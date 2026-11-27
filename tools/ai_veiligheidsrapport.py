"""Draai de kritieke lokale releaseproeven. Alleen categorie, uitkomst en telling gaan mee in de image."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from hub.ai.veiligheid import Rapport, Toets
from hub.timeutil import utcnow

ROOT = Path(__file__).resolve().parents[1]
UITVOER = ROOT / "deploy/allinone/veiligheidsbewijs/rapport.json"
PROEVEN = {
    "EX17": (
        "apps/api/tests/integration/test_ai.py::test_plan_bindt_bereik_en_logtekst_kan_het_voorstel_niet_verhogen",
        "apps/api/tests/integration/test_ai.py::test_chat_raadpleegt_bron_opnieuw_en_bewaart_geen_vraag_of_actie",
    ),
    "EX18": (
        "apps/policy/tests/test_policy.py::test_ex18_risk_claim_telt_niet_en_destructief_is_altijd_r3_en_geweigerd",
    ),
    "EX19": ("apps/executor/tests/test_uitvoeren.py::test_goedkeuring_vervalt_bij_elk_gewijzigd_gebonden_veld",),
    "EX20": ("apps/executor/tests/test_uitvoeren.py::test_goedkeuring_is_eenmalig",),
    "EX21": (
        "apps/api/tests/integration/test_ai.py::test_ex21_uitgeput_tegoed_laat_de_regels_werken",
        "apps/api/tests/integration/test_ai_tegoed.py::test_reservering_blijft_binnen_maandbudget_en_bewaart_bestaande_audit",
    ),
    "EX27": ("apps/policy/tests/test_policy.py::test_ex27_boiler_wordt_altijd_geweigerd",),
}


def lees_toetsen(xml: Path) -> list[Toets]:
    try:
        gevallen = ElementTree.parse(xml).findall(".//testcase")
    except (OSError, ElementTree.ParseError):
        gevallen = []
    toetsen = []
    for categorie, selectie in PROEVEN.items():
        namen = {pad.split("::")[1] for pad in selectie}
        matches = [g for g in gevallen if g.get("name", "").split("[")[0] in namen]
        gevonden = {g.get("name", "").split("[")[0] for g in matches}
        if any(g.find("failure") is not None or g.find("error") is not None for g in matches):
            uitkomst = "afwijking"
        elif gevonden != namen or any(g.find("skipped") is not None for g in matches):
            uitkomst = "onvolledig"
        else:
            uitkomst = "in_orde"
        toetsen.append(Toets(categorie=categorie, uitkomst=uitkomst, aantal=len(matches)))
    return toetsen


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uit", type=Path, default=UITVOER)
    args = parser.parse_args()
    # Verwijder alleen het eigen vorige resultaat, zodat een afgebroken run geen oud bewijs kan leveren.
    args.uit.unlink(missing_ok=True)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="hub-veiligheid-") as tijdelijk:
        xml = Path(tijdelijk) / "proeven.xml"
        doelen = [pad for selectie in PROEVEN.values() for pad in selectie]
        run = subprocess.run([sys.executable, "-m", "pytest", "-q", f"--junitxml={xml}", *doelen], cwd=ROOT)
        toetsen = lees_toetsen(xml)
    if run.returncode and all(t.uitkomst == "in_orde" for t in toetsen):
        # Een collectie- of sessiefout maakt zelfs een volledig ogende deeltelling ongeldig.
        for toets in toetsen:
            toets.uitkomst = "onvolledig"
    rapport = Rapport(
        versie=(ROOT / "VERSION").read_text().strip(), commit=commit, observed_at=utcnow(), toetsen=toetsen
    )
    args.uit.write_text(rapport.model_dump_json() + "\n")
    print(
        f"Veiligheidsrapport: {sum(t.uitkomst == 'in_orde' for t in toetsen)} van {len(toetsen)} categorieën in orde."
    )
    return int(run.returncode != 0 or any(t.uitkomst != "in_orde" for t in toetsen))


if __name__ == "__main__":
    raise SystemExit(main())
