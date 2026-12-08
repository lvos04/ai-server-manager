"""Leesroutes Forks (S-P5-60; B08-005, EX48 schermdeel): de Hub vraagt het forkregister van appstore-en-fork.

- Alleen lezen en alleen voor viewer, operator en admin (kind → 403). Samenvoegen is hier nooit een route: het voorstel
  is een gegeven van de dienst; goedkeuring loopt via de gewone actieweg.
- Per aanroep een nieuwe JWT met gebruikerscontext, via ``servicecalls`` (geen redirects, antwoord hooguit 1 MiB).
- Een dienst die niet gekoppeld of niet bereikbaar is geeft ``status: "onbekend"`` met een vaste reden, nooit een
  lege lijst of "bij".
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from sqlalchemy import select

from hub import servicecalls
from hub.deps import DB, Principal, SettingsDep, Viewer, get_keyring
from hub.errors import HubError
from hub.keys import KeyRing
from hub.models import Service
from hub.registry import service_base_url
from hub.timeutil import iso, utcnow

APP_ID = "appstore-en-fork"
router = APIRouter(prefix="/api/v1/forks", tags=["forks"])
Sleutel = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$", description="Sleutel van de fork.")]
KeyRingDep = Annotated[KeyRing, Depends(get_keyring)]


def _onbekend(reden: str, **extra: Any) -> dict[str, Any]:
    return {"status": "onbekend", "reden": reden, "observed_at": iso(utcnow()), **extra}


def _lees(db: DB, settings: SettingsDep, keyring: KeyRing, gebruiker: Principal, pad: str) -> dict[str, Any]:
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
        res = servicecalls.call(
            basis,
            "GET",
            pad,
            bearer=token,
            connect_timeout=settings.service_call_connect_timeout,
            read_timeout=settings.service_call_read_timeout,
        )
    except servicecalls.ServiceCallError as exc:
        return _onbekend("bron_niet_bereikbaar", detail=exc.reason)
    if res.status == 200 and res.body is not None:
        return {"status": "ok", "resultaat": res.body, "observed_at": iso(utcnow())}
    if res.status == 404:
        raise HubError(404, "not_found", "Deze fork staat niet in het register.")
    if res.status in (401, 403):
        return _onbekend("leesrecht_geweigerd")
    if res.status == 409 and res.code == "nog_niet_gemeten":
        return _onbekend("nog_niet_gemeten")
    if res.status == 429:
        raise HubError(429, "rate_limited", "Te veel aanvragen achter elkaar. Probeer het zo opnieuw.")
    return _onbekend("bron_niet_beschikbaar", detail=res.code or f"http_{res.status}")


@router.get("", summary="Forkregister: stand van elke fork ten opzichte van zijn upstream (alleen lezen)")
def lijst(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, "/catalog/v1/forks")


@router.get("/{sleutel}", summary="Eén fork met zijn laatste meting, licentiepunten en poort")
def detail(sleutel: Sleutel, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, f"/catalog/v1/forks/{sleutel}")


@router.get("/{sleutel}/voorstel", summary="Samenvoegvoorstel (alleen een gegeven; nooit een merge)")
def voorstel(sleutel: Sleutel, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, f"/catalog/v1/forks/{sleutel}/voorstel")
