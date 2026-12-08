"""Scherm Netwerk: leesroutes en voorstellen naar home-control-hub (S-P5-56; B10-001 t/m B10-006, EX33 schermdeel).

Patroon van ``routers/zoekbronnen.py``: per aanroep een nieuwe gebruikers-JWT, via ``servicecalls`` (geen redirects,
korte timeouts, antwoord hooguit 1 MiB). Lezen vanaf viewer (kind krijgt 403), markeren en voorstellen vanaf operator
met ``Idempotency-Key`` en audit. home-control-hub maskeert MAC- en tailnet-adressen al voor een viewer; de Hub
maskeert ze voor elke rol onder operator nog een keer (verdediging in de diepte). Een 501 ``capability_unavailable``
wordt ``status: "niet_beschikbaar"`` met de reden uit het antwoord; niet gekoppeld, onbereikbaar of 5xx wordt
``status: "onbekend"`` (nooit een kale 500). Geen enkele route voert iets uit: schrijven is alleen een voorstel.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from hub import audit, servicecalls
from hub.deps import DB, Idem, Operator, Principal, SettingsDep, Viewer, get_keyring
from hub.errors import HubError
from hub.keys import KeyRing
from hub.models import Service
from hub.registry import service_base_url
from hub.security import Role
from hub.timeutil import iso, utcnow

APP_ID = "home-control-hub"
BASIS = "/integrations/v1/network"
router = APIRouter(prefix="/api/v1/netwerk", tags=["netwerk"])
KeyRingDep = Annotated[KeyRing, Depends(get_keyring)]
Limiet = Annotated[int, Query(ge=1, le=200)]

#: rollen die volledige MAC- en tailnet-adressen en tunnelhostnamen mogen zien (gelijk aan home-control-hub)
VOLLEDIG = frozenset({Role.admin, Role.operator})
_MAC = re.compile(r"\b[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}\b")

Tekst = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Terugdraaiplan = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]


class DnsVoorstel(BaseModel):
    """Vorm van ``DnsRuleProposal`` in home-control-hub; alleen een voorstel, nooit een wijziging in AdGuard Home."""

    model_config = ConfigDict(extra="forbid")
    rule_kind: Literal["blokkeren", "toestaan"]
    pattern: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)]
    scope: Literal["pilot", "kinderprofiel", "netwerkbreed"]
    reason: Tekst
    rollback_plan: Terugdraaiplan
    rollback_ttl_s: int = Field(ge=60, le=7 * 86400)


class Markering(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["bevestigd", "onterecht", "opgelost"]
    toelichting: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class Maatregel(BaseModel):
    """Vorm van ``Measure`` in home-control-hub; firewall zonder uitvoerbare bron wordt tekstadvies."""

    model_config = ConfigDict(extra="forbid")
    maatregel: Literal["apparaat_blokkeren", "dns_regel", "firewall"]
    doel: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)] | None = None
    scope: Literal["pilot", "kinderprofiel", "netwerkbreed"] = "pilot"
    reason: Tekst
    rollback_plan: Terugdraaiplan
    rollback_ttl_s: int = Field(ge=60, le=7 * 86400)


def _onbekend(reden: str, **extra: Any) -> dict[str, Any]:
    return {"status": "onbekend", "reden": reden, "observed_at": iso(utcnow()), **extra}


def maskeer(waarde: Any) -> Any:
    """Geen volledig MAC- of tailnet-adres en geen tunnelhostnamen voor wie ze niet mag zien."""
    if isinstance(waarde, dict):
        uit: dict[str, Any] = {}
        for k, v in waarde.items():
            if k == "hostnamen":
                continue
            if k == "mac" and isinstance(v, str):
                uit[k] = "**:**:**:**:**:" + v[-2:]
            elif k == "tailnet_address" and isinstance(v, str):
                uit[k] = v.split(".")[0] + ".*.*.*" if "." in v else "****"
            else:
                uit[k] = maskeer(v)
        return uit
    if isinstance(waarde, list):
        return [maskeer(v) for v in waarde]
    if isinstance(waarde, str):
        return _MAC.sub(lambda m: "**:**:**:**:**:" + m.group(0)[-2:], waarde)
    return waarde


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
) -> dict[str, Any] | servicecalls.CallResult:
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
            BASIS + pad,
            bearer=token,
            body=body,
            idempotency_key=sleutel,
            connect_timeout=settings.service_call_connect_timeout,
            read_timeout=settings.service_call_read_timeout,
        )
    except servicecalls.ServiceCallError as exc:
        return _onbekend("bron_niet_bereikbaar", detail=exc.reason)


def _vertaal(res: dict[str, Any] | servicecalls.CallResult, gebruiker: Principal, *, schrijven: bool) -> dict[str, Any]:
    if isinstance(res, dict):
        return res
    if res.status in (200, 201, 202) and res.body is not None:
        body = res.body if gebruiker.role in VOLLEDIG else maskeer(res.body)
        return {"status": "ok", "resultaat": body, "observed_at": iso(utcnow())}
    if res.status == 501 and res.code == "capability_unavailable":
        assert res.body is not None
        details = res.body.get("details")
        return {
            "status": "niet_beschikbaar",
            "reden": str(res.body.get("message") or "Deze functie is in home-control-hub nog niet beschikbaar."),
            "capability": details.get("capability") if isinstance(details, dict) else None,
            "observed_at": iso(utcnow()),
        }
    if res.status in (401, 403):
        if schrijven:
            details = res.body.get("details") if res.body else None
            message = res.body.get("message") if res.body else None
            if isinstance(details, dict) and details.get("reason") and isinstance(message, str) and message.strip():
                raise HubError(403, "forbidden", message.strip()[:300])
            raise HubError(403, "forbidden", "home-control-hub weigert deze handeling voor jouw rol.")
        return _onbekend("leesrecht_geweigerd")
    if res.status == 404:
        raise HubError(404, "not_found", "Dit apparaat of deze bevinding bestaat niet (meer).")
    if res.status == 400 and res.code == "invalid_cursor":
        raise HubError(400, "invalid_cursor", "De cursor is ongeldig; begin opnieuw zonder cursor.")
    if res.status == 422:
        raise HubError(422, "validation_error", "home-control-hub weigert deze invoer. Controleer de velden.")
    if res.status == 429:
        raise HubError(429, "rate_limited", "Te veel aanvragen achter elkaar. Probeer het zo opnieuw.")
    return _onbekend("bron_niet_beschikbaar", detail=f"http_{res.status}")


def _lees(
    db: DB,
    settings: SettingsDep,
    keyring: KeyRing,
    gebruiker: Principal,
    pad: str,
    vereist: dict[str, type] | None = None,
    **query: Any,
) -> Any:
    params = {k: (v.isoformat() if isinstance(v, datetime) else str(v)) for k, v in query.items() if v is not None}
    pad = pad + ("?" + urlencode(params) if params else "")
    uit = _vertaal(_aanroep(db, settings, keyring, gebruiker, "GET", pad), gebruiker, schrijven=False)
    res = uit.get("resultaat")
    if (
        uit["status"] == "ok"
        and vereist
        and not (isinstance(res, dict) and all(isinstance(res.get(k), t) for k, t in vereist.items()))
    ):
        return _onbekend("ongeldig_antwoord")  # een 200 met een andere vorm is geen bruikbaar antwoord
    return uit


@router.get("/apparaten", summary="Apparatenlijst met status, 'nieuw sinds' en paginering (B10-001/B10-002)")
def apparaten(
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    status: Literal["online", "offline"] | None = None,
    nieuw_sinds: Annotated[datetime | None, Query(description="Alleen first_seen vanaf dit tijdstip.")] = None,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Limiet = 50,
) -> Any:
    if nieuw_sinds is not None and nieuw_sinds.tzinfo is None:
        raise HubError(422, "validation_error", "nieuw_sinds heeft een tijdzone nodig (bv. 2026-01-01T00:00:00Z).")
    return _lees(
        db,
        settings,
        keyring,
        gebruiker,
        "/devices",
        {"items": list},
        status=status,
        nieuw_sinds=nieuw_sinds,
        cursor=cursor,
        limit=limit,
    )


@router.get("/apparaten/{apparaat}/historie", summary="Adres- en signaalhistorie van één apparaat")
def historie(
    apparaat: uuid.UUID,
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Limiet = 50,
) -> Any:
    return _lees(
        db,
        settings,
        keyring,
        gebruiker,
        f"/devices/{apparaat}/history",
        {"items": list, "events": list, "device": dict},
        cursor=cursor,
        limit=limit,
    )


@router.get("/dns", summary="DNS- en trackerblokkade-samenvatting met dekking (B10-003)")
def dns(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> Any:
    return _lees(db, settings, keyring, gebruiker, "/dns/summary", {"coverage": str})


@router.get("/verkeer", summary="Netwerkprestatie met de labels geobserveerd, geschat en niet beschikbaar (B10-004)")
def verkeer(
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    app: Annotated[str | None, Query(max_length=120)] = None,
    device_id: uuid.UUID | None = None,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Limiet = 50,
) -> Any:
    return _lees(
        db,
        settings,
        keyring,
        gebruiker,
        "/traffic",
        {"items": list, "dns": dict},
        app=app,
        device_id=device_id,
        cursor=cursor,
        limit=limit,
    )


@router.get("/vpn", summary="VPN-peers met status, sleutelverloop en versheid (B10-005)")
def vpn(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> Any:
    return _lees(db, settings, keyring, gebruiker, "/vpn/peers", {"items": list})


@router.get("/tunnels", summary="Tunnels met status, certificaatverloop en publieke beheerdoelen (B10-005)")
def tunnels(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> Any:
    return _lees(db, settings, keyring, gebruiker, "/tunnels", {"items": list})


@router.get("/bevindingen", summary="Verdachte signalen met bewijs, ernst, zekerheid en uitleg (B10-006)")
def bevindingen(
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    status: Literal["open", "bevestigd", "onterecht", "opgelost"] | None = None,
    ernst: Literal["info", "laag", "middel", "hoog"] | None = None,
    categorie: Literal["nieuw_apparaat", "onbekend_apparaat", "dns_afwijking", "loginpogingen", "malware", "overig"]
    | None = None,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Limiet = 50,
) -> Any:
    return _lees(
        db, settings, keyring, gebruiker, "/findings", {"items": list},
        status=status, ernst=ernst, categorie=categorie, cursor=cursor, limit=limit,
    )  # fmt: skip


def _schrijf(
    db: DB,
    settings: SettingsDep,
    keyring: KeyRing,
    gebruiker: Principal,
    idem: Idem,
    pad: str,
    body: dict[str, Any],
    actie: str,
    doel: tuple[str, str],
) -> Any:
    if (replay := idem.replay()) is not None:
        return replay
    uitkomst = _vertaal(
        _aanroep(db, settings, keyring, gebruiker, "POST", pad, body=body, sleutel=str(idem.key)),
        gebruiker,
        schrijven=True,
    )
    if uitkomst["status"] != "ok":
        return uitkomst  # er is niets gebeurd: geen audit, geen bewaard antwoord
    resultaat = uitkomst["resultaat"]
    audit.record(
        db,
        actor_type="user",
        actor_id=gebruiker.name,
        action=actie,
        target_type=doel[0],
        target_id=doel[1],
        details={k: resultaat[k] for k in ("policy_change_id", "status", "executable", "applied") if k in resultaat},
    )
    return idem.save(200, uitkomst)


@router.post("/dns/voorstellen", summary="Uitzondering of blokkeerregel aanvragen: alleen een voorstel (R2)")
def dns_voorstel(
    body: DnsVoorstel, db: DB, settings: SettingsDep, gebruiker: Operator, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "/dns/proposals", body.model_dump(),
        "netwerk.dns_voorstel_aangevraagd", ("dns_regel", body.pattern),
    )  # fmt: skip


@router.post("/bevindingen/{bevinding}/markering", summary="Bevinding markeren: bevestigd, onterecht of opgelost")
def markeer(
    bevinding: uuid.UUID,
    body: Markering,
    db: DB,
    settings: SettingsDep,
    gebruiker: Operator,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, f"/findings/{bevinding}/review", body.model_dump(),
        "netwerk.bevinding_gemarkeerd", ("netwerkbevinding", str(bevinding)),
    )  # fmt: skip


@router.post(
    "/bevindingen/{bevinding}/voorstellen",
    summary="Maatregel voorstellen (altijd met goedkeuring; firewall zonder bron is tekstadvies, nooit uitvoering)",
)
def maatregel(
    bevinding: uuid.UUID,
    body: Maatregel,
    db: DB,
    settings: SettingsDep,
    gebruiker: Operator,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, f"/findings/{bevinding}/proposals", body.model_dump(),
        "netwerk.maatregel_voorgesteld", ("netwerkbevinding", str(bevinding)),
    )  # fmt: skip
