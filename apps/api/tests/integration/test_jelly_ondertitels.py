"""S-P5-62: kaart Nederlandse ondertitels en de ondertitelevents van Jelly Leon (nagebootste plugin, geen echte NAS)."""

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from apps.api.tests.integration import test_jelly_leon as jl
from conftest import login_as, make_user
from fakes.fake_http import Reply
from sqlalchemy import select

from hub.models import AdapterLink, InboxEvent, Incident
from hub.monitoring import periodic
from hub.timeutil import iso, utcnow

# Dezelfde nagebootste plugin als in test_jelly_leon; de fixture wordt hier opnieuw geregistreerd.
Sim, _event, sim = jl.Sim, jl._event, jl.sim
SOORTEN = {"subtitle_coverage", "subtitle_translation"}


def _opaak() -> str:
    return "o_" + uuid4().hex


def _dekking(total: int, met: int, onbekend: int) -> dict[str, Any]:
    # Vorm van SubtitlesModule.VertaalItems (plugin @ S-P5-107): alleen aantallen en ondoorzichtige ID's.
    return {
        "id": _opaak(),
        "library_id": _opaak(),
        "total": total,
        "with_nl": met,
        "without_nl": total - met - onbekend,
        "unknown": onbekend,
        "measured_at": iso(utcnow()),
    }


def _vertaling(status: str) -> dict[str, Any]:
    tid = _opaak()
    return {
        "id": tid,
        "translation_id": tid,
        "kind": "machine",
        "origin": "machine_translation",
        "status": status,
        "score": 0.71,
        "revision": 1,
        "updated_at": iso(utcnow()),
    }


def _ondertitel(soort: str, payload: dict[str, Any], entity: dict[str, str] | None = None) -> dict[str, Any]:
    ev = _event(soort, entity or {"type": "subtitle_translation", "id": _opaak()})
    ev["payload"] = payload
    return ev


def _motor(state: str, engine: str = "mt_app") -> dict[str, Any]:
    return _ondertitel(
        "media.subtitle_engine.changed", {"state": state, "engine": engine}, {"type": "subtitle_engine", "id": "media"}
    )


def _taak(app: Any, settings: Any, naam: str) -> dict[str, Any]:
    task = next(task for task in periodic.TASKS if task.naam == naam)
    with app.state.sessionmaker.begin() as db:
        return task.run(db, periodic.Context(settings, app.state.vault(), app.state.keyring(), utcnow()))


def test_kaart_telt_dekking_en_beoordeling_over_alle_paginas_en_motor_uit_de_inbox(
    admin: Any, app: Any, settings: Any, sim: Sim
) -> None:
    sim.soorten = SOORTEN
    sim.rijen = {
        "subtitle_coverage": [_dekking(100, 60, 10), _dekking(50, 20, 5)],
        # 250 vertalingen: twee pagina's van de connector; 3 wachten op beoordeling.
        "subtitle_translation": [_vertaling("gepubliceerd") for _ in range(247)]
        + [_vertaling("te_beoordelen") for _ in range(3)],
    }
    pad = sim.koppel(admin) + "/jelly-leon/ondertitels"
    antwoord = admin.get(pad).json()
    assert antwoord["dekking"] | {"measured_at": None} == {
        "total": 150,
        "with_nl": 80,
        "without_nl": 55,
        "unknown": 15,
        "measured_at": None,
        "bibliotheken": 2,
    }
    assert antwoord["dekking"]["measured_at"] is not None
    assert antwoord["beoordeling"] == {"wacht": 3, "vertalingen": 250}
    assert antwoord["meting"]["status"] == "healthy"
    # Zonder melding van de motor is de stand onbekend (nooit "aan" en nooit groen).
    assert antwoord["motor"] == {"stand": "onbekend", "motor": None, "gemeld_op": None, "reden": "geen_melding"}
    # Vertaalmotor uit: de kaart zegt "uit", er komt geen incident (geen storing).
    sim.events, sim.na = [_motor("uit", "none")], "1"
    assert _taak(app, settings, "jelly_leon_events") == {"nieuw": 1, "mislukt": 0}
    _taak(app, settings, "incidenten_bijwerken")
    motor = admin.get(pad).json()["motor"]
    assert motor["stand"] == "uit" and motor["motor"] == "none" and motor["reden"] is None
    with app.state.sessionmaker() as db:
        assert db.scalars(select(Incident).where(Incident.bron == "jelly-leon")).all() == []
    sim.events, sim.na = [_motor("beschikbaar")], "2"
    assert _taak(app, settings, "jelly_leon_events") == {"nieuw": 1, "mislukt": 0}
    assert admin.get(pad).json()["motor"]["stand"] == "beschikbaar"
    # Geen item-ID, geen ondertiteltekst en geen bibliotheek-ID in het antwoord: alleen aantallen.
    tekst = admin.get(pad).text
    assert "translation_id" not in tekst and "library_id" not in tekst and "o_" not in tekst


