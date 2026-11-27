"""Back-updekking en snapshotbeleid-voorstel (pure logica)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from hub.backup.coverage import CoverageInputs, compute, snapshot_policy_proposal
from hub.timeutil import iso

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


def ok(data: Any) -> dict[str, Any]:
    return {"status": "ok", "data": data, "observed_at": iso(NOW), "verouderd": False}


UNKNOWN = {"status": "unknown", "reason_code": "unreachable", "data": None}


def _inputs(**over: Any) -> CoverageInputs:
    base: dict[str, Any] = dict(
        apps=ok(
            [
                {
                    "naam": "mediaguard",
                    "herkend_als": "mediaguard",
                    "opslag": [{"bron": "/mnt/p/apps/mediaguard/config", "doel": "/data"}],
                    "opslag_gelezen": True,
                },
                {
                    "naam": "ai-server-manager",
                    "herkend_als": "ai-server-manager",
                    "opslag": [{"bron": "/mnt/p/apps/hub", "doel": "/appdata"}],
                    "opslag_gelezen": True,
                },
            ]
        ),
        datasets=ok(
            [
                {"naam": "p", "pool": "p", "mountpoint": "/mnt/p"},
                {"naam": "p/apps", "pool": "p", "mountpoint": "/mnt/p/apps"},
                {"naam": "p/apps/mediaguard", "pool": "p", "mountpoint": "/mnt/p/apps/mediaguard"},
                {"naam": "p/apps/hub", "pool": "p", "mountpoint": "/mnt/p/apps/hub"},
                {"naam": "p/photos", "pool": "p", "mountpoint": "/mnt/p/photos"},
            ]
        ),
        pools=ok([{"naam": "p", "gebruik_pct": 85.0}]),
        snapshot_tasks=ok(
            [{"id": 1, "dataset": "p/apps", "recursief": True, "uitgesloten": ["p/apps/hub"], "ingeschakeld": True}]
        ),
        latest_snapshots=ok(
            {"per_dataset": {"p/apps": {"naam": "p/apps@x", "aangemaakt_op": iso(NOW - timedelta(hours=3))}}}
        ),
        cloudsync=ok(
            [
                {
                    "id": 7,
                    "pad": "/mnt/p/photos",
                    "richting": "PUSH",
                    "ingeschakeld": True,
                    "provider": "ONEDRIVE",
                    "is_onedrive": True,
                    "laatste_job": {"staat": "SUCCESS", "beeindigd": iso(NOW - timedelta(hours=5))},
                }
            ]
        ),
        replication=ok([]),
        rpo_rto={
            "mediaguard": {"rpo_uren": 1.0, "rto_uren": 4.0},
            "ai-server-manager": {"rpo_uren": 24.0, "rto_uren": 2.0},
        },
        self_backup={"finished_at": NOW - timedelta(hours=2), "sha256": "ab" * 32, "id": "b1"},
        self_backup_max_age_seconds=26 * 3600,
        restore_tests=[],
        enrolled_apps=set(),
        extra_datasets=["p/photos"],
        now=NOW,
    )
    base.update(over)
    return CoverageInputs(**base)


def test_dekking_per_app_en_dataset() -> None:
    cov = compute(_inputs())
    apps = {a["app"]: a for a in cov["apps"]}
    mg = apps["mediaguard"]
    assert mg["datasets"] == ["p/apps/mediaguard"]
    assert mg["lokaal_snapshot"] == "gedekt"
    assert mg["db_export"]["reason_code"] == "capability_unavailable"
    assert mg["volledige_appbackup"] is False
    assert mg["rpo_rto"]["rpo_status"] == "overschreden"  # 3 uur oud > RPO 1 uur
    assert mg["rpo_rto"]["rto_status"] == "unknown"
    hub = apps["ai-server-manager"]
    assert hub["lokaal_snapshot"] == "niet_gedekt"  # uitgesloten in de taak
    assert hub["db_export"]["status"] == "geverifieerd"
    assert hub["volledige_appbackup"] is False  # geen snapshot of externe kopie van de dataset
    ds = {d["dataset"]: d for d in cov["datasets"]}
    assert ds["p/photos"]["extern"]["status"] == "gedekt" and ds["p/photos"]["extern"]["herstelgarantie"] is False
    assert ds["p/photos"]["extern"]["cloud_sync"][0]["leeftijd_uren"] == 5.0


def test_hersteltest_geeft_herstelgarantie_en_rto() -> None:
    tests = [
        {
            "app_id": "mediaguard",
            "dataset": None,
            "resultaat": "geslaagd",
            "uitgevoerd_op": iso(NOW),
            "duur_minuten": 30,
        },
        {"app_id": None, "dataset": "p/photos", "resultaat": "geslaagd", "uitgevoerd_op": iso(NOW), "duur_minuten": 10},
    ]
    cov = compute(_inputs(restore_tests=tests))
    apps = {a["app"]: a for a in cov["apps"]}
    assert apps["mediaguard"]["rpo_rto"]["rto_status"] == "binnen"
    ds = {d["dataset"]: d for d in cov["datasets"]}
    assert ds["p/photos"]["extern"]["herstelgarantie"] is True


def test_ingeschreven_connector_en_hub_volledig() -> None:
    inp = _inputs(
        enrolled_apps={"mediaguard"},
        snapshot_tasks=ok([{"id": 1, "dataset": "p/apps", "recursief": True, "uitgesloten": [], "ingeschakeld": True}]),
    )
    apps = {a["app"]: a for a in compute(inp)["apps"]}
    assert apps["mediaguard"]["db_export"]["reason_code"] == "connector_not_queried"
    assert apps["ai-server-manager"]["volledige_appbackup"] is True


def test_onbekende_bronnen_zijn_unknown() -> None:
    cov = compute(_inputs(snapshot_tasks=UNKNOWN, cloudsync=UNKNOWN, replication=UNKNOWN))
    apps = {a["app"]: a for a in cov["apps"]}
    assert apps["mediaguard"]["lokaal_snapshot"] == "unknown" and apps["mediaguard"]["extern"] == "unknown"
    assert cov["bronnen"]["cloudsync"]["reason_code"] == "unreachable"


def test_ongelezen_of_onbekende_opslag_is_nooit_gedeeltelijk_gedekt() -> None:
    # Positieve witte lijst (R-HARDE-EIS-1): een niet gelezen volumelijst of een koppeling buiten elk koppelpunt maakt
    # de dekking onbekend; een alleen-lezen koppeling en tmpfs tellen niet mee.
    mg = {"naam": "mediaguard", "herkend_als": "mediaguard", "opslag_gelezen": True}
    data = "/mnt/p/apps/mediaguard/config"
    gevallen = [
        ({**mg, "opslag": [{"bron": data}], "opslag_gelezen": False}, []),
        ({**mg, "opslag": [{"bron": data}, {"bron": "/var/lib/docker/x", "type": "volume"}]}, []),
        ({**mg, "opslag": [{"bron": data}, {"bron": "/etc/localtime", "alleen_lezen": True}, {"type": "tmpfs"}]},
         ["p/apps/mediaguard"]),
    ]  # fmt: skip
    for app, verwacht in gevallen:
        rij = compute(_inputs(apps=ok([app])))["apps"]
        assert next(a for a in rij if a["app"] == "mediaguard")["datasets"] == verwacht


def test_zonder_inventaris_staat_de_hub_er_toch_in() -> None:
    cov = compute(_inputs(apps=UNKNOWN, datasets=UNKNOWN, self_backup=None))
    assert [a["app"] for a in cov["apps"]] == ["ai-server-manager"]
    assert cov["apps"][0]["db_export"]["status"] == "ontbreekt"


def test_verouderde_eigen_backup() -> None:
    inp = _inputs(self_backup={"finished_at": NOW - timedelta(hours=30), "sha256": "x", "id": "b"})
    apps = {a["app"]: a for a in compute(inp)["apps"]}
    assert apps["ai-server-manager"]["db_export"]["status"] == "verouderd"


def test_snapshotvoorstel_met_ruimtewaarschuwing() -> None:
    inp = _inputs()
    prop = snapshot_policy_proposal(inp, compute(inp))
    assert prop["toegepast"] is False and prop["status"] == "voorstel"
    by_ds = {p["dataset"]: p for p in prop["voorstellen"]}
    assert set(by_ds) == {"p/apps/hub", "p/photos"}
    assert by_ds["p/apps/hub"]["voorstel"]["frequentie"] == "dagelijks"
    assert any("85.0% vol" in w for w in prop["waarschuwingen"])


# ---------------------------------------------------------------- OneDrive-verificatie (B12-004, S-P2-090)
D04 = ("Ingevuld", {"methode": "truenas_cloud_sync", "taken": ["Foto's naar OneDrive"]})
MAX = 26 * 3600


def _taak(staat: str | None, uur_geleden: float = 4, fout: str | None = None, **over: Any) -> dict[str, Any]:
    job = (
        None if staat is None else {"staat": staat, "beeindigd": iso(NOW - timedelta(hours=uur_geleden)), "fout": fout}
    )
    t = {
        "id": 1,
        "omschrijving": "Foto's naar OneDrive",
        "richting": "PUSH",
        "is_onedrive": True,
        "ingeschakeld": True,
        "laatste_job": job,
    }
    return {**t, **over}


def _extern(*taken: dict[str, Any], d04: Any = D04, cloudsync: Any = None) -> dict[str, Any]:
    from hub.backup.offsite import beoordeel

    return beoordeel(d04, cloudsync or ok(list(taken)), NOW, MAX)


def test_extern_vers_en_geslaagd_is_ok() -> None:
    uit = _extern(_taak("SUCCESS"))
    assert uit["status"] == "ok" and uit["taken"][0]["status"] == "ok"


@pytest.mark.parametrize(
    ("taak", "status", "reden"),
    [
        (_taak("SUCCESS", uur_geleden=27), "verouderd", "laatste_upload_te_oud"),
        (_taak("SUCCESS", uur_geleden=-1), "verouderd", "laatste_upload_te_oud"),  # in de toekomst
        (_taak(None), "verouderd", "nooit_geupload"),
        (_taak("FAILED", fout="invalid_grant: AADSTS70008 refresh token expired"), "aanmelding_verlopen", None),
        (_taak("FAILED", fout="Failed to copy: quota"), "mislukt", "laatste_upload_mislukt"),
        (_taak("SUCCESS", ingeschakeld=False), "ontbreekt", "taak_uit_of_geen_onedrive_push"),
        (_taak("SUCCESS", is_onedrive=False), "ontbreekt", "taak_uit_of_geen_onedrive_push"),
        (_taak("SUCCESS", omschrijving="iets anders", id=9), "ontbreekt", "taak_niet_gevonden"),
        (_taak("RUNNING"), "unknown", "job_running"),
    ],
)
def test_extern_negatief_nooit_ok(taak: dict[str, Any], status: str, reden: str | None) -> None:
    uit = _extern(taak)
    assert uit["status"] == status and uit["reden"] == (reden or status)


def test_extern_onbekend_zonder_bruikbare_invoer() -> None:
    assert _extern(_taak("SUCCESS"), d04=None)["reden"] == "d04_niet_ingevuld"
    assert _extern(_taak("SUCCESS"), d04=("Ingevuld", {"methode": "rclone", "taken": ["x"]}))["reden"] == (
        "capability_unavailable"
    )
    assert _extern(cloudsync=UNKNOWN)["status"] == "unknown"
    # Eén goede en één verouderde taak: het slechtste telt.
    d04 = ("Getest", {"methode": "truenas_cloud_sync", "taken": ["Foto's naar OneDrive", "2"]})
    uit = _extern(_taak("SUCCESS"), _taak("SUCCESS", uur_geleden=30, id=2, omschrijving="b"), d04=d04)
    assert uit["status"] == "verouderd" and [t["status"] for t in uit["taken"]] == ["ok", "verouderd"]


def test_extern_onzekere_bron_is_nooit_ok() -> None:
    """R-HARDE-EIS-4: alleen boolean true en een SUCCESS zonder foutinformatie tellen."""
    from hub.truenas.normalize import cloudsync

    ruw = {"id": 1, "description": "x", "direction": "PUSH", "credentials": {"provider": {"type": "ONEDRIVE"}}}
    for enabled in ("false", "true", 1, None):
        assert cloudsync([{**ruw, "enabled": enabled}])[0]["ingeschakeld"] is False
    assert cloudsync([{**ruw, "enabled": True}])[0]["ingeschakeld"] is True
    uit = _extern(_taak("SUCCESS", fout="upload mislukt"))
    assert (uit["status"], uit["reden"]) == ("mislukt", "tegenstrijdige_jobstatus")


def test_extern_dubbele_omschrijving_is_in_elke_volgorde_dicht() -> None:
    """R-HARDE-EIS-3: een omschrijving of ID die op twee taken past, koppelt niet."""
    gezond, kapot = _taak("SUCCESS"), _taak("FAILED", fout="quota", id=2)
    for volgorde in ([gezond, kapot], [kapot, gezond]):
        uit = _extern(*volgorde)
        assert (uit["status"], uit["reden"]) == ("ontbreekt", "taak_niet_eenduidig")
    # Op een eenduidige taak-ID koppelt het wel.
    d04 = ("Ingevuld", {"methode": "truenas_cloud_sync", "taken": ["1"]})
    assert _extern(gezond, kapot, d04=d04)["status"] == "ok"


def test_extern_storing_vraagt_een_latere_upload() -> None:
    """R-HARDE-EIS-5: een upload van vóór (of gelijk aan) de laatste bevestigde storing heft die niet op."""
    from hub.backup.offsite import beoordeel

    storing = {"1": iso(NOW - timedelta(hours=1))}
    oud = beoordeel(D04, ok([_taak("SUCCESS", uur_geleden=4)]), NOW, MAX, storing)
    assert (oud["status"], oud["reden"]) == ("mislukt", "geen_upload_na_storing")
    gelijk = beoordeel(D04, ok([_taak("SUCCESS", uur_geleden=1)]), NOW, MAX, storing)
    assert gelijk["status"] == "mislukt"
    assert beoordeel(D04, ok([_taak("SUCCESS", uur_geleden=0.5)]), NOW, MAX, storing)["status"] == "ok"
    assert beoordeel(D04, ok([_taak("SUCCESS")]), NOW, MAX, {"1": "geen tijd"})["status"] == "mislukt"


def test_extern_geeft_geen_vrije_taaktekst_uit() -> None:
    """R-HARDE-EIS-7: de omschrijving (vrije tekst) staat nooit in de uitkomst."""
    uit = _extern(_taak("SUCCESS"))
    assert "Foto's naar OneDrive" not in str(uit) and "omschrijving" not in str(uit)


# ---------------------------------------------------------------- herstelpunt per app (B12-006, S-P2-090)
DB = {"bron": "connector", "id": "x", "sha256": "a" * 64}


@pytest.mark.parametrize(
    ("namen", "db_export", "uur_oud", "rpo_uur", "verwacht"),
    [
        ({"demo-app"}, None, 0.5, 24, ("geverifieerd", None, True)),
        ({"demo-app"}, None, 0.5, None, ("geverifieerd", "rpo_onbekend", False)),
        ({"demo-app"}, None, 2, 1, ("geverifieerd", "herstelpunt_ouder_dan_rpo", False)),
        ({"demo-app"}, None, -0.1, 24, ("geverifieerd", "herstelpunt_ouder_dan_rpo", False)),  # toekomst
        # HARDE EIS: MediaGuard, Emby en de mediaserver alleen mét database (kijkgeschiedenis, voortgang).
        ({"media-guard", "mediaguard"}, None, 0.5, 24, ("niet_geverifieerd", "database_export_ontbreekt", False)),
        ({"emby"}, {"sha256": None}, 0.5, 24, ("niet_geverifieerd", "database_export_ontbreekt", False)),
        ({"jellyfin"}, None, 0.5, 24, ("niet_geverifieerd", "database_export_ontbreekt", False)),
        ({"mediaguard"}, DB, 0.5, 24, ("geverifieerd", None, True)),
    ],
)
def test_herstelpunt_telt_alleen_geverifieerd_en_binnen_rpo(
    namen: set[str], db_export: Any, uur_oud: float, rpo_uur: float | None, verwacht: tuple[str, Any, bool]
) -> None:
    from hub.actions.blokkades import beoordeel_herstelpunt

    rpo_s = None if rpo_uur is None else rpo_uur * 3600
    gemaakt = NOW - timedelta(hours=uur_oud)
    assert beoordeel_herstelpunt(namen=namen, db_export=db_export, gemaakt_op=gemaakt, rpo_s=rpo_s, now=NOW) == verwacht


def test_bestaande_bronnen_en_ontbrekend_archief() -> None:
    rows = compute(_inputs())["app_backups"]
    assert set(rows) == {"mediaguard", "media-source-optimizer", "my_house", "emby_exportarchief"}
    assert all(r["status"] == "unknown" for r in rows.values())
    assert rows["emby_exportarchief"]["reden"] == "nog niet gemaakt (overname, P4-0)"
    assert rows["emby_exportarchief"]["plaats"] is None
    assert "leesrecht" in rows["media-source-optimizer"]["reden"]


@pytest.mark.parametrize(
    ("wijziging", "verwacht"),
    [
        ("geen", "gedekt"),
        ("oude back-up", "degraded"),
        ("ontbrekende fork", "degraded"),
        ("fork niet geverifieerd", "degraded"),
        ("dubbele fork-ID", "unknown"),
        ("verkeerd type", "unknown"),
        ("tijd zonder Z", "unknown"),
        ("te oude pagina", "unknown"),
        ("geen sleutelmatch", "degraded"),
        ("ongeldige checksum", "unknown"),
        ("deel in toekomst", "unknown"),
        ("uitval", "unknown"),
    ],
)
def test_herstelrapport_per_onderdeel(wijziging: str, verwacht: str) -> None:
    from backupfixtures import bevestig_herstelpagina, herstelpagina

    from hub.backup.appdekking import AppBronnen, herstelrapport

    body = herstelpagina(NOW, 49 if wijziging == "oude back-up" else 0.5)
    report = body["items"][0]
    if wijziging == "ontbrekende fork":
        report["forks"].pop()
    if wijziging == "fork niet geverifieerd":
        report["forks"][0]["verified"] = False
    if wijziging == "dubbele fork-ID":
        report["forks"].append(report["forks"][0])
    if wijziging == "verkeerd type":
        report["core"]["verified"] = "true"
    if wijziging == "tijd zonder Z":
        report["encoder"]["created_at"] = NOW.isoformat()
    if wijziging == "te oude pagina":
        body["observed_at"] = iso(NOW - timedelta(seconds=901))
    if wijziging == "geen sleutelmatch":
        report["bundle"]["key_match"] = False
    if wijziging == "ongeldige checksum":
        report["core"]["sha256"] = "ongeldig"
    if wijziging == "deel in toekomst":
        report["forks"][0]["created_at"] = iso(NOW + timedelta(seconds=2))
    if wijziging == "uitval":
        body.update(status="unknown", items=[], total=None, reason_code="vrije bronmelding")
    report["vrije_tekst"] = "privébronveld"
    bevestig_herstelpagina(body)
    bron = AppBronnen(metingen={"mediaguard": herstelrapport(body, NOW, 900)})
    rij = compute(_inputs(app_bronnen=bron))["app_backups"]["mediaguard"]
    assert rij["status"] == verwacht
    assert "privébronveld" not in str(rij) and "vrije bronmelding" not in str(rij)
    if "fork" in wijziging and verwacht == "degraded":
        assert "fork" in rij["reden"].lower()


def test_p2_groen_zonder_appmetingen_sluit_gate_en_actie() -> None:
    from asm_policy import load_policy

    from hub.actions.blokkades import uit_gates
    from hub.onboarding.gates import GateInputs, evaluate

    inp = GateInputs(
        decisions=dict.fromkeys(("D04", "D05", "D16", "D06"), ("Getest", None)),
        pools_state=ok([{"naam": "test", "gezond": True, "status": "ONLINE"}]),
        eigen_backup={"finished_at": NOW},
        eigen_backup_max_age_seconds=3600,
        extern_backup={"status": "ok"},
        executor_gekoppeld=True,
        now=NOW,
    )
    result = evaluate(inp)
    gate = next(g for g in result if g["id"] == "backup_gate")
    assert gate["toegestaan"] is False
    assert {"mediaguard", "emby_exportarchief", "media-source-optimizer", "my_house"} == {
        r["id"] for r in gate["redenen"]
    }
    assert [b["code"] for b in uit_gates(load_policy(), result, ["data_mutatie"])] == ["backup_gate_rood"]


def test_archief_zonder_bevestigde_export_bewijst_geen_dekking(tmp_path: Any) -> None:
    from backupfixtures import archiefopname, exportbewijs, inventaris_referentie, schrijf_archiefpaar

    from hub.backup.emby_archief import lees_archief

    inventaris = inventaris_referentie(tmp_path)
    opname = archiefopname(NOW)
    digest = schrijf_archiefpaar(tmp_path, opname)
    exportbewijs(tmp_path, opname, digest, gelezen_sporen={"proef": ["film"]})
    bestanden = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    meting = lees_archief(tmp_path / "overname", tmp_path / "backups", NOW, inventaris)
    assert (meting.status, meting.reden) == ("unknown", "leesbewijs")
    assert bestanden == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_exportarchief_bewijst_leeftijd_en_zelfstandige_kopie(tmp_path: Any) -> None:
    import hashlib
    import json
    import shutil

    from backupfixtures import archiefopname, exportbewijs, inventaris_referentie

    from hub.backup.appdekking import AppBronnen
    from hub.backup.emby_archief import lees_archief

    bron, kopie = tmp_path / "overname", tmp_path / "backups"
    bron.mkdir()
    kopie.mkdir()
    pin = inventaris_referentie(tmp_path)
    export_pin = None

    def rij() -> dict[str, Any]:
        meting = lees_archief(bron, kopie, NOW, pin, export_pin)
        return AppBronnen(metingen={"emby_exportarchief": meting}, rpo_uren={"emby": 24}).item(
            "emby_exportarchief", NOW
        )

    assert rij()["status"] == "unknown" and rij()["aanwezig"] is False
    archief = archiefopname(NOW - timedelta(hours=2))
    bestand = bron / "emby-export.json"

    def schrijf(opname, mapje):
        inhoud = json.dumps(
            {k: v for k, v in opname.items() if k != "gemaakt"},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
        data = json.dumps(
            {**opname, "gemaakt": iso(NOW - timedelta(hours=2)), "inhoud_sha256": hashlib.sha256(inhoud).hexdigest()}
        ).encode()
        (mapje / bestand.name).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        exportbewijs(tmp_path, json.loads(data), digest, gelezen_sporen={"proef": ["film"]})
        (mapje / "emby-export.json.sha256").write_text(f"{digest}  {bestand.name}\n")
        return digest

    for ongeldig in ({**archief, "bron": {"product": "Emby Server"}}, {**archief, "items": {"film": {"id": "film"}}}):
        for mapje in (bron, kopie):
            export_pin = schrijf(ongeldig, mapje)
        assert rij()["status"] == "unknown"
    export_pin = schrijf(archief, bron)
    assert rij()["status"] == "degraded" and rij()["aanwezig"] is True
    shutil.copyfile(bestand, kopie / bestand.name)
    shutil.copyfile(bron / "emby-export.json.sha256", kopie / "emby-export.json.sha256")
    goed = rij()
    assert (goed["status"], goed["leeftijd_uren"], goed["plaats"]) == ("gedekt", 2, "backups/emby-export.json")
    assert "testpersoon" not in str(goed)
    grenzen = AppBronnen(
        metingen={"emby_exportarchief": lees_archief(bron, kopie, NOW, pin, export_pin)},
        rpo_uren={"emby": 24, "emby_exportarchief": 1},
    )
    assert grenzen.item("emby_exportarchief", NOW)["status"] == "degraded"
    (kopie / bestand.name).write_bytes(bestand.read_bytes() + b" ")
    assert rij()["status"] == "degraded"
    (kopie / bestand.name).unlink()
    (kopie / bestand.name).symlink_to(bestand)
    assert rij()["status"] != "gedekt"


@pytest.mark.parametrize(
    ("state", "age", "failures", "verwacht"),
    [
        ("ok", 3.2, 0, "gedekt"),
        ("warn", 40, 0, "degraded"),
        ("error", None, 1, "degraded"),
        ("ok", True, 0, "unknown"),
        ("ok", 0.5, False, "unknown"),
        ("ok", 36, 0, "degraded"),
        ("ok", 2.0, 1, "degraded"),
        ("anders", 1, 0, "unknown"),
    ],
)
def test_huis_backupcheck(state: Any, age: Any, failures: Any, verwacht: str) -> None:
    from hub.backup.appdekking import AppBronnen, huisrapport

    raw = {"key": "backup", "state": state, "age_h": age, "auto_failures": failures, "auto_last_error": None}
    meting = huisrapport({"checks": [raw]}, NOW)
    bron = AppBronnen(metingen={"my_house": meting})
    assert bron.item("my_house", NOW)["status"] == verwacht
    assert bron.item("my_house", NOW + timedelta(seconds=901))["status"] == "unknown"
    dubbel = huisrapport({"checks": [raw, raw]}, NOW)
    assert dubbel.status == "unknown"


def test_gate_weegt_mso_en_de_harde_eis_afzonderlijk() -> None:
    from backupfixtures import groene_appmetingen

    from hub.backup.appdekking import EMBY, MG, MSO
    from hub.onboarding.gates import GateInputs, evaluate

    bronnen = groene_appmetingen(NOW)
    inp = GateInputs(
        decisions=dict.fromkeys(("D04", "D05", "D16"), ("Getest", None)),
        pools_state=ok([]),
        eigen_backup={"finished_at": NOW},
        eigen_backup_max_age_seconds=3600,
        extern_backup={"status": "ok"},
        now=NOW,
        app_bronnen=bronnen,
    )

    def redenen() -> set[str]:
        return {r["id"] for g in evaluate(inp) if g["id"] == "backup_gate" for r in g["redenen"]}

    assert redenen() == set()
    bronnen.afwezig.clear()
    bronnen.metingen[MSO] = bronnen.metingen[MG]
    assert redenen() == {MSO}
    bronnen.afwezig.update({MSO, MG, EMBY})
    bronnen.metingen.pop(EMBY)
    assert redenen() == {EMBY}
    bronnen.metingen.pop(MG)
    assert redenen() == {EMBY, MG}


def test_herstelrapport_weigert_andere_controlesom() -> None:
    from backupfixtures import herstelpagina

    from hub.backup.appdekking import herstelrapport

    body = herstelpagina(NOW)
    assert herstelrapport(body, NOW, 900).status == "gedekt"
    som = body["snapshot_id"]
    body["snapshot_id"] = ("0" if som[0] != "0" else "1") + som[1:]
    assert herstelrapport(body, NOW, 900).status == "unknown"


@pytest.mark.parametrize(
    "geval",
    [
        "zonder_leesbewijs",
        "sporen_overgeslagen",
        "andere_bron",
        "gebruiker_ontbreekt",
        "andere_export",
        "andere_exportreferentie",
        "geen_bronreferentie",
        "andere_gebruiker_leest_spoor",
        "verwisseld_leeslog",
        "onbekende_spoorvoorkeuren",
    ],
)
def test_exportarchief_vereist_bevestigde_bron_en_volledige_lezing(tmp_path, geval):
    from backupfixtures import archiefopname, exportbewijs, inventaris_referentie, schrijf_archiefpaar

    from hub.backup.emby_archief import lees_archief

    pin = inventaris_referentie(
        tmp_path, namen=("testpersoon", "tweede") if geval == "gebruiker_ontbreekt" else ("testpersoon",)
    )
    opname = archiefopname(NOW, server="andere-proefbron" if geval == "andere_bron" else "proefserver")
    if geval == "sporen_overgeslagen":
        opname["gebruikers"][0]["spoorkeuzes"] = {}
    if geval == "onbekende_spoorvoorkeuren":
        opname["gebruikers"][0].update(configuratie={}, spoorkeuzes={})
    if geval == "andere_gebruiker_leest_spoor":
        from copy import deepcopy

        tweede = deepcopy(opname["gebruikers"][0])
        tweede.update(id="ander", naam="tweede")
        opname["gebruikers"].append(tweede)
        pin = inventaris_referentie(tmp_path, namen=("testpersoon", "tweede"))
    digest = schrijf_archiefpaar(tmp_path, opname)
    if geval != "zonder_leesbewijs":
        exportbewijs(
            tmp_path,
            opname,
            "0" * 64 if geval == "andere_export" else digest,
            gelezen_sporen={} if geval == "sporen_overgeslagen" else {"proef": ["film"]},
        )
    if geval == "verwisseld_leeslog":
        log = tmp_path / "overnamebron" / "emby-export.log.jsonl"
        log.write_bytes(log.read_bytes().replace(b'"status": 200', b'"status": 201'))
    meting = lees_archief(
        tmp_path / "overname",
        tmp_path / "backups",
        NOW,
        None if geval == "geen_bronreferentie" else pin,
        "0" * 64 if geval == "andere_exportreferentie" else digest,
    )
    assert meting.status == "unknown" and meting.aanwezig is True


@pytest.mark.parametrize("rauw", [None, {}, [{}, None]])
def test_onvolledige_appinventaris_bewijst_geen_afwezigheid(rauw):
    from hub.truenas import normalize

    with pytest.raises(ValueError, match="onvolledig"):
        normalize.apps(rauw)


@pytest.mark.parametrize(
    ("leeftijd", "aantal", "paginas", "verwacht"),
    [(86400, 1, 1, "gedekt"), (86401, 1, 1, "unknown"), (0, 501, 1, "unknown"), (0, 501, 2, "gedekt")],
)
def test_exportarchief_toetst_leesperiode_en_itempaginas(tmp_path, leeftijd, aantal, paginas, verwacht):
    from backupfixtures import archiefopname, exportbewijs, inventaris_referentie, schrijf_archiefpaar

    from hub.backup.emby_archief import lees_archief

    pin = inventaris_referentie(tmp_path)
    opname = archiefopname(NOW)
    for i in range(1, aantal):
        item = f"proef-{i}"
        opname["items"][item] = {**opname["items"]["film"], "id": item}
        opname["gebruikers"][0]["zichtbaar"].append(item)
    digest = schrijf_archiefpaar(tmp_path, opname)
    exportbewijs(
        tmp_path,
        opname,
        digest,
        gelezen_sporen={"proef": ["film"]},
        paginas={"proef": paginas},
        leestijd=iso(NOW - timedelta(seconds=leeftijd)),
    )
    meting = lees_archief(tmp_path / "overname", tmp_path / "backups", NOW, pin, digest)
    assert meting.status == verwacht
