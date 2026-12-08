"""B01-010 / EX15 / EX48: updatecentrum. Echte Hub-API en PostgreSQL; catalogusgegevens zijn nagebootst (geen NAS)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from conftest import login_as, make_user

from hub.models import ActionRequest, CatalogApp, Herstelpunt
from hub.timeutil import utcnow

pytestmark = pytest.mark.integration
PAD = "/api/v1/updatecentrum/apps"
GOED = {"migrations": False, "tag_only_rollback_safe": True}
MIGRATIE = {"migrations": True, "tag_only_rollback_safe": False}


def voeg_app(
    app: Any, naam: str, *, tag: str = "1.0", nieuw: str | None = "2.0", versies: Any = None, **bron: Any
) -> None:
    appstore: dict[str, Any] = {
        "status": "gekoppeld",
        "laatste_versie": nieuw,
        "manifest_geldig": True,
        "entry_status": "valid",
    }
    appstore.update(bron)
    if versies is not None:
        appstore["versies"] = versies
    with app.state.sessionmaker.begin() as db:
        db.add(
            CatalogApp(
                runtime_id=naam,
                naam=naam,
                app_id=naam,
                adaptertype="x",
                soort="derde",
                installatiewijze="custom_app",
                image_repository=f"registry.invalid/{naam}",
                image_tag=tag,
                runtime_staat="RUNNING",
                appstore=appstore,
            )
        )


def herstelpunt(
    app: Any, naam: str, *, leeftijd_s: int = 60, status: str = "geverifieerd", reden: str | None = None
) -> None:
    with app.state.sessionmaker.begin() as db:
        db.add(
            Herstelpunt(
                app=naam,
                checkpoint_id=str(uuid.uuid4()),
                gemaakt_op=utcnow() - timedelta(seconds=leeftijd_s),
                snapshot={"datasets": ["pool/apps/x"]},
                db_export={"bron": "pg_dump", "sha256": "ab" * 32},
                status=status,
                reden=reden,
            )
        )


@pytest.fixture
def op(admin: Any, app: Any) -> Any:
    make_user(admin, "bediener", "operator")
    return login_as(app, "bediener")


def test_overzicht_en_detail_met_versieverschil_en_herkomst(admin: Any, app: Any) -> None:
    info = {
        "upgrade": GOED,
        "samenvatting": "Beveiligingsherstel",
        "onderbreking_s": 30,
        "bron_commit": "abc123",
        "digest": "sha256:" + "a" * 64,
    }
    voeg_app(app, "demo", versies={"2.0": info, "1.0": {"upgrade": GOED}})
    r = admin.get(PAD)
    assert r.status_code == 200
    rij = next(i for i in r.json()["items"] if i["app"] == "demo")
    b = rij["versie"]["beschikbaar"]
    assert rij["versie"]["status"] == "update_beschikbaar"
    assert (b["versieverschil"], b["schema_change"], b["verwachte_onderbreking_s"]) == ("1.0 → 2.0", "nee", 30)
    assert b["samenvatting"] == "Beveiligingsherstel" and b["herkomst"]["bron_commit"] == "abc123"
    d = admin.get(f"{PAD}/demo")
    assert d.status_code == 200 and d.json()["beleid"]["app.update"]["risk_class"] == "R2"
    assert admin.get(f"{PAD}/bestaat-niet").status_code == 404


def test_schema_onbekend_is_onbekend_niet_nee(admin: Any, app: Any) -> None:
    voeg_app(app, "demo")
    b = admin.get(f"{PAD}/demo").json()["versie"]["beschikbaar"]
    assert b["schema_change"] == "onbekend"


def test_afgekeurde_versie_wordt_niet_aangeboden(admin: Any, app: Any) -> None:
    voeg_app(app, "kaput", manifest_geldig=False)
    voeg_app(app, "gemarkeerd", versies={"2.0": {"afgekeurd": True}})
    for naam in ("kaput", "gemarkeerd"):
        v = admin.get(f"{PAD}/{naam}").json()["versie"]
        assert (v["status"], v["reden"], v["beschikbaar"]) == ("geen_aanbod", "versie_afgekeurd", None)


def test_catalogus_onbereikbaar_is_onbekend_niet_geen_updates(admin: Any, app: Any) -> None:
    voeg_app(app, "demo", status="unknown", reden="appstore_onbereikbaar", laatste_versie=None)
    v = admin.get(f"{PAD}/demo").json()["versie"]
    assert v["status"] == "onbekend" and v["reden"] == "appstore_onbereikbaar"


def test_zelfde_versie_is_geen_updates(admin: Any, app: Any) -> None:
    voeg_app(app, "demo", nieuw="1.0")
    assert admin.get(f"{PAD}/demo").json()["versie"]["status"] == "geen_updates"


def test_update_zonder_herstelpunt_is_geblokkeerd(op: Any, app: Any) -> None:
    voeg_app(app, "demo", versies={"2.0": {"upgrade": GOED}})
    for hp in ({"leeftijd_s": 7200}, {"status": "niet_geverifieerd"}, {"reden": "rpo_onbekend"}):
        r = op.post(f"{PAD}/demo/updateplan")
        assert r.status_code == 409 and r.json()["code"] == "herstelpunt_ontbreekt"
        herstelpunt(app, "demo", **hp)
    assert op.post(f"{PAD}/demo/updateplan").status_code == 409


def test_update_zonder_schemawijziging_geeft_plan_met_beleid(op: Any, app: Any) -> None:
    voeg_app(app, "demo", versies={"2.0": {"upgrade": GOED}})
    herstelpunt(app, "demo")
    r = op.post(f"{PAD}/demo/updateplan")
    assert r.status_code == 200, r.text
    p = r.json()
    assert (
        p["update"]["schema_change"] == "nee" and p["beleid"]["risk_class"] == "R2" and p["beleid"]["goedkeuring_nodig"]
    )
    assert p["proefuitrol"]["eerst_proef"] and p["bijwerken_voert_niets_uit"] is True


def test_terugzetten_alleen_tag_geweigerd_bij_nieuwer_schema_met_herstelplan(op: Any, app: Any) -> None:
    voeg_app(app, "demo", tag="2.0", nieuw="2.0", versies={"2.0": {"upgrade": MIGRATIE}})
    herstelpunt(app, "demo")
    r = op.post(f"{PAD}/demo/terugzetplan")
    assert r.status_code == 409
    e = r.json()
    plan = e["details"]["herstelplan"]
    assert e["code"] == "terugzetten_alleen_tag_geweigerd" and e["details"]["schema_change"] == "ja"
    assert plan["dataset_snapshot"] and plan["database_export"] and plan["herstelpunt_beschikbaar"] is True


@pytest.mark.parametrize(
    "versies",
    [
        {},
        {"2.0": {}},
        {"2.0": {"upgrade": {"migrations": False}}},
        {"2.0": {"upgrade": {"migrations": "false", "tag_only_rollback_safe": True}}},
    ],
)
def test_terugzetten_bij_onbekend_schema_ook_geweigerd(op: Any, app: Any, versies: Any) -> None:
    voeg_app(app, "demo", tag="2.0", nieuw="2.0", versies=versies)
    r = op.post(f"{PAD}/demo/terugzetplan")
    assert r.status_code == 409 and r.json()["code"] == "terugzetten_alleen_tag_geweigerd"
    assert r.json()["details"]["herstelplan"]["herstelpunt_beschikbaar"] is False


def test_terugzetten_alleen_tag_mag_als_het_manifest_het_veilig_noemt(op: Any, app: Any) -> None:
    voeg_app(app, "demo", tag="2.0", nieuw="2.0", versies={"2.0": {"upgrade": GOED}})
    r = op.post(f"{PAD}/demo/terugzetplan")
    assert r.status_code == 200 and r.json()["methode"] == "alleen_vorige_tag"


@pytest.mark.parametrize("naam", ["emby", "prowlarr", "mediaguard", "jellyfin"])
def test_beschermde_app_krijgt_geen_actie_en_directe_aanroep_wordt_geweigerd(
    admin: Any, op: Any, app: Any, naam: str
) -> None:
    voeg_app(app, naam, versies={"2.0": {"upgrade": GOED}})
    herstelpunt(app, naam)
    rij = next(i for i in admin.get(PAD).json()["items"] if i["app"] == naam)
    assert rij["beschermd"] and not rij["acties"]["app.update"]["toegestaan"] and rij["acties"]["app.update"]["reden"]
    for route in ("updateplan", "terugzetplan"):
        r = op.post(f"{PAD}/{naam}/{route}")
        assert r.status_code == 403 and r.json()["code"] != "forbidden", (naam, route, r.text)
    r = op.post(f"{PAD}/{naam}/uitval", json={"bijgewerkt_op": utcnow().isoformat()})
    assert r.status_code == 403


def _zet(app: Any, naam: str, **velden: Any) -> None:
    with app.state.sessionmaker.begin() as db:
        rij = db.query(CatalogApp).filter_by(runtime_id=naam).one()
        for k, v in velden.items():
            setattr(rij, k, v)


@pytest.mark.parametrize("route", ["updateplan", "terugzetplan"])
def test_emby_als_tweede_image_in_de_echte_discovery_vorm_wordt_geweigerd(op: Any, app: Any, route: str) -> None:
    voeg_app(app, "filmserver", tag="2.0", versies={"2.0": {"upgrade": GOED}})
    herstelpunt(app, "filmserver")
    _zet(
        app,
        "filmserver",
        images=[
            {"repository": "registry.invalid/sidecar", "tag": "1"},
            {"repository": "emby/embyserver", "tag": "4.8"},
        ],
    )
    assert op.post(f"{PAD}/filmserver/{route}").status_code == 403


def test_gestopte_custom_app_zonder_image_is_niet_herkenbaar_op_alle_routes(admin: Any, op: Any, app: Any) -> None:
    voeg_app(app, "filmserver", tag="1.0", versies={"2.0": {"upgrade": GOED}})
    herstelpunt(app, "filmserver")
    _zet(app, "filmserver", images=[], image_repository=None, runtime_staat="STOPPED")
    for route in ("updateplan", "terugzetplan"):
        r = op.post(f"{PAD}/filmserver/{route}")
        assert r.status_code == 403 and r.json()["code"] == "doel_niet_herkenbaar", (route, r.text)
    r = op.post(f"{PAD}/filmserver/uitval", json={"bijgewerkt_op": (utcnow() - timedelta(minutes=2)).isoformat()})
    assert r.status_code == 403 and r.json()["code"] == "doel_niet_herkenbaar"
    rij = next(i for i in admin.get(PAD).json()["items"] if i["app"] == "filmserver")
    assert not rij["acties"]["app.update"]["toegestaan"] and rij["acties"]["app.update"]["reden"]


@pytest.mark.parametrize(
    ("geinstalleerd", "catalogus", "status", "reden"),
    [
        ("2.0", "v2.0", "geen_updates", None),
        ("v2.0", "2.0", "geen_updates", None),
        ("2.0", "2.0@sha256:" + "a" * 64, "geen_updates", None),
        ("3.0", "2.0", "geen_updates", "nieuwer_dan_catalogus"),
        ("latest", "2.0", "onbekend", "versies_niet_vergelijkbaar"),
        ("2.0", "stable", "onbekend", "versies_niet_vergelijkbaar"),
        ("2.0", "2.1", "update_beschikbaar", None),
        ("1.9", "1.10", "update_beschikbaar", None),
    ],
)
def test_versievergelijking_is_semantisch_en_biedt_nooit_een_downgrade_aan(
    admin: Any, app: Any, geinstalleerd: str, catalogus: str, status: str, reden: str | None
) -> None:
    voeg_app(app, "demo", tag=geinstalleerd, nieuw=catalogus, versies={catalogus: {"upgrade": GOED}})
    v = admin.get(f"{PAD}/demo").json()["versie"]
    assert (v["status"], v["reden"]) == (status, reden)


def test_terugzetten_weigert_ook_bij_gemelde_migratie_in_eigen_p2_registratie(op: Any, app: Any) -> None:
    voeg_app(app, "demo", tag="2.0", nieuw="2.0", versies={"2.0": {"upgrade": GOED}})
    herstelpunt(app, "demo")
    assert op.post(f"{PAD}/demo/terugzetplan").status_code == 200
    with app.state.sessionmaker.begin() as db:
        db.add(
            ActionRequest(
                id=uuid.uuid4(),
                geldig_tot=utcnow() + timedelta(hours=1),
                actor_type="user",
                actor_id="x",
                action_id="app.update",
                parameters={"upgrade": MIGRATIE},
                risk_class="R2",
                policy_hash="x",
                doel_sleutel="app:demo",
                status="uitgevoerd",
                gestart_op=utcnow(),
            )
        )
    r = op.post(f"{PAD}/demo/terugzetplan")
    assert r.status_code == 409 and r.json()["code"] == "terugzetten_alleen_tag_geweigerd"
    assert r.json()["details"]["herstelplan"]["dataset_snapshot"]


def test_uitval_in_venster_geeft_voorstel_zonder_uitvoering(op: Any, app: Any) -> None:
    voeg_app(app, "demo", tag="2.0", nieuw="2.0", versies={"2.0": {"upgrade": MIGRATIE}})
    herstelpunt(app, "demo")
    with app.state.sessionmaker.begin() as db:
        db.query(CatalogApp).filter_by(runtime_id="demo").one().runtime_staat = "STOPPED"
    nu = utcnow()
    r = op.post(f"{PAD}/demo/uitval", json={"bijgewerkt_op": (nu - timedelta(minutes=2)).isoformat()})
    assert r.status_code == 200
    v = r.json()["voorstel"]
    assert v["actie"] == "app.rollback" and v["automatisch_uitvoeren"] is False and v["herstelplan"]["dataset_snapshot"]
    buiten = op.post(f"{PAD}/demo/uitval", json={"bijgewerkt_op": (nu - timedelta(hours=2)).isoformat()})
    assert buiten.json()["voorstel"] is None


def test_kijker_mag_lezen_maar_geen_plan_maken(admin: Any, app: Any) -> None:
    voeg_app(app, "demo")
    make_user(admin, "kijker", "viewer")
    k = login_as(app, "kijker")
    assert k.get(PAD).status_code == 200
    assert k.post(f"{PAD}/demo/updateplan").status_code == 403
