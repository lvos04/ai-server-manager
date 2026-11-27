"""De integratie-ingang maakt de repopakketten ook zonder ingesteld Python-zoekpad importeerbaar."""

import os
import subprocess
import sys
from pathlib import Path


def test_make_test_integration_vindt_pakketten_in_de_werkmap(tmp_path):
    makefile = Path(__file__).resolve().parents[4] / "Makefile"
    tests = tmp_path / "apps/api/tests/integration"
    tests.mkdir(parents=True)
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy/proefmodule.py").write_text("waarde = 7\n")
    (tests / "test_import.py").write_text(
        "def test_import():\n    from deploy.proefmodule import waarde\n    assert waarde == 7\n"
    )
    omgeving = os.environ.copy()
    omgeving.pop("PYTHONPATH", None)
    omgeving["PYTEST_ADDOPTS"] = "-q --import-mode=importlib -p no:cacheprovider"
    omgeving["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    uit = subprocess.run(
        ["make", "-f", str(makefile), f"BIN={Path(sys.executable).parent}", "test-integration"],
        cwd=tmp_path,
        env=omgeving,
        capture_output=True,
        text=True,
        check=False,
    )
    assert uit.returncode == 0, uit.stdout + uit.stderr
