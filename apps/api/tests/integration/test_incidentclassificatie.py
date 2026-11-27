"""Rolgrenzen bij nieuwe en historische correlaties, met een lokale Hub en een eigen testdatabase."""

from __future__ import annotations

import uuid
from unittest.mock import Mock

import pytest
from conftest import idem, login_as, make_user
from eventhelpers import active, event, post, service
from sqlalchemy import delete, select, text

from hub import migrations
from hub.ai import runner, tegoed
from hub.events.envelope import EventEnvelope, accept, emit
from hub.incidents import engine
from hub.models import Incident, IncidentEvent, LogEntry
from hub.timeutil import utcnow

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "route",
    [
        "herhaling",
        "heropening",
        "correlatie",
        "tijdlijnspoor",
        "herstel",
        "volle-tijdlijn",
        "historisch",
        "historisch-vol",
    ],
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
    if route == "tijdlijnspoor":
        spoor = meld("diagnosed", "public")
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
        if route == "tijdlijnspoor":
            assert spoor not in db.get(Incident, uuid.UUID(iid)).trace_ids
            assert any(r.trace_id == spoor and r.classificatie == "public" for r in rijen)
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

    if route == "heropening":
        assert admin.get(f"/api/v1/incidents/{iid}").json()["heropend"] == 1
    _controleer_afscherming(admin, app, monkeypatch, iid, spoor)


def _controleer_afscherming(admin, app, monkeypatch, iid, spoor):
    kennis = f"/api/v1/ai/kennis/{iid}"
    basis = f"/api/v1/incidents/{iid}"
    antwoord = admin.get(kennis)
    assert antwoord.status_code == 200 and antwoord.json()["incident"]["classificatie"] == "sensitive"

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
            events = lezer.get("/api/v1/events")
            assert events.status_code == 200 and spoor not in events.text
            for pad in (diagnose, "/api/v1/ai/plan"):
                assert lezer.post(pad, json={"incident_id": iid}, headers=idem()).status_code == 403
            for pad in ("/api/v1/incidents", basis, basis + "/bewijs", basis + "/events"):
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


@pytest.mark.parametrize("rol", ["viewer", "operator"])
def test_gebeurtenissenlijst_weegt_het_hele_spoor(admin, app, rol):
    vrij, gemengd, uitgaand = (str(uuid.uuid4()) for _ in range(3))
    type_info = "automation.proef.diagnosed"
    with app.state.sessionmaker.begin() as db:
        for spoor, klasse, bron, soort in (
            (vrij, "internal", "home-control-hub", type_info),
            (gemengd, "sensitive", "media-guard-ultimate", "media.proef.failed"),
            (uitgaand, "public", "home-control-hub", type_info),
            (gemengd, "public", "home-control-hub", type_info),
        ):
            melding = event(bron, soort, ("app", "proef"), classification=klasse, correlation_id=spoor)
            melding.update(trace_id=spoor, payload_ref="bewijs/proef")
            assert accept(db, EventEnvelope.model_validate(melding), service_id=None)[0] == "accepted"
        emit(
            db, "monitoring.proef.failed", "app", "proef", {}, classification="sensitive", trace_id=uuid.UUID(uitgaand)
        )

    def pagina(lezer, **params):
        antwoord = lezer.get("/api/v1/events", params=params)
        assert antwoord.status_code == 200
        return antwoord.json()

    beheer = pagina(admin)["items"]
    assert [r["trace_id"] for r in beheer] == [gemengd, uitgaand, gemengd, vrij]
    assert all(r["correlation_id"] == r["trace_id"] and r["payload_ref"] == "bewijs/proef" for r in beheer)
    make_user(admin, rol, rol)
    with login_as(app, rol) as lezer:
        regels = pagina(lezer)["items"]
        assert [r["event_id"] for r in regels] == [r["event_id"] for r in beheer]
        assert [r["trace_id"] for r in regels] == [None, None, None, vrij]
        assert regels[-1] == beheer[-1]
        for r in regels[:-1]:
            assert r["correlation_id"] is None and r["payload_ref"] is None
            assert r["payload"] is None and r["payload_verborgen"]

        # De gevoelige inboxbron valt buiten beide filters én buiten de eerste pagina.
        for selectie in ({"event_type": type_info}, {"source_app": "home-control-hub"}):
            eerste = pagina(lezer, limit=1, **selectie)
            assert eerste["items"] == regels[:1] and eerste["next_cursor"]
            rest = pagina(lezer, cursor=eerste["next_cursor"], **selectie)
            assert rest["items"] == [regels[1], regels[3]] and rest["next_cursor"] is None


