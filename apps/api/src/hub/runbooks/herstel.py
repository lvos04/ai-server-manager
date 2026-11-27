"""Bind een herstelreeks aan het incident en aan de werkelijk gestarte acties op zijn app."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from hub.errors import HubError
from hub.events.envelope import emit
from hub.incidents import engine as incidents
from hub.models import ActionRequest, CatalogApp, Incident, IncidentEvent, Service
from hub.runbooks.catalogus import Runbook, runbook_hash
from hub.timeutil import utcnow


def doelapp(db: Session, inc: Incident) -> CatalogApp | None:
    if inc.onderwerp_type != "app":
        return None
    if inc.bron == "hub:alerts":
        try:
            return db.get(CatalogApp, uuid.UUID(inc.onderwerp_id))
        except ValueError:
            return None
    if inc.onderwerp_id != inc.bron:
        return None
    apps = db.scalars(
        select(CatalogApp)
        .join(Service, CatalogApp.service_id == Service.id)
        .where(Service.app_id == inc.bron, Service.status == "active")
        .limit(2)
    ).all()
    return apps[0] if len(apps) == 1 else None


def pogingen(db: Session, inc: Incident, sleutel: str, *, voorgesteld_op: datetime | None = None) -> list[str]:
    vrijgegeven = db.scalar(
        select(func.max(IncidentEvent.op)).where(
            IncidentEvent.incident_id == inc.id,
            IncidentEvent.soort == "status",
            IncidentEvent.event_type == "runbook.vrijgegeven",
        )
    )
    if vrijgegeven and voorgesteld_op and voorgesteld_op <= vrijgegeven:
        raise HubError(409, "herstel_gestopt", "Dit voorstel is van vóór de vrijgave. Vraag een nieuw voorstel aan.")
    return list(
        db.scalars(
            select(ActionRequest.status)
            .where(
                or_(
                    ActionRequest.action_id == "app.restart",
                    and_(
                        ActionRequest.action_id == "app.rollback",
                        ActionRequest.actor_type == "ai",
                        ActionRequest.actor_id == "hub-ai",
                        ActionRequest.evidence_ids.contains([f"incident:{inc.id}"]),
                    ),
                ),
                ActionRequest.doel_sleutel == sleutel,
                ActionRequest.gestart_op >= (vrijgegeven or min(inc.eerste_op, inc.aangemaakt_op)),
            )
            .order_by(ActionRequest.gestart_op.desc())
            .limit(2)
        )
    )


def controleer_budget(db: Session, inc: Incident, app: CatalogApp, *, voorgesteld_op: datetime | None = None) -> None:
    reeks = pogingen(db, inc, f"app:{app.runtime_id}", voorgesteld_op=voorgesteld_op)
    if len(reeks) >= 2:
        raise HubError(409, "herstelbudget_op", "Er zijn al twee herstelpogingen gedaan voor dit incident.")
    if any(stand in ("bezig", "onbekend") for stand in reeks):
        raise HubError(409, "herstel_in_behandeling", "De uitkomst van de vorige herstelpoging is nog onbekend.")


def terugzetrecept(db: Session, app: CatalogApp) -> dict[str, Any] | None:
    bijwerking = db.scalar(
        select(ActionRequest)
        .where(
            ActionRequest.action_id == "app.update",
            ActionRequest.doel_sleutel == f"app:{app.runtime_id}",
            ActionRequest.status == "uitgevoerd",
        )
        .order_by(ActionRequest.uitgevoerd_op.desc())
        .limit(1)
    )
    if bijwerking is None:
        return None
    wijziging = (bijwerking.preview or {}).get("wijziging") or {}
    if "naar_catalogusversie" in wijziging:
        vorige_versie = wijziging.get("van")
        return {"catalog_version": vorige_versie} if isinstance(vorige_versie, str) and vorige_versie else None
    return {"herstel_van": str(bijwerking.id)}


def bewijs(inc: Incident, rb: Runbook) -> list[str]:
    return [f"incident:{inc.id}", f"runbook:{rb.id}", runbook_hash()]


def gebonden(req: ActionRequest) -> bool:
    return (req.actor_type, req.actor_id) == ("ai", "hub-ai") and req.action_id in ("app.restart", "app.rollback")


def hercontroleer(db: Session, req: ActionRequest, staat: dict[str, Any]) -> None:
    # Alleen de Hub maakt deze actor. De algemene actieroute accepteert uitsluitend de eigen gebruikersidentiteit.
    if not gebonden(req):
        return
    from hub.runbooks.engine import runbook_for

    refs = req.evidence_ids or []
    try:
        incident_id = uuid.UUID(refs[0].removeprefix("incident:"))
    except (AttributeError, IndexError, ValueError):
        raise HubError(
            409, "runbook_gewijzigd", "De incidentbinding ontbreekt. Vraag een nieuw voorstel aan."
        ) from None
    inc = db.get(Incident, incident_id, with_for_update=True)
    rb = runbook_for(inc) if inc is not None else None
    if not inc or not rb or rb.herstart_voorstel != req.action_id or refs != bewijs(inc, rb):
        raise HubError(409, "runbook_gewijzigd", "Het runbook is veranderd. Vraag een nieuw voorstel aan.")
    app = doelapp(db, inc)
    if not app or not app.aanwezig or req.target != {"host_id": "nas-primary", "app_id": app.runtime_id}:
        raise HubError(409, "doel_buiten_bereik", "Het oorspronkelijke doel hoort niet meer bij dit incident.")
    if inc.veilige_modus or inc.status not in ("open", "erkend"):
        raise HubError(409, "herstel_gestopt", "Het incident staat geen herstelactie meer toe.")
    controleer_budget(db, inc, app, voorgesteld_op=req.aangemaakt_op)
    if req.action_id == "app.rollback" and terugzetrecept(db, app) != req.parameters:
        raise HubError(
            409, "terugzetrecept_gewijzigd", "De laatste bijwerking is gewijzigd. Vraag een nieuw voorstel aan."
        )
    if req.action_id == "app.restart" and staat.get("staat") != "CRASHED":
        raise HubError(409, "crash_niet_bevestigd", "De actuele appmeting bevestigt geen crash.")


def stop(db: Session, inc: Incident, now: datetime) -> None:
    if inc.veilige_modus:
        return
    inc.veilige_modus, inc.veilige_modus_sinds = True, now
    inc.bijgewerkt_op, inc.version = now, inc.version + 1
    incidents.add_event(
        db,
        inc,
        ref=f"herstel:{uuid.uuid4()}",
        soort="status",
        op=now,
        force=True,
        samenvatting="Herstel gestopt na twee herstelpogingen. Onderzoek de oorzaak.",
    )
    emit(
        db,
        "action.recovery.stopped",
        "incident",
        str(inc.id),
        {"pogingen": 2},
        classification=inc.effectieve_classificatie,
        timestamp=now,
    )


def na_uitkomst(db: Session, req: ActionRequest) -> None:
    """Ook een handmatig gestarte herstart telt. Een replay of een geweigerde preview verbruikt geen poging."""
    herstelactie = req.action_id == "app.restart" or (req.action_id == "app.rollback" and req.actor_type == "ai")
    if not herstelactie or req.gestart_op is None or req.status not in ("mislukt", "afwijking", "onbekend"):
        return
    from hub.runbooks.engine import runbook_for

    app = db.scalar(select(CatalogApp).where(CatalogApp.runtime_id == req.target.get("app_id")))
    if not app:
        return
    dienst = db.get(Service, app.service_id) if app.service_id else None
    doel = and_(Incident.bron == "hub:alerts", Incident.onderwerp_id == str(app.id))
    if dienst and dienst.status == "active":
        doel = or_(doel, and_(Incident.bron == dienst.app_id, Incident.onderwerp_id == dienst.app_id))
    kandidaten = db.scalars(
        select(Incident)
        .where(
            doel,
            Incident.onderwerp_type == "app",
            Incident.status.in_(("open", "erkend")),
            Incident.veilige_modus.is_(False),
        )
        .order_by(Incident.id)
        .with_for_update()
    )
    for inc in kandidaten:
        rb = runbook_for(inc)
        if rb and rb.herstart_voorstel and doelapp(db, inc) == app and len(pogingen(db, inc, req.doel_sleutel)) >= 2:
            stop(db, inc, utcnow())
