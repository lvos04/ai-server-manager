"""Diagnose en voorstellen. De Hub bewaakt rollen, D09 en het beleid voor elk voorstel."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select

from hub import audit
from hub.actions import service, updateproef
from hub.ai import aanbevelingen, chat, feedback, flowconcept, kennis, plan, runner, tegoed, triage, veiligheid
from hub.deps import DB, Admin, Cursor, Idem, Limit, Operator, SettingsDep, Viewer, decode_cursor, encode_cursor
from hub.errors import HubError, trace_id_of
from hub.models import AuditEvent, IdempotencyRecord, IncidentFeedback
from hub.redact import redact_log_text
from hub.routers.actions import VaultDep, _afhandelen
from hub.runbooks.catalogus import runbook_hash
from hub.runbooks.engine import runbook_for
from hub.timeutil import UtcDateTime, utcnow

router = APIRouter(prefix="/api/v1/ai", tags=["AI-diagnose"])


class AanbiederUit(BaseModel):
    tegoed: tegoed.Tegoed
    bron: Literal["D09"] = "D09"
    observed_at: UtcDateTime


@router.get("/providers", summary="Gekozen aanbieder en het resterende inbegrepen maandtegoed")
def providers(db: DB, settings: SettingsDep, _: Viewer) -> AanbiederUit:
    now = utcnow()
    return AanbiederUit(tegoed=tegoed.stand(db, settings, now), observed_at=now)


@router.get("/audit", summary="Kredietreserveringen, diagnose-uitkomsten en AI-voorstellen")
def ai_audit(db: DB, _: Admin, limit: Limit = 50, cursor: Cursor = None) -> dict[str, Any]:
    q = select(AuditEvent).where(or_(AuditEvent.action.startswith("ai."), AuditEvent.actor_type == "ai"))
    if (before := decode_cursor(cursor)) is not None:
        q = q.where(AuditEvent.id < before)
    rows = list(db.scalars(q.order_by(AuditEvent.id.desc()).limit(limit + 1)))
    return {
        "items": [audit.to_dict(r) for r in rows[:limit]],
        "next_cursor": encode_cursor(rows[limit - 1].id) if len(rows) > limit else None,
    }


@router.get(
    "/kennis/{incident_id}", summary="Lokale bronnen bij een incident (logtekst alleen voor operators en beheerders)"
)
def ai_kennis(incident_id: uuid.UUID, db: DB, settings: SettingsDep, principal: Viewer) -> kennis.Kennis:
    return kennis.lees(db, settings, kennis.incident(db, incident_id, principal), principal)


@router.post("/chat", summary="Beantwoord een vrije vraag uit lokale leesbronnen")
def lees_chat(
    body: chat.ChatVraag,
    request: Request,
    response: Response,
    db: DB,
    settings: SettingsDep,
    principal: Viewer,
    idem: Idem,
) -> chat.ChatAntwoord:
    # POST houdt de vrije tekst uit URL en toegangslog. Iedere lezing toetst opnieuw de actuele rol en bron.
    recent = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.action == "ai.chat",
            AuditEvent.actor_id == principal.name,
            AuditEvent.at >= utcnow() - timedelta(minutes=1),
        )
    )
    if recent is not None and recent >= 30:
        raise HubError(
            429, "rate_limited", "Wacht een minuut voor de volgende chatvraag.", headers={"Retry-After": "60"}
        )
    antwoord = chat.antwoord(db, settings, principal, body)
    audit.record(
        db,
        actor_type="user",
        actor_id=principal.name,
        action="ai.chat",
        target_type="chat",
        target_id=str(idem.key),
        trace_id=trace_id_of(request),
        details={"onderwerp": antwoord.onderwerp},
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return antwoord


class DiagnoseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: uuid.UUID


class DiagnoseUit(BaseModel):
    incident_id: uuid.UUID
    regel: str
    melding: str
    gebeurtenissen: int
    status: str
    advies: str | None
    zekerheid_regel: float | None
    bron: str
    observed_at: UtcDateTime


def _frequentie(db: DB, idem: Idem) -> None:
    aantal = db.scalar(
        select(func.count())
        .select_from(IdempotencyRecord)
        .where(IdempotencyRecord.scope == idem.scope, IdempotencyRecord.created_at >= utcnow() - timedelta(minutes=1))
    )
    if aantal is not None and aantal >= 30:
        raise HubError(
            429, "rate_limited", "Wacht een minuut voordat je een nieuw verzoek doet.", headers={"Retry-After": "60"}
        )


@router.post(
    "/diagnose",
    response_model=DiagnoseUit,
    summary="Verklaar een incident met vaste regels en zo nodig een begrensde analyse",
)
def diagnose(
    body: DiagnoseIn, request: Request, db: DB, settings: SettingsDep, principal: Operator, idem: Idem
) -> JSONResponse:
    inc = kennis.incident(db, body.incident_id, principal)
    if (replay := idem.replay()) is not None:
        return replay
    _frequentie(db, idem)
    bronnen = kennis.lees(db, settings, inc, principal)
    regel, melding = triage.beoordeel(db, inc, bronnen)
    status, advies = "vaste_regel", None
    if regel == "geen_regel" and bronnen.incident.classificatie != "sensitive":
        telling = runner.Triage(
            ernst=bronnen.incident.ernst,
            gebeurtenissen=inc.aantal,
            inventaris=bronnen.inventaris.status,
            logregels=len(bronnen.logs),
        )
        status, taak = tegoed.reserveer(db, settings, idem.key, principal.name, telling)
        if taak is not None:
            antwoord = runner.vraag_runner(taak)
            status, advies = antwoord.status, antwoord.analyse
            if status == "tegoed_op":
                tegoed.uitgeput(db, taak)
    elif regel == "geen_regel":
        status = "alleen_lokaal"
    audit.record(
        db,
        actor_type="user",
        actor_id=principal.name,
        action="ai.diagnose",
        target_type="incident",
        target_id=str(inc.id),
        trace_id=trace_id_of(request),
        details={"status": status, "regel": regel},
    )
    uitkomst = DiagnoseUit(
        incident_id=inc.id,
        regel=regel,
        melding=melding,
        gebeurtenissen=inc.aantal,
        status=status,
        advies=advies,
        zekerheid_regel=bronnen.incident.zekerheid,
        bron=f"/api/v1/ai/kennis/{inc.id}",
        observed_at=inc.laatste_op,
    )
    return idem.save(200, uitkomst.model_dump(mode="json"))


class PlanIn(DiagnoseIn):
    action_id: str | None = Field(default=None, min_length=1, max_length=96)
    target: dict[str, str] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    expected_version: str | None = Field(default=None, max_length=300)


class PlanUit(BaseModel):
    """De gedeelde actieroute levert ook de overige preview- en goedkeuringsvelden."""

    model_config = ConfigDict(extra="allow")
    request_id: uuid.UUID
    status: str
    action_id: str
    target: dict[str, str]
    actor: dict[str, str]
    risk_class: Literal["R0", "R1", "R2", "R3"]
    evidence_ids: list[str]
    runbook_hash: str | None = None
    preview: dict[str, Any]
    preview_hash: str
    policy_hash: str
    resource_etag: str
    goedkeuring_nodig: bool


@router.post(
    "/plan", status_code=201, response_model=PlanUit, summary="Maak een gebonden ActionProposal bij een incident"
)
def maak_plan(
    body: PlanIn, request: Request, db: DB, settings: SettingsDep, principal: Operator, idem: Idem, vault: VaultDep
) -> JSONResponse:
    inc = kennis.incident(db, body.incident_id, principal, vergrendel=True)

    def werk() -> tuple[int, dict[str, Any]]:
        _frequentie(db, idem)
        voorstel = plan.voorstel(
            db,
            settings,
            vault,
            inc,
            request_id=idem.key,
            action_id=body.action_id,
            target=body.target,
            parameters=body.parameters,
            expected_version=body.expected_version,
            trace_id=trace_id_of(request),
        )
        audit.record(
            db,
            actor_type="user",
            actor_id=principal.name,
            action="ai.plan",
            target_type="action_request",
            target_id=str(idem.key),
            trace_id=trace_id_of(request),
            details={"incident_id": str(inc.id)},
        )
        return 201, voorstel

    return _afhandelen(request, idem, werk)


@router.post("/flowconcept", summary="Ontwerp een uitgeschakelde flow met een lokale testgebeurtenis")
def ontwerp_flow(body: flowconcept.FlowConcept, db: DB, principal: Operator, idem: Idem) -> JSONResponse:
    if (replay := idem.replay()) is not None:
        return replay
    uit = flowconcept.voorstel(body, idem.key)
    passend, afwijkend = flowconcept.meet(body, uit["concept"])
    audit.record(
        db,
        actor_type="user",
        actor_id=principal.name,
        action="ai.flow.drafted",
        target_type="flowconcept",
        target_id=str(idem.key),
        details={"gebeurtenis": body.wanneer, "maker": principal.id, "door_filter": passend, "afwijkend": afwijkend},
    )
    return idem.save(200, {**uit, "concept_id": str(idem.key)})


@router.get("/flowconcept/{concept_id}/zandbak", summary="Lees de gemeten lokale proef van je eigen flowconcept")
def zandbak(concept_id: uuid.UUID, db: DB, principal: Operator) -> flowconcept.ZandbakUit:
    proef = db.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.action == "ai.flow.drafted",
            AuditEvent.target_id == str(concept_id),
            AuditEvent.details["maker"].astext == principal.id,
        )
        .order_by(AuditEvent.id.desc())
        .limit(1)
    )
    if proef is None:
        raise HubError(404, "not_found", "Geen zandbakmeting voor dit concept.")
    return flowconcept.ZandbakUit(
        concept_id=concept_id,
        wanneer=proef.details["gebeurtenis"],
        passend=proef.details.get("door_filter"),
        afwijkend=proef.details["afwijkend"],
        observed_at=proef.at,
    )


@router.get("/veiligheidsrapport", summary="Kritieke veiligheidstoetsen van de draaiende release")
def lees_veiligheidsrapport(_: Viewer) -> veiligheid.ReleaseStand:
    return veiligheid.lees(veiligheid.BEWIJSMAP)


@router.get("/aanbevelingen", summary="Runbookadviezen met de gemeten tijd tot herstel van het bronincident")
def lees_aanbevelingen(db: DB, _: Admin, limit: Limit = 50, cursor: Cursor = None) -> aanbevelingen.Aanbevelingen:
    offset = decode_cursor(cursor) or 0
    if not 0 <= offset <= 2**31 - 1:
        raise HubError(400, "invalid_cursor", "Ongeldige cursor.")
    return aanbevelingen.lees(db, limit, offset)


@router.get("/feedback/{incident_id}", summary="Lees eigen feedback en de beoordeling van dit runbook")
def lees_feedback(incident_id: uuid.UUID, db: DB, principal: Admin) -> dict[str, Any]:
    inc = kennis.incident(db, incident_id, principal)
    rij = db.get(IncidentFeedback, (inc.id, uuid.UUID(principal.id)))
    rb = runbook_for(inc)
    return {
        "eigen": {"waardering": rij.waardering, "toelichting": rij.toelichting} if rij else None,
        "ervaring": feedback.ervaring(db, rb.id) if rb else None,
    }


@router.put("/feedback/{incident_id}", summary="Bewaar eigen feedback bij het lokale hersteladvies")
def schrijf_feedback(
    incident_id: uuid.UUID, body: feedback.Beoordeling, db: DB, principal: Admin, idem: Idem
) -> JSONResponse:
    if (replay := idem.replay()) is not None:
        return replay
    inc = kennis.incident(db, incident_id, principal, vergrendel=True)
    rb = runbook_for(inc)
    beheerder_id = uuid.UUID(principal.id)
    if body.alleen_waardering:
        # Het scherm wijzigt alleen de keuze. Behoud de huidige toelichting onder hetzelfde incidentslot als wissen.
        vorige = db.get(IncidentFeedback, (inc.id, beheerder_id))
        toelichting = vorige.toelichting if vorige is not None else ""
    else:
        toelichting = redact_log_text(body.toelichting, max_len=500)
    db.merge(
        IncidentFeedback(
            incident_id=inc.id,
            beheerder_id=beheerder_id,
            runbook_id=rb.id if rb else None,
            runbook_hash=runbook_hash() if rb else None,
            waardering=body.waardering,
            toelichting=toelichting,
        )
    )
    audit.record(
        db,
        actor_type="user",
        actor_id=principal.name,
        action="ai.feedback.saved",
        target_type="incident",
        target_id=str(inc.id),
        details={},
    )
    # De herhaalcache bevat geen beoordeling of tekst die na verwijderen terug zou kunnen komen.
    return idem.save(200, {"incident_id": str(inc.id), "opgeslagen": True})


@router.delete("/feedback/{incident_id}", summary="Verwijder eigen feedback bij dit incident")
def verwijder_feedback(incident_id: uuid.UUID, db: DB, principal: Admin, idem: Idem) -> JSONResponse:
    if (replay := idem.replay()) is not None:
        return replay
    inc = kennis.incident(db, incident_id, principal, vergrendel=True)
    rij = db.get(IncidentFeedback, (inc.id, uuid.UUID(principal.id)))
    if rij is not None:
        db.delete(rij)
    return idem.save(200, {"incident_id": str(inc.id), "verwijderd": True})


@router.post(
    "/updateplan/{app_id}",
    status_code=201,
    response_model=PlanUit,
    summary="Stel een geteste update voor via de pre-updatepoort",
)
def stel_update_voor(
    app_id: uuid.UUID,
    body: updateproef.Kandidaat,
    request: Request,
    db: DB,
    settings: SettingsDep,
    vault: VaultDep,
    principal: Operator,
    idem: Idem,
) -> JSONResponse:
    def werk() -> tuple[int, dict[str, Any]]:
        _frequentie(db, idem)
        app = updateproef.doel(db, app_id)
        target = {"host_id": "nas-primary", "app_id": app.runtime_id}
        service.voorcontrole(db, "app.update", target, body.parameters)
        updateproef.controleer_kandidaat(target, body.parameters)
        proef = updateproef.eis_groen(db, app.id, body.parameters)
        voorstel = service.stel_voor(
            db,
            settings,
            vault,
            None,
            actor=("ai", "hub-ai"),
            request_id=idem.key,
            action_id="app.update",
            target=target,
            parameters=body.parameters,
            reason=f"Bijwerking na testrun {proef.testrun}.",
            risk_claim=None,
            evidence_ids=updateproef.referenties(proef),
            expected_version=None,
            expires_in_seconds=300,
            trace_id=trace_id_of(request),
        )

        audit.record(
            db,
            actor_type="user",
            actor_id=principal.name,
            action="ai.update.proposed",
            target_type="action_request",
            target_id=str(idem.key),
            trace_id=trace_id_of(request),
        )
        return 201, voorstel

    return _afhandelen(request, idem, werk)
