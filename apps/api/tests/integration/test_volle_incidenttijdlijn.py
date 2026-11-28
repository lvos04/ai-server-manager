"""Rolproeven met een volle incidenttijdlijn en een onafhankelijk intern spoor."""

from __future__ import annotations

import uuid

import pytest
from conftest import login_as, make_user
from eventhelpers import event
from sqlalchemy import event as sql_event
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from hub import migrations
from hub.events.envelope import EventEnvelope, accept, emit
from hub.incidents import engine
from hub.incidents.sporen import gevoelige_sporen, ruim_verweesde_sporen_op
from hub.models import AfgeschermdLogspoor, InboxEvent, Incident, IncidentEvent, LogEntry
from hub.timeutil import utcnow

pytestmark = pytest.mark.integration


def _bericht(db, verband, *, opening=False, klasse="public", spoor=None):
    bericht = event(
        "home-control-hub",
        "automation.proef.failed" if opening else "automation.proef.diagnosed",
        ("app", "proef"),
        {"meting": 1},
        classification=klasse,
        correlation_id=verband,
    )
    if spoor is not None:
        bericht["trace_id"] = spoor
    bericht["payload_ref"] = "bewijs/proef"
    status, bron = accept(db, EventEnvelope.model_validate(bericht), service_id=None)
    assert status == "accepted"
    return bron


@pytest.mark.parametrize("historisch", [False, True], ids=["motor", "upgrade"])
def test_alle_51_sporen_bij_50_tijdlijnregels(admin, app, settings, historisch):
    settings.incident_max_events = 50
    verband = str(uuid.uuid4())
    if historisch:
        migrations.downgrade(settings.database_url, "0033")
    try:
        with app.state.sessionmaker.begin() as db:
            for n in range(50):
                _bericht(db, verband, opening=n == 0, klasse="sensitive" if n == 0 else "public")
            engine.ingest(db, settings, utcnow(), engine.Stats())
            extra = _bericht(db, verband)
            vrij = _bericht(db, str(uuid.uuid4()), klasse="internal")
            if historisch:
                # De oude motor markeerde beide bronnen als verwerkt. De volle tijdlijn kreeg geen extra rij.
                extra.incident_verwerkt_op = vrij.incident_verwerkt_op = utcnow()
                db.flush()
            else:
                stats = engine.Stats()
                engine.ingest(db, settings, utcnow(), stats)
                assert (stats.events, stats.genegeerd) == (2, 1)
            inc = db.scalars(select(Incident)).one()
            iid, extra_spoor, vrij_spoor = inc.id, str(extra.trace_id), str(vrij.trace_id)
            assert inc.effectieve_classificatie == "sensitive" and extra_spoor not in inc.trace_ids
            assert db.scalar(select(func.count()).select_from(IncidentEvent)) == 50
            assert db.scalar(select(func.count()).where(InboxEvent.incident_verwerkt_op.is_not(None))) == 52
            if historisch:
                db.add(AfgeschermdLogspoor(trace_id=extra_spoor, gevoelige_bron=False))
            for spoor, tekst in ((extra_spoor, "Gekoppelde meetregel"), (vrij_spoor, "Vrije meetregel")):
                db.add(LogEntry(op=utcnow(), bron="home-control-hub", niveau="warning", trace_id=spoor, bericht=tekst))
    finally:
        if historisch:
            migrations.upgrade(settings.database_url)

    pad = "/api/v1/events"
    beheer = admin.get(pad, params={"limit": 100})
    assert beheer.status_code == 200
    regels = beheer.json()["items"]
    assert len({r["trace_id"] for r in regels if r["correlation_id"] == verband}) == 51
    vrij = next(r for r in regels if r["trace_id"] == vrij_spoor)
    assert not vrij["payload_verborgen"] and vrij["payload_ref"] == "bewijs/proef"
    logs = "/api/v1/logs"
    assert admin.get(logs, params={"trace_id": extra_spoor}).json()["items"][0]["bericht"] == "Gekoppelde meetregel"
    for rol in ("viewer", "operator"):
        make_user(admin, rol, rol)
        with login_as(app, rol) as lezer:
            pagina = lezer.get(pad, params={"limit": 100})
            assert pagina.status_code == 200
            gelezen = pagina.json()["items"]
            assert [r["event_id"] for r in gelezen] == [r["event_id"] for r in regels]
            assert vrij in gelezen
            verborgen = [r for r in gelezen if r["payload_verborgen"]]
            assert len(verborgen) == 51
            velden = ("trace_id", "correlation_id", "payload", "payload_ref")
            assert all(r[k] is None for r in verborgen for k in velden)
            if rol == "operator":
                for params in ({}, {"incident_id": str(iid)}):
                    antwoord = lezer.get(logs, params=params)
                    assert antwoord.status_code == 200 and "Vrije meetregel" in antwoord.text
                    assert "Gekoppelde meetregel" not in antwoord.text and extra_spoor not in antwoord.text
                assert lezer.get(logs, params={"trace_id": extra_spoor}).json()["items"] == []
                bundel = lezer.get(f"/api/v1/incidents/{iid}/supportbundel")
                assert bundel.status_code == 200 and "Vrije meetregel" in bundel.text
                assert "Gekoppelde meetregel" not in bundel.text and extra_spoor not in bundel.text
    if historisch:
        with app.state.sessionmaker.begin() as db:
            assert db.get(AfgeschermdLogspoor, extra_spoor).gevoelige_bron is False
            db.delete(db.get(Incident, iid))
            db.flush()
            db.expire_all()
            assert db.get(AfgeschermdLogspoor, extra_spoor).gevoelige_bron is True


