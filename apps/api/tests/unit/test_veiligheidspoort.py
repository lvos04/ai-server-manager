"""Beide imagebouwers en beide publicatieroutes wachten op dezelfde kritieke proeven."""

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[4]
ZWAAR = (
    "github.event_name != 'push' || github.ref == 'refs/heads/main' || "
    "startsWith(github.ref, 'refs/heads/hotfix-') || startsWith(github.ref, 'refs/tags/')"
)
PROEF = 'make test-veiligheid BIN="$(dirname "$(command -v python)")"'


@pytest.mark.parametrize("platform", [".github", ".forgejo"])
def test_image_en_publicatie_wachten_op_de_verplichte_veiligheidssuite(platform: str) -> None:
    mapnaam = REPO / platform / "workflows"
    jobs = yaml.safe_load((mapnaam / "ci.yml").read_text())["jobs"]
    images = jobs["images"]
    # Forgejo bouwt de image alleen bij PR, main, hotfix-*, tags en met de hand; nooit een andere voorwaarde.
    assert "veiligheid" in images["needs"] and images.get("if") == (ZWAAR if platform == ".forgejo" else None)
    # Een voorwaarde op een job uit needs zou images op een PR stil overslaan (run toch success).
    for nodig in images["needs"]:
        assert jobs[nodig].get("if") in (None, ZWAAR), nodig
    assert any(
        step.get("env", {}).get("RAPPORT") == "${{ needs.veiligheid.outputs.veiligheidsrapport }}"
        for step in images["steps"]
    )
    poort = jobs["veiligheid"]
    assert "if" not in poort and "continue-on-error" not in poort
    (toets,) = [step for step in poort["steps"] if step.get("id") == "veiligheid"]
    assert toets["run"].splitlines()[0] == PROEF
    assert "continue-on-error" not in toets and "if" not in toets
    assert poort["outputs"]["veiligheidsrapport"] == "${{ steps.veiligheid.outputs.rapport }}"

    stappen = yaml.safe_load((mapnaam / "release.yml").read_text())["jobs"]["release"]["steps"]
    (proef,) = [s for s in stappen if s.get("run") == PROEF]
    publicaties = [
        s for s in stappen if "release-images.sh" in s.get("run", "") or "build-push-action@" in s.get("uses", "")
    ]
    assert publicaties and "continue-on-error" not in proef
    for publiceren in publicaties:
        assert stappen.index(proef) < stappen.index(publiceren)
        assert proef.get("if") == publiceren.get("if")