def test_te_veel_paginas_onvolledige_rij_en_lege_inventaris(admin: Any, sim: Sim) -> None:
    sim.soorten = SOORTEN
    sim.rijen = {"subtitle_coverage": [], "subtitle_translation": []}
    pad = sim.koppel(admin) + "/jelly-leon/ondertitels"
    leeg = admin.get(pad).json()
    assert leeg["dekking"] is None and leeg["beoordeling"] == {"wacht": 0, "vertalingen": 0}
    sim.rijen["subtitle_coverage"] = [{k: v for k, v in _dekking(10, 5, 0).items() if k != "unknown"}]
    response = admin.get(pad)
    assert response.status_code == 502 and response.json()["details"]["reason"] == "bron_antwoord_ongeldig"
    sim.rijen["subtitle_coverage"] = [_dekking(10, 5, 0)]
    sim.rijen["subtitle_translation"] = [_vertaling("gepubliceerd")] * 5001
    response = admin.get(pad)
    assert response.status_code == 502 and response.json()["details"]["reason"] == "te_veel_items"
    # Elke status van Vertaling.Statussen in de plugin wordt geteld; alleen te_beoordelen wacht.
    statussen = ["concept", "te_beoordelen", "gepubliceerd", "afgekeurd", "verborgen"]
    statussen += ["vervangen_door_menselijk", "opnieuw_controleren", "wees"]
    sim.rijen["subtitle_translation"] = [_vertaling(s) for s in statussen]
    assert admin.get(pad).json()["beoordeling"] == {"wacht": 1, "vertalingen": 8}
    # Een meettijd in de toekomst (pluginklok loopt voor) is onbekend zonder meettijd; nooit een serverfout.
    toekomst = iso(utcnow() + timedelta(minutes=3))
    for meettijd in (
        {"subtitle_coverage": toekomst},
        {"subtitle_coverage": toekomst, "subtitle_translation": toekomst},
    ):
        sim.meettijd = meettijd
        response = admin.get(pad)
        assert response.status_code == 200, response.text
        meting = response.json()["meting"]
        assert (meting["status"], meting["observed_at"], meting["reason_code"]) == (
            "unknown",
            None,
            "meettijd_onbekend",
        )
    sim.meettijd = {}
    # Een vrije tekst als status (bijvoorbeeld een titel) is geen vast woord: het antwoord wordt geweigerd.
    sim.rijen["subtitle_translation"] = [{**_vertaling("gepubliceerd"), "status": "Een Film"}]
    assert admin.get(pad).status_code == 502


def test_niet_gepind_module_uit_kind_en_kijker(admin: Any, app: Any, sim: Sim) -> None:
    sim.soorten = SOORTEN
    sim.rijen = {"subtitle_coverage": [_dekking(4, 4, 0)], "subtitle_translation": []}
    pad = sim.koppel(admin) + "/jelly-leon/ondertitels"
    make_user(admin, "proefkijker", "viewer")
    make_user(admin, "proefkind", "kind")
    with login_as(app, "proefkijker") as kijker, login_as(app, "proefkind") as kind:
        assert kijker.get(pad).status_code == 200
        voor = len(sim.plugin.verzoeken)
        response = kind.get(pad)
        assert response.status_code == 403 and "with_nl" not in response.text
        assert len(sim.plugin.verzoeken) == voor  # de kindrol leest niets bij de plugin
    sim.soorten = {"quality_summary"}  # ondertitelmodule uit: de plugin biedt de itemtypen niet aan
    assert admin.get(pad).status_code == 501
    sim.soorten = SOORTEN
    sim.resultaat = Reply(401, {"code": "unauthorized", "details": {"reason": "not_linked"}})
    assert admin.get(pad).json()["code"] == "not_linked"


