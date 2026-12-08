"""Hub-routes verwijder- en verhuisplan (S-P5-61; B08-006 schermdeel): projectie, bescherming, rollen, storing.

Een nagebootste planner geeft vaste plannen terug. Sim-getest; niets op een echte NAS.
"""

import json
from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from conftest import login_as, make_user
from fakes.fake_http import FakeHTTP, Reply, Seen
from fastapi.testclient import TestClient

from hub import registry
from hub.models import Service
from hub.routers.verwijderen import APP_ID

pytestmark = pytest.mark.integration
BASIS = "/api/v1/verwijderen"
DOCUMENT = {
    "plan_id": "x",
    "blokkades": [],
    "diff": {
        # Een foute planner mag een dataset onder "wordt_verwijderd" zetten: de Hub laat die nooit door.
        "wordt_verwijderd": [
            {"soort": "app", "naam": "immich"},
            {"soort": "dataset", "naam": "tank/appdata/immich-media"},
        ],
        "blijft_staan": {
            "datasets": ["tank/appdata/immich-media", "tank/appdata/immich-db"],
            "koppelingen": [{"bron": "/mnt/tank/x"}],
        },
    },
    "terugweg": {
        "gemaakt_op": "2026-12-08T10:00:00Z",
        "rpo_uren": 24,
        "catalog_app": "immich",
        "version": "1.2",
        "instructie_nl": "Installeer opnieuw.",
        "archief": {"pad": "/mnt/tank/geheim"},
    },
    "herstelpunt_geldig_tot": "2026-12-09T10:00:00Z",
}
# Echte vorm van ``plan_view`` (jelly-leon-platform lifecycle/api_plans.py): het document staat onder "plan".
UNINSTALL = {"id": "p1", "soort": "uninstall", "status": "klaar_voor_voorstel", "vervallen": False, "plan": DOCUMENT}
MOVE = {
    "status": "beschikbaar",
    "reden": None,
    "melding_nl": None,
    "datasets": [{"rol": "data", "soort": "data", "grootte_bytes": 5}],
    "geheimen": [{"naam": "DB_WACHTWOORD", "invoeren_in": "Kluis"}],
    "stappen": ["Exporteer.", "Importeer."],
    "opnieuw_kiezen": ["pool"],
    "waarden": {"host": "192.0.2.5"},
    "manifest": {"app_id": "x"},
    "herstelkaart": {
        "bron": "Bron blijft.",
        "doel": "Doel.",
        "terugweg": "Blijf bij de bron.",
        "geldig_tot": "z",
        "waarden_sha256": "sha256:" + "0" * 64,
    },
}


class Planner(FakeHTTP):
    def __init__(self, publiek: Any) -> None:
        super().__init__()
        self.publiek = publiek
        self.antwoord: Reply | None = None
        self.bodies: list[Any] = []

    def handle(self, seen: Seen) -> Reply:
        try:
            jwt.decode(
                seen.headers["authorization"].removeprefix("Bearer "),
                self.publiek,
                algorithms=["EdDSA"],
                audience=APP_ID,
            )
        except (KeyError, jwt.InvalidTokenError):
            return Reply(401, {"code": "invalid_token"})
        self.bodies.append(seen.body)
        if self.antwoord is not None:
            return self.antwoord
        if seen.path.endswith("/uninstall/preview"):
            return Reply(201, UNINSTALL)
        if seen.path.endswith("/move/preview"):
            return Reply(200, MOVE)
        return Reply(404, {"code": "not_found"})


@pytest.fixture
def planner(admin: Any, app: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Planner]:
    bron = Planner(app.state.keyring().jwt_signing.public_key())
    bron.start()
    try:
        with app.state.sessionmaker() as db:
            db.add(Service(app_id=APP_ID, enrolled_via="koppelcode"))
            db.commit()
        monkeypatch.setattr(registry, "nas_address", lambda db: "localhost")
        monkeypatch.setattr(
            registry,
            "measured_apps",
            lambda db, settings: {
                "status": "ok",
                "data": [
                    {
                        "naam": APP_ID,
                        "images": [{"repository": registry.expected_repository(APP_ID)}],
                        "poorten": [{"container_poort": 30460, "host_poort": bron.port, "protocol": "tcp"}],
                    }
                ],
            },
        )
        yield bron
    finally:
        bron.stop()


def test_niet_gekoppeld_is_onbekend(admin: Any) -> None:
    for pad in ("verwijderplan", "verhuisplan"):
        b = admin.get(f"{BASIS}/immich/{pad}").json()
        assert b["status"] == "onbekend" and b["reden"] == "planner_niet_gekoppeld" and "plan" not in b


