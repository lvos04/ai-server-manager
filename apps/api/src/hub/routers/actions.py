"""Acties, previews en goedkeuringen (contract 1.3 §8; B01-007, B01-003, B02-005/006; ADR-0030).

Eén weg voor elke wijziging buiten de Hub:

1. ``POST /api/v1/actions`` — een getypt voorstel (``ActionProposal``). De policy-engine bepaalt de risicoklasse;
   ``risk_claim`` uit het voorstel wordt bewaard en genegeerd. Het antwoord bevat de preview en drie hashes.
2. ``POST /api/v1/actions/{id}/approve`` — alleen een beheerder keurt een actie goed voor de getoonde preview
   met (``preview_hash``, ``resource_etag``, ``policy_hash``). Hooguit 15 minuten geldig, één keer bruikbaar.
3. ``POST /api/v1/actions/{id}/execute`` — de Hub controleert alles opnieuw, ondertekent een ``ExecutionRequest`` en
   stuurt dat naar de executor. De executor controleert zelf nog eens en voert uit met readback.

De Hub heeft geen schrijfsleutel van TrueNAS en geen route om een blokkade weg te klikken. Deze routes zijn alleen voor
gebruikerssessies. Een flow stelt voor via het event ``flow.action.requested`` in de inbox (``hub/actions/flows.py``,
B01-008); diensten en de AI krijgen een eigen ingang in een latere fase.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from hub import audit
from hub.actions import beleid, mso, service, updateproef
from hub.actions import blokkades as blok_mod
from hub.catalog import plannen
from hub.deps import (
    DB,
    Admin,
    Cursor,
    Idem,
    Idempotency,
    Limit,
    Operator,
    SettingsDep,
    Viewer,
    decode_cursor,
    encode_cursor,
    get_keyring,
    get_vault,
)
from hub.errors import HubError, error_body, trace_id_of
from hub.keys import KeyRing
from hub.models import ActionRequest
from hub.timeutil import iso, utcnow
from hub.vault import Vault

router = APIRouter(prefix="/api/v1", tags=["acties en goedkeuringen"])
VaultDep = Annotated[Vault, Depends(get_vault)]
KeyRingDep = Annotated[KeyRing, Depends(get_keyring)]

SHA = r"^sha256:[0-9a-f]{64}$"
StatusFilter = Literal[
    "alle",
    "open",
    "wacht_op_goedkeuring",
    "klaar",
    "goedgekeurd",
    "afgewezen",
    "concept",
    "geweigerd",
    "bezig",
    "uitgevoerd",
    "mislukt",
    "afwijking",
    "onbekend",
    "verlopen",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActorIn(Strict):
    type: str = Field(min_length=1, max_length=16)
    id: str = Field(min_length=1, max_length=80)


class ProposalIn(Strict):
    """``ActionProposal`` (contract §8). ``idempotency_key`` staat in de header; in de body mag hij ook, mits gelijk."""

    idempotency_key: uuid.UUID | None = None
    adapter_link_id: uuid.UUID | None = Field(default=None, description="Bevestigde MSO-instantie voor een wijziging.")
    action_id: str = Field(min_length=1, max_length=96, description="Getypte actie uit de allowlist, bv. app.restart.")
    target: dict[str, Any] = Field(default_factory=dict)
    parameters: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(min_length=1, max_length=500)
    actor: ActorIn | None = Field(default=None, description="Moet passen bij de aangemelde gebruiker.")
    expected_version: str | None = Field(default=None, max_length=300, description="ETag die de aanvrager zag.")
    risk_claim: str | None = Field(default=None, max_length=16, description="Wordt bewaard en genegeerd.")
    evidence_ids: list[Annotated[str, Field(min_length=1, max_length=128)]] = Field(default_factory=list, max_length=20)
    expires_in_seconds: int = Field(default=3600, ge=60, le=86400)


class ApproveIn(Strict):
    """De drie hashes van de preview die de beheerder zag; wijkt er één af, dan is er niets goedgekeurd."""

    preview_hash: str = Field(pattern=SHA)
    resource_etag: str = Field(min_length=1, max_length=300)
    policy_hash: str = Field(pattern=SHA)
    bevestig_naam: str | None = Field(default=None, max_length=200, description="Exacte doelnaam bij R3.")


class RejectIn(Strict):
    reden: str = Field(min_length=1, max_length=300)


class NoodstopIn(Strict):
    actief: bool
    reden: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _reden(self) -> NoodstopIn:
        if self.actief and not (self.reden or "").strip():
            raise ValueError("een reden is verplicht bij het inschakelen van de noodstop")
        return self


def _afhandelen(request: Request, idem: Idempotency, werk: Callable[[], tuple[int, dict[str, Any]]]) -> JSONResponse:
    """Idempotent uitvoeren. Een :class:`service.Bewaard`-fout wordt mét de toestandswijziging vastgelegd; elke
    andere fout laat de database ongemoeid."""
    replay = idem.replay()
    if replay is not None:
        return replay
    try:
        status, body = werk()
    except service.Bewaard as exc:
        return idem.save(exc.status, error_body(request, exc.code, exc.message, exc.details))
    return idem.save(status, body)


# ------------------------------------------------------------------ beleid en noodstop
@router.get("/policy", summary="Het risicobeleid: acties, klassen, blokkades en policy_hash (alleen-lezen)")
def get_policy(_: Viewer) -> dict[str, Any]:
    return {**beleid.weergave(beleid.get_policy()), "observed_at": iso(utcnow())}


@router.get("/actions/noodstop", summary="Staat de noodstop aan? (dan voert de Hub geen enkele actie uit)")
def get_noodstop(db: DB, _: Viewer) -> dict[str, Any]:
    return blok_mod.noodstop(db)


@router.put("/actions/noodstop", summary="Noodstop in- of uitschakelen (alleen beheerder)")
def put_noodstop(body: NoodstopIn, request: Request, db: DB, principal: Admin, idem: Idem) -> JSONResponse:
    # Een herhaling met dezelfde Idempotency-Key geeft altijd de werkelijke stand terug, nooit het bewaarde antwoord van
    # toen (S-P2-040, R-VEILIG-4; ADR-0030 besluit 32). Alleen de veilige kant wordt opnieuw gezet: een herhaald
    # aan-verzoek zet de noodstop echt aan; een herhaald uit-verzoek wijzigt niets, zodat het een noodstop die een ander
    # daarna heeft gezet niet opheft (herstelronde 2, R-VEILIG-7). Een sleutel die al voor een ander verzoek is
    # gebruikt, blijft 422 (``Idempotency.replay``).
    herhaling = idem.replay() is not None
    if herhaling and not body.actief:
        return JSONResponse(blok_mod.noodstop(db), status_code=200)
    staat = blok_mod.zet_noodstop(db, actief=body.actief, reden=(body.reden or "").strip() or None, door=principal.name)
    audit.record(
        db,
        actor_type="user",
        actor_id=principal.name,
        action="action.emergency_stop.enabled" if body.actief else "action.emergency_stop.disabled",
        target_type="hub_setting",
        target_id=blok_mod.NOODSTOP_KEY,
        details={"reden": staat["reden"]},
        trace_id=trace_id_of(request),
    )
    if herhaling:
        db.commit()
        return JSONResponse(staat, status_code=200)
    return idem.save(200, staat)


# ------------------------------------------------------------------ voorstellen
@router.post(
    "/actions",
    status_code=201,
    summary="Actie voorstellen: classificatie, preview en hashes (er wordt nog niets uitgevoerd)",
)
def propose(
    body: ProposalIn,
    request: Request,
    db: DB,
    settings: SettingsDep,
    vault: VaultDep,
    keyring: KeyRingDep,
    principal: Operator,
    idem: Idem,
) -> JSONResponse:
    if body.idempotency_key is not None and body.idempotency_key != idem.key:
        raise HubError(
            422,
            "idempotency_key_past_niet",
            "idempotency_key in het voorstel moet gelijk zijn aan de header Idempotency-Key.",
        )
    if body.actor is not None and (body.actor.type != "user" or body.actor.id != principal.name):
        # Een voorstel namens iemand anders bestaat hier niet: de actor is altijd de aangemelde gebruiker.
        raise HubError(422, "actor_past_niet", "actor in het voorstel past niet bij de aangemelde gebruiker.")
    if request.query_params and body.action_id.strip().lower().startswith("mso."):
        raise HubError(422, "parameters_ongeldig", "Een MSO-voorstel accepteert uitsluitend de gebonden invoervelden.")
    service.voorcontrole(db, body.action_id, body.target, body.parameters, principal)

    def werk() -> tuple[int, dict[str, Any]]:
        return 201, service.stel_voor(
            db,
            settings,
            vault,
            principal,
            request_id=idem.key,
            action_id=body.action_id,
            adapter_link_id=body.adapter_link_id,
            target=body.target,
            parameters=body.parameters,
            reason=body.reason.strip(),
            risk_claim=body.risk_claim,
            evidence_ids=body.evidence_ids,
            expected_version=body.expected_version,
            expires_in_seconds=body.expires_in_seconds,
            keyring=keyring,
            trace_id=trace_id_of(request),
        )

    return _afhandelen(request, idem, werk)


@router.get("/actions", summary="Voorstellen en uitvoeringen (nieuwste eerst, cursor)")
def list_actions(
    db: DB,
    _: Viewer,
    limit: Limit = 50,
    cursor: Cursor = None,
    status: StatusFilter = "alle",
    action_id: str | None = Query(default=None, max_length=96),
) -> dict[str, Any]:
    now = utcnow()
    service.veeg(db, now)
    db.commit()
    offset = decode_cursor(cursor) or 0
    stmt = select(ActionRequest)
    if status == "open":
        stmt = stmt.where(ActionRequest.status.in_(service.OPEN))
    elif status != "alle":
        stmt = stmt.where(ActionRequest.status == status)
    if action_id:
        stmt = stmt.where(ActionRequest.action_id == action_id.strip().lower())
    rows = list(
        db.scalars(stmt.order_by(ActionRequest.aangemaakt_op.desc(), ActionRequest.id).offset(offset).limit(limit + 1))
    )
    return {
        "items": [service.weergave(db, r) for r in rows[:limit]],
        "next_cursor": encode_cursor(offset + limit) if len(rows) > limit else None,
        "noodstop": blok_mod.noodstop(db),
        "bijgewerkt_op": iso(now),
    }


@router.get("/actions/{request_id}", summary="Eén voorstel met preview, hashes, blokkades, goedkeuring en uitkomst")
def get_action(request_id: uuid.UUID, db: DB, _: Viewer) -> dict[str, Any]:
    service.veeg(db)
    db.commit()
    return service.weergave(db, service.haal(db, request_id))


@router.get("/actions/{request_id}/open-in-mso", summary="Oorspronkelijke wijziging openen in MSO")
def open_in_mso(request_id: uuid.UUID, db: DB, _: Viewer, settings: SettingsDep) -> RedirectResponse:
    req = service.haal(db, request_id)
    if req.action_id not in (mso.SAB, mso.QB) or not req.preview_hash:
        raise HubError(404, "not_found", "Deze actie heeft geen MSO-wijziging.")
    url = mso.teruglink(db, settings, req.preview["huidig"]["mso_binding"], req.target["change_id"])
    return RedirectResponse(
        url, status_code=303, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    )


# ------------------------------------------------------------------ goedkeuren, afwijzen, uitvoeren
@router.post(
    "/actions/{request_id}/approve",
    summary="Actie goedkeuren voor precies deze preview (beheerder; 15 minuten, één keer bruikbaar)",
)
def approve(
    request_id: uuid.UUID,
    body: ApproveIn,
    request: Request,
    db: DB,
    settings: SettingsDep,
    vault: VaultDep,
    keyring: KeyRingDep,
    principal: Admin,
    idem: Idem,
) -> JSONResponse:
    req = service.haal(db, request_id, vergrendel=True)
    if req.action_id in (mso.SAB, mso.QB) and request.query_params:
        raise HubError(422, "parameters_ongeldig", "De MSO-goedkeuring accepteert alleen de drie gebonden velden.")

    def werk() -> tuple[int, dict[str, Any]]:
        plannen.hercontroleer(db, settings, keyring, req)
        return 200, service.keur_goed(
            db,
            settings,
            vault,
            principal,
            req,
            preview_hash=body.preview_hash,
            resource_etag=body.resource_etag,
            policy_hash=body.policy_hash,
            bevestig_naam=body.bevestig_naam,
            trace_id=trace_id_of(request),
            keyring=keyring,
        )

    return _afhandelen(request, idem, werk)


@router.post("/actions/{request_id}/reject", summary="Voorstel afwijzen (beheerder); er wordt niets uitgevoerd")
def reject(
    request_id: uuid.UUID, body: RejectIn, request: Request, db: DB, principal: Admin, idem: Idem
) -> JSONResponse:
    def werk() -> tuple[int, dict[str, Any]]:
        return 200, service.wijs_af(
            db,
            principal,
            service.haal(db, request_id, vergrendel=True),
            reden=body.reden.strip(),
            trace_id=trace_id_of(request),
        )

    return _afhandelen(request, idem, werk)


@router.post(
    "/actions/{request_id}/execute",
    summary="Uitvoeren: alles opnieuw controleren, ondertekenen en naar de executor (R2/R3: alleen beheerder)",
)
def execute(
    request_id: uuid.UUID,
    request: Request,
    db: DB,
    settings: SettingsDep,
    vault: VaultDep,
    keyring: KeyRingDep,
    principal: Operator,
    idem: Idem,
    body: dict[str, Any] | None = None,
) -> JSONResponse:
    # Gebruik de opgeslagen actie en de huidige rol, ook bij een idempotente herhaling.
    req = service.haal(db, request_id, vergrendel=True)
    if req.action_id.startswith("mso.") and (body or request.query_params):
        raise HubError(422, "parameters_ongeldig", "De uitvoering accepteert uitsluitend het goedgekeurde voorstel.")
    service.controleer_kloonrol(req.action_id, principal)

    def werk() -> tuple[int, dict[str, Any]]:
        plannen.hercontroleer(db, settings, keyring, req)
        try:
            return service.voer_uit(db, settings, vault, keyring, principal, req, trace_id=trace_id_of(request))
        finally:
            plannen.na_uitvoering(db, settings, keyring, req)

    return _afhandelen(request, idem, werk)


@router.post(
    "/actions/{request_id}/reconcile",
    summary="Onbekende uitkomst ophelderen met het journaal van de executor (alleen lezen; er wordt niets herhaald)",
)
def reconcile(
    request_id: uuid.UUID,
    request: Request,
    db: DB,
    settings: SettingsDep,
    keyring: KeyRingDep,
    vault: VaultDep,
    principal: Operator,
    idem: Idem,
) -> JSONResponse:
    def werk() -> tuple[int, dict[str, Any]]:
        return service.haal_uitkomst_op(
            db, settings, keyring, principal, service.haal(db, request_id, vergrendel=True), vault
        )

    return _afhandelen(request, idem, werk)


@router.put("/apps/{app_id}/updateproef", summary="Leg als beheerder de uitkomst van de kandidaat-test vast")
def bewaar_updateproef(
    app_id: uuid.UUID, body: updateproef.ProefIn, db: DB, principal: Admin, idem: Idem
) -> JSONResponse:
    if (replay := idem.replay()) is not None:
        return replay
    app = updateproef.doel(db, app_id, vergrendel=True)
    target = {"host_id": "nas-primary", "app_id": app.runtime_id}
    service.voorcontrole(db, "app.update", target, body.parameters)
    updateproef.controleer_kandidaat(target, body.parameters)
    proef = updateproef.registreer(db, app, body)
    details = {"testrun": proef.testrun, "resultaat": proef.resultaat, "parameters_hash": proef.parameters_hash}
    audit.record(
        db,
        actor_type="user",
        actor_id=principal.name,
        action="app.update.test_recorded",
        target_type="catalog_app",
        target_id=str(app.id),
        details=details,
    )
    return idem.save(200, details)
