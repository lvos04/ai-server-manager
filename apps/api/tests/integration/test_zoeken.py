"""Leesroute Zoeken (S-P5-57; EX36 schermdeel): de Hub geeft de gebruikerscontext door en filtert niet zelf na.

De nagebootste zoekdienst controleert de Hub-JWT (handtekening, aud, token_use) en antwoordt per gebruikerscontext
anders: een kind krijgt alleen de bron die het mag zien. Sim-getest; geen echte bronnen of accounts.
"""

from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from conftest import login_as, make_user
from fakes.fake_http import FakeHTTP, Reply, Seen

from hub import registry
from hub.keys import TOKEN_USE_USER
from hub.models import Service
from hub.routers.zoeken import APP_ID

pytestmark = pytest.mark.integration
ZOEK = "/api/v1/zoeken"
ANTWOORD = "/api/v1/zoeken/antwoord"
GEDEELD = {"bron": {"id": "11111111-1111-4111-8111-111111111111", "naam": "Kinderfilms", "soort": "jellyfin"}}
PRIVE = {"bron": {"id": "22222222-2222-4222-8222-222222222222", "naam": "Belastingmap", "soort": "files"}}


def _item(bron: dict[str, Any], titel: str) -> dict[str, Any]:
    return {**bron, "chunk_id": titel, "titel": titel, "fragment": f"«{titel}» <b>tekst</b>", "score": 0.5}


class Zoekdienst(FakeHTTP):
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
        # De dienst beslist: een kind ziet alleen de gedeelde bron (zijn eigen ACL), een volwassene ook de private.
        items = (
            [_item(GEDEELD, "Draak")]
            if "kind" in claims["roles"]
            else [_item(GEDEELD, "Draak"), _item(PRIVE, "Aanslag")]
        )
        if seen.path == "/search/v1/search":
            return Reply(
                200, {"mode": "fulltext", "items": items, "next_cursor": None, "observed_at": "2026-11-29T10:00:00Z"}
            )
        if seen.path == "/search/v1/answer":
            passages = [{**i, "id": f"P{n}"} for n, i in enumerate(items, 1)]
            tekst = "Het staat in [P1]." if len(passages) == 1 else "Zie [P1] en [P2]."
            return Reply(
                200,
                {
                    "passages": passages,
                    "antwoord": {"status": "beschikbaar", "tekst": tekst, "citaten": [p["id"] for p in passages]},
                },
            )
        return Reply(404, {"code": "not_found"})


@pytest.fixture
def dienst(admin: Any, app: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Zoekdienst]:
    bron = Zoekdienst(app.state.keyring().jwt_signing.public_key())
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
                        "poorten": [{"container_poort": 30450, "host_poort": bron.port, "protocol": "tcp"}],
                    }
                ],
            },
        )
        yield bron
    finally:
        bron.stop()


def test_niet_gekoppeld_is_onbekend_nooit_leeg(admin: Any) -> None:
    for pad in (ZOEK, ANTWOORD):
        r = admin.get(pad, params={"q": "draak"})
        assert r.status_code == 200, r.text
        assert r.json() == {"status": "onbekend", "reden": "bron_niet_gekoppeld"}


def test_ex36_kind_krijgt_eigen_context_en_hub_filtert_niet(admin: Any, app: Any, dienst: Zoekdienst) -> None:
    make_user(admin, "kind", "kind")
    with login_as(app, "kind") as kind:
        kind_id = kind.get("/api/v1/auth/me").json()["user"]["id"]
        zoek = kind.get(ZOEK, params={"q": "draak"}).json()
        antw = kind.get(ANTWOORD, params={"q": "waar is de draak"}).json()
    assert zoek["status"] == "ok"
    assert [i["bron"]["naam"] for i in zoek["resultaat"]["items"]] == ["Kinderfilms"]
    assert [p["bron"]["naam"] for p in antw["resultaat"]["passages"]] == ["Kinderfilms"]
    assert "Belastingmap" not in str(antw)
    assert [c["roles"] for c in dienst.claims] == [["kind"], ["kind"]]
    assert {c["sub"] for c in dienst.claims} == {kind_id}
    assert all(c["aud"] == APP_ID and c["exp"] - c["iat"] <= 120 for c in dienst.claims)
    assert len({c["jti"] for c in dienst.claims}) == 2  # per aanroep een nieuwe JWT

    beheerder = admin.get(ZOEK, params={"q": "draak"}).json()
    assert dienst.claims[-1]["roles"] == ["admin"]
    # Wat de dienst teruggeeft, gaat ongewijzigd door: geen eigen filter of herschrijving in de Hub.
    assert beheerder["resultaat"]["items"] == [_item(GEDEELD, "Draak"), _item(PRIVE, "Aanslag")]


