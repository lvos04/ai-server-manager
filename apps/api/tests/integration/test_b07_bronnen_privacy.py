"""Bronnen en rechten, indexstatus en privacy (S-P5-58; B07-001/002/006, EX43/EX44 schermdeel, kant van de Hub).

De nagebootste ``zoeken-en-persoonlijke-ai`` heeft de vorm van haar OpenAPI (``/search/v1/sources``, ``…/consent``,
``…/revoke``, ``…/runs``, ``/reindex``, ``/privacy/report``) en controleert de Hub-JWT. Alleen simulators.
"""

from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from conftest import idem, login_as, make_user
from fakes.fake_http import FakeHTTP, Reply, Seen

from hub import registry
from hub.keys import TOKEN_USE_USER
from hub.models import AuditEvent, Service
from hub.routers.zoekbronnen import APP_ID

pytestmark = pytest.mark.integration
BRON = "11111111-1111-4111-8111-111111111111"
ZOEK = "/api/v1/zoeken"
TOESTEMMING = {"scopes": ["files.read"], "consent_text_version": "1", "bevestiging": True}


def _bron(status: str = "concept", docs: int = 0) -> dict[str, Any]:
    return {
        "id": BRON, "kind": "files", "name": "Documenten", "status": status, "scopes": [],
        "available_scopes": ["files.read"],
        "derived": {"documenten": docs, "chunks": 0, "embeddings": 0, "transcripten": 0},
        "consent": None, "data_leaves_nas": False,
    }  # fmt: skip


