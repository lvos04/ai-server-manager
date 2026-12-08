"""Hub-leesroutes Forks (S-P5-60; B08-005, EX48 schermdeel): rollen, forkgegevens, storing van de dienst.

De nagebootste dienst controleert de Hub-JWT en geeft vaste forkgegevens terug. Sim-getest; geen echte forks.
"""

from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from conftest import login_as, make_user
from fakes.fake_http import FakeHTTP, Reply, Seen
from fastapi.testclient import TestClient

from hub import registry
from hub.keys import TOKEN_USE_USER
from hub.models import Service
from hub.routers.forks import APP_ID

pytestmark = pytest.mark.integration
BASIS = "/api/v1/forks"
SHA = "a" * 40
FORK = {"key": "jellyfin-web", "naam": "Jellyfin web", "eigen_commit": SHA, "commits_voor": 3, "alleen_lezen": True}
VOORSTEL = {"key": "jellyfin-web", "risico": "hoog", "merge_uitgevoerd": False, "pull_request_geopend": False}


class Forkdienst(FakeHTTP):
    def __init__(self, publiek: Any) -> None:
        super().__init__()
        self.publiek = publiek
        self.claims: list[dict[str, Any]] = []
        self.antwoord: Reply | None = None

    def handle(self, seen: Seen) -> Reply:
        try:
            claims = jwt.decode(
                seen.headers["authorization"].removeprefix("Bearer "),
                self.publiek,
                algorithms=["EdDSA"],
                audience=APP_ID,
            )
        except (KeyError, jwt.InvalidTokenError):
            return Reply(401, {"code": "invalid_token"})
        if claims["token_use"] != TOKEN_USE_USER:
            return Reply(401, {"code": "token_use_invalid"})
        self.claims.append(claims)
        if self.antwoord is not None:
            return self.antwoord
        if seen.path == "/catalog/v1/forks":
            return Reply(200, {"items": [FORK], "alleen_lezen": True})
        if seen.path == "/catalog/v1/forks/jellyfin-web":
            return Reply(200, FORK)
        if seen.path == "/catalog/v1/forks/jellyfin-web/voorstel":
            return Reply(200, VOORSTEL)
        return Reply(404, {"code": "not_found"})


@pytest.fixture
def dienst(admin: Any, app: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Forkdienst]:
    bron = Forkdienst(app.state.keyring().jwt_signing.public_key())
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


def test_niet_gekoppeld_is_onbekend_nooit_leeg(admin: Any) -> None:
    for pad in (BASIS, f"{BASIS}/jellyfin-web", f"{BASIS}/jellyfin-web/voorstel"):
        r = admin.get(pad)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "onbekend" and r.json()["reden"] == "bron_niet_gekoppeld"
        assert "resultaat" not in r.json()


def test_forkgegevens_gaan_ongewijzigd_door_met_gebruikerscontext(admin: Any, dienst: Forkdienst) -> None:
    assert admin.get(BASIS).json()["resultaat"] == {"items": [FORK], "alleen_lezen": True}
    assert admin.get(f"{BASIS}/jellyfin-web").json()["resultaat"] == FORK
    assert admin.get(f"{BASIS}/jellyfin-web/voorstel").json()["resultaat"] == VOORSTEL
    assert [r.path for r in dienst.requests] == [
        "/catalog/v1/forks",
        "/catalog/v1/forks/jellyfin-web",
        "/catalog/v1/forks/jellyfin-web/voorstel",
    ]
    assert all(c["roles"] == ["admin"] and c["aud"] == APP_ID for c in dienst.claims)
    assert len({c["jti"] for c in dienst.claims}) == 3


def test_rollen_viewer_mag_lezen_kind_en_anoniem_niet(admin: Any, app: Any, dienst: Forkdienst) -> None:
    make_user(admin, "kijker", "viewer")
    make_user(admin, "kind", "kind")
    with login_as(app, "kijker") as viewer:
        assert viewer.get(BASIS).status_code == 200
        assert dienst.claims[-1]["roles"] == ["viewer"]
    n = len(dienst.requests)
    with login_as(app, "kind") as kind:
        r = kind.get(BASIS)
        assert r.status_code == 403 and r.json()["code"] == "forbidden"
        assert kind.get(f"{BASIS}/jellyfin-web/voorstel").status_code == 403
    anoniem = TestClient(app, base_url="https://testserver")
    assert anoniem.get(BASIS).status_code == 401
    assert len(dienst.requests) == n  # geweigerde aanvragen bereiken de dienst niet


def test_geen_schrijfroutes(admin: Any, dienst: Forkdienst) -> None:
    for methode in ("post", "put", "patch", "delete"):
        r = getattr(admin, methode)(f"{BASIS}/jellyfin-web/voorstel")
        assert r.status_code in (404, 405), (methode, r.status_code)
    assert dienst.requests == []


@pytest.mark.parametrize(
    ("reply", "verwacht"),
    [
        (Reply(500, "storing"), {"reden": "bron_niet_beschikbaar", "detail": "http_500"}),
        (Reply(403, {"code": "forbidden"}), {"reden": "leesrecht_geweigerd"}),
        (Reply(409, {"code": "nog_niet_gemeten"}), {"reden": "nog_niet_gemeten"}),
        (Reply(502, {"code": "bron_onleesbaar"}), {"reden": "bron_niet_beschikbaar", "detail": "bron_onleesbaar"}),
    ],
)
def test_fouten_van_de_dienst_zijn_onbekend_met_reden(
    admin: Any, dienst: Forkdienst, reply: Reply, verwacht: Any
) -> None:
    dienst.antwoord = reply
    r = admin.get(f"{BASIS}/jellyfin-web/voorstel")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "onbekend" and "resultaat" not in body
    assert {k: body[k] for k in verwacht} == verwacht


def test_dienst_onbereikbaar_is_onbekend(admin: Any, dienst: Forkdienst) -> None:
    dienst.stop()
    body = admin.get(BASIS).json()
    assert body["status"] == "onbekend" and body["reden"] == "bron_niet_bereikbaar"


def test_onbekende_fork_is_404_en_ongeldige_sleutel_422(admin: Any, dienst: Forkdienst) -> None:
    assert admin.get(f"{BASIS}/bestaat-niet").status_code == 404
    assert admin.get(f"{BASIS}/..%2Fx").status_code in (404, 422)
    assert admin.get(f"{BASIS}/HOOFD").status_code == 422
