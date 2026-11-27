"""Bind één runbookactie aan het onderwerp van een incident, vóór de gemeenschappelijke voorstelcontrole."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from hub.actions import beleid, service
from hub.config import Settings
from hub.errors import HubError
from hub.models import Incident
from hub.registry import measured_apps
from hub.runbooks import engine, herstel
from hub.vault import Vault


def voorstel(
    db: Session,
    settings: Settings,
    vault: Vault,
    inc: Incident,
    *,
    request_id: uuid.UUID,
    action_id: str | None,
    target: dict[str, str] | None,
    parameters: dict[str, Any],
    expected_version: str | None,
    trace_id: str,
) -> dict[str, Any]:
    if action_id is not None and beleid.get_policy().actie(action_id) is None:
        raise HubError(422, "actie_onbekend", "Deze actie staat niet in het beleid.")
    rb = engine.runbook_for(inc)
    if inc.status not in ("open", "erkend") or inc.veilige_modus or not rb or not rb.herstart_voorstel:
        raise HubError(422, "geen_runbookvoorstel", "Dit incident heeft nu geen toegestane runbookactie.")
    if action_id is not None and action_id != rb.herstart_voorstel:
        raise HubError(422, "actie_buiten_bereik", "De actie valt buiten het runbook voor dit incident.")
    app = herstel.doelapp(db, inc)
    if not app or not app.aanwezig:
        raise HubError(422, "doel_buiten_bereik", "Er is geen gekoppelde app voor dit incident.")
    herstel.controleer_budget(db, inc, app)
    doel = {"host_id": "nas-primary", "app_id": app.runtime_id}
    if target is not None and target != doel:
        raise HubError(422, "doel_buiten_bereik", "Het doel valt buiten dit incident.")
    apps = measured_apps(db, settings)
    meting = next((a for a in apps["data"] or [] if a.get("naam") == app.runtime_id), None)
    if apps["status"] != "ok" or meting is None:
        raise HubError(422, "doel_buiten_bereik", "De huidige inventaris bevestigt de app niet.")
    if rb.herstart_voorstel == "app.rollback":
        recept = herstel.terugzetrecept(db, app)
        if recept is None or (parameters and parameters != recept):
            raise HubError(
                422, "terugzetrecept_ongeldig", "Alleen het terugzetrecept van de laatste bijwerking is toegestaan."
            )
        parameters = recept
    service.voorcontrole(db, rb.herstart_voorstel, doel, parameters)
    if rb.herstart_voorstel == "app.restart" and meting.get("staat") != "CRASHED":
        raise HubError(422, "crash_niet_bevestigd", "De actuele appmeting bevestigt geen crash.")
    return service.stel_voor(
        db,
        settings,
        vault,
        None,
        actor=("ai", "hub-ai"),
        request_id=request_id,
        action_id=rb.herstart_voorstel,
        target=doel,
        parameters=parameters,
        reason=f"Voorstel uit runbook {rb.id} voor incident {inc.id}.",
        risk_claim=None,
        evidence_ids=herstel.bewijs(inc, rb),
        expected_version=expected_version,
        expires_in_seconds=300,
        trace_id=trace_id,
    )
