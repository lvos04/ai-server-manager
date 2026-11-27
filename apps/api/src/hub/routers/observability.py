"""Observability van de NAS (B01-004) en de belastingsmeting voor de dagplanner (contract 1.4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from hub import werklast
from hub.deps import DB, SettingsDep
from hub.monitoring.observability import nas_view
from hub.timeutil import utcnow

router = APIRouter(prefix="/api/v1/observability", tags=["observability"])


@router.get(
    "/nas",
    summary="Live NAS-metingen voor een kijker of CPU-, geheugen- en GPU-belasting voor home-control-hub",
    dependencies=werklast.BEVEILIGING,
    response_model=None,
    responses={
        **werklast.FOUTEN,
        200: {"model": werklast.NasBelasting | dict[str, Any], "description": "NasBelasting bij werklast.lezen"},
    },
)
def nas(
    request: Request, db: DB, settings: SettingsDep, principal: werklast.Lezer
) -> werklast.NasBelasting | dict[str, Any]:
    """De dienst vraagt zonder queryparameters. `onbekend` noemt elke metriek zonder verse waarde."""
    if principal.kind == "user":
        return nas_view(db, settings)
    werklast.toets_parameters(request)
    meting = werklast.nas_belasting(db, utcnow(), settings.nas_metrics_ttl_seconds)
    werklast.registreer(db, request, principal, "observability.nas.read")
    return meting
