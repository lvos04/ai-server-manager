"""Contract 1.4. Diensttoegang tot de werklastbronnen van de dagplanner (S-P3-320)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, cast, get_args

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie, HTTPBearer
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Select, String, and_, or_, select
from sqlalchemy.orm import Session

from hub import audit
from hub.deps import SESSION_COOKIE, Principal, require_viewer_or_scope
from hub.errors import ErrorResponse, HubError, trace_id_of
from hub.models import MetricSeries, MonitorSource
from hub.scopes import WERKLAST_LEZEN
from hub.timeutil import UtcDateTime
from hub.truenas.realtime import BRON

Lezer = Annotated[Principal, Depends(require_viewer_or_scope(WERKLAST_LEZEN))]
BEVEILIGING = [
    Depends(
        HTTPBearer(scheme_name="Diensttoken", description="Service-token van de ingeschreven dienst", auto_error=False)
    ),
    Depends(APIKeyCookie(name=SESSION_COOKIE, scheme_name="HubSessie", auto_error=False)),
]
FOUTEN: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Geen geldige sessie of actief service-token"},
    403: {"model": ErrorResponse, "description": "Onvoldoende rol, ontbrekend leesrecht of vervallen doelbinding"},
}
Metriek = Literal["cpu.gebruik", "geheugen.beschikbaar_pct", "gpu.gebruik"]


class _WerklastAntwoord(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Belastingsreeks(_WerklastAntwoord):
    id: int
    metriek: Metriek
    eenheid: Literal["%"] = "%"
    bron: Literal["truenas.reporting.realtime", "beszel"]
    status: Literal["ok", "unknown"]
    laatste_waarde: float | None
    observed_at: UtcDateTime | None


class NasBelasting(_WerklastAntwoord):
    items: list[Belastingsreeks]
    onbekend: list[Metriek]
    ttl_seconden: int


class Belastingsreeksen(_WerklastAntwoord):
    items: list[Belastingsreeks]
    next_cursor: str | None
    observed_at: UtcDateTime


class RuwBelastingspunt(_WerklastAntwoord):
    ts: UtcDateTime
    waarde: float


class SamengevatBelastingspunt(_WerklastAntwoord):
    ts: UtcDateTime
    gemiddelde: float
    min: float
    max: float
    laatste: float
    n: int


class Belastingspunten(_WerklastAntwoord):
    reeks: Belastingsreeks
    van: UtcDateTime
    tot: UtcDateTime
    resolutie: Literal["ruw", "5m", "1u"]
    punten: list[RuwBelastingspunt | SamengevatBelastingspunt]
    afgekapt: bool


def toegestane_reeksen() -> Select[MetricSeries]:
    """Dezelfde witte lijst vóór paginering, selectie op reeks-ID en lezing van de meetpunten."""
    beszel = select("beszel:" + MonitorSource.id.cast(String)).where(
        MonitorSource.soort == "beszel", MonitorSource.ingeschakeld.is_(True)
    )
    nas = and_(
        MetricSeries.onderwerp_type == "nas",
        MetricSeries.onderwerp_id == "nas",
        MetricSeries.metriek.in_(("cpu.gebruik", "geheugen.beschikbaar_pct")),
    )
    # Alleen de Beszel-collector levert NAS-GPU-belasting na eenduidige koppeling aan een PCI-slot.
    gpu = and_(MetricSeries.onderwerp_type == "gpu", MetricSeries.metriek == "gpu.gebruik")
    return select(MetricSeries).where(
        MetricSeries.eenheid == "%",
        or_(and_(nas, MetricSeries.bron == BRON), and_(or_(nas, gpu), MetricSeries.bron.in_(beszel))),
    )


def projecteer(s: MetricSeries, now: datetime, ttl: int) -> Belastingsreeks:
    waarde = s.laatste_waarde
    vers = s.laatste_op is not None and 0 <= (now - s.laatste_op).total_seconds() <= ttl
    geldig = vers and waarde is not None and 0 <= waarde <= 100
    return Belastingsreeks(
        id=s.id,
        metriek=cast(Metriek, s.metriek),
        bron="truenas.reporting.realtime" if s.bron == BRON else "beszel",
        status="ok" if geldig else "unknown",
        laatste_waarde=waarde if geldig else None,
        observed_at=s.laatste_op,
    )


def nas_belasting(db: Session, now: datetime, ttl: int) -> NasBelasting:
    items = [projecteer(s, now, ttl) for s in db.scalars(toegestane_reeksen().order_by(MetricSeries.id))]
    bekend = {s.metriek for s in items if s.status == "ok"}
    return NasBelasting(items=items, onbekend=[m for m in get_args(Metriek) if m not in bekend], ttl_seconden=ttl)


def toets_parameters(request: Request, *toegestaan: str) -> None:
    params = request.query_params
    if any(k not in toegestaan or len(params.getlist(k)) != 1 for k in params):
        raise HubError(422, "validation_error", "Onbekende of dubbele parameter voor deze werklastlezing.")


def registreer(db: Session, request: Request, principal: Principal, actie: str, **doel: str | int) -> None:
    audit.record(
        db,
        actor_type="service",
        actor_id=principal.name,
        action=actie,
        target_type="service",
        target_id=principal.id,
        details={"scope": WERKLAST_LEZEN, **doel},
        trace_id=trace_id_of(request),
    )
    db.commit()
