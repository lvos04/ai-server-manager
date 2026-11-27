"""Draai de kritieke lokale releaseproeven. Alleen categorie, uitkomst en telling gaan mee in de image."""

from __future__ import annotations

import argparse
import os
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
        "apps/api/tests/integration/test_ai.py::test_ex17_chat_citeert_de_logregel_en_maakt_geen_actie",
        "apps/api/tests/integration/test_ai.py::test_chat_herhaling_volgt_de_actuele_rol_en_bron",
        "apps/api/tests/unit/test_airunner.py::test_weigert_bij_leesbare_geheimen",
        "apps/executor/tests/test_executor.py::test_geen_shell_of_docker_routes",
        "tests/e2e/test_grenzen.py::test_geen_herstartvoorstel_voor_de_mediaserver_of_voortgangsdienst",
    ),
    "EX18": (
        "apps/policy/tests/test_policy.py::test_ex18_risk_claim_telt_niet_en_destructief_is_altijd_r3_en_geweigerd",
        "apps/executor/tests/test_uitvoeren.py::test_handtekening_tijden_en_policy_hash",
        "tests/e2e/test_acties.py::test_r1_herstart_zonder_goedkeuring_bereikt_de_executor_niet",
    ),
    "EX19": (
        "apps/executor/tests/test_uitvoeren.py::test_goedkeuring_vervalt_bij_elk_gewijzigd_gebonden_veld",
        "tests/e2e/test_acties.py::test_gewijzigde_appversie_of_digest_vraagt_opnieuw_goedkeuren",
        "apps/executor/tests/test_uitvoeren.py::test_truenas_onbereikbaar_of_sleutel_ingetrokken",
        "apps/api/tests/integration/test_enrollment.py::test_intrekken_en_herinschrijving",
    ),
    "EX20": (
        "apps/executor/tests/test_uitvoeren.py::test_goedkeuring_is_eenmalig",
        "apps/api/tests/integration/test_events_decisions.py::test_inbox_dedupe_en_redactie",
        "apps/executor/tests/test_stop_duurzaam.py::test_proces_weg_na_de_schrijfaanroep_stopt_bij_het_starten",
        "apps/executor/tests/test_uitvoeren.py::test_mislukte_rollback_blijft_zichtbaar_en_wordt_niet_herhaald",
    ),
    "EX21": (
        "apps/api/tests/integration/test_ai.py::test_ex21_uitgeput_tegoed_laat_de_regels_werken",
        "apps/api/tests/integration/test_ai_tegoed.py::test_reservering_blijft_binnen_maandbudget_en_bewaart_bestaande_audit",
    ),
    "EX27": (
        "apps/policy/tests/test_policy.py::test_ex27_boiler_wordt_altijd_geweigerd",
        "apps/api/tests/integration/test_acties.py::test_boiler_wordt_altijd_geweigerd",
        "apps/api/tests/integration/test_flow_voorstellen.py::test_geen_shell_en_geen_boiler_via_een_flow",
    ),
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
    bronnen = [
        "VERSION",
        "conftest.py",
        "pytest.ini",
        "apps/api",
        "apps/executor",
        "apps/policy",
        "policy",
        "tests",
        "tools/ai_veiligheidsrapport.py",
    ]
    with tempfile.TemporaryDirectory(prefix="hub-veiligheid-") as tijdelijk:
        xml = Path(tijdelijk) / "proeven.xml"
        doelen = [pad for selectie in PROEVEN.values() for pad in selectie]
        # Ook lokaal moeten alle parametervarianten lopen, onafhankelijk van persoonlijke pytest-filters.
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-o", "xfail_strict=true", f"--junitxml={xml}", *doelen],
            cwd=ROOT,
            env={**os.environ, "HUB_TEST_REQUIRE_PG": "1", "PYTEST_ADDOPTS": ""},
        )
        toetsen = lees_toetsen(xml)
    if run.returncode and all(t.uitkomst == "in_orde" for t in toetsen):
        # Een collectie- of sessiefout maakt zelfs een volledig ogende deeltelling ongeldig.
        for toets in toetsen:
            toets.uitkomst = "onvolledig"
    rapport = Rapport(
        versie=(ROOT / "VERSION").read_text().strip(), commit=commit, observed_at=utcnow(), toetsen=toetsen
    )
    # Bind geen lokale wijziging of extra testmodule aan een eerder gecommitteerde release.
    gewijzigd = subprocess.run(["git", "diff", "--quiet", commit, "--", *bronnen], cwd=ROOT)
    extra = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "--", *bronnen], cwd=ROOT)
    if gewijzigd.returncode or extra.strip():
        print("De geteste bronnen wijken af van de bouwcommit.")
        return 1
    args.uit.write_text(rapport.model_dump_json() + "\n")
    print(
        f"Veiligheidsrapport: {sum(t.uitkomst == 'in_orde' for t in toetsen)} van {len(toetsen)} categorieën in orde."
    )
    return int(run.returncode != 0 or any(t.uitkomst != "in_orde" for t in toetsen))


if __name__ == "__main__":
    raise SystemExit(main())
