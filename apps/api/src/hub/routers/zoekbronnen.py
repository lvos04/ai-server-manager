"""Zoekbronnen, toestemming, indexstatus en privacy (S-P5-58; B07-001, B07-002, B07-006, EX43, EX44).

Volgt het patroon van ``routers/zoeken.py``: per aanroep een nieuwe gebruikers-JWT, via ``servicecalls`` (geen
redirects, korte timeouts, antwoord hooguit 1 MiB). De dienst beslist over rechten; de Hub weigert alleen vooraf wie
nooit mag schrijven (viewer, kind). Schrijfroutes geven de Hub-``Idempotency-Key`` door aan de dienst. Een dienst die
niet gekoppeld of niet bereikbaar is geeft ``status: "onbekend"`` met een vaste reden (nooit een kale 500).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from hub import audit, servicecalls
from hub.deps import DB, AnyUser, Idem, Operator, Principal, SettingsDep, get_keyring
from hub.errors import HubError
from hub.keys import KeyRing
from hub.models import Service
from hub.registry import service_base_url
from hub.timeutil import iso, utcnow

APP_ID = "zoeken-en-persoonlijke-ai"
router = APIRouter(prefix="/api/v1/zoeken", tags=["zoekbronnen"])
KeyRingDep = Annotated[KeyRing, Depends(get_keyring)]

_CONFLICT = {
    "geen_toestemming": "Deze bron heeft geen toestemming; er wordt niets gelezen of geïndexeerd.",
    "bron_ingetrokken": "Deze bron is ingetrokken.",
}


class Toestemming(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scopes: list[str] = Field(min_length=1, max_length=10)
    consent_text_version: str = Field(max_length=40)
    bevestiging: Literal[True] = Field(description="De eigenaar heeft de toestemmingstekst gelezen.")


class Intrekking(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reden: str = Field(default="", max_length=200)


def _onbekend(reden: str, **extra: Any) -> dict[str, Any]:
    return {"status": "onbekend", "reden": reden, "observed_at": iso(utcnow()), **extra}


def _aanroep(
    db: DB,
    settings: SettingsDep,
    keyring: KeyRing,
    gebruiker: Principal,
    methode: str,
    pad: str,
    *,
    body: dict[str, Any] | None = None,
    sleutel: str | None = None,
    raw_body: bytes | None = None,
    content_type: str | None = None,
) -> dict[str, Any] | servicecalls.CallResult:
    """Het antwoord van de dienst, of een ``onbekend``-dict als de dienst niet te bereiken is."""
    dienst = db.scalar(select(Service).where(Service.app_id == APP_ID, Service.status == "active"))
    if dienst is None:
        return _onbekend("bron_niet_gekoppeld")
    basis, reden = service_base_url(db, settings, dienst)
    if basis is None:
        return _onbekend(reden or "bron_niet_beschikbaar")
    assert gebruiker.role is not None
    token, _ = keyring.issue_user_jwt(
        subject=gebruiker.id, audience=APP_ID, roles=[gebruiker.role.value], ttl_seconds=settings.jwt_ttl_seconds
    )
    try:
        return servicecalls.call(
            basis,
            methode,
            pad,
            bearer=token,
            body=body,
            raw_body=raw_body,
            content_type=content_type,
            idempotency_key=sleutel,
            connect_timeout=settings.service_call_connect_timeout,
            read_timeout=settings.service_call_read_timeout,
        )
    except servicecalls.ServiceCallError as exc:
        return _onbekend("bron_niet_bereikbaar", detail=exc.reason)


def _vertaal(res: dict[str, Any] | servicecalls.CallResult, *, schrijven: bool) -> dict[str, Any]:
    """Zet het dienstantwoord om; een mislukte schrijfactie wordt nooit als gelukt of leeg getoond."""
    if isinstance(res, dict):
        return res
    if res.status in (200, 201, 202) and res.body is not None:
        return {"status": "ok", "resultaat": res.body, "observed_at": iso(utcnow())}
    if res.status in (401, 403):
        if schrijven:
            raise HubError(403, "forbidden", "De zoekdienst weigert deze handeling voor jouw rol of voor deze bron.")
        return _onbekend("leesrecht_geweigerd")
    if res.status == 404:
        raise HubError(404, "not_found", "Deze bron bestaat niet of is niet voor jou zichtbaar.")
    if res.status == 409:
        code = res.code or "conflict"
        raise HubError(409, code, _CONFLICT.get(code, "De zoekdienst kan dit nu niet uitvoeren."))
    if res.status == 422:
        raise HubError(422, "validation_error", "De zoekdienst weigert deze invoer. Controleer de gekozen onderdelen.")
    if res.status == 429:
        raise HubError(429, "rate_limited", "Te veel aanvragen achter elkaar. Probeer het zo opnieuw.")
    if res.status in (501, 503) and res.code in ("capability_unavailable", "dependency_unavailable"):
        return _onbekend(res.code, detail=res.reason)
    return _onbekend("bron_niet_beschikbaar", detail=f"http_{res.status}")


def _opschoning(body: dict[str, Any]) -> dict[str, Any]:
    """Wat de dienst na het verwijderen zelf teruglas. Ontbreekt iets, dan staat er ``None``: nooit een aanname."""
    run = body.get("opschonen")
    run = run if isinstance(run, dict) else {}
    ver = run.get("verification")
    ver = ver if isinstance(ver, dict) else {}
    counts = run.get("counts")
    counts = counts if isinstance(counts, dict) else {}

    def tellers(waarde: Any) -> dict[str, int]:
        return (
            {k: v for k, v in waarde.items() if isinstance(v, int) and not isinstance(v, bool)}
            if isinstance(waarde, dict)
            else {}
        )

    na = tellers(ver.get("na_verwijderen"))
    return {
        "gecontroleerd": run.get("status") == "succeeded" and ver.get("leeg") is True,
        "run_status": run.get("status") if isinstance(run.get("status"), str) else None,
        "fout": run.get("error_code") if isinstance(run.get("error_code"), str) else None,
        "verwijderd": tellers(counts.get("verwijderd")),
        "resterend": na,
        "resterende_documenten": na.get("documenten"),
    }


def _lees(db: DB, settings: SettingsDep, keyring: KeyRing, gebruiker: Principal, pad: str) -> dict[str, Any]:
    return _vertaal(_aanroep(db, settings, keyring, gebruiker, "GET", pad), schrijven=False)


@router.get("/bronnen", summary="Zoekbronnen met toestemming en afgeleide data (de zoekdienst beslist wat je ziet)")
def bronnen(db: DB, settings: SettingsDep, gebruiker: AnyUser, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, "/search/v1/sources")


@router.get("/bronnen/toestemmingstekst", summary="Actuele toestemmingstekst en scopes per bronsoort")
def toestemmingstekst(db: DB, settings: SettingsDep, gebruiker: AnyUser, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, "/search/v1/consent-text")


@router.get("/bronnen/{bron}/runs", summary="Indexstatus: laatste runs van een bron met aantallen en fouten")
def runs(bron: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: AnyUser, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, f"/search/v1/sources/{bron}/runs")


@router.get("/privacy", summary="Privacyrapport van de ingelogde gebruiker (eigen bronnen en afgeleide data)")
def privacy(db: DB, settings: SettingsDep, gebruiker: AnyUser, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, "/search/v1/privacy/report")


def _schrijf(
    db: DB,
    settings: SettingsDep,
    keyring: KeyRing,
    gebruiker: Principal,
    idem: Idem,
    methode: str,
    pad: str,
    body: dict[str, Any],
    actie: str,
    bron: uuid.UUID,
    details: dict[str, Any],
    *,
    opschoning: bool = False,
) -> Any:
    if (replay := idem.replay()) is not None:
        return replay
    uitkomst = _vertaal(
        _aanroep(db, settings, keyring, gebruiker, methode, pad, body=body, sleutel=str(idem.key)), schrijven=True
    )
    if uitkomst["status"] != "ok":
        return uitkomst  # er is niets gebeurd: geen audit, geen bewaard antwoord, de beheerder kan opnieuw proberen
    if opschoning:
        uitkomst["opschoning"] = _opschoning(uitkomst["resultaat"])
    audit.record(
        db,
        actor_type="user",
        actor_id=gebruiker.name,
        action=actie,
        target_type="zoekbron",
        target_id=str(bron),
        details=details,
    )
    return idem.save(200, uitkomst)


@router.post(
    "/bronnen/{bron}/toestemming",
    summary="Toestemming geven voor één bron (operator of beheerder; de dienst controleert de eigenaar)",
)
def geef_toestemming(
    bron: uuid.UUID,
    body: Toestemming,
    db: DB,
    settings: SettingsDep,
    gebruiker: Operator,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"/search/v1/sources/{bron}/consent",
        body.model_dump(mode="json"), "zoeken.toestemming_gegeven", bron,
        {"scopes": body.scopes, "tekstversie": body.consent_text_version},
    )  # fmt: skip


@router.post(
    "/bronnen/{bron}/intrekken", summary="Toestemming intrekken en alle afgeleide data van de bron verwijderen"
)
def trek_in(
    bron: uuid.UUID,
    body: Intrekking,
    db: DB,
    settings: SettingsDep,
    gebruiker: Operator,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"/search/v1/sources/{bron}/revoke",
        body.model_dump(), "zoeken.toestemming_ingetrokken", bron, {"reden": body.reden},
        opschoning=True,
    )  # fmt: skip


@router.post(
    "/bronnen/{bron}/herindexeren",
    summary="Opnieuw indexeren aanvragen (alleen met toestemming; operator of beheerder)",
)
def herindexeer(
    bron: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: Operator, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", "/search/v1/reindex",
        {"source_id": str(bron)}, "zoeken.herindexeren_gevraagd", bron, {},
    )  # fmt: skip
