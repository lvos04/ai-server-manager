"""Controle op het testbewijs van een AI-update, los van de bestaande back-up- en goedkeuringspoort."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from asm_policy.execreq import parameters_sha256
from asm_policy.params import validate_parameters
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from hub.actions.beleid import get_policy
from hub.errors import HubError
from hub.models import ActionRequest, CatalogApp, Updateproef


class Kandidaat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parameters: dict[str, Any]


class ProefIn(Kandidaat):
    testrun: int = Field(gt=0, le=2**63 - 1, strict=True)
    resultaat: Literal["groen", "rood"]


def doel(db: Session, app_id: uuid.UUID, *, vergrendel: bool = False) -> CatalogApp:
    app = db.get(CatalogApp, app_id, with_for_update=vergrendel)
    if app is None or not app.aanwezig:
        raise HubError(404, "app_onbekend", "De app is niet aanwezig in de catalogus.")
    return app


def controleer_kandidaat(target: dict[str, str], parameters: dict[str, Any]) -> None:
    policy = get_policy()
    actie = policy.actie("app.update")
    if not actie or validate_parameters(policy, actie, target, parameters):
        raise HubError(422, "parameters_ongeldig", "De kandidaat voldoet niet aan het schema voor een gepinde update.")


def registreer(db: Session, app: CatalogApp, body: ProefIn) -> Updateproef:
    digest = parameters_sha256(body.parameters)
    rij = db.get(Updateproef, (app.id, digest))
    if rij is not None and body.testrun <= rij.testrun:
        raise HubError(409, "testrun_verouderd", "Deze of een nieuwere testrun is al vastgelegd.")
    return db.merge(Updateproef(app_id=app.id, parameters_hash=digest, testrun=body.testrun, resultaat=body.resultaat))


def eis_groen(db: Session, app_id: uuid.UUID, parameters: dict[str, Any]) -> Updateproef:
    rij = db.get(Updateproef, (app_id, parameters_sha256(parameters)), with_for_update={"read": True})
    if rij is None or rij.resultaat != "groen":
        raise HubError(409, "updateproef_niet_groen", "Voor deze app en kandidaat ontbreekt een groene testrun.")
    return rij


def hercontroleer(db: Session, req: ActionRequest) -> None:
    if req.actor_type != "ai" or req.action_id != "app.update":
        return
    app_id = db.scalar(
        select(CatalogApp.id).where(CatalogApp.runtime_id == req.target.get("app_id"), CatalogApp.aanwezig.is_(True))
    )
    if app_id is None:
        raise HubError(409, "doel_buiten_bereik", "De catalogus bevestigt deze app niet meer.")
    rij = eis_groen(db, app_id, req.parameters)
    if req.evidence_ids != referenties(rij):
        raise HubError(409, "updateproef_gewijzigd", "De test is veranderd. Vraag een nieuw voorstel aan.")


def referenties(rij: Updateproef) -> list[str]:
    return [f"app:{rij.app_id}", f"testrun:{rij.testrun}", rij.parameters_hash]
