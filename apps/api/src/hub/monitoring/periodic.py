"""Periodieke taken van de worker (B09): gezondheid vastleggen, tijdreeksonderhoud, alerts en meldingen.

Elke taak heeft een rij in ``periodic_task`` (laatst gestart/klaar, status, duur) die met ``FOR UPDATE SKIP LOCKED``
wordt geclaimd: meerdere workers voeren een taak nooit dubbel uit. Een fout in één taak stopt de andere niet en wordt
vastgelegd (nooit stil).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from hub.backup import bronmetingen
from hub.catalog.discovery import is_inventory_fresh
from hub.config import Settings
from hub.events.envelope import emit
from hub.incidents.rules import CONTAINER_DRAAIT, CONTAINER_GESTOPT
from hub.inventory.store import kind_state
from hub.keys import KeyRing
from hub.models import CatalogApp, Incident, OutboxEvent, PeriodicTask
from hub.monitoring import alerts, timeseries
from hub.monitoring.appstatus import app_health
from hub.monitoring.health import status_value
from hub.monitoring.timeseries import Sample
from hub.notify.dispatch import dispatch
from hub.timeutil import binnen_venster, iso, utcnow
from hub.truenas.connection import current_target
from hub.vault import Vault

log = logging.getLogger("hub.worker.periodiek")


@dataclass
class Context:
    settings: Settings
    vault: Vault
    keyring: KeyRing | None
    now: datetime
    meetronde: str | None = None


@dataclass(frozen=True)
class Task:
    naam: str
    interval: Callable[[Settings], float]
    run: Callable[[Session, Context], dict[str, Any]]


def _parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def inventory_samples(db: Session, settings: Settings, now: datetime | None = None) -> list[Sample]:
    """Pool-gebruik, vrije ruimte en gezondheid uit een verse ``pool.query``-meting (geen meting → geen samples)."""
    target = current_target(db)
    st = kind_state(
        db, "pools", target=target.url if target else None, ttl_seconds=settings.inventory_max_age_seconds, now=now
    )
    observed = _parse(st.get("observed_at"))
    if st["status"] != "ok" or observed is None:
        return []
    out: list[Sample] = []
    for p in st.get("data") or []:
        name = str(p.get("naam") or "")
        if not name:
            continue
        if isinstance(p.get("gebruik_pct"), int | float):
            out.append(
                Sample("pool", name, "pool.gebruik", "%", "truenas.pool.query", observed, float(p["gebruik_pct"]))
            )
        if isinstance(p.get("vrij_bytes"), int | float):
            out.append(Sample("pool", name, "pool.vrij", "B", "truenas.pool.query", observed, float(p["vrij_bytes"])))
        if isinstance(p.get("gezond"), bool):
            out.append(
                Sample(
                    "pool",
                    name,
                    "pool.gezond",
                    "status",
                    "truenas.pool.query",
                    observed,
                    1.0 if p["gezond"] else 0.0,
                    {"status": p.get("status")},
                )
            )
    return out


def record_inventory_metrics(db: Session, settings: Settings, now: datetime | None = None) -> dict[str, Any]:
    return timeseries.record(db, settings, inventory_samples(db, settings, now), now=now).as_dict()


def _gemelde_containerstops(db: Session) -> set[str]:
    wachtend = db.execute(
        select(OutboxEvent.entity_id, OutboxEvent.event_type)
        .where(
            OutboxEvent.incident_verwerkt_op.is_(None),
            OutboxEvent.entity_type == "catalog_app",
            OutboxEvent.event_type.in_((CONTAINER_GESTOPT, CONTAINER_DRAAIT)),
        )
        .order_by(OutboxEvent.seq)
    ).all()
    gestopt = set(
        db.scalars(
            select(Incident.onderwerp_id).where(
                Incident.soort == "monitoring.container_gestopt", Incident.status != "opgelost"
            )
        )
    )
    for app_id, soort in wachtend:
        if soort == CONTAINER_GESTOPT:
            gestopt.add(app_id)
        else:
            gestopt.discard(app_id)
    return gestopt


def _meld_containerstand(db: Session, row: CatalogApp, gezondheid: dict[str, Any], gemeld: set[str]) -> None:
    runtime: dict[str, Any] = next((c for c in gezondheid.get("componenten", []) if c["soort"] == "truenas"), {})
    staat = runtime.get("staat")
    if (staat, runtime.get("status")) not in (("STOPPED", "down"), ("RUNNING", "healthy")):
        return
    gestopt = staat == "STOPPED"
    if gestopt != (str(row.id) in gemeld):
        emit(
            db,
            CONTAINER_GESTOPT if gestopt else CONTAINER_DRAAIT,
            "catalog_app",
            str(row.id),
            {"app_id": row.app_id},
            timestamp=_parse(runtime["observed_at"]),
        )


def _task_health(db: Session, ctx: Context) -> dict[str, Any]:
    """Gezondheid per aanwezige app als reeks ``app.status`` (1/0.5/0; ``unknown`` → geen meting, een gat)."""
    inv = is_inventory_fresh(db, ctx.settings, ctx.now)
    samples = []
    unknown = 0
    gemeld = _gemelde_containerstops(db)
    for row in db.scalars(select(CatalogApp).where(CatalogApp.aanwezig.is_(True))):
        h = app_health(db, ctx.settings, row, inv, ctx.now)
        _meld_containerstand(db, row, h, gemeld)
        v = status_value(h["status"])
        if v is None:
            unknown += 1
            continue
        samples.append(
            Sample("app", str(row.id), "app.status", "status", "hub.gezondheid", ctx.now, v, {"naam": row.naam})
        )
    res = timeseries.record(db, ctx.settings, samples, now=ctx.now).as_dict()
    return {**res, "onbekend": unknown}


def _task_maintenance(db: Session, ctx: Context) -> dict[str, Any]:
    row = db.get(PeriodicTask, "tijdreeksen_onderhoud")
    previous = row.laatst_klaar if row is not None else None
    since = (
        (previous - timedelta(minutes=10))
        if previous
        else ctx.now - timedelta(seconds=ctx.settings.metrics_raw_retention_seconds)
    )
    return {"aggregatie": timeseries.rollup(db, since=since), "retentie": timeseries.prune(db, now=ctx.now)}


def _task_nas(db: Session, ctx: Context) -> dict[str, Any]:
    """Live NAS-metingen via ``reporting.realtime`` (alleen TrueNAS). Zonder koppeling: niets gemeten, eerlijk
    ``not_configured`` (de observability toont dan ``unknown``)."""
    from hub.truenas import realtime
    from hub.truenas.connection import API_KEY_REF, connection_row, tls_for

    target = current_target(db)
    api_key = ctx.vault.get(db, API_KEY_REF) if target is not None else None
    if target is None or not api_key:
        return {"meting": "unknown", "reden": "not_configured"}
    res = asyncio.run(
        realtime.fetch(
            target.url,
            api_key,
            tls=tls_for(connection_row(db), target, ctx.settings),
            connect_timeout=ctx.settings.truenas_connect_timeout,
            read_timeout=ctx.settings.truenas_read_timeout,
        )
    )
    if res.status != "ok":
        return {"meting": "unknown", "reden": res.reason_code, "detail": res.detail}
    rec = timeseries.record(db, ctx.settings, res.samples, now=ctx.now)
    return {
        "meting": "ok",
        "observed_at": iso(res.observed_at),
        "metingen": rec.as_dict(),
        "threads": res.threads,
        "interfaces": res.interfaces,
    }


def _task_sources(db: Session, ctx: Context) -> dict[str, Any]:
    from hub.monitoring.sources import poll_all

    return poll_all(db, ctx.settings, ctx.vault, ctx.keyring, now=ctx.now)


def _task_my_house(db: Session, ctx: Context) -> dict[str, Any]:
    from hub.routers.adapterkoppelingen import renew_my_house_links

    return renew_my_house_links(db, ctx.settings, ctx.vault, ctx.now)


def _task_jelly_events(db: Session, ctx: Context) -> dict[str, Any]:
    from hub.adapters.jelly_leon import poll_links

    if ctx.keyring is None:
        return {"status": "unknown", "reason_code": "sleutel_ontbreekt"}
    return poll_links(db, ctx.settings, ctx.keyring)


def _task_alerts(db: Session, ctx: Context) -> dict[str, Any]:
    added = alerts.seed_default_rules(db)
    return {"standaardregels_toegevoegd": added, **alerts.evaluate(db, ctx.settings, now=ctx.now)}


def _task_voorspellingen(db: Session, ctx: Context) -> dict[str, Any]:
    from hub.monitoring import forecast

    return forecast.ververs(db, ctx.settings, now=ctx.now)


def _task_notify(db: Session, ctx: Context) -> dict[str, Any]:
    return dispatch(db, ctx.settings, ctx.vault, now=ctx.now)


def _task_audit_anchor(db: Session, ctx: Context) -> dict[str, Any]:
    from hub import audit

    return audit.write_anchor(db, ctx.settings.data_dir, ctx.now)


def _task_audit_verify(db: Session, ctx: Context) -> dict[str, Any]:
    """Volledige controle van de hash-ketting; een (nieuwe) breuk → event ``audit.chain.broken`` (→ incident)."""
    from hub import audit
    from hub.events.envelope import emit

    res = audit.verify(db, ctx.settings.data_dir)
    row = db.get(PeriodicTask, "audit_controleren")
    before = (row.details or {}).get("ketting") if row is not None else None
    if res["status"] == "verbroken" and before != "verbroken":
        emit(db, "audit.chain.broken", "audit_chain", "hub", {"fouten": res["fouten"], "anker": res["anker"]})
    return {"ketting": res["status"], "gecontroleerd": res["gecontroleerd"], "fouten": res["fouten"][:3]}


def _backup_versheid(db: Session, ctx: Context) -> bool:
    """EX12: is de laatste geverifieerde eigen back-up te oud voor de back-upgate? Bij een overgang een event
    (``backup.freshness.stale`` / ``.recovered`` → incident). Zelfde invoer en grens als de gate (één waarheid)."""
    from hub.events.envelope import emit
    from hub.incidents import engine, rules
    from hub.routers.onboarding import gate_inputs

    inp = gate_inputs(db, ctx.settings)
    b = inp.eigen_backup
    # De incidentverwerker kan achterlopen. De laatste wachtende overgang telt al mee.
    pending = db.scalar(
        select(OutboxEvent.event_type)
        .where(
            OutboxEvent.entity_type == "self_backup",
            OutboxEvent.entity_id == "hub",
            OutboxEvent.event_type.in_(("backup.freshness.stale", "backup.freshness.recovered")),
            OutboxEvent.incident_verwerkt_op.is_(None),
        )
        .order_by(OutboxEvent.seq.desc())
        .limit(1)
    )
    voor = (
        pending == "backup.freshness.stale" if pending else engine.active_for(db, rules.BACKUP_VEROUDERD_FP) is not None
    )
    if b is None:
        return voor  # Zonder geverifieerd bewijs verandert de vorige incidentstand niet.
    verouderd = not binnen_venster(b["finished_at"], ctx.now, inp.eigen_backup_max_age_seconds)
    if verouderd != voor:
        emit(
            db,
            "backup.freshness.stale" if verouderd else "backup.freshness.recovered",
            "self_backup",
            "hub",
            {
                "laatste_geverifieerd": iso(b["finished_at"]),
                "max_leeftijd_s": inp.eigen_backup_max_age_seconds,
            },
        )
        db.flush()
    return verouderd


def _extern_backup(db: Session, ctx: Context) -> str:
    """B12-004: verouderde upload of verlopen aanmelding van de externe back-up → event ``backup.offsite.stale`` (→
    incident met hoge prioriteit); alleen een positief ``ok`` geeft ``.recovered``. ``unknown`` laat het incident
    staan zoals het is (de gate is dan wel dicht). Zelfde beoordeling als de back-upgate (één waarheid)."""
    from hub.events.envelope import emit
    from hub.incidents import engine, rules
    from hub.routers.onboarding import gate_inputs

    e = gate_inputs(db, ctx.settings).extern_backup or {"status": "unknown", "reden": "niet_gemeten"}
    _bewaar_storingen(db, e, ctx.now)
    open_ = engine.active_for(db, rules.OFFSITE_FP) is not None
    probleem = e["status"] not in ("ok", "unknown")
    if probleem != open_ and e["status"] != "unknown":
        taken = [{"id": t.get("id"), "status": t.get("status"), "reden": t.get("reden")} for t in e.get("taken") or []]
        emit(
            db,
            "backup.offsite.stale" if probleem else "backup.offsite.recovered",
            "offsite_backup",
            "hub",
            {
                "status": e["status"],
                "reden": e.get("reden"),
                "taken": taken,
                "max_leeftijd_s": e.get("max_leeftijd_s"),
                "meting_op": e.get("afgeleid_op"),  # het herstel hoort bij deze meting (R-HARDE-EIS-6)
            },
        )
        db.flush()
    return str(e["status"])


def _bewaar_storingen(db: Session, e: dict[str, Any], now: datetime) -> None:
    """R-HARDE-EIS-5: per taak de laatste bevestigde storing; alleen een latere geslaagde upload heft die op."""
    from hub.backup import offsite
    from hub.models import HubSetting

    nieuw = {
        str(t["id"]): t.get("beeindigd") or iso(now)
        for t in e.get("taken") or []
        if t.get("id") is not None and t.get("status") in offsite.STORINGEN
    }
    if not nieuw:
        return
    row = db.get(HubSetting, offsite.STORINGEN_KEY, with_for_update=True)
    oud = dict(row.waarde or {}) if row is not None else {}
    samen = {**oud}
    for taak, tijd in nieuw.items():
        vorige = offsite.lees_tijd(oud.get(taak))
        if vorige is None or (offsite.lees_tijd(tijd) or now) > vorige:
            samen[taak] = tijd
    if samen == oud:
        return
    if row is None:
        db.add(HubSetting(sleutel=offsite.STORINGEN_KEY, waarde=samen, gewijzigd_op=now, gewijzigd_door="system:hub"))
    else:
        row.waarde, row.gewijzigd_op, row.gewijzigd_door = samen, now, "system:hub"
    db.flush()


def _task_incidents(db: Session, ctx: Context) -> dict[str, Any]:
    from hub.incidents import engine

    verouderd = _backup_versheid(db, ctx)
    extern = _extern_backup(db, ctx)
    return {**engine.run(db, ctx.settings, ctx.now), "backup_verouderd": verouderd, "extern_backup": extern}


def _task_logs(db: Session, ctx: Context) -> dict[str, Any]:
    from hub.logsink import prune

    return prune(db, ctx.settings.log_retention_seconds, ctx.settings.log_max_rows, ctx.now)


TASKS: list[Task] = [
    Task(
        bronmetingen.TAAK,
        lambda s: min(300, s.inventory_interval_seconds),
        lambda db, ctx: bronmetingen.verzamel(db, ctx.settings, ctx.vault, ctx.meetronde),
    ),
    Task("nas_meten", lambda s: s.nas_metrics_interval_seconds, _task_nas),
    Task("bronnen_pollen", lambda s: s.monitoring_interval_seconds, _task_sources),
    Task("jelly_leon_events", lambda s: s.monitoring_interval_seconds, _task_jelly_events),
    Task("my_house_vernieuwen", lambda _s: 3600, _task_my_house),
    Task("gezondheid_vastleggen", lambda s: s.health_record_interval_seconds, _task_health),
    Task("alerts_evalueren", lambda s: s.alert_interval_seconds, _task_alerts),
    Task("voorspellingen_berekenen", lambda _s: 3600, _task_voorspellingen),
    Task("incidenten_bijwerken", lambda s: s.incident_interval_seconds, _task_incidents),
    Task("meldingen_versturen", lambda s: 0, _task_notify),
    Task("tijdreeksen_onderhoud", lambda s: s.metrics_maintenance_interval_seconds, _task_maintenance),
    Task("logs_onderhoud", lambda s: s.log_maintenance_interval_seconds, _task_logs),
    Task("audit_verankeren", lambda s: s.audit_anchor_interval_seconds, _task_audit_anchor),
    Task("audit_controleren", lambda s: s.audit_verify_interval_seconds, _task_audit_verify),
]


def _claim(
    db: Session, task: Task, now: datetime, force: bool, settings: Settings, meetronde: str | None
) -> PeriodicTask | None:
    row = db.scalars(
        select(PeriodicTask).where(PeriodicTask.naam == task.naam).with_for_update(skip_locked=True)
    ).first()
    if row is None:
        db.add(PeriodicTask(naam=task.naam, details={}))
        try:
            db.flush()
        except IntegrityError:  # een andere worker maakte de rij tegelijk aan
            db.rollback()
            return None
        row = db.scalars(
            select(PeriodicTask).where(PeriodicTask.naam == task.naam).with_for_update(skip_locked=True)
        ).first()
        if row is None:
            return None
    recent = row.laatst_gestart is not None and (now - row.laatst_gestart).total_seconds() < task.interval(settings)
    if recent and not force:
        db.rollback()
        return None
    if meetronde is not None:
        storing = row.laatst_klaar if row.laatste_status == "failed" else row.laatst_gestart
        row.details = {"meetronde": meetronde}
        if row.laatste_status != "ok" and storing is not None:
            row.details["storing_sinds"] = storing.astimezone(UTC).isoformat().replace("+00:00", "Z")
        row.laatste_status, row.laatste_reden = None, None
    row.laatst_gestart = now
    db.commit()
    return row


def run_due(
    factory: sessionmaker[Session],
    settings: Settings,
    vault: Vault,
    keyring: KeyRing | None,
    *,
    now: datetime | None = None,
    force: bool = False,
    only: set[str] | None = None,
    tasks: list[Task] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for task in tasks or TASKS:
        if only is not None and task.naam not in only:
            continue
        ctx = Context(settings, vault, keyring, now or utcnow())
        if task.naam == bronmetingen.TAAK:
            ctx.meetronde = str(uuid4())
        with factory() as db:
            if _claim(db, task, ctx.now, force, settings, ctx.meetronde) is None:
                continue
            started = time.monotonic()
            try:
                details = task.run(db, ctx)
                db.commit()
                status, reason = "ok", None
            except Exception as exc:
                db.rollback()
                log.exception("periodieke taak %s mislukt", task.naam)
                details, status, reason = {"fout": type(exc).__name__}, "failed", "exception"
            row = db.get(PeriodicTask, task.naam, with_for_update=True, populate_existing=True)
            if row is not None and (ctx.meetronde is None or row.details.get("meetronde") == ctx.meetronde):
                row.laatst_klaar = ctx.now if now is not None else utcnow()
                row.laatste_status, row.laatste_reden = status, reason
                row.duur_ms = int((time.monotonic() - started) * 1000)
                row.details = details
                db.commit()
            out.append({"taak": task.naam, "status": status, **details})
    return out


def task_dict(row: PeriodicTask, interval: float) -> dict[str, Any]:
    return {
        "naam": row.naam,
        "interval_s": interval,
        "laatst_gestart": iso(row.laatst_gestart),
        "laatst_klaar": iso(row.laatst_klaar),
        "status": row.laatste_status or "unknown",
        "reden": row.laatste_reden,
        "duur_ms": row.duur_ms,
        "details": row.details,
    }