def test_verwijderplan_toont_nooit_een_dataset_onder_wordt_verwijderd(admin: Any, planner: Planner) -> None:
    b = admin.get(f"{BASIS}/immich/verwijderplan").json()
    plan = b["plan"]
    assert plan["wordt_verwijderd"] == [{"soort": "app", "naam": "immich"}]
    assert plan["blijft_bewaard"] == ["immich-db", "immich-media"]  # alleen padnamen, geen pool of hostpad
    assert plan["status"] == "klaar" and plan["herstelkaart"]["rpo_uren"] == 24
    tekst = str(b)
    assert "tank" not in tekst and "/mnt" not in tekst and "archief" not in tekst
    assert planner.bodies and all(
        json.loads(x) == {"app_name": "immich"} for x in planner.bodies
    )  # geen verwijderopties of vlaggen


def test_verhuisplan_zonder_waarden_of_manifest(admin: Any, planner: Planner) -> None:
    plan = admin.get(f"{BASIS}/immich/verhuisplan").json()["plan"]
    assert plan["stappen"] == ["Exporteer.", "Importeer."]
    assert plan["geheimen"] == [{"naam": "DB_WACHTWOORD", "invoeren_in": "Kluis"}]
    assert "waarden" not in plan and "manifest" not in plan and "192.0.2.5" not in str(plan)
    assert "waarden_sha256" not in plan["herstelkaart"]


@pytest.mark.parametrize("naam", ["emby", "mediaguard", "prowlarr", "ai-server-manager"])
def test_beschermde_app_wordt_geweigerd_zonder_planner_te_vragen(admin: Any, planner: Planner, naam: str) -> None:
    for pad in ("verwijderplan", "verhuisplan"):
        r = admin.get(f"{BASIS}/{naam}/{pad}")
        assert r.status_code == 403 and r.json()["code"] != "forbidden", r.text
    assert planner.requests == []


def test_rollen(admin: Any, app: Any, planner: Planner) -> None:
    make_user(admin, "kijker", "viewer")
    make_user(admin, "kind", "kind")
    with login_as(app, "kijker") as viewer:
        assert viewer.get(f"{BASIS}/immich/verwijderplan").status_code == 200
    n = len(planner.requests)
    with login_as(app, "kind") as kind:
        assert kind.get(f"{BASIS}/immich/verwijderplan").status_code == 403
        assert kind.get(f"{BASIS}/immich/verhuisplan").status_code == 403
    assert TestClient(app, base_url="https://testserver").get(f"{BASIS}/immich/verwijderplan").status_code == 401
    assert len(planner.requests) == n


def test_planner_storing_is_onbekend_en_blokkade_blijft_blokkade(admin: Any, planner: Planner) -> None:
    planner.antwoord = Reply(500, "storing")
    b = admin.get(f"{BASIS}/immich/verwijderplan").json()
    assert b["status"] == "onbekend" and b["detail"] == "http_500"
    planner.antwoord = Reply(
        201,
        {
            **UNINSTALL,
            "plan": {**DOCUMENT, "blokkades": [{"code": "herstelpunt_ontbreekt", "melding_nl": "Geen herstelpunt."}]},
        },
    )
    plan = admin.get(f"{BASIS}/immich/verwijderplan").json()["plan"]
    assert plan["status"] == "geblokkeerd" and plan["blokkades"][0]["code"] == "herstelpunt_ontbreekt"
    planner.stop()
    assert admin.get(f"{BASIS}/immich/verhuisplan").json()["reden"] == "planner_niet_bereikbaar"


@pytest.mark.parametrize(
    "antwoord",
    [
        {"id": "p1", "status": "klaar_voor_voorstel", "vervallen": False},  # plan ontbreekt
        {"id": "p1", "plan": "vlak"},  # plan geen dict
        DOCUMENT,  # plat document zonder plan_view-omhulsel
    ],
)
def test_plat_of_ontbrekend_plan_is_nooit_klaar(admin: Any, planner: Planner, antwoord: dict[str, Any]) -> None:
    planner.antwoord = Reply(201, antwoord)
    b = admin.get(f"{BASIS}/immich/verwijderplan").json()
    assert b["status"] == "onbekend" and b["reden"] == "planner_antwoord_ongeldig" and "plan" not in b


@pytest.mark.parametrize("buiten", [{"vervallen": True}, {"status": "geblokkeerd"}])
def test_vervallen_of_geblokkeerd_plan_is_nooit_klaar(admin: Any, planner: Planner, buiten: dict[str, Any]) -> None:
    planner.antwoord = Reply(201, {**UNINSTALL, **buiten})
    plan = admin.get(f"{BASIS}/immich/verwijderplan").json()["plan"]
    assert plan["status"] == "geblokkeerd" and plan["blokkades"]


def test_ongeldige_naam_422(admin: Any, planner: Planner) -> None:
    assert admin.get(f"{BASIS}/HOOFD/verwijderplan").status_code == 422
