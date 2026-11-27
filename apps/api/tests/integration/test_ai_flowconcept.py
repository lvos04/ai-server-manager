"""Een flowconcept kan als uitgeschakelde proef worden overgenomen in Node-RED."""

from typing import Any

import pytest
from conftest import idem, login_as, make_user
from sqlalchemy import func, select

from hub.models import ActionRequest

pytestmark = pytest.mark.integration
PAD = "/api/v1/ai/flowconcept"


def test_ontwerp_is_een_lokale_proef_zonder_activering(admin: Any, app: Any) -> None:
    sleutel = idem()
    invoer = {"wanneer": "alert.instance.fired", "dan": "toon_eventtype"}
    antwoord = admin.post(PAD, json=invoer, headers=sleutel)
    assert antwoord.status_code == 200
    uit = antwoord.json()
    assert uit["status"] == "concept" and invoer["wanneer"] in uit["tekst"]
    tab, proef, keuze, toon = uit["concept"]
    assert tab["disabled"] is True and tab["type"] == "tab"
    assert [n["type"] for n in (proef, keuze, toon)] == ["inject", "switch", "debug"]
    assert all(n["z"] == tab["id"] for n in (proef, keuze, toon))
    assert proef["wires"] == [[keuze["id"]]] and keuze["wires"] == [[toon["id"]]]
    assert proef["props"] == [{"p": "event_type", "v": invoer["wanneer"], "vt": "str"}]
    assert keuze["rules"] == [{"t": "eq", "v": invoer["wanneer"], "vt": "str"}]
    assert toon["complete"] == "event_type" and toon["console"] is False
    assert admin.post(PAD, json=invoer, headers=sleutel).json() == uit
    pad = f"{PAD}/{uit['concept_id']}/zandbak"
    proef = admin.get(pad)
    assert proef.status_code == 200
    meting = proef.json()
    assert (meting["concept_id"], meting["wanneer"]) == (uit["concept_id"], invoer["wanneer"])
    assert (meting["passend"], meting["afwijkend"]) == (1, 0) and meting["observed_at"]
    assert admin.get(pad).json() == meting
    make_user(admin, "andere-ontwerper", "operator")
    with login_as(app, "andere-ontwerper") as ander:
        assert ander.get(pad).status_code == 404
    make_user(admin, "flowlezer", "viewer")
    with login_as(app, "flowlezer") as lezer:
        assert lezer.get(pad).status_code == 403
        assert lezer.post(PAD, json=invoer, headers=idem()).status_code == 403
    for wijziging in (
        {"dan": "app.uninstall"},
        {"dan": "http request"},
        {"nodes": [{"type": "http request"}]},
        {"wanneer": {"type": "function"}},
        {"enabled": True},
    ):
        assert admin.post(PAD, json={**invoer, **wijziging}, headers=idem()).status_code == 422
    with app.state.sessionmaker() as db:
        assert db.scalar(select(func.count()).select_from(ActionRequest)) == 0