@pytest.mark.parametrize(
    ("basis", "vol", "bron_bewaard"),
    [("0027", False, True), ("0027", True, True), ("actueel", True, True), ("0028", True, True), ("0028", True, False)],
    ids=["oud-met-ruimte", "oud-vol", "nieuw-vol", "al-op-0028", "bron-ontbreekt"],
)
def test_correlatie_zonder_extra_probleem(admin, app, settings, monkeypatch, basis, vol, bron_bewaard):
    settings.incident_max_events = 50
    spoor, verband = str(uuid.uuid4()), str(uuid.uuid4())
    vulling = settings.incident_max_events - 1 if vol else 0
    with app.state.sessionmaker.begin() as db:
        berichten = [("failed", "internal"), *[("diagnosed", "public")] * vulling, ("diagnosed", "sensitive")]
        for werkwoord, klasse in berichten:
            bericht = event(
                "home-control-hub",
                f"automation.proef.{werkwoord}",
                ("app", "proef"),
                classification=klasse,
                correlation_id=verband,
            )
            bericht["trace_id"] = spoor
            _, bron = accept(db, EventEnvelope.model_validate(bericht), service_id=None)
        engine.ingest(db, settings, utcnow(), engine.Stats())
        inc = db.scalars(select(Incident)).one()
        iid = str(inc.id)
        assert inc.aantal == 1 and spoor in inc.trace_ids and verband in inc.correlatie_ids
        assert bron.incident_verwerkt_op is not None and bron.classification == "sensitive"
        bronrefs = db.scalars(select(IncidentEvent.bron_ref).where(IncidentEvent.incident_id == inc.id)).all()
        assert len(bronrefs) == (50 if vol else 2)
        assert (f"inbox:{bron.event_id}" not in bronrefs) == vol
        if not bron_bewaard:
            db.delete(bron)
        db.add(LogEntry(op=utcnow(), bron=inc.bron, niveau="warning", trace_id=spoor, bericht="Lokale meetregel"))

    if basis != "actueel":
        # 0027 bewaarde bij een correlatie alleen de openingsklasse in de incidentrij.
        url = settings.database_url
        migrations.downgrade(url, "0027")
        try:
            with app.state.sessionmaker.begin() as db:
                db.execute(text("UPDATE incident SET classificatie = 'internal' WHERE id = :id"), {"id": iid})
            if basis == "0028":
                migrations.upgrade(url, "0028")
            incidentrij = text("SELECT to_jsonb(i) FROM incident i WHERE id = :id")
            with app.state.sessionmaker() as db:
                voor = db.scalar(incidentrij, {"id": iid})
                assert voor["classificatie"] == "internal"
                if basis == "0028":
                    assert voor["historische_bronklasse"] is None
        finally:
            migrations.upgrade(url)
        with app.state.sessionmaker() as db:
            na = db.scalar(incidentrij, {"id": iid})
            assert {kolom: na[kolom] for kolom in voor} == voor
            assert set(db.scalars(select(IncidentEvent.bron_ref))) == set(bronrefs)
    _controleer_afscherming(admin, app, monkeypatch, iid, spoor)


@pytest.mark.parametrize(
    ("stroom", "koppeling", "verwerkt", "klasse", "verwacht"),
    [
        ("inbox", "correlatie", True, "sensitive", "sensitive"),
        ("outbox", "spoor", True, "sensitive", "sensitive"),
        ("outbox", "correlatie", True, "internal", "internal"),
        ("inbox", "spoor", False, "sensitive", "public"),
        ("inbox", "geen", True, "sensitive", "public"),
    ],
)
def test_migratie_weegt_verwerkte_berichten_met_een_bronverband(
    app, settings, stroom, koppeling, verwerkt, klasse, verwacht
):
    verband = str(uuid.uuid4())
    opening = event(
        "home-control-hub", "automation.proef.failed", ("app", "proef"), classification="public", correlation_id=verband
    )
    with app.state.sessionmaker.begin() as db:
        accept(db, EventEnvelope.model_validate(opening), service_id=None)
        engine.ingest(db, settings, utcnow(), engine.Stats())
        iid = db.scalars(select(Incident.id)).one()
        spoor = uuid.UUID(opening["trace_id"]) if koppeling == "spoor" else uuid.uuid4()
        correlatie = verband if koppeling == "correlatie" else str(uuid.uuid4())
        if stroom == "inbox":
            bericht = event(
                "home-control-hub",
                "automation.proef.diagnosed",
                ("app", "proef"),
                classification=klasse,
                correlation_id=correlatie,
            )
            bericht["trace_id"] = str(spoor)
            _, bron = accept(db, EventEnvelope.model_validate(bericht), service_id=None)
        else:
            bron = emit(
                db,
                "monitoring.mso_probe.failed",
                "app",
                "proef",
                {"correlation_id": correlatie},
                classification=klasse,
                trace_id=spoor,
            )
        if verwerkt:
            bron.incident_verwerkt_op = utcnow()

    migrations.downgrade(settings.database_url, "0028")
    migrations.upgrade(settings.database_url)
    with app.state.sessionmaker() as db:
        inc = db.get(Incident, iid)
        assert inc.classificatie == "public" and inc.historische_bronklasse is None
        assert inc.effectieve_classificatie == verwacht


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