def test_ondertitelevents_witte_lijst_geweigerd_geschoond_en_ontdubbeld(
    admin: Any, app: Any, settings: Any, sim: Sim
) -> None:
    sim.koppel(admin)
    vertaling = _opaak()
    # De zes events die de plugin bouwt (S-P5-107), plus de drie geplande uit B03 §10.10.
    goed = [
        _ondertitel(
            "media.subtitle.translated",
            {"translation_id": vertaling, "pair": "en-nl", "score": 0.82, "status": "te_beoordelen", "revision": 1},
        ),
        _ondertitel(
            "media.subtitle.review_requested", {"translation_id": vertaling, "score": None, "reason_code": "score_band"}
        ),
        _ondertitel(
            "media.subtitle.rejected", {"translation_id": vertaling, "blockers": ["onvertaald", "vrije tekst"]}
        ),
        _ondertitel("media.subtitle.corrected", {"translation_id": vertaling, "revision": 2, "cues_changed": 4}),
        _ondertitel(
            "media.subtitle.depublished",
            {"scope": "item", "count": 1, "failed": 0},
            {"type": "subtitle_publication", "id": "media"},
        ),
        _motor("onbereikbaar"),
        _ondertitel("media.subtitle.synced", {"translation_id": vertaling, "offset_ms": -120, "framerate_factor": 1.0}),
        _ondertitel("media.subtitle.superseded", {"translation_id": vertaling}),
        _ondertitel(
            "media.subtitle_store.frozen",
            {"reason_code": "orphan_surge", "orphan_count": 40},
            {"type": "subtitle_store", "id": "jelly-leon"},
        ),
    ]
    sim.events, sim.na = goed, "9"
    assert _taak(app, settings, "jelly_leon_events") == {"nieuw": 9, "mislukt": 0}
    with app.state.sessionmaker() as db:
        payloads = {e.event_type: e.payload for e in db.scalars(select(InboxEvent))}
    assert payloads["media.subtitle.rejected"] == {"translation_id": vertaling, "blockers": ["onvertaald"]}
    assert payloads["media.subtitle_engine.changed"] == {"state": "onbereikbaar", "engine": "mt_app"}
    assert payloads["media.subtitle.depublished"] == {"scope": "item", "count": 1, "failed": 0}
    assert payloads["media.subtitle.synced"]["offset_ms"] == -120
    # Vertaling.Score is nullable in de plugin: een lege score valt weg, het event blijft.
    assert payloads["media.subtitle.review_requested"] == {"translation_id": vertaling, "reason_code": "score_band"}

    def geweigerd(event: dict[str, Any], na: str) -> None:
        sim.events, sim.na = [event], na
        assert _taak(app, settings, "jelly_leon_events") == {"nieuw": 0, "mislukt": 1}
        with app.state.sessionmaker() as db:
            assert db.get(AdapterLink, UUID(sim.link)).jelly_event_cursor == "9"  # cursor blijft staan
            assert len(db.scalars(select(InboxEvent)).all()) == 9

    # GEWEIGERD (ADR-0017): titel of gebruikersnaam als veld, onbekend ondertiteltype, veld buiten de witte lijst,
    # een item-ID en ondertiteltekst. De hele pagina valt weg en de cursor blijft staan; niets komt in de inbox.
    geweigerd(_ondertitel("media.subtitle.translated", {"translation_id": vertaling, "title": "verboden-proef"}), "10")
    geweigerd(_ondertitel("media.subtitle.corrected", {"translation_id": vertaling, "username": "proefpersoon"}), "10")
    geweigerd(_ondertitel("media.subtitle.lekt", {"translation_id": vertaling}), "10")
    geweigerd(_ondertitel("media.subtitle_engine.changed", {"state": "uit", "cue_text": "Hallo"}), "10")
    geweigerd(_ondertitel("media.subtitle.translated", {"translation_id": vertaling, "item_id": _opaak()}), "10")
    geweigerd(_ondertitel("media.subtitle.superseded", {"translation_id": "Een Film (2024)"}), "10")
    with app.state.sessionmaker() as db:
        opgeslagen = " ".join(str(e.payload) for e in db.scalars(select(InboxEvent)))
    assert "verboden-proef" not in opgeslagen and "proefpersoon" not in opgeslagen and "Hallo" not in opgeslagen

    # GESCHOOND: een titel als waarde van een vast-woordveld valt weg; de rest van het event blijft.
    geschoond = _ondertitel(
        "media.subtitle.translated",
        {"translation_id": vertaling, "status": "Een Film", "pair": "Een Film", "score": 0.5, "revision": 3},
    )
    sim.events, sim.na = [geschoond, geschoond], "11"  # ontdubbeld: twee keer hetzelfde event is één rij
    assert _taak(app, settings, "jelly_leon_events") == {"nieuw": 1, "mislukt": 0}
    with app.state.sessionmaker() as db:
        rij = db.scalars(select(InboxEvent).where(InboxEvent.event_id == UUID(geschoond["event_id"]))).one()
        assert rij.payload == {"translation_id": vertaling, "score": 0.5, "revision": 3}
    sim.events, sim.na = [geschoond], "12"
    assert _taak(app, settings, "jelly_leon_events") == {"nieuw": 0, "mislukt": 0}

    # Alleen de opslag bevroren is een incident; een afgewezen vertaling of een onbereikbare motor niet (ADR-0051).
    _taak(app, settings, "incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        titels = db.scalars(select(Incident.titel).where(Incident.bron == "jelly-leon")).all()
    assert titels == ["Ondertitelopslag bevroren"]
