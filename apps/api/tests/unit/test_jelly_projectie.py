"""Positieve veldkeuze en vaste fouten voor ongeldige connectorinvoer."""

from uuid import uuid4

import pytest

from hub.adapters import jelly_projectie as projectie
from hub.outbound import OutboundError


@pytest.mark.parametrize(
    "soort,veld",
    [
        ("watch_together_stats", "participants"),
        ("recommender_status", "users_warm"),
        ("recommender_evaluation", "samples"),
        ("subtitle_coverage", "total"),
        ("subtitle_translation", "revision"),
        ("quality_summary", "scans"),
        ("device", "sessies"),
        ("playback_stats", "direct_play"),
        ("gpu_lane", "slots"),
        ("segment_coverage", "episodes"),
        ("segment_review", "review_open"),
        ("backups", "migratiekopieen"),
    ],
)
def test_alleen_toegelaten_tellingen(soort: str, veld: str) -> None:
    assert projectie.projecteer({veld: 0, "extra": 6}, soort) == {veld: 0}
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({veld: "gevoelige vrije tekst"}, soort)
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({veld: True}, soort)


def test_bevinding_en_opaak_id() -> None:
    finding = str(uuid4())
    row = {"finding_id": finding, "onderdrukt": True, "extra": "weglaten"}
    assert projectie.projecteer(row, "quality_finding") == {"finding_id": finding, "onderdrukt": True}
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({"finding_id": "proefnaam"}, "quality_finding")


@pytest.mark.parametrize(
    "veld",
    ["originalTitle", "library_path", "bestandspad", "e-mail", "Gebruikersnaam", "fileName", "ipAddress", "item_id"],
)
def test_privacycontrole_kijkt_ook_in_onbekende_geneste_velden(veld: str) -> None:
    with pytest.raises(OutboundError, match="bron_privacyveld"):
        projectie.controleer_inhoud({"extra": [{"dieper": {veld: "test"}}]})


def test_een_tijdstempel_heeft_een_tijdzone_en_een_cursor_is_begrensd() -> None:
    with pytest.raises(OutboundError):
        projectie.tijd("2026-01-02")
    for waarde in ("-1", "01", "1" * 19, str(2**63), "volgende/pagina", 3):
        with pytest.raises(OutboundError):
            projectie.cursor(waarde)
    assert projectie.cursor("1" * 18) == "1" * 18


def test_geneste_verdeling_heeft_een_eigen_veldkeuze() -> None:
    data = {"open": {"hoog": 2, "extra": 3}, "coverage": {"level1_pct": 50.5, "vrij": 10}}
    assert projectie.projecteer(data, "quality_summary") == {"open": {"hoog": 2}, "coverage": {"level1_pct": 50.5}}
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({"open": {"hoog": "vrije tekst"}}, "quality_summary")
