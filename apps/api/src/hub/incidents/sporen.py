"""Gedeelde leesgrens voor sporen in gebeurtenissen en logregels."""

from __future__ import annotations

from sqlalchemy import Select, String, cast, func, or_, select, union_all
from sqlalchemy.sql.elements import ColumnElement

from hub.models import InboxEvent, Incident, IncidentEvent, LogEntry, OutboxEvent


def gevoelige_sporen() -> Select[tuple[str]]:
    lagere_klassen = ("public", "internal")
    gevoelig_incident = or_(
        Incident.classificatie.not_in(lagere_klassen),
        Incident.historische_bronklasse.not_in(lagere_klassen),
        Incident.verwerkte_bronklasse.not_in(lagere_klassen),
    )
    sporen = union_all(
        select(cast(InboxEvent.trace_id, String).label("spoor")).where(
            InboxEvent.classification.not_in(lagere_klassen)
        ),
        select(cast(OutboxEvent.trace_id, String)).where(OutboxEvent.classification.not_in(lagere_klassen)),
        # Een gecorreleerde bron kan alleen in de tijdlijn van het gevoelige incident staan.
        select(IncidentEvent.trace_id)
        .join(Incident, Incident.id == IncidentEvent.incident_id)
        .where(or_(IncidentEvent.classificatie.not_in(lagere_klassen), gevoelig_incident)),
        select(func.jsonb_array_elements_text(Incident.trace_ids)).where(
            func.jsonb_typeof(Incident.trace_ids) == "array", gevoelig_incident
        ),
    ).subquery()
    return select(sporen.c.spoor).where(sporen.c.spoor.is_not(None))


def logspoor_zonder_gevoelige_bron() -> ColumnElement[bool]:
    return or_(LogEntry.trace_id.is_(None), LogEntry.trace_id.not_in(gevoelige_sporen()))
