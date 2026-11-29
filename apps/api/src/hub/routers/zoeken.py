"""Leesroute Zoeken (S-P5-57): de Hub vraagt zoeken-en-persoonlijke-ai namens de aangemelde gebruiker.

- Per aanroep een nieuwe JWT met gebruikerscontext (contract §4.2: ``sub`` = gebruiker, ``roles`` = zijn rol, ook
  ``kind``). De dienst beslist wat iemand mag zien; de Hub filtert de resultaten niet zelf na.
- Via ``servicecalls`` (geen redirects, antwoord hooguit 1 MiB). Een dienst die niet gekoppeld of niet bereikbaar is,
  geeft ``status: "onbekend"`` met een vaste reden, nooit een lege lijst.
- De zoekvraag wordt niet gelogd of in het auditspoor gezet (de dienst bewaart haar standaard ook niet).
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy import select

from hub import servicecalls
from hub.deps import DB, AnyUser, Principal, SettingsDep, get_keyring
from hub.errors import HubError
from hub.keys import KeyRing
from hub.models import Service
from hub.registry import service_base_url

APP_ID = "zoeken-en-persoonlijke-ai"
router = APIRouter(prefix="/api/v1/zoeken", tags=["zoeken"])
Vraag = Annotated[str, Query(min_length=1, max_length=300, description="De zoekvraag; wordt niet bewaard.")]


def _onbekend(reden: str, **extra: Any) -> dict[str, Any]:
    return {"status": "onbekend", "reden": reden, **extra}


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
        return {"status": "ok", "resultaat": res.body}
    if res.status in (401, 403):
        return _onbekend("leesrecht_geweigerd")
    if res.status == 409 and res.code == "snapshot_changed":
        raise HubError(409, "snapshot_changed", "De resultaten zijn intussen veranderd. Zoek opnieuw.")
    if res.status == 422:
        code = res.code if res.code == "vraag_zonder_zoekwoorden" else "validation_error"
        raise HubError(422, code, "De zoekdienst kan deze vraag niet gebruiken. Pas de zoekvraag of de filters aan.")
    if res.status == 429:
        wacht = res.headers.get("retry-after", "")
        raise HubError(
            429,
            "rate_limited",
            "Te veel zoekopdrachten achter elkaar. Probeer het zo opnieuw.",
            headers={"Retry-After": wacht} if wacht.isdigit() else None,
        )
    if res.status in (501, 503) and res.code in ("capability_unavailable", "dependency_unavailable"):
        return _onbekend(res.code, detail=res.reason)
    return _onbekend("bron_niet_beschikbaar", detail=f"http_{res.status}")


@router.get("", summary="Zoeken in de bronnen die deze gebruiker mag doorzoeken (de zoekdienst beslist; R0)")
def zoek(
    db: DB,
    settings: SettingsDep,
    gebruiker: AnyUser,
    keyring: Annotated[KeyRing, Depends(get_keyring)],
    q: Vraag,
    soort: Annotated[Literal["files", "immich", "jellyfin", "logs"] | None, Query(description="Bronsoort.")] = None,
    bron: Annotated[uuid.UUID | None, Query(description="Eén bron (id uit een eerder resultaat).")] = None,
    gewijzigd_na: Annotated[AwareDatetime | None, Query(description="Gewijzigd in de bron op of na.")] = None,
    gewijzigd_voor: Annotated[AwareDatetime | None, Query(description="Gewijzigd in de bron vóór.")] = None,
    cursor: Annotated[str | None, Query(max_length=2000, description="next_cursor van de zoekdienst.")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    params: dict[str, str] = {"q": q, "mode": "fulltext", "limit": str(limit)}
    if soort:
        params["kind"] = soort
    if bron:
        params["source_id"] = str(bron)
    if gewijzigd_na:
        params["changed_after"] = gewijzigd_na.isoformat()
    if gewijzigd_voor:
        params["changed_before"] = gewijzigd_voor.isoformat()
    if cursor:
        params["cursor"] = cursor
    return _lees(db, settings, keyring, gebruiker, "/search/v1/search?" + urlencode(params))


@router.get(
    "/antwoord", summary="Antwoordkaart: passages met bron en, alleen met een lokale taalmodel-app, een antwoord"
)
def antwoord(
    db: DB,
    settings: SettingsDep,
    gebruiker: AnyUser,
    keyring: Annotated[KeyRing, Depends(get_keyring)],
    q: Vraag,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> dict[str, Any]:
    pad = "/search/v1/answer?" + urlencode({"q": q, "limit": str(limit), "processing": "local"})
    return _lees(db, settings, keyring, gebruiker, pad)
