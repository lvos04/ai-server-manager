import uuid

import pytest
from pydantic import ValidationError

from hub.ai.flowconcept import FlowConcept, meet, voorstel


@pytest.mark.parametrize("gebeurtenis", ["alert.instance.fired", "app.health.changed", "backup.run.failed"])
def test_proef_en_filter_gebruiken_hetzelfde_eventtype(gebeurtenis: str) -> None:
    concept = FlowConcept.model_validate({"wanneer": gebeurtenis, "dan": "toon_eventtype"})
    _, proef, keuze, toon = voorstel(concept, uuid.uuid4())["concept"]
    assert proef["props"][0]["v"] == keuze["rules"][0]["v"] == gebeurtenis
    assert proef["once"] is False and toon["targetType"] == "msg"


def test_concept_weigert_een_meegestuurde_bestemming() -> None:
    with pytest.raises(ValidationError):
        FlowConcept.model_validate({"wanneer": "backup.run.failed", "dan": "toon_eventtype", "bestemming": "extern"})


def test_proef_meet_het_filter_en_weigert_een_onbekende_topologie() -> None:
    concept = FlowConcept(wanneer="app.health.changed", dan="toon_eventtype")
    nodes = voorstel(concept, uuid.uuid4())["concept"]
    assert meet(concept, nodes) == (1, 0)
    nodes[2]["rules"][0]["v"] = "zandbak.controle"
    assert meet(concept, nodes) == (0, 1)
    nodes[2]["wires"] = []
    assert meet(concept, nodes) == (None, None)