class Zoekdienst(FakeHTTP):
    def __init__(self, publiek: Any) -> None:
        super().__init__()
        self.publiek = publiek
        self.claims: list[dict[str, Any]] = []
        self.antwoord: Reply | None = None
        self.resterend = 0
        self.run_status = "succeeded"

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
        m, p = seen.method, seen.path
        if (m, p) == ("GET", "/search/v1/sources"):
            return Reply(200, {"items": [_bron()], "next_cursor": None, "observed_at": "2026-12-08T10:00:00Z"})
        if (m, p) == ("GET", f"/search/v1/sources/{BRON}/runs"):
            return Reply(200, {"items": [], "next_cursor": None, "laatste_indexrun": None})
        if (m, p) == ("GET", "/search/v1/privacy/report"):
            return Reply(200, {"bronnen": [], "zoekgeschiedenis_bewaard": 0, "observed_at": "2026-12-08T10:00:00Z"})
        if (m, p) == ("GET", "/search/v1/consent-text"):
            return Reply(200, {"version": "1", "text_nl": "Tekst", "scopes": {}, "scopes_per_kind": {}})
        if (m, p) == ("POST", f"/search/v1/sources/{BRON}/consent"):
            return Reply(200, _bron("active"))
        if (m, p) == ("POST", f"/search/v1/sources/{BRON}/revoke"):
            na = {"documenten": self.resterend, "chunks": 0, "embeddings": 0, "transcripten": 0}
            ok = self.run_status == "succeeded"
            run = {
                "id": "22222222-2222-4222-8222-222222222222", "kind": "purge", "status": self.run_status,
                "counts": {"verwijderd": {"documenten": 4, "chunks": 9, "embeddings": 0, "transcripten": 0}},
                "verification": {"na_verwijderen": na, "leeg": ok}, "error_code": None if ok else "purge_onvolledig",
            }  # fmt: skip
            return Reply(200, {"bron": _bron("revoked", self.resterend), "opschonen": run})
        if (m, p) == ("POST", "/search/v1/reindex"):
            return Reply(
                202, {"run": {"id": "33333333-3333-4333-8333-333333333333", "status": "running"}, "nieuw": True}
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


def test_niet_gekoppeld_is_onbekend_nooit_een_500(admin: Any) -> None:
    for pad in (
        f"{ZOEK}/bronnen",
        f"{ZOEK}/privacy",
        f"{ZOEK}/bronnen/{BRON}/runs",
        f"{ZOEK}/bronnen/toestemmingstekst",
    ):
        r = admin.get(pad)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "onbekend" and r.json()["reden"] == "bron_niet_gekoppeld"
    r = admin.post(f"{ZOEK}/bronnen/{BRON}/toestemming", json=TOESTEMMING, headers=idem())
    assert r.status_code == 200 and r.json()["reden"] == "bron_niet_gekoppeld"


def test_lezen_geeft_de_gebruikerscontext_door(admin: Any, app: Any, dienst: Zoekdienst) -> None:
    lijst = admin.get(f"{ZOEK}/bronnen").json()
    assert lijst["status"] == "ok" and lijst["resultaat"]["items"][0]["status"] == "concept"
    assert admin.get(f"{ZOEK}/bronnen/{BRON}/runs").json()["status"] == "ok"
    assert admin.get(f"{ZOEK}/privacy").json()["status"] == "ok"
    make_user(admin, "kind", "kind")
    with login_as(app, "kind") as kind:
        assert kind.get(f"{ZOEK}/bronnen").json()["status"] == "ok"
    assert [c["roles"] for c in dienst.claims] == [["admin"]] * 3 + [["kind"]]
    assert all(c["aud"] == APP_ID and c["exp"] - c["iat"] <= 120 for c in dienst.claims)


def test_padtraversie_en_ongeldig_id_bereiken_de_dienst_niet(admin: Any, dienst: Zoekdienst) -> None:
    for slecht in ("..%2F..%2Fconnector", "geen-uuid", "1%3Fx%3D1"):
        assert admin.get(f"{ZOEK}/bronnen/{slecht}/runs").status_code in (404, 422)
        assert admin.post(f"{ZOEK}/bronnen/{slecht}/herindexeren", headers=idem()).status_code in (404, 422)
    assert dienst.requests == []


def test_toestemming_geven_met_idempotency_audit_en_herhaling(admin: Any, app: Any, dienst: Zoekdienst) -> None:
    sleutel = idem()
    r = admin.post(f"{ZOEK}/bronnen/{BRON}/toestemming", json=TOESTEMMING, headers=sleutel)
    assert r.status_code == 200 and r.json()["resultaat"]["status"] == "active"
    herhaald = admin.post(f"{ZOEK}/bronnen/{BRON}/toestemming", json=TOESTEMMING, headers=sleutel)
    assert herhaald.headers["idempotent-replay"] == "true"
    posts = [q for q in dienst.requests if q.method == "POST"]
    assert len(posts) == 1 and posts[0].headers["idempotency-key"] == sleutel["Idempotency-Key"]
    with app.state.sessionmaker() as db:
        acties = [e.action for e in db.query(AuditEvent).all()]
    assert acties.count("zoeken.toestemming_gegeven") == 1
    assert admin.post(f"{ZOEK}/bronnen/{BRON}/toestemming", json=TOESTEMMING).status_code == 400  # zonder sleutel
    slecht = {**TOESTEMMING, "bevestiging": False}
    assert admin.post(f"{ZOEK}/bronnen/{BRON}/toestemming", json=slecht, headers=idem()).status_code == 422


@pytest.mark.parametrize("rol", ["viewer", "kind"])
def test_viewer_en_kind_krijgen_403_en_de_dienst_wordt_niet_geraakt(
    admin: Any, app: Any, dienst: Zoekdienst, rol: str
) -> None:
    make_user(admin, "lezer", rol)
    with login_as(app, "lezer") as c:
        for pad, body in (
            (f"{ZOEK}/bronnen/{BRON}/toestemming", TOESTEMMING),
            (f"{ZOEK}/bronnen/{BRON}/intrekken", {}),
            (f"{ZOEK}/bronnen/{BRON}/herindexeren", None),
        ):
            assert c.post(pad, json=body, headers=idem()).status_code == 403
    assert dienst.requests == []


def test_ex44_intrekken_geeft_de_teruggelezen_aantallen_van_de_dienst(admin: Any, dienst: Zoekdienst) -> None:
    r = admin.post(f"{ZOEK}/bronnen/{BRON}/intrekken", json={"reden": "niet meer nodig"}, headers=idem())
    o = r.json()["opschoning"]
    assert o["gecontroleerd"] is True and o["resterende_documenten"] == 0 and o["verwijderd"]["documenten"] == 4


def test_ex44_resterend_of_mislukte_run_is_nooit_gecontroleerd(admin: Any, dienst: Zoekdienst) -> None:
    dienst.resterend, dienst.run_status = 2, "failed"
    o = admin.post(f"{ZOEK}/bronnen/{BRON}/intrekken", json={}, headers=idem()).json()["opschoning"]
    assert o["gecontroleerd"] is False and o["resterende_documenten"] == 2 and o["fout"] == "purge_onvolledig"


def test_ex44_dienst_zonder_aantallen_geeft_geen_nul_uit_eigen_aanname(admin: Any, dienst: Zoekdienst) -> None:
    dienst.antwoord = Reply(200, {"bron": _bron("revoked")})
    o = admin.post(f"{ZOEK}/bronnen/{BRON}/intrekken", json={}, headers=idem()).json()["opschoning"]
    assert o["gecontroleerd"] is False and o["resterende_documenten"] is None


def test_herindexeren_stuurt_alleen_de_bron_en_weigert_zonder_toestemming(admin: Any, dienst: Zoekdienst) -> None:
    r = admin.post(f"{ZOEK}/bronnen/{BRON}/herindexeren", headers=idem())
    assert r.status_code == 200 and r.json()["resultaat"]["run"]["status"] == "running"
    assert (
        dienst.requests[-1].path == "/search/v1/reindex"
        and dienst.requests[-1].body == f'{{"source_id":"{BRON}"}}'.encode()
    )
    dienst.antwoord = Reply(409, {"code": "geen_toestemming"})
    n = admin.post(f"{ZOEK}/bronnen/{BRON}/herindexeren", headers=idem())
    assert n.status_code == 409 and n.json()["code"] == "geen_toestemming"
    dienst.antwoord = Reply(501, {"code": "capability_unavailable"})
    assert admin.post(f"{ZOEK}/bronnen/{BRON}/herindexeren", headers=idem()).json()["reden"] == "capability_unavailable"


@pytest.mark.parametrize(
    ("reply", "status"),
    [(Reply(403, {"code": "forbidden"}), 403), (Reply(404, {"code": "not_found"}), 404), (Reply(500, "storing"), 200)],
)
def test_fouten_van_de_dienst_bij_schrijven_worden_nooit_succes(
    admin: Any, app: Any, dienst: Zoekdienst, reply: Reply, status: int
) -> None:
    dienst.antwoord = reply
    r = admin.post(f"{ZOEK}/bronnen/{BRON}/intrekken", json={}, headers=idem())
    assert r.status_code == status
    if status == 200:
        assert r.json()["status"] == "onbekend" and "opschoning" not in r.json()
    with app.state.sessionmaker() as db:
        assert not [e for e in db.query(AuditEvent).all() if e.action == "zoeken.toestemming_ingetrokken"]


def test_dienst_onbereikbaar_of_redirect_is_onbekend(admin: Any, dienst: Zoekdienst) -> None:
    dienst.redirect_to = "http://127.0.0.1:1/elders"
    r = admin.get(f"{ZOEK}/bronnen").json()
    assert r["status"] == "onbekend" and r["detail"] == "redirect_niet_gevolgd"
    dienst.redirect_to = None
    dienst.stop()
    assert (
        admin.post(f"{ZOEK}/bronnen/{BRON}/intrekken", json={}, headers=idem()).json()["reden"]
        == "bron_niet_bereikbaar"
    )