def test_bronspoor_overleeft_herhaling_bronverval_en_terugstap(app, settings):
    settings.incident_max_events = 50
    verband, spoor = str(uuid.uuid4()), str(uuid.uuid4())
    with app.state.sessionmaker.begin() as db:
        _bericht(db, verband, opening=True)
        engine.ingest(db, settings, utcnow(), engine.Stats())
        inc = db.scalars(select(Incident)).one()
        db.add_all(
            IncidentEvent(incident_id=inc.id, soort="info", bron_ref=f"proef:{n}", op=utcnow()) for n in range(49)
        )
        bronnen = [_bericht(db, verband, spoor=spoor) for _ in range(2)]
        engine.ingest(db, settings, utcnow(), engine.Stats())
        assert spoor not in db.scalars(gevoelige_sporen()).all()
        for bron in bronnen:
            db.delete(bron)
        db.add(LogEntry(op=utcnow(), bron="home-control-hub", niveau="warning", trace_id=spoor, bericht="Meetregel"))
        _bericht(db, verband, klasse="sensitive")
        engine.ingest(db, settings, utcnow(), engine.Stats())
        assert spoor in db.scalars(gevoelige_sporen()).all()

    migrations.downgrade(settings.database_url, "0033")
    migrations.upgrade(settings.database_url)
    with app.state.sessionmaker.begin() as db:
        db.delete(db.scalars(select(Incident)).one())
        db.flush()
        ruim_verweesde_sporen_op(db)
        assert spoor in db.scalars(gevoelige_sporen()).all()


def test_onbeschikbare_spooropslag_laat_de_bron_open_voor_herhaling(app, settings):
    settings.incident_max_events = 50
    verband = str(uuid.uuid4())
    with app.state.sessionmaker.begin() as db:
        _bericht(db, verband, opening=True, klasse="sensitive")
        engine.ingest(db, settings, utcnow(), engine.Stats())
        iid = db.scalars(select(Incident.id)).one()
        db.add_all(IncidentEvent(incident_id=iid, soort="info", bron_ref=f"proef:{n}", op=utcnow()) for n in range(49))
        bron = _bericht(db, verband)
        bron_id, spoor = bron.event_id, str(bron.trace_id)

    def weiger_opslag(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO incident_bronspoor "):
            raise OperationalError(None, None, OSError("Lokale opslagfout"))

    sql_event.listen(app.state.engine, "before_cursor_execute", weiger_opslag)
    try:
        with pytest.raises(OperationalError), app.state.sessionmaker.begin() as db:
            engine.ingest(db, settings, utcnow(), engine.Stats())
    finally:
        sql_event.remove(app.state.engine, "before_cursor_execute", weiger_opslag)
    with app.state.sessionmaker.begin() as db:
        bron = db.scalars(select(InboxEvent).where(InboxEvent.event_id == bron_id)).one()
        assert bron.incident_verwerkt_op is None
        engine.ingest(db, settings, utcnow(), engine.Stats())
        assert bron.incident_verwerkt_op is not None and spoor in db.scalars(gevoelige_sporen()).all()


@pytest.mark.parametrize("stroom", ["inbox", "outbox"])
def test_upgrade_koppelt_een_ouder_probleemspoor_zonder_correlatie(app, settings, stroom):
    verband = str(uuid.uuid4())

    def probleem(db, klasse, correlatie=None):
        if stroom == "inbox":
            return _bericht(db, correlatie, opening=True, klasse=klasse)
        inhoud = {"correlation_id": correlatie} if correlatie else {}
        bron = emit(db, "monitoring.mso_probe.failed", "app", "proef", inhoud, classification=klasse)
        db.flush()
        return bron

    migrations.downgrade(settings.database_url, "0033")
    try:
        with app.state.sessionmaker.begin() as db:
            probleem(db, "sensitive", verband)
            engine.ingest(db, settings, utcnow(), engine.Stats())
            inc = db.scalars(select(Incident)).one()
            db.add_all(
                IncidentEvent(incident_id=inc.id, soort="probleem", bron_ref=f"proef:{n}", op=utcnow())
                for n in range(49)
            )
            oud = probleem(db, "public")
            oud.incident_verwerkt_op = utcnow()
            # Twintig latere probleemsporen hebben dit verwerkte spoor uit de samenvatting verdrongen.
            laatste = [probleem(db, "public") for _ in range(20)]
            for bron in laatste:
                bron.incident_verwerkt_op = utcnow()
            inc.aantal, inc.trace_ids = 71, [str(bron.trace_id) for bron in laatste]
            verwerkt, nog_open = str(oud.trace_id), str(probleem(db, "public").trace_id)
            # Dit herstelsignaal heeft een eigen vingerafdruk en kan niet via hetzelfde verband aansluiten.
            apart = event("home-control-hub", "automation.ander.recovered", ("app", "ander"), correlation_id=verband)
            _, andere_bron = accept(db, EventEnvelope.model_validate(apart), service_id=None)
            andere_bron.incident_verwerkt_op = utcnow()
    finally:
        migrations.upgrade(settings.database_url)
    with app.state.sessionmaker() as db:
        afgeschermd = set(db.scalars(gevoelige_sporen()))
        assert verwerkt in afgeschermd and nog_open not in afgeschermd and apart["trace_id"] not in afgeschermd
