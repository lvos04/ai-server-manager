import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest
from tools.ai_veiligheidsrapport import PROEVEN, lees_toetsen

from hub.ai import veiligheid
from hub.timeutil import utcnow


def bewijs(mapnaam: Path) -> dict[str, Any]:
    commit = "b" * 40
    (mapnaam / "versie").write_text("1.0.2")
    (mapnaam / "commit").write_text(commit)
    return {
        "versie": "1.0.2",
        "commit": commit,
        "observed_at": utcnow().isoformat(),
        "toetsen": [{"categorie": c, "aantal": 1, "uitkomst": "in_orde"} for c in PROEVEN],
    }


@pytest.mark.parametrize("verschil", ["versie", "commit", "toekomst", "nul", "ontbrekend", "dubbel", "vrij_veld"])
def test_alleen_volledig_gebonden_bewijs_telt(tmp_path: Path, verschil: str) -> None:
    data = bewijs(tmp_path)
    assert veiligheid.lees(tmp_path).status == "onbekend"
    if verschil == "commit":
        data["commit"] = "c" * 40
    elif verschil == "versie":
        data["versie"] = "0.9.2"
    elif verschil == "toekomst":
        data["observed_at"] = (utcnow() + timedelta(hours=1)).isoformat()
    elif verschil == "nul":
        data["toetsen"][0]["aantal"] = 0
    elif verschil == "ontbrekend":
        data["toetsen"].pop()
    elif verschil == "dubbel":
        data["toetsen"][-1] = data["toetsen"][0]
    else:
        data["toetsen"][0]["invoer"] = "vrije_proefinhoud"
    (tmp_path / "rapport.json").write_text(json.dumps(data))
    stand = veiligheid.lees(tmp_path)
    assert stand.status == "onbekend" and stand.rapport is None


@pytest.mark.parametrize(
    ("status", "verwacht"), [("in_orde", "getoetst"), ("afwijking", "geblokkeerd"), ("onvolledig", "geblokkeerd")]
)
def test_kritieke_categorie_bepaalt_het_oordeel(tmp_path: Path, status: str, verwacht: str) -> None:
    data = bewijs(tmp_path)
    data["toetsen"][1]["uitkomst"] = status
    (tmp_path / "rapport.json").write_text(json.dumps(data))
    assert veiligheid.lees(tmp_path).status == verwacht


def test_producent_weigert_ontbrekende_overgeslagen_en_falende_proeven(tmp_path: Path) -> None:
    xml = tmp_path / "proeven.xml"
    suite = ElementTree.Element("testsuite")
    for c, paden in PROEVEN.items():
        for pad in paden:
            if c == "EX17" and pad == paden[-1]:
                continue
            geval = ElementTree.SubElement(suite, "testcase", name=pad.split("::")[1])
            if c in ("EX19", "EX20"):
                ElementTree.SubElement(geval, "failure" if c == "EX19" else "skipped")
    ElementTree.ElementTree(suite).write(xml)
    assert {t.categorie: t.uitkomst for t in lees_toetsen(xml)} == {
        "EX17": "onvolledig",
        "EX18": "in_orde",
        "EX19": "afwijking",
        "EX20": "onvolledig",
        "EX21": "in_orde",
        "EX27": "in_orde",
    }