@pytest.mark.parametrize("bronstaat", ["met-bron", "zonder-bron", "alleen-openbare-bron"])
def test_historisch_logspoor_buiten_de_tijdlijn(admin, app, settings, bronstaat):
    verband = str(uuid.uuid4())
    opening = event("home-control-hub", "automation.proef.failed", ("app", "proef"), correlation_id=verband)
    apart = event(
        "home-control-hub",
        "automation.proef.diagnosed",
        ("app", "proef"),
        classification="sensitive",
        correlation_id=verband,
    )
    with app.state.sessionmaker.begin() as db:
        accept(db, EventEnvelope.model_validate(opening), service_id=None)
        engine.ingest(db, settings, utcnow(), engine.Stats())
        inc = db.scalars(select(Incident)).one()
        iid = inc.id
        assert inc.aantal == 1 and apart["trace_id"] not in inc.trace_ids
        db.add_all(IncidentEvent(incident_id=iid, soort="info", bron_ref=f"proef:{n}", op=utcnow()) for n in range(49))

    # Schrijf de meetregel op het oude schema, waar het spoor geen eigen classificatie had.
    migrations.downgrade(settings.database_url, "0027")
    try:
        with app.state.sessionmaker.begin() as db:
            _, bron = accept(db, EventEnvelope.model_validate(apart), service_id=None)
            bron.incident_verwerkt_op = utcnow()
            if bronstaat != "met-bron":
                db.delete(bron)
            if bronstaat == "alleen-openbare-bron":
                openbaar = event(
                    "home-control-hub", "automation.proef.diagnosed", ("app", "proef"), classification="public"
                )
                openbaar["trace_id"] = apart["trace_id"]
                accept(db, EventEnvelope.model_validate(openbaar), service_id=None)
            db.add(
                LogEntry(
                    op=utcnow(),
                    bron="home-control-hub",
                    niveau="warning",
                    trace_id=apart["trace_id"],
                    bericht="Afzonderlijke meetregel",
                )
            )
            db.add(LogEntry(op=utcnow(), bron="home-control-hub", niveau="warning", bericht="Historisch zonder spoor"))
    finally:
        migrations.upgrade(settings.database_url)

    assert admin.get(f"/api/v1/ai/kennis/{iid}").json()["incident"]["classificatie"] == "sensitive"
    _controleer_logregels(admin, app, iid, apart["trace_id"], extra_zichtbaar=("Historisch zonder spoor",))


@pytest.mark.parametrize("stroom", ["inbox", "outbox"])
def test_logspoor_behoudt_classificatie_na_verwijderen_bron(admin, app, settings, stroom):
    spoor = uuid.uuid4()
    opening = event("home-control-hub", "automation.proef.failed", ("app", "proef"))
    with app.state.sessionmaker.begin() as db:
        accept(db, EventEnvelope.model_validate(opening), service_id=None)
        engine.ingest(db, settings, utcnow(), engine.Stats())
        iid = db.scalars(select(Incident.id)).one()
        db.add(
            LogEntry(
                op=utcnow(),
                bron="home-control-hub",
                niveau="warning",
                trace_id=str(spoor),
                bericht="Afzonderlijke meetregel",
            )
        )
    with app.state.sessionmaker.begin() as db:
        if stroom == "inbox":
            bericht = event(
                "home-control-hub", "automation.proef.diagnosed", ("app", "proef"), classification="sensitive"
            )
            bericht["trace_id"] = str(spoor)
            _, bron = accept(db, EventEnvelope.model_validate(bericht), service_id=None)
        else:
            bron = emit(
                db, "automation.proef.diagnosed", "app", "proef", {}, classification="sensitive", trace_id=spoor
            )
        db.flush()
        db.delete(bron)
    _controleer_logregels(admin, app, iid, str(spoor))


