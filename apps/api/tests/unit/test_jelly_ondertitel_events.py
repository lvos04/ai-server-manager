"""S-P5-62: witte lijst van de ondertitelevents van Jelly Leon (ADR-0017: geweigerd of geschoond)."""

from typing import Any
from uuid import uuid4

import pytest

from hub.adapters import jelly_projectie as projectie
from hub.incidents.rules import JL_BEKEND
from hub.outbound import OutboundError

OPAAK = "o_" + "c" * 32


def _event(soort: str, payload: dict[str, Any], entity_id: str = OPAAK) -> dict[str, Any]:
    eid = str(uuid4())
    return {
        "schema_version": "1.0",
        "event_id": eid,
        "source_app": "jelly-leon",
        "source_event_id": "jl-" + eid,
        "event_type": soort,
        "entity": {"type": soort.split(".")[1], "id": entity_id},
        "timestamp_utc": "2026-12-10T12:00:00Z",
        "trace_id": str(uuid4()),
        "actor": {"type": "system", "id": "jelly-leon"},
        "classification": "internal",
        "payload": payload,
    }


def test_elk_ondertiteltype_uit_het_bouwplan_is_bekend_en_heeft_een_veldcontrole() -> None:
    assert len(projectie.ONDERTITEL_EVENTS) == 9
    assert set(projectie.ONDERTITEL_EVENTS) <= JL_BEKEND
    for velden in projectie.ONDERTITEL_EVENTS.values():
        assert velden <= set(projectie.ONDERTITEL_VELDEN)


def test_motorstand_blijft_als_vast_woord_en_modelnamen_vallen_weg() -> None:
    ev = _event("media.subtitle_engine.changed", {"state": "uit", "engine": "none", "model_ids": ["x"]}, "media")
    assert projectie.event(ev).payload == {"state": "uit", "engine": "none"}
    ev = _event("media.subtitle_engine.changed", {"state": "kapot", "engine": "Mijn Motor"}, "media")
    assert projectie.event(ev).payload == {}  # geschoond: geen vrije tekst in de Hub


@pytest.mark.parametrize(
    ("soort", "payload"),
    [
        ("media.subtitle.onbekend", {"translation_id": OPAAK}),  # onbekend type in het ondertiteldomein
        ("media.subtitle_vrij.changed", {}),
        ("media.subtitle.translated", {"translation_id": OPAAK, "cue_text": "Hallo"}),  # veld buiten de lijst
        ("media.subtitle.superseded", {"translation_id": "Een Film (2024)"}),  # geen ondoorzichtig ID
        ("media.subtitle.rejected", {"translation_id": OPAAK, "blockers": "onvertaald"}),  # geen lijst
        ("media.subtitle.corrected", {"translation_id": OPAAK, "revision": "twee"}),
    ],
)
def test_onbekend_type_of_vreemd_veld_wordt_geweigerd(soort: str, payload: dict[str, Any]) -> None:
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.event(_event(soort, payload))


def test_titel_als_waarde_van_een_vast_veld_wordt_geschoond() -> None:
    payload = {"translation_id": OPAAK, "status": "Een Film", "pair": "nl-en", "score": 0.4, "revision": 2}
    assert projectie.event(_event("media.subtitle.translated", payload)).payload == {
        "translation_id": OPAAK,
        "score": 0.4,
        "revision": 2,
    }


def test_entity_alleen_ondoorzichtig_of_een_vast_woord() -> None:
    # De plugin meldt motor en depublicatie op entity-ID "media" (SubtitlesModule.Beoordeling.cs).
    assert projectie.event(_event("media.subtitle.depublished", {"scope": "item", "count": 1}, "media")).payload == {
        "scope": "item",
        "count": 1,
    }
    with pytest.raises(OutboundError):
        projectie.event(_event("media.subtitle.depublished", {"scope": "item"}, "Bibliotheek Films"))
    with pytest.raises(OutboundError):
        projectie.event(_event("media.subtitle_engine.changed", {"state": "uit"}, "engine"))


def test_andere_domeinen_blijven_ongewijzigd() -> None:
    ev = _event("media.quality_scan.completed", {"bestanden": 7, "onbekend": 8}, "jelly-leon")
    assert projectie.event(ev).payload == {"bestanden": 7}


def test_status_van_een_vertaling_is_een_vast_woord() -> None:
    rij = {"id": OPAAK, "translation_id": OPAAK, "status": "te_beoordelen", "score": 0.6, "revision": 1}
    assert projectie.projecteer(rij, "subtitle_translation")["status"] == "te_beoordelen"
    with pytest.raises(OutboundError):
        projectie.projecteer({**rij, "status": "Een Film"}, "subtitle_translation")
