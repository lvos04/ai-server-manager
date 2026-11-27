"""Rolgrenzen bij nieuwe en historische correlaties, met een lokale Hub en een eigen testdatabase."""

from __future__ import annotations

import uuid
from unittest.mock import Mock

import pytest
from conftest import idem, login_as, make_user
from eventhelpers import active, event, post, service
from sqlalchemy import select, text

from hub import migrations
from hub.ai import runner, tegoed
from hub.models import IncidentEvent, LogEntry
from hub.timeutil import utcnow

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "route", ["herhaling", "heropening", "correlatie", "herstel", "volle-tijdlijn", "historisch", "historisch-vol"]
)
def test_strengste_bron_blijft_lokaal_en_afgeschermd(admin, app, settings, periodic_run, monkeypatch, route):
    dienst = service(admin)
    correlatie = str(uuid.uuid4())

    def meld(werkwoord, klasse):
        bron = event(
            "home-control-hub",
            f"automation.proef.{werkwoord}",
            ("app", "proef"),
            classification=klasse,
            correlation_id=correlatie,
        )
        post(admin, dienst, bron)
        periodic_run("incidenten_bijwerken")
        return bron["trace_id"]

    meld("failed", "public")
    (eerste,) = active(admin)
    iid = eerste["id"]
    if route == "heropening":
        meld("recovered", "public")
    if route in ("volle-tijdlijn", "historisch-vol"):
        settings.incident_max_events = 50
        with app.state.sessionmaker.begin() as db:
            db.add_all(
                IncidentEvent(incident_id=uuid.UUID(iid), soort="info", bron_ref=f"proef:{n}", op=utcnow())
                for n in range(1, settings.incident_max_events)
            )
    werkwoord = {"correlatie": "diagnosed", "herstel": "recovered"}.get(route, "failed")
    spoor = meld(werkwoord, "sensitive")
    meld("failed", "internal")
    with app.state.sessionmaker() as db:
        db.add(
            LogEntry(op=utcnow(), bron="home-control-hub", niveau="warning", bericht="Lokale meetregel", trace_id=spoor)
        )
        db.commit()
        bronrijen = (
            select(IncidentEvent.id, IncidentEvent.classificatie, IncidentEvent.trace_id)
            .where(IncidentEvent.incident_id == uuid.UUID(iid))
            .order_by(IncidentEvent.id)
        )
        rijen = db.execute(bronrijen).all()
    assert rijen
    if route in ("volle-tijdlijn", "historisch-vol"):
        assert len(rijen) == settings.incident_max_events and all(r.trace_id != spoor for r in rijen)
    if route.startswith("historisch"):
        # In 0027 ontbrak de verhoging in de incidentrij. Alle oorspronkelijke kolommen en bronrijen blijven bewaard.
        url = settings.database_url
        migrations.downgrade(url, "0027")
        try:
            with app.state.sessionmaker.begin() as db:
                db.execute(text("UPDATE incident SET classificatie = 'internal' WHERE id = :iid"), {"iid": iid})
        finally:
            migrations.upgrade(url)
        with app.state.sessionmaker() as db:
            assert db.scalar(text("SELECT classificatie FROM incident WHERE id = :iid"), {"iid": iid}) == "internal"
            assert db.execute(bronrijen).all() == rijen

    kennis = f"/api/v1/ai/kennis/{iid}"
    basis = f"/api/v1/incidents/{iid}"
    antwoord = admin.get(kennis)
    assert antwoord.status_code == 200 and antwoord.json()["incident"]["classificatie"] == "sensitive"
    if route == "heropening":
        assert admin.get(basis).json()["heropend"] == 1

    reservering, verzending = Mock(), Mock()
    monkeypatch.setattr(tegoed, "reserveer", reservering)
    monkeypatch.setattr(runner, "vraag_runner", verzending)
    diagnose = "/api/v1/ai/diagnose"
    lokaal = admin.post(diagnose, json={"incident_id": iid}, headers=idem())
    assert lokaal.status_code == 200 and lokaal.json()["status"] == "alleen_lokaal"
    for rol in ("viewer", "operator"):
        make_user(admin, rol, rol)
        with login_as(app, rol) as lezer:
            assert lezer.get(kennis).status_code == 403
            for pad in (diagnose, "/api/v1/ai/plan"):
                assert lezer.post(pad, json={"incident_id": iid}, headers=idem()).status_code == 403
            for pad in ("/api/v1/incidents", basis, basis + "/bewijs", basis + "/events", "/api/v1/events"):
                weergave = lezer.get(pad)
                assert weergave.status_code == 200
                assert spoor not in weergave.text
            if rol == "operator":
                for params in ({}, {"trace_id": spoor}, {"incident_id": iid}):
                    log = lezer.get("/api/v1/logs", params=params)
                    assert log.status_code == 200 and "Lokale meetregel" not in log.text
                bundel = lezer.get(basis + "/supportbundel")
                assert bundel.status_code == 200 and "Lokale meetregel" not in bundel.text and spoor not in bundel.text
    reservering.assert_not_called()
    verzending.assert_not_called()
    assert admin.get("/api/v1/logs", params={"trace_id": spoor}).json()["items"][0]["bericht"] == "Lokale meetregel"


def test_openbare_bron_wordt_intern_en_blijft_toegankelijk(admin, periodic_run):
    dienst = service(admin)
    for klasse in ("public", "internal", "public"):
        post(
            admin, dienst, event("home-control-hub", "automation.proef.failed", ("app", "proef"), classification=klasse)
        )
    periodic_run("incidenten_bijwerken")
    (melding,) = active(admin)
    kennis = admin.get(f"/api/v1/ai/kennis/{melding['id']}")
    assert kennis.status_code == 200 and kennis.json()["incident"]["classificatie"] == "internal"
