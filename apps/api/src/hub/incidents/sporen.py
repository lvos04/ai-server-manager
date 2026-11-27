"""Gedeelde leesgrens voor sporen in gebeurtenissen en logregels."""

from __future__ import annotations

from psycopg.errors import LockNotAvailable
from sqlalchemy import Select, String, cast, delete, func, or_, select, text, true, union_all
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from hub.models import (
    AfgeschermdLogspoor,
    InboxEvent,
    Incident,
    IncidentBronspoor,
    IncidentEvent,
    LogEntry,
    OutboxEvent,
)


def bewaar_incidentsporen(db: Session, inc: Incident, spoor: str | None, *, verhoogd: bool) -> None:
    sporen = {spoor} if spoor else set()
    markeer = insert(AfgeschermdLogspoor).on_conflict_do_update(
        index_elements=[AfgeschermdLogspoor.trace_id],
        set_={"gevoelige_bron": True},
        where=AfgeschermdLogspoor.gevoelige_bron.is_(False),
    )
    if verhoogd:
        sporen.update(s for s in inc.trace_ids if isinstance(s, str) and len(s) <= 36)
        sporen.update(
            s for s in db.scalars(select(IncidentEvent.trace_id).where(IncidentEvent.incident_id == inc.id)) if s
        )
        buiten_tijdlijn = (
            select(IncidentBronspoor.trace_id, true())
            .where(IncidentBronspoor.incident_id == inc.id)
            .order_by(IncidentBronspoor.trace_id)
        )
        db.execute(markeer.from_select(["trace_id", "gevoelige_bron"], buiten_tijdlijn))
    if sporen:
        db.execute(markeer.values(gevoelige_bron=True), [{"trace_id": s} for s in sorted(sporen)])


def gevoelige_sporen(*, ook_onzekere_logs: bool = False) -> Select[tuple[str]]:
    lagere_klassen = ("public", "internal")
    gevoelig_incident = or_(
        Incident.classificatie.not_in(lagere_klassen),
        Incident.historische_bronklasse.not_in(lagere_klassen),
        Incident.verwerkte_bronklasse.not_in(lagere_klassen),
    )
    bewaard = select(AfgeschermdLogspoor.trace_id.label("spoor"))
    if not ook_onzekere_logs:
        bewaard = bewaard.where(AfgeschermdLogspoor.gevoelige_bron)
    sporen = union_all(
        bewaard,
        select(cast(InboxEvent.trace_id, String)).where(InboxEvent.classification.not_in(lagere_klassen)),
        select(cast(OutboxEvent.trace_id, String)).where(OutboxEvent.classification.not_in(lagere_klassen)),
        # Een gecorreleerde bron kan alleen in de tijdlijn van het gevoelige incident staan.
        select(IncidentEvent.trace_id)
        .join(Incident, Incident.id == IncidentEvent.incident_id)
        .where(or_(IncidentEvent.classificatie.not_in(lagere_klassen), gevoelig_incident)),
        select(IncidentBronspoor.trace_id).join(Incident).where(gevoelig_incident),
        select(func.jsonb_array_elements_text(Incident.trace_ids)).where(
            func.jsonb_typeof(Incident.trace_ids) == "array", gevoelig_incident
        ),
    ).subquery()
    return select(sporen.c.spoor).where(sporen.c.spoor.is_not(None))


def logspoor_zonder_gevoelige_bron() -> ColumnElement[bool]:
    return or_(LogEntry.trace_id.is_(None), LogEntry.trace_id.not_in(gevoelige_sporen(ook_onzekere_logs=True)))


def ruim_verweesde_sporen_op(db: Session) -> None:
    spoor = AfgeschermdLogspoor.trace_id
    verwijzingen = union_all(
        select(cast(InboxEvent.trace_id, String).label("spoor")),
        select(cast(OutboxEvent.trace_id, String)),
        select(IncidentEvent.trace_id),
        select(IncidentBronspoor.trace_id),
        select(func.jsonb_array_elements_text(Incident.trace_ids)).where(
            func.jsonb_typeof(Incident.trace_ids) == "array"
        ),
    ).subquery()
    zonder_bron = spoor.not_in(select(verwijzingen.c.spoor).where(verwijzingen.c.spoor.is_not(None)))
    verweesd = ~select(LogEntry.id).where(LogEntry.trace_id == spoor).exists() & or_(
        AfgeschermdLogspoor.gevoelige_bron.is_(False), zonder_bron
    )
    if db.scalar(select(AfgeschermdLogspoor.trace_id).where(verweesd).limit(1)) is None:
        return
    # Controleer opnieuw met schrijvers uitgesloten. Bij gelijktijdige inname mag de markering
    # langer blijven staan; de volgende retentieronde probeert het opnieuw.
    try:
        with db.begin_nested():
            db.execute(text("LOCK TABLE log_entry, afgeschermd_logspoor IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
            db.execute(delete(AfgeschermdLogspoor).where(verweesd).execution_options(synchronize_session=False))
    except OperationalError as exc:
        if not isinstance(exc.orig, LockNotAvailable):
            raise
