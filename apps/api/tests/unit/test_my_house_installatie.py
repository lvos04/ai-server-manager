"""De twee installatieopdrachten gebruiken in de takenbron en de handleiding hetzelfde formulier."""

import json
from pathlib import Path

import pytest

PLATFORM = Path(__file__).resolve().parents[4] / "docs/platform-v2"


@pytest.mark.parametrize(("stap", "kenmerk"), [(2, "/appdata"), (3, "digest")])
def test_formulierinstructie_en_acceptatie_zijn_gelijk_in_beide_bronnen(stap: int, kenmerk: str) -> None:
    taken = json.loads((PLATFORM / "08_EXCEL/tasks.json").read_text())
    taak = next(t for t in taken if t["ID"] == f"I05-05-0{stap}")
    doc = (
        (PLATFORM / "03_INSTALLATIE/I05_MY_HOUSE.md").read_text().split(f"### Stap {stap}. ", 1)[1].split("### ", 1)[0]
    )
    assert "formulier" in taak["Uitvoering"].lower()
    assert kenmerk in taak["Acceptatie"].lower()
    assert "yaml" not in (taak["Uitvoering"] + taak["Acceptatie"]).lower()
    assert f"**Uitvoeren:** {taak['Uitvoering']}" in doc
    assert f"**Verifiëren:** {taak['Acceptatie']}" in doc
