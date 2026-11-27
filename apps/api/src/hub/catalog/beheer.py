"""Beheerstatus van de gemeten instantie. Een catalogusvermelding is geen installatie- of adoptiebewijs."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from hub.models import ActionRequest, CatalogApp, CatalogPlan
from hub.timeutil import iso, parse_brondatum


def registraties(db: Session, naam: str | None = None) -> dict[str, dict[str, Any]]:
    q = (
        select(CatalogPlan.app_name, CatalogPlan.instance_id, CatalogPlan.registratie)
        .where(CatalogPlan.status == "geinstalleerd_controles_open", CatalogPlan.registratie.is_not(None))
        .where(
            ~select(ActionRequest.id)
            .where(
                ActionRequest.action_id == "app.uninstall",
                ActionRequest.status == "uitgevoerd",
                ActionRequest.target["app_id"].astext == CatalogPlan.app_name,
                ActionRequest.bijgewerkt_op >= CatalogPlan.updated_at,
            )
            .exists()
        )
        .distinct(CatalogPlan.app_name)
        .order_by(CatalogPlan.app_name, CatalogPlan.updated_at.desc(), CatalogPlan.id.desc())
    )
    if naam is not None:
        q = q.where(CatalogPlan.app_name == naam)
    result = {}
    for app_name, instance_id, registratie in db.execute(q):
        if (
            isinstance(registratie, dict)
            and registratie.get("app_name") == app_name
            and registratie.get("instance_id") == str(instance_id)
        ):
            result[app_name] = registratie
    return result


def beheerstand(row: CatalogApp, registratie: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    if not row.aanwezig:
        return None
    grens = (row.bron or {}).get("identiteit_sinds")
    sinds = parse_brondatum(grens)
    if grens is not None and sinds is None:
        return None
    if registratie:
        bevestigd = parse_brondatum(registratie.get("bevestigd_op"))
        digests = registratie.get("digests")
        if (
            bevestigd
            and bevestigd <= now
            and (sinds is None or bevestigd >= sinds)
            and row.image_digest
            and re.fullmatch(r"sha256:[0-9a-f]{64}", row.image_digest)
            and isinstance(digests, list)
            and (row.image_digest in digests or f"{row.image_repository}@{row.image_digest}" in digests)
        ):
            return {"status": "managed", "observed_at": iso(row.laatst_gezien)}
    # Alleen de huidige lezing. Een laatst bekende bevestiging bewijst geen actuele beheerstatus.
    adoptie = (row.appstore or {}).get("adoptie")
    if not isinstance(adoptie, dict):
        return None
    gemeten = parse_brondatum(adoptie.get("observed_at"))
    if not gemeten or gemeten > now or (sinds and gemeten < sinds):
        return None
    status = adoptie.get("status")
    if status == "adopted":
        bevestigd = parse_brondatum(adoptie.get("adopted_at"))
        if not bevestigd or bevestigd > now or bevestigd < row.eerst_gezien or (sinds and bevestigd < sinds):
            return None
    elif status not in ("kandidaat", "onbekend"):
        return None
    return {"status": "adopted" if status == "adopted" else "unmanaged", "observed_at": iso(gemeten)}
