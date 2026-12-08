"""Update- en rollbackcentrum (B01-010): overzicht en detail per app, plannen voor bijwerken en terugzetten.

Alleen lezen en berekenen; een voorstel loopt daarna via de gewone actieweg. De weigeringen zitten in
``hub.updatecentrum``, niet in deze routes.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Path
from pydantic import AwareDatetime, BaseModel, ConfigDict

from hub import updatecentrum
from hub.deps import DB, Operator, Viewer

router = APIRouter(prefix="/api/v1/updatecentrum", tags=["updatecentrum"])
AppNaam = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")]


class UitvalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bijgewerkt_op: AwareDatetime


@router.get("/apps", summary="Versie- en updateoverzicht per app")
def overzicht(db: DB, _: Viewer) -> dict[str, Any]:
    return updatecentrum.overzicht(db)


@router.get("/apps/{app}", summary="Versiestand, beleid en herstelpunten van één app")
def detail(app: AppNaam, db: DB, _: Viewer) -> dict[str, Any]:
    return updatecentrum.detail(db, app)


@router.post("/apps/{app}/updateplan", summary="Updateplan; geblokkeerd zonder herstelpunt of voor een beschermde app")
def updateplan(app: AppNaam, db: DB, _: Operator) -> dict[str, Any]:
    return updatecentrum.updateplan(db, app)


@router.post("/apps/{app}/terugzetplan", summary="Terugzetplan; weigert alleen-tag bij een nieuwer of onbekend schema")
def terugzetplan(app: AppNaam, db: DB, _: Operator) -> dict[str, Any]:
    return updatecentrum.terugzetplan(db, app)


@router.post("/apps/{app}/uitval", summary="Terugzetvoorstel bij uitval in het gezondheidsvenster (geen uitvoering)")
def uitval(app: AppNaam, body: UitvalIn, db: DB, _: Operator) -> dict[str, Any]:
    return updatecentrum.uitvalvoorstel(db, app, body.bijgewerkt_op)
