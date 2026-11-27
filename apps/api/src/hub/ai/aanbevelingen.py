"""Meet tijd tot het eerste herstelsignaal na een goedgekeurd, incidentgebonden runbookadvies."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import NotNullable, String, cast, func, select
from sqlalchemy.orm import Session

from hub.deps import encode_cursor
from hub.models import ActionRequest, Approval, Incident, IncidentEvent
from hub.timeutil import UtcDateTime, utcnow


class Aanbeveling(BaseModel):
    verzoek_id: uuid.UUID
    incident_id: uuid.UUID
    actie: Literal["app.restart", "app.rollback"]
    uitgevoerd_op: UtcDateTime
    hersteld_op: UtcDateTime | None
    seconden_tot_herstel: int | None = Field(ge=0)


class Aanbevelingen(BaseModel):
    items: list[Aanbeveling]
    observed_at: UtcDateTime
    next_cursor: str | None


def lees(db: Session, limit: int, offset: int) -> Aanbevelingen:
    nu = utcnow()
    # Alleen de herstelgebeurtenis van dit incident telt. Handmatig sluiten en positieve feedback zijn geen meting.
    eerste_herstel = (
        select(func.min(IncidentEvent.op))
        .where(
            IncidentEvent.incident_id == Incident.id,
            IncidentEvent.soort == "herstel",
            IncidentEvent.op >= ActionRequest.uitgevoerd_op,
            IncidentEvent.op <= nu,
        )
        .correlate(Incident, ActionRequest)
        .scalar_subquery()
    )
    gebruikt = (
        select(Approval.id)
        .where(Approval.request_id == ActionRequest.id, Approval.used_at <= ActionRequest.uitgevoerd_op)
        .exists()
    )
    rijen = db.execute(
        select(
            ActionRequest.id,
            Incident.id,
            ActionRequest.action_id,
            NotNullable(ActionRequest.uitgevoerd_op),
            eerste_herstel,
        )
        .join_from(
            ActionRequest, Incident, ActionRequest.evidence_ids[0].astext == "incident:" + cast(Incident.id, String)
        )
        .where(
            ActionRequest.actor_type == "ai",
            ActionRequest.actor_id == "hub-ai",
            ActionRequest.action_id.in_(("app.restart", "app.rollback")),
            ActionRequest.status == "uitgevoerd",
            ActionRequest.evidence_ids[1].astext.startswith("runbook:"),
            ActionRequest.uitgevoerd_op <= nu,
            gebruikt,
        )
        .order_by(ActionRequest.uitgevoerd_op.desc(), ActionRequest.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return Aanbevelingen(
        items=[
            Aanbeveling(
                verzoek_id=v,
                incident_id=i,
                actie=a,
                uitgevoerd_op=start,
                hersteld_op=einde,
                seconden_tot_herstel=int((einde - start).total_seconds()) if einde is not None else None,
            )
            for v, i, a, start, einde in rijen[:limit]
        ],
        observed_at=nu,
        next_cursor=encode_cursor(offset + limit) if len(rijen) > limit else None,
    )
