"""Kopieergegevens uit het adapterregister en geredigeerde leesroutes voor Jelly Leon."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel
from sqlalchemy import select

from hub.adapters import jelly_leon
from hub.adapters.binding import confirmed_binding
from hub.deps import DB, Admin, Cursor, Limit, SettingsDep, Viewer, get_keyring, get_vault
from hub.errors import HubError
from hub.inventory.store import kind_state
from hub.keys import KeyRing
from hub.models import AdapterLink, CatalogApp
from hub.outbound import OutboundError
from hub.timeutil import UtcDateTime
from hub.truenas.connection import current_target
from hub.vault import Vault

router = APIRouter(prefix="/api/v1/adapterkoppelingen", tags=["adapterkoppelingen"])


class Registratie(BaseModel):
    installatie: str
    service_id: UUID | None


class Register(BaseModel):
    geldig_tot: UtcDateTime | None
    items: list[Registratie]


@router.get("/jelly-leon/registraties", summary="Dienst-ID per bevestigde Jelly Leon-installatie (beheerder)")
def registraties(db: DB, settings: SettingsDep, _: Admin, response: Response) -> Register:
    response.headers["Cache-Control"] = "no-store"
    nas = current_target(db)
    inventaris = kind_state(db, "apps", target=nas.url if nas else None, ttl_seconds=settings.inventory_max_age_seconds)
    rows = db.execute(
        select(AdapterLink, CatalogApp)
        .join(CatalogApp)
        .where(AdapterLink.app_id == jelly_leon.APP_ID)
        .order_by(CatalogApp.naam, AdapterLink.id)
    )
    return Register(
        geldig_tot=inventaris["geldig_tot"] if inventaris["status"] == "ok" else None,
        items=[
            Registratie(
                installatie=app.naam, service_id=link.id if confirmed_binding(db, settings, link, nas) else None
            )
            for link, app in rows
        ],
    )


def _link(link_id: UUID, db: DB, _: Viewer, response: Response) -> AdapterLink:
    response.headers["Cache-Control"] = "no-store"
    # Ontkoppelen en wijzigen moeten wachten tot deze lezing haar bevestigde bestemming heeft gebruikt.
    link = db.get(AdapterLink, link_id, with_for_update={"read": True})
    if link is None or link.app_id != jelly_leon.APP_ID:
        raise HubError(404, "not_found", "Jelly Leon-koppeling niet gevonden.")
    return link


def _adapter(
    link: Annotated[AdapterLink, Depends(_link)],
    db: DB,
    settings: SettingsDep,
    keys: Annotated[KeyRing, Depends(get_keyring)],
) -> jelly_leon.Adapter:
    return jelly_leon.Adapter(db, settings, link, keys)


def _fout(exc: OutboundError) -> HubError:
    if exc.reason == "forbidden":
        return HubError(403, "forbidden", "De plugin weigert deze leestoegang.")
    if exc.reason == "not_linked":
        return HubError(409, "not_linked", "Jelly Leon is niet gekoppeld.")
    if exc.reason == "capability_unavailable":
        return HubError(501, "capability_unavailable", "Deze functie is niet beschikbaar in de plugin.")
    return HubError(502, "source_unavailable", "De Hub kon de gegevens niet veilig lezen.", {"reason": exc.reason})


@router.get("/{link_id}/jelly-leon/items", summary="Tellingen en ondoorzichtige ID’s uit de plugin")
def items(
    type: str, adapter: Annotated[jelly_leon.Adapter, Depends(_adapter)], cursor: Cursor = None, limit: Limit = 50
) -> dict[str, Any]:
    try:
        return adapter.items(type, cursor=cursor, limit=limit)
    except OutboundError as exc:
        raise _fout(exc) from None


@router.get(
    "/{link_id}/jelly-leon/ondertitels",
    summary="Nederlandse ondertitels: dekking, wachtende beoordelingen en vertaalmotor (alleen lezen)",
)
def ondertitels(adapter: Annotated[jelly_leon.Adapter, Depends(_adapter)]) -> dict[str, Any]:
    try:
        return adapter.ondertitels()
    except OutboundError as exc:
        raise _fout(exc) from None


@router.get("/{link_id}/jelly-leon/evidence/{bewijs_id}", summary="Geredigeerde bewijsmeting uit de plugin")
def evidence(
    bewijs_id: Annotated[str, Path(pattern=r"^(?:o_[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$")],
    adapter: Annotated[jelly_leon.Adapter, Depends(_adapter)],
) -> dict[str, Any]:
    try:
        return adapter.evidence(bewijs_id)
    except OutboundError as exc:
        raise _fout(exc) from None


@router.get("/{link_id}/jelly-leon/bibliotheek", summary="Bibliotheekaantallen voor de gekoppelde Jellyfin-lezer")
def bibliotheek(
    link: Annotated[AdapterLink, Depends(_link)],
    db: DB,
    settings: SettingsDep,
    vault: Annotated[Vault, Depends(get_vault)],
) -> dict[str, int]:
    try:
        return jelly_leon.bibliotheek(db, settings, link, vault)
    except OutboundError as exc:
        raise _fout(exc) from None
