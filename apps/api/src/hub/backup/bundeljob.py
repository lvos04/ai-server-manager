"""De exportjob bewaart alleen ciphertext op schijf. De wachtzin leeft uitsluitend in de API-taak."""

from __future__ import annotations

import os
import stat
import uuid
from datetime import timedelta
from pathlib import Path

from asm_policy.bestandsrechten import prive_map, prive_rechten
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from hub import audit
from hub.backup import draagbaar
from hub.backup.bundelformaat import MAX_BUNDEL, versleutel
from hub.config import Settings
from hub.errors import HubError
from hub.firststart import _write_secret
from hub.models import Job
from hub.timeutil import utcnow

SOORT = "draagbare_export"


def bestand(settings: Settings, job_id: uuid.UUID) -> Path:
    return settings.backups_dir / "draagbaar" / f"{job_id}.hub"


def lees_bestand(path: Path) -> bytes:
    try:
        directory = os.open(path.parent, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
        try:
            if stat.S_IMODE(os.fstat(directory).st_mode) != 0o700:
                raise ValueError
            prive_rechten(directory, 0o700, os.geteuid())
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BUNDEL or stat.S_IMODE(st.st_mode) != 0o600:
                raise ValueError
            prive_rechten(fd, 0o600, os.geteuid())
            data = f.read(MAX_BUNDEL + 1)
            if len(data) > MAX_BUNDEL:
                raise ValueError
            return data
    except (OSError, ValueError):
        raise HubError(422, "bundelbestand_onleesbaar", "Het privébundelbestand ontbreekt of is onleesbaar.") from None


def uitvoeren(factory: sessionmaker[Session], settings: Settings, job_id: uuid.UUID, wachtzin: str) -> None:
    pad = bestand(settings, job_id)
    try:
        with factory() as db:
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            inhoud = draagbaar.momentopname(db, settings)
        data = versleutel(inhoud, wachtzin)
        pad.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        prive_map(pad.parent, os.geteuid())
        _write_secret(pad, data)
        with factory.begin() as db:
            job = db.get_one(Job, job_id, with_for_update=True)
            if job.status != "running":
                pad.unlink(missing_ok=True)
                return
            job.status, job.finished_at = "done", utcnow()
            job.result = {"bytes": len(data), "schema_version": draagbaar.VERSIE}
            audit.record(
                db,
                actor_type="user",
                actor_id=job.requested_by,
                action="backup.draagbaar_geexporteerd",
                target_type="job",
                target_id=str(job_id),
            )
    except Exception as exc:
        pad.unlink(missing_ok=True)
        with factory.begin() as db:
            job = db.get_one(Job, job_id)
            job.status, job.finished_at = "failed", utcnow()
            job.result = {"reden": exc.code if isinstance(exc, HubError) else "export_mislukt"}
            audit.record(
                db,
                actor_type="user",
                actor_id=job.requested_by,
                action="backup.draagbaar_mislukt",
                target_type="job",
                target_id=str(job_id),
                details=job.result,
            )


def opruimen(db: Session, settings: Settings) -> None:
    nu = utcnow()
    db.execute(
        update(Job)
        .where(Job.kind == SOORT, Job.status == "running", Job.started_at < nu - timedelta(hours=1))
        .values(status="failed", finished_at=nu, result={"reden": "export_onderbroken"})
    )
    oude = db.scalars(select(Job.id).where(Job.kind == SOORT, Job.created_at < nu - timedelta(days=14)))
    for job_id in oude:
        bestand(settings, job_id).unlink(missing_ok=True)