def test_filters_en_cursor_gaan_naar_de_dienst(admin: Any, dienst: Zoekdienst) -> None:
    params = {
        "q": "rapport",
        "soort": "files",
        "bron": PRIVE["bron"]["id"],
        "gewijzigd_na": "2026-01-01T00:00:00+01:00",
        "gewijzigd_voor": "2026-02-01T00:00:00+00:00",
        "cursor": "abc.def",
        "limit": "5",
    }
    assert admin.get(ZOEK, params=params).status_code == 200
    q = dienst.requests[-1].query
    assert q == {
        "q": ["rapport"],
        "mode": ["fulltext"],
        "limit": ["5"],
        "kind": ["files"],
        "source_id": [PRIVE["bron"]["id"]],
        "changed_after": ["2026-01-01T00:00:00+01:00"],
        "changed_before": ["2026-02-01T00:00:00+00:00"],
        "cursor": ["abc.def"],
    }
    admin.get(ANTWOORD, params={"q": "wat", "limit": "3"})
    assert dienst.requests[-1].path == "/search/v1/answer"
    assert dienst.requests[-1].query == {"q": ["wat"], "limit": ["3"], "processing": ["local"]}


@pytest.mark.parametrize(
    ("params", "veld"),
    [
        ({"q": ""}, "q"),
        ({"q": "x" * 301}, "q"),
        ({"q": "a", "limit": "101"}, "limit"),
        ({"q": "a", "soort": "mail"}, "soort"),
    ],
)
def test_ongeldige_invoer_bereikt_de_dienst_niet(admin: Any, dienst: Zoekdienst, params: Any, veld: str) -> None:
    r = admin.get(ZOEK, params=params)
    assert r.status_code == 422 and veld in r.text
    assert dienst.requests == []


def test_zonder_aanmelding_geen_toegang(client: Any) -> None:
    assert client.get(ZOEK, params={"q": "a"}).status_code == 401
    assert client.get(ANTWOORD, params={"q": "a"}).status_code == 401


@pytest.mark.parametrize(
    ("reply", "status", "verwacht"),
    [
        (Reply(403, {"code": "forbidden"}), 200, {"status": "onbekend", "reden": "leesrecht_geweigerd"}),
        (Reply(500, "storing"), 200, {"status": "onbekend", "reden": "bron_niet_beschikbaar", "detail": "http_500"}),
        (
            Reply(503, {"code": "dependency_unavailable", "details": {"reason": "zoeken_tijdslimiet"}}),
            200,
            {"status": "onbekend", "reden": "dependency_unavailable", "detail": "zoeken_tijdslimiet"},
        ),
        (Reply(409, {"code": "snapshot_changed"}), 409, "snapshot_changed"),
        (Reply(429, {"code": "rate_limited"}, {"Retry-After": "7"}), 429, "rate_limited"),
        (Reply(422, {"code": "vraag_zonder_zoekwoorden"}), 422, "vraag_zonder_zoekwoorden"),
    ],
)
def test_fouten_van_de_dienst(admin: Any, dienst: Zoekdienst, reply: Reply, status: int, verwacht: Any) -> None:
    dienst.antwoord = reply
    r = admin.get(ZOEK, params={"q": "a"})
    assert r.status_code == status, r.text
    if status == 200:
        assert r.json() == verwacht
    else:
        assert r.json()["code"] == verwacht
    if status == 429:
        assert r.headers["retry-after"] == "7"


def test_onbereikbaar_en_redirect_zijn_onbekend(admin: Any, dienst: Zoekdienst) -> None:
    dienst.redirect_to = "http://127.0.0.1:1/elders"
    assert admin.get(ZOEK, params={"q": "a"}).json() == {
        "status": "onbekend",
        "reden": "bron_niet_bereikbaar",
        "detail": "redirect_niet_gevolgd",
    }
    dienst.redirect_to = None
    dienst.stop()
    r = admin.get(ANTWOORD, params={"q": "a"}).json()
    assert r["status"] == "onbekend" and r["reden"] == "bron_niet_bereikbaar"
