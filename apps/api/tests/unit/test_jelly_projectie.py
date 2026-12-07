"""Positieve veldkeuze en vaste fouten voor ongeldige connectorinvoer."""

from datetime import UTC
from uuid import uuid4

import pytest

from hub.adapters import jelly_projectie as projectie
from hub.outbound import OutboundError


@pytest.mark.parametrize(
    "soort,veld",
    [
        ("watch_together_stats", "participants"),
        ("recommender_status", "libraries_without_order"),
        ("subtitle_coverage", "total"),
        ("subtitle_translation", "revision"),
        ("quality_summary", "scans"),
        ("device", "devices"),
        ("playback_stats", "direct_play"),
        ("gpu_lane", "capaciteit"),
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


def test_watch_together_item_van_de_plugin_komt_door_zonder_naam_of_adres() -> None:
    # Vorm van het echte pluginitem (S-G4-11): vaste naam als id, p95 mag ontbreken, vast woord voor de decorator.
    rij = {
        "id": "watch_together_stats", "type": "watch_together_stats", "observed_at": "2026-12-04T12:00:00Z",
        "active_groups": 1, "participants": 4, "followers": 1, "vpn_participants": 1, "external_participants": 1,
        "transcoding_participants": 1, "p95_drift_ms_24h": None, "laggard_events_24h": 0,
        "decorator_active": True, "decorator_status": "healthy",
    }  # fmt: skip
    uit = projectie.projecteer(rij, "watch_together_stats")
    assert uit == {k: v for k, v in rij.items() if k != "type"} | {"observed_at": uit["observed_at"]}
    for slecht in ({"id": "groep-1"}, {"decorator_status": "vrije tekst"}, {"participants": "Filmavond"}):
        with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
            projectie.projecteer({**rij, **slecht}, "watch_together_stats")
    with pytest.raises(OutboundError, match="bron_privacyveld"):
        projectie.controleer_inhoud({"items": [{**rij, "group_name": "Filmavond"}]})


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


def _jl_event(payload: dict) -> dict:
    eid = str(uuid4())
    return {
        "schema_version": "1.0",
        "event_id": eid,
        "source_app": "jelly-leon",
        "source_event_id": "jl-" + eid,
        "event_type": "media.watchgroup.degraded",
        "entity": {"type": "watch_group", "id": str(uuid4())},
        "timestamp_utc": "2026-12-04T12:00:00Z",
        "trace_id": str(uuid4()),
        "actor": {"type": "system", "id": "jelly-leon"},
        "classification": "internal",
        "payload": payload,
    }


def test_event_laat_ernst_en_reden_alleen_als_vast_woord_door() -> None:
    uit = projectie.event(_jl_event({"ernst": "kritiek", "severity": "critical", "reason": "drift", "x": 1})).payload
    assert uit == {"ernst": "kritiek", "severity": "critical", "reason": "drift"}
    uit = projectie.event(_jl_event({"ernst": "ramp", "severity": "boem", "reason": "vrije tekst"})).payload
    assert uit == {}


def test_ernst_gaat_door_de_projectie_heen_naar_het_incident() -> None:
    from datetime import datetime

    from hub.incidents.rules import EventIn, classify

    def sig(payload: dict):
        env = projectie.event(_jl_event(payload))
        return classify(
            EventIn(
                "inbox",
                "inbox:1",
                env.source_app,
                env.event_type,
                env.entity.type,
                env.entity.id,
                env.payload,
                "internal",
                datetime.now(UTC),
            )
        )

    assert sig({"ernst": "kritiek"}).ernst == "kritiek"
    assert sig({"ernst": "onbekende-waarde"}).ernst == "waarschuwing"


@pytest.mark.parametrize("waarde", [["kritiek"], {"a": 1}, 5, None, True])
def test_event_laat_een_niet_tekstwaarde_voor_ernst_en_reden_stil_weg(waarde: object) -> None:
    assert projectie.event(_jl_event({"ernst": waarde, "severity": waarde, "reason": waarde})).payload == {}


def test_event_severity_info_is_toegestaan() -> None:
    assert projectie.event(_jl_event({"severity": "info"})).payload == {"severity": "info"}


def test_segment_coverage_item_van_de_plugin_komt_door_met_vast_schattingssoort() -> None:
    # Vorm van het echte pluginitem (SegmentsModule.Connector): ondoorzichtig id, alleen aantallen en vaste woorden.
    rij = {
        "id": "o_" + "a" * 32, "observed_at": "2026-12-06T12:00:00Z", "library_id": "o_" + "a" * 32,
        "episodes": 80,
        "with_intro": 60, "with_outro": 40, "with_recap": 5, "review_open": 7, "backlog": 12,
        "backlog_estimate_days": 2.5,
        "backlog_estimate_kind": "schatting", "publication": "shadow", "last_run_utc": "2026-12-06T03:00:00Z",
    }  # fmt: skip
    uit = projectie.projecteer(rij, "segment_coverage")
    assert (uit["backlog_estimate_kind"], uit["backlog_estimate_days"]) == ("schatting", 2.5)
    assert "publication" not in uit
    leeg = projectie.projecteer({**rij, "backlog_estimate_days": None, "backlog": None}, "segment_coverage")
    assert leeg["backlog"] is None
    slechte = ({"backlog_estimate_kind": "gemeten"}, {"episodes": "80"}, {"backlog": -1}, {"id": "bibliotheek-1"})
    for slecht in slechte:
        with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
            projectie.projecteer({**rij, **slecht}, "segment_coverage")
    with pytest.raises(OutboundError, match="bron_privacyveld"):
        projectie.controleer_inhoud({"items": [{**rij, "episode_title": "Pilot"}]})


def test_bewijs_bevat_alleen_vensters_meetwaarden_en_detector() -> None:
    fid = "o_" + "c" * 32
    rij = {
        "id": fid, "finding_id": fid, "observed_at": "2026-12-06T12:00:00Z", "windows": [{"start_s": 1, "end_s": 2.5}],
        "measurements": {"offset_s": 1.5, "regels": ["tekst"], "Hoofd": 3},
        "detector": {"name": "quality.1", "version": "1", "thresholds": {"stil_db": -50}},
        "verification": {"reproduced": True, "runs": 2},
    }  # fmt: skip
    uit = projectie.evidence(projectie.controleer_bewijs(rij), fid)
    assert uit["measurements"] == {"offset_s": 1.5} and uit["detector"]["thresholds"] == {"stil_db": -50}
    for slecht in ({"id": "o_" + "d" * 32}, {"windows": ["x"]}):
        with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
            projectie.evidence({**rij, **slecht}, fid)
    for naam in ("log_excerpt", "file_name", "thumbnail", "title"):
        with pytest.raises(OutboundError, match="bron_privacyveld"):
            projectie.controleer_bewijs({**rij, naam: "x"})


def _bewijsrij(fid: str, **extra: object) -> dict:
    return {
        "id": fid, "finding_id": fid, "observed_at": "2026-12-06T12:00:00Z", "windows": [], "measurements": {},
        "detector": {"name": "quality.2", "version": "1"}, **extra,
    }  # fmt: skip


def test_bewijs_met_meer_dan_vijf_vensters_wordt_afgekapt() -> None:
    fid = "o_" + "e" * 32
    vensters = [{"start_s": i, "end_s": i + 1.5, "localized": True} for i in range(50)]
    uit = projectie.evidence(projectie.controleer_bewijs(_bewijsrij(fid, windows=vensters)), fid)
    assert uit["windows"] == [{"start_s": i, "end_s": i + 1.5} for i in range(5)]
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.evidence(_bewijsrij(fid, windows=[*vensters, {"start_s": 1, "end_s": 2}]), fid)


@pytest.mark.parametrize(
    "naam", ["the.matrix.1999.1080p.mkv", "breaking_bad.s01e01", "quality.9", "quality", "Quality.1"]
)
def test_detectornaam_buiten_de_allowlist_wordt_null(naam: str) -> None:
    fid = "o_" + "f" * 32
    rij = _bewijsrij(fid, detector={"name": naam, "version": "1"})
    assert projectie.evidence(projectie.controleer_bewijs(rij), fid)["detector"]["name"] is None


@pytest.mark.parametrize("naam", ["quality.0", "quality.1.5", "quality.inventory", "quality.sample"])
def test_detectornaam_uit_de_plugin_blijft(naam: str) -> None:
    fid = "o_" + "f" * 32
    uit = projectie.evidence(projectie.controleer_bewijs(_bewijsrij(fid, detector={"name": naam, "version": "1"})), fid)
    assert uit["detector"]["name"] == naam


@pytest.mark.parametrize("versie", ["the.matrix", "1.0", "12345", "v1"])
def test_detectorversie_buiten_de_allowlist_wordt_null(versie: str) -> None:
    fid = "o_" + "f" * 32
    rij = _bewijsrij(fid, detector={"name": "quality.1", "version": versie})
    assert projectie.evidence(projectie.controleer_bewijs(rij), fid)["detector"]["version"] is None


def test_type_en_categorie_alleen_uit_de_plugin() -> None:
    fid = "o_" + "a" * 32
    echt = projectie.projecteer({"id": fid, "type": "storage_read_error", "category": "opslag"}, "quality_finding")
    assert (echt["type"], echt["category"]) == ("storage_read_error", "opslag")
    rij = {"id": fid, "type": "the.matrix.1999.mkv", "category": "breaking_bad"}
    smokkel = projectie.projecteer(rij, "quality_finding")
    assert smokkel["type"] is None and smokkel["category"] is None


@pytest.mark.parametrize(
    "soort,veld,waarde",
    [
        ("device", "device_class", "Woonkamer-TV"),
        ("device", "role", "Leon"),
        ("playback_stats", "window", "7d"),
        ("gpu_lane", "stand", "gemeten"),
        ("gpu_lane", "topologie", "Intel A310 van Leon"),
    ],
)
def test_vaste_woorden_voor_apparaat_afspelen_en_gpubaan(soort: str, veld: str, waarde: str) -> None:
    # B03-069: een naam of vrije tekst in een vast-woordveld maakt het antwoord ongeldig.
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({veld: waarde}, soort)


def test_gpubaan_ongemeten_blijft_null() -> None:
    rij = {"id": "cpu", "topologie": "none", "live": None, "mediaguard": None, "capaciteit": None, "stand": "unknown"}
    assert projectie.projecteer(rij, "gpu_lane") == rij
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({**rij, "id": "Leons-GPU"}, "gpu_lane")


NU = "2026-12-07T10:00:00Z"
EVAL = "eval-20261206120000-0a1b2c3d"
# Vorm van het echte pluginitem (RecommendationsModule.Statusobject, voorHub = true; S-G4-12).
STATUS = {
    "id": "recommendations", "observed_at": NU, "status": "degraded", "reason_code": "provider_order_not_first",
    "model": {"version": "klassiek-1", "trained_at": NU, "items": 120, "users_warm": "lt_3", "users_cold": 5,
              "last_rebuild_ms": 900, "pss_delta_mib": None},
    "embeddings": {"mode": "off", "status": "off", "model_name": None, "model_digest": None, "dim": None,
                   "coverage": None},
    "provider_order": [{"library_id": "o_" + "a" * 32, "library_kind": "movies", "type": "movie", "first": False}],
    "libraries_without_order": 2,
    "last_evaluation": {"run_id": EVAL, "dataset": "local_holdout", "finished_at": NU, "ndcg10": 0.4123,
                        "recall10": 0.3, "baseline_best": {"name": "pop", "ndcg10": 0.35},
                        "users": "lt_3", "claim": "niet_aangetoond"},
}  # fmt: skip


def test_aanbevelingenstatus_van_de_echte_plugin_komt_door_zonder_bibliotheken() -> None:
    projectie.controleer_inhoud({"items": [STATUS]}, soort="recommender_status")  # codes, geen namen
    uit = projectie.projecteer(STATUS, "recommender_status")
    assert uit["id"] == "recommendations" and uit["libraries_without_order"] == 2
    assert uit["model"]["users_warm"] == "lt_3" and uit["model"]["items"] == 120
    assert uit["embeddings"] == {"mode": "off", "status": "off", "model_name": None}
    assert uit["last_evaluation"]["baseline_best_ndcg10"] == 0.35 and uit["last_evaluation"]["users"] == "lt_3"
    assert "provider_order" not in uit and "library_id" not in str(uit)


def test_aanbevelingen_zonder_evaluatie_blijft_null() -> None:
    uit = projectie.projecteer({**STATUS, "last_evaluation": None}, "recommender_status")
    assert uit["last_evaluation"] is None


@pytest.mark.parametrize(
    "wijziging",
    [
        {"id": "Films van Leon"},
        {"status": "gezond"},
        {"reason_code": "Films van Leon"},
        {"embeddings": {"mode": "Leon", "status": "off"}},
        {"embeddings": {"mode": "on", "status": "healthy", "model_name": "Films van Leon"}},
        {"embeddings": {"mode": "on", "status": "healthy", "model_name": "the.matrix.1999.1080p.mkv"}},
        {"embeddings": {"mode": "on", "status": "healthy", "model_name": "breaking_bad.s01e01"}},
        {"embeddings": {"mode": "on", "status": "healthy", "model_name": "leon"}},
        {"model": {"items": "veel"}},
        {"last_evaluation": {**STATUS["last_evaluation"], "claim": "gewoon top"}},
        {"last_evaluation": {**STATUS["last_evaluation"], "ndcg10": 7}},
        {"last_evaluation": {**STATUS["last_evaluation"], "run_id": "eval-Leon"}},
    ],
)
def test_aanbevelingen_weigert_vrije_tekst_in_vaste_velden(wijziging: dict) -> None:
    with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
        projectie.projecteer({**STATUS, **wijziging}, "recommender_status")


def test_aanbevelingen_negeert_titels_en_bibliotheeknamen_en_weigert_hun_sleutels() -> None:
    # Een onbekende sleutel valt weg; een sleutel die een naam of titel draagt maakt het antwoord ongeldig.
    status = {**STATUS, "bibliotheken": ["Films van Leon"], "gebruikers": {"leon": 3}}
    uit = projectie.projecteer(status, "recommender_status")
    assert "Films van Leon" not in str(uit) and "leon" not in str(uit)
    for sleutel in ("library_name", "title", "user_name", "naam", "path"):
        with pytest.raises(OutboundError, match="bron_privacyveld"):
            projectie.controleer_inhoud({"items": [{**STATUS, sleutel: "Films van Leon"}]})
    with pytest.raises(OutboundError, match="bron_privacyveld"):
        projectie.controleer_inhoud({"items": [{**STATUS, "model": {"title": "x"}}]})


def test_evaluatierun_van_de_echte_plugin() -> None:
    rij = {**STATUS["last_evaluation"], "id": EVAL, "observed_at": NU}
    uit = projectie.projecteer(rij, "recommender_evaluation")
    assert uit["id"] == EVAL and uit["baseline_best_ndcg10"] == 0.35 and uit["claim"] == "niet_aangetoond"
    for slecht in ({"id": "o_" + "a" * 32}, {"dataset": "d_ml"}, {"users": "Leon"}, {"claim": "top"}):
        with pytest.raises(OutboundError, match="bron_antwoord_ongeldig"):
            projectie.projecteer({**rij, **slecht}, "recommender_evaluation")
    with pytest.raises(OutboundError, match="bron_privacyveld"):
        projectie.controleer_inhoud({"items": [{**rij, "user_id": "x"}]})


def test_sleuteluitzondering_geldt_alleen_voor_recommender_typen() -> None:
    with pytest.raises(OutboundError, match="bron_privacyveld"):
        projectie.controleer_inhoud({"items": [STATUS]}, soort="quality_summary")