@pytest.mark.parametrize("vol", [False, True], ids=["later-verhoogd", "al-gevoelig-en-vol"])
def test_logspoor_van_een_gevoelig_incident_overleeft_de_tijdlijn(admin, app, settings, vol):
    verband = str(uuid.uuid4())
    settings.incident_max_events = 50
    with app.state.sessionmaker.begin() as db:

        def verwerk(soort, klasse):
            bericht = event(
                "home-control-hub",
                f"automation.proef.{soort}",
                ("app", "proef"),
                classification=klasse,
                correlation_id=verband,
            )
            _, bron = accept(db, EventEnvelope.model_validate(bericht), service_id=None)
            engine.ingest(db, settings, utcnow(), engine.Stats())
            return str(bron.trace_id)

        verwerk("failed", "sensitive" if vol else "public")
        inc = db.scalars(select(Incident)).one()
        iid = inc.id
        if vol:
            db.add_all(
                IncidentEvent(incident_id=iid, soort="info", bron_ref=f"proef:{n}", op=utcnow()) for n in range(49)
            )
        spoor = verwerk("diagnosed", "public")
        if not vol:
            verwerk("diagnosed", "sensitive")
        assert inc.effectieve_classificatie == "sensitive" and spoor not in inc.trace_ids
        assert (db.scalar(select(IncidentEvent.id).where(IncidentEvent.trace_id == spoor)) is None) == vol
        db.execute(delete(IncidentEvent).where(IncidentEvent.trace_id == spoor))
        db.add(
            LogEntry(op=utcnow(), bron=inc.bron, niveau="warning", trace_id=spoor, bericht="Afzonderlijke meetregel")
        )
    _controleer_logregels(admin, app, iid, spoor)


def _controleer_logregels(admin, app, iid, spoor, *, extra_zichtbaar=()):
    dienst = service(admin)
    regels = [
        {"op": utcnow().isoformat(), "niveau": "warning", "bericht": bericht, "trace_id": trace}
        for bericht, trace in [("Latere meetregel", spoor), ("Vrije meetregel", str(uuid.uuid4()))]
    ]
    assert admin.post("/api/v1/logs", json={"regels": regels}, headers=dienst).status_code == 202
    verwacht = {"Afzonderlijke meetregel", "Latere meetregel"}
    beheer = admin.get("/api/v1/logs", params={"trace_id": spoor})
    assert beheer.status_code == 200 and {r["bericht"] for r in beheer.json()["items"]} == verwacht
    make_user(admin, "loglezer", "operator")
    with login_as(app, "loglezer") as lezer:
        logs = lezer.get("/api/v1/logs")
        bundel = lezer.get(f"/api/v1/incidents/{iid}/supportbundel")
        assert logs.status_code == bundel.status_code == 200
        for rijen in (logs.json()["items"], bundel.json()["logregels"]):
            berichten = {r["bericht"] for r in rijen}
            assert {"Vrije meetregel", *extra_zichtbaar} <= berichten and berichten.isdisjoint(verwacht)
        exact = lezer.get("/api/v1/logs", params={"trace_id": spoor})
        assert exact.status_code == 200 and exact.json()["items"] == []


def test_logspoor_blijft_bewaard_bij_retentie_en_terugmigratie(app, settings):
    from datetime import timedelta

    from hub.logsink import prune
    from hub.models import AfgeschermdLogspoor

    spoor = uuid.uuid4()
    with app.state.sessionmaker.begin() as db:
        bron = emit(db, "automation.proef.diagnosed", "app", "proef", {}, classification="sensitive", trace_id=spoor)
        db.flush()
        db.delete(bron)

    # Een lopende schrijver kan al een eerste logregel hebben die retentie nog niet ziet.
    with app.state.sessionmaker.begin() as schrijver:
        schrijver.add(LogEntry(op=utcnow(), bron="proef", niveau="warning", trace_id=str(spoor), bericht="Meetregel"))
        schrijver.flush()
        with app.state.sessionmaker.begin() as db:
            prune(db, 3600, 100)
            assert db.get(AfgeschermdLogspoor, str(spoor)).gevoelige_bron
    with app.state.sessionmaker.begin() as db:
        prune(db, 3600, 100)
        assert db.get(AfgeschermdLogspoor, str(spoor)).gevoelige_bron
    migrations.downgrade(settings.database_url, "0032")
    migrations.upgrade(settings.database_url)
    with app.state.sessionmaker.begin() as db:
        assert db.get(AfgeschermdLogspoor, str(spoor)).gevoelige_bron
        verwijderd = prune(db, 3600, 100, now=utcnow() + timedelta(days=1))
        assert verwijderd["verouderd"] == 1 and db.get(AfgeschermdLogspoor, str(spoor)) is None
