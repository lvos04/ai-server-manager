"""De gevalideerde eigenaarproeven horen bij de gewone Forgejo-pushcontrole."""

import re
from pathlib import Path

import yaml


def test_pushcontrole_voert_de_drie_eigenaarproeven_op_een_eigen_database_uit():
    bestand = Path(__file__).resolve().parents[4] / ".forgejo/workflows/ci.yml"
    jobs = yaml.safe_load(bestand.read_text())["jobs"]
    job = jobs["mso"]
    assert "if" not in job
    assert "mso" in jobs["images"]["needs"]
    assert job["services"]["postgres"] == jobs["python"]["services"]["postgres"]
    stappen = job["steps"]
    bron = next(
        stap["with"]
        for stap in stappen
        if stap.get("with", {}).get("repository", "").endswith("/media-source-optimizer")
    )
    assert re.fullmatch(r"[0-9a-f]{40}", bron["ref"]) and bron["persist-credentials"] is False
    proef = next(stap for stap in stappen if "tests/interop/test_mso_eigenaar.py" in stap.get("run", ""))
    assert proef["env"]["PYTHONPATH"] == bron["path"] + "/apps/core"
    assert proef["env"]["HUB_TEST_REQUIRE_PG"] == "1"
    assert "pytest -v " in proef["run"]
