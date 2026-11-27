"""Ervaring van beheerders bij een runbook. Alleen de lokale beheerweergave leest de telling."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hub.models import IncidentFeedback
from hub.runbooks.catalogus import runbook_hash


class Beoordeling(BaseModel):
    model_config = ConfigDict(extra="forbid")
    waardering: Literal["bruikbaar", "onbruikbaar"]
    toelichting: str = Field(default="", max_length=500)
    alleen_waardering: bool = Field(
        default=False, strict=True, exclude=True, description="Behoud de huidige toelichting bij de beoordeling."
    )


def ervaring(db: Session, runbook_id: str) -> dict[str, int]:
    aantallen = {"bruikbaar": 0, "onbruikbaar": 0}
    rijen = db.execute(
        select(IncidentFeedback.waardering, func.count())
        .where(IncidentFeedback.runbook_id == runbook_id, IncidentFeedback.runbook_hash == runbook_hash())
        .group_by(IncidentFeedback.waardering)
    )
    for waardering, aantal in rijen:
        aantallen[waardering] = aantal
    return aantallen
