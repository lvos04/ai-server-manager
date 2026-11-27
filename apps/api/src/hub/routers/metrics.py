"""Tijdreeksen lezen (B09-003): reeksen met bron, eenheid en veroudering; punten ruw, per 5 min of per uur."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from hub import werklast
from hub.deps import DB, Cursor, Limit, SettingsDep, decode_cursor, encode_cursor
from hub.errors import HubError
from hub.models import MetricSeries
from hub.monitoring.timeseries import query, series_dict
from hub.timeutil import iso, utcnow

router = APIRouter(prefix="/api/v1/metrics", tags=["tijdreeksen"])


@router.get(
    "/series",
    summary="Tijdreeksen voor een kijker of NAS-belastingsreeksen voor home-control-hub",
    dependencies=werklast.BEVEILIGING,
    response_model=None,
    responses={
        **werklast.FOUTEN,
        200: {
            "model": werklast.Belastingsreeksen | dict[str, Any],
            "description": "Belastingsreeksen bij werklast.lezen",
        },
    },
)
def list_series(
    request: Request,
    db: DB,
    settings: SettingsDep,
    principal: werklast.Lezer,
    limit: Limit = 100,
    cursor: Cursor = None,
    onderwerp_type: str | None = Query(default=None, max_length=16),
    onderwerp_id: str | None = Query(default=None, max_length=128),
    metriek: str | None = Query(default=None, max_length=64),
    bron: str | None = Query(default=None, max_length=96),
) -> werklast.Belastingsreeksen | dict[str, Any]:
    """Bij `werklast.lezen` zijn alleen limit, cursor, onderwerp_type en metriek toegestaan.
    De witte lijst geldt ook op vervolgpagina's en bij een aanvraag zonder filters."""
    if principal.kind == "service":
        werklast.toets_parameters(request, "limit", "cursor", "onderwerp_type", "metriek")
        q = werklast.toegestane_reeksen()
    else:
        q = select(MetricSeries)
    q = q.where(MetricSeries.id > (decode_cursor(cursor) or 0))
    if onderwerp_type:
        q = q.where(MetricSeries.onderwerp_type == onderwerp_type)
    if onderwerp_id:
        q = q.where(MetricSeries.onderwerp_id == onderwerp_id)
    if metriek:
        q = q.where(MetricSeries.metriek == metriek)
    if bron:
        q = q.where(MetricSeries.bron == bron)
    rows = list(db.scalars(q.order_by(MetricSeries.id).limit(limit + 1)))
    now = utcnow()
    volgende = encode_cursor(rows[limit - 1].id) if len(rows) > limit else None
    if principal.kind == "service":
        pagina = werklast.Belastingsreeksen(
            items=[werklast.projecteer(s, now, settings.nas_metrics_ttl_seconds) for s in rows[:limit]],
            next_cursor=volgende,
            observed_at=now,
        )
        werklast.registreer(db, request, principal, "metrics.series.read")
        return pagina
    return {
        "items": [series_dict(s, stale_seconds=settings.alert_stale_seconds, now=now) for s in rows[:limit]],
        "next_cursor": volgende,
        "observed_at": iso(now),
    }


@router.get(
    "/query",
    summary="Punten van één toegankelijke reeks (auto: ≤ 6 u ruw, ≤ 7 d per 5 min, anders per uur)",
    dependencies=werklast.BEVEILIGING,
    response_model=None,
    responses={
        **werklast.FOUTEN,
        200: {
            "model": werklast.Belastingspunten | dict[str, Any],
            "description": "Belastingspunten bij werklast.lezen",
        },
        404: {"description": "Onbekende reeks of reeks buiten het leesrecht"},
    },
)
def query_series(
    request: Request,
    db: DB,
    settings: SettingsDep,
    principal: werklast.Lezer,
    series: int = Query(ge=1, description="Reeks-id uit /api/v1/metrics/series."),
    van: datetime | None = None,
    tot: datetime | None = None,
    resolutie: Literal["auto", "ruw", "5m", "1u"] = "auto",
    max_punten: int = Query(default=500, ge=10, le=2000),
) -> werklast.Belastingspunten | dict[str, Any]:
    """Met `werklast.lezen` moet series een ID uit de witte lijst zijn, ook voor historische aggregaten."""
    if principal.kind == "service":
        werklast.toets_parameters(request, "series", "van", "tot", "resolutie", "max_punten")
        s = db.scalar(werklast.toegestane_reeksen().where(MetricSeries.id == series))
    else:
        s = db.get(MetricSeries, series)
    if s is None:
        raise HubError(404, "not_found", "Reeks niet gevonden.")
    now = utcnow()
    tot = tot or now
    van = van or tot - timedelta(hours=6)
    if van.tzinfo is None or tot.tzinfo is None:
        raise HubError(422, "validation_error", "Tijden moeten een tijdzone hebben (UTC, eindigend op Z).")
    if van >= tot:
        raise HubError(422, "validation_error", "'van' moet vóór 'tot' liggen.")
    if tot - van > timedelta(days=400):
        raise HubError(422, "validation_error", "Hooguit 400 dagen per opvraging.")
    data = query(db, s, van=van, tot=tot, resolutie=resolutie, max_punten=max_punten)
    if principal.kind == "service":
        meting = werklast.Belastingspunten(
            reeks=werklast.projecteer(s, now, settings.nas_metrics_ttl_seconds), van=van, tot=tot, **data
        )
        werklast.registreer(db, request, principal, "metrics.query.read", reeks_id=series)
        return meting
    return {
        "reeks": series_dict(s, stale_seconds=settings.alert_stale_seconds, now=now),
        "van": iso(van),
        "tot": iso(tot),
        **data,
    }
