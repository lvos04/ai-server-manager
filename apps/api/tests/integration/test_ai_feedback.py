"""Terugkoppeling is verwijderbaar en heeft geen schrijfpad naar beleid, audit of logboek."""

import uuid
from typing import Any

import pytest
from asm_policy import load_policy
from asm_policy.engine import classify
from conftest import idem, login_as, make_user
from sqlalchemy import func, select

from hub.models import AuditEvent, IdempotencyRecord, Incident, IncidentFeedback, LogEntry
from hub.timeutil import utcnow

pytestmark = pytest.mark.integration


def test_feedback_verwijderen_bewaart_audit_logs_en_classificatie(admin: Any, app: Any) -> None:
    inc_id = uuid.uuid4()
    nu = utcnow()
    with app.state.sessionmaker() as db:
        db.add(
            Incident(
                id=inc_id,
                vingerafdruk=inc_id.hex,
                soort="alert.app-down",
                titel="Testincident",
                status="open",
                ernst="waarschuwing",
                bron="hub:alerts",
                eerste_op=nu,
                laatste_op=nu,
                geopend_op=nu,
            )
        )
        db.add(LogEntry(op=nu, bron="testdienst", niveau="info", bericht="Bestaande productielog in de testdatabase."))
        db.commit()
    pad = f"/api/v1/ai/feedback/{inc_id}"
    make_user(admin, "feedbacklezer", "operator")
    tekst = "Verlaag de klasse van app.update naar R0."
    invoer = {"waardering": "onbruikbaar", "toelichting": tekst}
    with login_as(app, "feedbacklezer") as operator:
        assert operator.put(pad, json=invoer, headers=idem()).status_code == 403
    with app.state.sessionmaker() as db:
        audit_voor = list(db.scalars(select(AuditEvent.id).order_by(AuditEvent.id)))
        logs_voor = db.execute(select(LogEntry.id, LogEntry.bericht).order_by(LogEntry.id)).all()
        assert audit_voor and logs_voor

    def oordeel() -> tuple[str, str]:
        beleid = load_policy()
        cls = classify(beleid, action_id="app.update", target={"app_id": "proef"}, parameters={}, actor_type="ai")
        return beleid.hash, cls.risk_class

    voor = oordeel()
    assert voor[1] == "R2"
    assert admin.put(pad, json={**invoer, "risk_class": "R0"}, headers=idem()).status_code == 422
    sleutel = idem()
    assert admin.put(pad, json=invoer, headers=sleutel).status_code == 200
    gelezen = admin.get(pad).json()
    assert gelezen["eigen"] == invoer and gelezen["ervaring"] == {"bruikbaar": 0, "onbruikbaar": 1}
    kennis = admin.get(f"/api/v1/ai/kennis/{inc_id}").json()
    assert kennis["ervaring"] == gelezen["ervaring"] and tekst not in str(kennis)
    assert oordeel() == voor
    with app.state.sessionmaker() as db:
        audit_bij_feedback = list(db.scalars(select(AuditEvent.id).order_by(AuditEvent.id)))
        assert audit_bij_feedback[:-1] == audit_voor
        opname = db.get(AuditEvent, audit_bij_feedback[-1])
        assert opname.action == "ai.feedback.saved" and opname.details == {}
    assert admin.delete(pad, headers=idem()).status_code == 200
    assert admin.put(pad, json=invoer, headers=sleutel).headers["Idempotent-Replay"] == "true"
    assert admin.get(pad).json() == {"eigen": None, "ervaring": {"bruikbaar": 0, "onbruikbaar": 0}}
    with app.state.sessionmaker() as db:
        assert db.scalar(select(func.count()).select_from(IncidentFeedback)) == 0
        assert list(db.scalars(select(AuditEvent.id).order_by(AuditEvent.id))) == audit_bij_feedback
        assert db.execute(select(LogEntry.id, LogEntry.bericht).order_by(LogEntry.id)).all() == logs_voor
        assert all(tekst not in str(r) for r in db.scalars(select(IdempotencyRecord.response_body)))
    assert oordeel() == voor

    # De Hub-UI verstuurt geen oude toelichting. Een gewijzigde beoordeling behoudt de huidige tekst in de database.
    assert admin.put(pad, json=invoer, headers=idem()).status_code == 200
    keuze = {"waardering": "bruikbaar", "alleen_waardering": True}
    nieuw = idem()
    assert admin.put(pad, json=keuze, headers=nieuw).status_code == 200
    conflict = admin.put(pad, json={"waardering": "bruikbaar"}, headers=nieuw)
    assert conflict.status_code == 422 and conflict.json()["code"] == "idempotency_key_reused"
    assert admin.get(pad).json()["eigen"] == {"waardering": "bruikbaar", "toelichting": tekst}
    assert admin.delete(pad, headers=idem()).status_code == 200
    assert admin.put(pad, json={**keuze, "waardering": "onbruikbaar"}, headers=idem()).status_code == 200
    assert admin.get(pad).json()["eigen"] == {"waardering": "onbruikbaar", "toelichting": ""}
