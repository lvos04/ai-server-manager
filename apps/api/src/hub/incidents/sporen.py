"""Gedeelde leesgrens voor logregels die via een incident, event of tijdvenster gevonden kunnen worden."""

from __future__ import annotations

from sqlalchemy import String, cast, func, or_, select, union_all
from sqlalchemy.sql.elements import ColumnElement

from hub.models import InboxEvent, Incident, IncidentEvent, LogEntry, OutboxEvent


def logspoor_zonder_gevoelige_bron() -> ColumnElement[bool]:
    lagere_klassen = ("public", "internal")
    sporen = union_all(
        select(cast(InboxEvent.trace_id, String).label("spoor")).where(
            InboxEvent.classification.not_in(lagere_klassen)
        ),
        select(cast(OutboxEvent.trace_id, String)).where(OutboxEvent.classification.not_in(lagere_klassen)),
        select(IncidentEvent.trace_id).where(IncidentEvent.classificatie.not_in(lagere_klassen)),
        select(func.jsonb_array_elements_text(Incident.trace_ids)).where(
            func.jsonb_typeof(Incident.trace_ids) == "array",
            or_(
                Incident.classificatie.not_in(lagere_klassen),
                Incident.historische_bronklasse.not_in(lagere_klassen),
                Incident.verwerkte_bronklasse.not_in(lagere_klassen),
            ),
        ),
    ).subquery()
    return or_(
        LogEntry.trace_id.is_(None), LogEntry.trace_id.not_in(select(sporen.c.spoor).where(sporen.c.spoor.is_not(None)))
    )
