"""Opslag van inventaris-momentopnamen en afleiding van de actuele toestand (met ``observed_at`` en veroudering).

Regels: de laatste poging bepaalt de status. Mislukte poging → ``unknown`` met reason_code; de laatst bekende data wordt
wel getoond maar als ``verouderd``. Een geslaagde meting ouder dan de TTL → ``unknown`` (``stale``). Inventaris van een
ander NAS-adres dan het huidige (D03 gewijzigd) telt niet mee.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, case, cast, func, select, text
from sqlalchemy.orm import Session

from hub.catalog.identity import Installation, continuity
from hub.inventory.collector import CollectResult
from hub.models import CatalogApp, InventoryRun, InventorySnapshot
from hub.timeutil import binnen_venster, iso, utcnow
from hub.truenas.messages import advice, message

# Interne momentopname naast app.query. De cataloguscontrole vergrendelt geen catalogusrij:
# een lopende adapterproef moet een nieuw opgeslagen poorteigenaar direct kunnen lezen.
_IDENTITY_KIND = "catalogus_identiteit"
_IDENTITY_LOCK = text("SELECT pg_advisory_xact_lock(hashtext('hub.catalogus_identiteit'))")


def _last_identity(db: Session, *, exclude_runs: list[UUID] | None = None) -> tuple[InventorySnapshot | None, int]:
    # Alleen ongeordende rijen uit oudere versies gebruiken hun opgeslagen tijd als beginstand.
    # Zo kan een nagekomen oude rij een onbewezen bestemming afschermen. Iedere nieuwe schrijver telt één verder.
    number = InventorySnapshot.data["volgnummer"]
    ordered = case((func.jsonb_typeof(number) == "number", cast(number.astext, BigInteger)))
    legacy = cast(func.extract("epoch", InventorySnapshot.observed_at) * 1_000_000, BigInteger)
    position = func.coalesce(ordered, legacy)
    query = select(InventorySnapshot, position).where(InventorySnapshot.kind == _IDENTITY_KIND)
    if exclude_runs:
        query = query.where(InventorySnapshot.run_id.not_in(exclude_runs))
    row = db.execute(
        query.order_by(position.desc(), ordered.asc().nulls_first(), InventorySnapshot.id.desc())
        .limit(1)
        .execution_options(populate_existing=True)
    ).first()
    return (row[0], row[1]) if row else (None, 0)


def _apps_for_identity(db: Session, identity: InventorySnapshot, target: str) -> InventorySnapshot | None:
    return db.scalar(
        select(InventorySnapshot)
        .join(InventoryRun, InventoryRun.id == InventorySnapshot.run_id)
        .where(
            InventorySnapshot.run_id == identity.run_id,
            InventorySnapshot.kind == "apps",
            InventoryRun.target_url == target,
        )
    )


def _installations(identity: InventorySnapshot | None) -> dict[str, Installation]:
    if identity is None or not isinstance(identity.data, dict):
        return {}
    data = identity.data
    entries = data.get("installaties")
    if type(data.get("volgnummer")) is int and isinstance(entries, dict):
        return entries
    # Oude meettijden blijven bruikbaar voor monitoring. Zonder verwerkingsvolgorde bewijzen ze geen installatie.
    return {
        rid: {"sinds": stamp, "generatie": None}
        for rid, stamp in data.items()
        if stamp is None or isinstance(stamp, str)
    }


def _boundaries_for(
    db: Session, identity: InventorySnapshot | None, apps: InventorySnapshot | None, target: str
) -> dict[str, Installation]:
    if identity is None or apps is None:
        return {}
    if identity.run_id != apps.run_id:
        # Eerdere versies koppelden een laat antwoord aan de oudere poging.
        earlier = _apps_for_identity(db, identity, target)
        if earlier is None or not isinstance(apps.data, list) or earlier.data != apps.data:
            return {}
    return _installations(identity)


def _save_identity(db: Session, run: InventoryRun, data: Any) -> None:
    db.execute(_IDENTITY_LOCK)
    db.flush()
    selected = _latest(db, "apps", run.target_url, only_ok=True)
    assert selected is not None  # De zojuist opgeslagen app-meting is geslaagd.
    recorded = utcnow()
    previous, number = _last_identity(db)
    earlier = _apps_for_identity(db, previous, run.target_url) if previous is not None else None
    known = set(db.scalars(select(CatalogApp.runtime_id)))
    installations = continuity(
        earlier.data if earlier else None, _installations(previous), data, known, recorded, str(run.id)
    )
    identity = None
    if selected.run_id != run.id:
        # De catalogus toont de laatste gestarte meting. Een doel dat alleen daarin staat, kan nu niet worden bevestigd.
        installations = continuity(data, installations, selected.data, known, recorded, None)
        identity = db.scalar(
            select(InventorySnapshot).where(
                InventorySnapshot.run_id == selected.run_id, InventorySnapshot.kind == _IDENTITY_KIND
            )
        )
    # De transactievergrendeling ordent alle schrijvers, ook wanneer ze dezelfde inventarisrij bijwerken.
    state = {"volgnummer": number + 1, "installaties": installations}
    if identity is not None:
        identity.observed_at = recorded
        identity.data = state
        return
    db.add(
        InventorySnapshot(
            run_id=selected.run_id,
            kind=_IDENTITY_KIND,
            status="ok",
            method="app.query",
            message="",
            data=state,
            observed_at=recorded,
        )
    )


def save_run(db: Session, result: CollectResult, *, trigger: str, started_at: datetime | None = None) -> InventoryRun:
    run = InventoryRun(
        started_at=started_at or utcnow(),
        finished_at=utcnow(),
        status=result.status,
        reason_code=result.reason_code,
        nas_version=result.nas_version,
        capability_source=result.capabilities.source if result.capabilities else None,
        capabilities=result.capabilities.as_dict() if result.capabilities else {},
        key_scope=result.key_scope,
        target_url=result.target_url,
        trigger=trigger,
    )
    db.add(run)
    db.flush()
    for k in result.kinds:
        db.add(
            InventorySnapshot(
                run_id=run.id,
                kind=k.kind,
                status=k.status,
                reason_code=k.reason_code,
                message=k.message,
                method=k.method,
                data=k.data,
                observed_at=k.observed_at,
            )
        )
        if k.kind == "apps" and k.status == "ok":
            _save_identity(db, run, k.data)
    db.flush()
    return run


def _latest(db: Session, kind: str, target: str, only_ok: bool) -> InventorySnapshot | None:
    q = (
        select(InventorySnapshot)
        .join(InventoryRun, InventoryRun.id == InventorySnapshot.run_id)
        .where(InventorySnapshot.kind == kind, InventoryRun.target_url == target)
    )
    if only_ok:
        q = q.where(InventorySnapshot.status == "ok")
    # Een traag antwoord op een oudere poging mag een nieuwere mislukking niet uitwissen.
    return db.scalars(
        q.order_by(
            InventoryRun.started_at.desc(), InventorySnapshot.observed_at.desc(), InventorySnapshot.id.desc()
        ).limit(1)
    ).first()


def kind_state(
    db: Session,
    kind: str,
    *,
    target: str | None,
    ttl_seconds: int,
    now: datetime | None = None,
    include_identity: bool = False,
) -> dict[str, Any]:
    now = now or utcnow()
    base: dict[str, Any] = {
        "kind": kind,
        "status": "unknown",
        "reason_code": "not_configured",
        "melding": message("not_configured"),
        "advies": advice("not_configured"),
        "observed_at": None,
        "geldig_tot": None,
        "laatste_poging": None,
        "verouderd": False,
        "bron": None,
        "data": None,
    }
    if include_identity:
        base["identiteit_sinds"] = {}
        base["installatie_generaties"] = {}
    if target is None:
        return base
    attempt = _latest(db, kind, target, only_ok=False)
    if attempt is None:
        base.update(reason_code="stale", melding="Nog niet gemeten.", advies="Vernieuw de inventaris.")
        return base
    last_ok = attempt if attempt.status == "ok" else _latest(db, kind, target, only_ok=True)
    base["laatste_poging"] = iso(attempt.observed_at)
    if last_ok is not None:
        base["observed_at"] = iso(last_ok.observed_at)
        base["data"] = last_ok.data
        base["bron"] = {"methode": last_ok.method, "nas": target}
        if include_identity:
            identity, _ = _last_identity(db)
            installations = _boundaries_for(db, identity, last_ok, target)
            base["identiteit_sinds"] = {rid: item["sinds"] for rid, item in installations.items()}
            base["installatie_generaties"] = {rid: item["generatie"] for rid, item in installations.items()}
    if attempt.status != "ok":
        base.update(
            reason_code=attempt.reason_code,
            melding=attempt.message or message(attempt.reason_code),
            advies=advice(attempt.reason_code),
            verouderd=last_ok is not None,
        )
        return base
    if not binnen_venster(attempt.observed_at, now, ttl_seconds):
        # Contract 1.3 §6.2: verouderd = unknown met meting_verouderd (laatst bekende data blijft zichtbaar).
        # Een meettijd verder in de toekomst dan de klokmarge is evenmin vers (R-VEILIG-3).
        base.update(
            reason_code="meting_verouderd",
            melding=message("meting_verouderd"),
            advies=advice("meting_verouderd"),
            verouderd=True,
        )
        return base
    base.update(
        status="ok",
        reason_code=None,
        melding="",
        advies="",
        verouderd=False,
        geldig_tot=iso(attempt.observed_at + timedelta(seconds=ttl_seconds)),
    )
    return base


def latest_run(db: Session, target: str | None = None) -> InventoryRun | None:
    q = select(InventoryRun)
    if target is not None:
        q = q.where(InventoryRun.target_url == target)
    return db.scalars(q.order_by(InventoryRun.started_at.desc()).limit(1)).first()


def prune_runs(db: Session, keep: int = 50) -> int:
    db.execute(_IDENTITY_LOCK)
    ids = list(db.scalars(select(InventoryRun.id).order_by(InventoryRun.started_at.desc()).offset(keep)))
    if not ids:
        return 0
    last, number = _last_identity(db)
    if last is not None and last.run_id in ids:
        # Bij een laat antwoord (ook van een ander doel) mag retentie geen oudere bevestiging herstellen.
        kept, _ = _last_identity(db, exclude_runs=ids)
        if kept is not None:
            target = db.get_one(InventoryRun, kept.run_id).target_url
            installations = _boundaries_for(db, last, _apps_for_identity(db, kept, target), target)
            kept.data = {"volgnummer": number, "installaties": installations}
            kept.observed_at = last.observed_at
    for run_id in ids:
        run = db.get(InventoryRun, run_id)
        if run is not None:
            db.delete(run)
    db.flush()
    return len(ids)
