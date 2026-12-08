"""Scherm Netwerk, kant van de Hub (S-P5-56; B10-001 t/m B10-006, EX33 schermdeel).

De nagebootste ``home-control-hub`` geeft de antwoordvormen van ``domains/network/router.py`` (``/devices``,
``/devices/{id}/history``, ``/dns/summary``, ``/dns/proposals``, ``/traffic``, ``/vpn/peers``, ``/tunnels``,
``/findings``, ``/findings/{id}/review``, ``/findings/{id}/proposals``) en controleert de Hub-JWT. Alleen simulators.
De nabootsing maskeert bewust níét voor een viewer: zo blijkt dat de Hub zelf ook maskeert.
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
from hub.routers.netwerk import APP_ID

pytestmark = pytest.mark.integration
NET = "/api/v1/netwerk"
HCH = "/integrations/v1/network"
APP = "44444444-4444-4444-8444-444444444444"
BEV = "55555555-5555-4555-8555-555555555555"
MAC = "aa:bb:cc:dd:ee:0f"
WAAR = "2026-12-08T10:00:00Z"
BRON = {"source_id": "netalertx", "status": "healthy", "reason_code": "ok", "observed_at": WAAR}
APPARAAT = {
    "id": APP, "mac": MAC, "mac_masked": False, "mac_randomized": False, "display_name": "Apparaat 1",
    "vendor": None, "classification": "onbekend", "status": "online", "ip_address": "192.0.2.10",
    "first_seen": WAAR, "last_seen": WAAR, "observed_at": WAAR, "source_id": "netalertx",
}  # fmt: skip
DNS_VOORSTEL = {
    "rule_kind": "toestaan", "pattern": "voorbeeld.test", "scope": "pilot", "reason": "Site werkt niet",
    "rollback_plan": "Regel weer verwijderen", "rollback_ttl_s": 3600,
}  # fmt: skip
MAATREGEL = {
    "maatregel": "firewall", "reason": "Onbekend apparaat", "rollback_plan": "Regel weer verwijderen",
    "rollback_ttl_s": 3600,
}  # fmt: skip
VOORSTEL = {
    "policy_change_id": "66666666-6666-4666-8666-666666666666", "finding_id": BEV, "status": "voorstel",
    "risk_class": "R2", "approval_required": True, "executable": False, "applied": False,
    "message_nl": "Tekstadvies zonder uitvoerbare actie.",
}  # fmt: skip
BEVINDING = {
    "id": BEV, "categorie": "nieuw_apparaat", "regel": "nieuw_apparaat", "ernst": "laag", "zekerheid": 0.6,
    "status": "open", "uitleg_nl": "Er is een nieuw apparaat gezien.",
    "bewijs": [{"soort": "regeltoets", "regel": "nieuw_apparaat", "onderwerp": APP, "mac": MAC}],
    "device_id": APP, "detected_by": "regel:nieuw_apparaat", "created_at": WAAR, "updated_at": WAAR,
}  # fmt: skip
NIET_INGESTELD = "Tailscale is nog niet als bron ingesteld of staat uit; stel het adres van de bron in (zie ADR-0019)."


class Netwerkdienst(FakeHTTP):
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
            return Reply(401, {"code": "unauthorized"})
        if claims["token_use"] != TOKEN_USE_USER:
            return Reply(401, {"code": "token_use_invalid"})
        self.claims.append(claims)
        if self.antwoord is not None:
            return self.antwoord
        m, p = seen.method, seen.path
        if (m, p) == ("GET", f"{HCH}/devices"):
            return Reply(200, {"items": [APPARAAT], "next_cursor": None, "source": BRON})
        if (m, p) == ("GET", f"{HCH}/devices/{APP}/history"):
            return Reply(200, {"items": [], "next_cursor": None, "device": APPARAAT, "events": [], "source": BRON})
        if (m, p) == ("GET", f"{HCH}/dns/summary"):
            return Reply(200, {"coverage": "volledig", "totals": {"queries": 10, "blocked": 2}, "note_nl": None})
        if (m, p) == ("GET", f"{HCH}/traffic"):
            return Reply(200, {"items": [], "next_cursor": None, "dns": {"label": "niet_beschikbaar"}})
        if (m, p) == ("GET", f"{HCH}/vpn/peers"):
            return Reply(501, {"code": "capability_unavailable", "message": NIET_INGESTELD,
                               "details": {"capability": "network.vpn.status.read"}, "trace_id": "t"})  # fmt: skip
        if (m, p) == ("GET", f"{HCH}/tunnels"):
            doel = {"ernst": "hoog", "doel": "hub", "doel_nl": "Hub", "hostnamen": ["beheer.voorbeeld.test"]}
            return Reply(200, {"source": BRON, "items": [{"id": "t1", "findings": [doel], "observed_at": WAAR}]})
        if (m, p) == ("GET", f"{HCH}/findings"):
            return Reply(200, {"items": [BEVINDING], "next_cursor": None})
        if (m, p) == ("POST", f"{HCH}/dns/proposals"):
            return Reply(202, {**VOORSTEL, "finding_id": None})
        if (m, p) == ("POST", f"{HCH}/findings/{BEV}/review"):
            return Reply(200, {**BEVINDING, "status": "onterecht"})
        if (m, p) == ("POST", f"{HCH}/findings/{BEV}/proposals"):
            return Reply(202, VOORSTEL)
        return Reply(404, {"code": "not_found"})


@pytest.fixture
def dienst(admin: Any, app: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Netwerkdienst]:
    bron = Netwerkdienst(app.state.keyring().jwt_signing.public_key())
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
                        "poorten": [{"container_poort": 30420, "host_poort": bron.port, "protocol": "tcp"}],
                    }
                ],
            },
        )
        yield bron
    finally:
        bron.stop()


LEESPADEN = ("/apparaten", f"/apparaten/{APP}/historie", "/dns", "/verkeer", "/vpn", "/tunnels", "/bevindingen")


def test_niet_gekoppeld_is_onbekend_op_elk_tabblad_nooit_een_500(admin: Any) -> None:
    for pad in LEESPADEN:
        r = admin.get(NET + pad)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "onbekend" and r.json()["reden"] == "bron_niet_gekoppeld"
    r = admin.post(f"{NET}/dns/voorstellen", json=DNS_VOORSTEL, headers=idem())
    assert r.status_code == 200 and r.json()["status"] == "onbekend"


def test_lezen_geeft_echte_paden_en_gebruikerscontext_door(admin: Any, dienst: Netwerkdienst) -> None:
    r = admin.get(f"{NET}/apparaten", params={"status": "online", "nieuw_sinds": "2026-12-01T00:00:00Z", "limit": 5})
    body = r.json()
    assert body["status"] == "ok" and body["resultaat"]["items"][0]["mac"] == MAC  # admin ziet het volledige adres
    assert body["resultaat"]["items"][0]["classification"] == "onbekend"
    gevraagd = dienst.requests[-1]
    assert (
        gevraagd.path == f"{HCH}/devices"
        and gevraagd.query["status"] == ["online"]
        and gevraagd.query["limit"] == ["5"]
    )
    assert gevraagd.query["nieuw_sinds"] == ["2026-12-01T00:00:00+00:00"]
    for pad in ("/dns", "/verkeer", f"/apparaten/{APP}/historie", "/tunnels", "/bevindingen"):
        assert admin.get(NET + pad).json()["status"] == "ok"
    assert all(c["aud"] == APP_ID and c["roles"] == ["admin"] for c in dienst.claims)


def test_200_met_onverwachte_vorm_is_onbekend_ongeldig_antwoord(admin: Any, dienst: Netwerkdienst) -> None:
    dienst.antwoord = Reply(200, {"mutaties_op_nas": []})
    for pad in LEESPADEN:
        body = admin.get(NET + pad).json()
        assert body["status"] == "onbekend" and body["reden"] == "ongeldig_antwoord", pad


def test_501_wordt_niet_beschikbaar_met_de_reden_uit_het_antwoord(admin: Any, dienst: Netwerkdienst) -> None:
    body = admin.get(f"{NET}/vpn").json()
    assert body["status"] == "niet_beschikbaar" and body["reden"] == NIET_INGESTELD
    assert body["capability"] == "network.vpn.status.read"


def test_viewer_ziet_nooit_een_volledig_mac_of_tunnelhostnaam(admin: Any, app: Any, dienst: Netwerkdienst) -> None:
    make_user(admin, "lezer", "viewer")
    with login_as(app, "lezer") as c:
        lijst = c.get(f"{NET}/apparaten").json()
        hist = c.get(f"{NET}/apparaten/{APP}/historie").json()
        bev = c.get(f"{NET}/bevindingen").json()
        tun = c.get(f"{NET}/tunnels").json()
    for antwoord in (lijst, hist, bev, tun):
        assert MAC not in str(antwoord) and "beheer.voorbeeld.test" not in str(antwoord)
    assert lijst["resultaat"]["items"][0]["mac"] == "**:**:**:**:**:0f"
    assert dienst.claims[-1]["roles"] == ["viewer"]


@pytest.mark.parametrize("rol", ["viewer", "kind"])
def test_schrijven_403_voor_viewer_en_kind_zonder_dienstaanroep(
    admin: Any, app: Any, dienst: Netwerkdienst, rol: str
) -> None:
    make_user(admin, "lezer", rol)
    with login_as(app, "lezer") as c:
        for pad, body in (
            ("/dns/voorstellen", DNS_VOORSTEL),
            (f"/bevindingen/{BEV}/markering", {"status": "onterecht"}),
            (f"/bevindingen/{BEV}/voorstellen", MAATREGEL),
        ):
            assert c.post(NET + pad, json=body, headers=idem()).status_code == 403
        if rol == "kind":
            assert all(c.get(NET + pad).status_code == 403 for pad in LEESPADEN)
    assert dienst.requests == []


def test_anoniem_krijgt_401(app: Any) -> None:
    from fastapi.testclient import TestClient

    with TestClient(app) as anoniem:
        assert anoniem.get(f"{NET}/apparaten").status_code == 401


def test_voorstellen_met_idempotency_audit_en_herhaling(admin: Any, app: Any, dienst: Netwerkdienst) -> None:
    sleutel = idem()
    r = admin.post(f"{NET}/bevindingen/{BEV}/voorstellen", json=MAATREGEL, headers=sleutel)
    res = r.json()["resultaat"]
    assert r.status_code == 200 and res["applied"] is False and res["approval_required"] is True
    herhaald = admin.post(f"{NET}/bevindingen/{BEV}/voorstellen", json=MAATREGEL, headers=sleutel)
    assert herhaald.headers["idempotent-replay"] == "true"
    posts = [q for q in dienst.requests if q.method == "POST"]
    assert len(posts) == 1 and posts[0].headers["idempotency-key"] == sleutel["Idempotency-Key"]
    assert admin.post(f"{NET}/dns/voorstellen", json=DNS_VOORSTEL, headers=idem()).json()["status"] == "ok"
    m = admin.post(f"{NET}/bevindingen/{BEV}/markering", json={"status": "onterecht"}, headers=idem())
    assert m.json()["resultaat"]["status"] == "onterecht"
    with app.state.sessionmaker() as db:
        acties = [e.action for e in db.query(AuditEvent).all()]
    assert acties.count("netwerk.maatregel_voorgesteld") == 1
    assert "netwerk.dns_voorstel_aangevraagd" in acties and "netwerk.bevinding_gemarkeerd" in acties
    assert admin.post(f"{NET}/dns/voorstellen", json=DNS_VOORSTEL).status_code == 400  # zonder sleutel
    te_kort = {**DNS_VOORSTEL, "rollback_ttl_s": 1}
    assert admin.post(f"{NET}/dns/voorstellen", json=te_kort, headers=idem()).status_code == 422


def test_padtraversie_en_ongeldig_id_bereiken_de_dienst_niet(admin: Any, dienst: Netwerkdienst) -> None:
    for slecht in ("..%2F..%2Fconnector", "geen-uuid", "1%3Fx%3D1"):
        assert admin.get(f"{NET}/apparaten/{slecht}/historie").status_code in (404, 422)
        r = admin.post(f"{NET}/bevindingen/{slecht}/markering", json={"status": "onterecht"}, headers=idem())
        assert r.status_code in (404, 422)
    assert admin.get(f"{NET}/apparaten", params={"nieuw_sinds": "2026-12-01T00:00:00"}).status_code == 422
    assert dienst.requests == []


def test_beleidsweigering_geeft_echte_reden_door(admin: Any, dienst: Netwerkdienst) -> None:
    reden = "Een heel topdomein blokkeren is niet toegestaan."
    dienst.antwoord = Reply(403, {"code": "forbidden", "message": reden, "details": {"reason": "heel_topdomein"}})
    r = admin.post(f"{NET}/dns/voorstellen", json=DNS_VOORSTEL, headers=idem())
    assert r.status_code == 403
    assert reden in r.text and "voor jouw rol" not in r.text


@pytest.mark.parametrize(
    ("reply", "status"),
    [(Reply(403, {"code": "forbidden"}), 403), (Reply(404, {"code": "not_found"}), 404), (Reply(500, "storing"), 200)],
)
def test_fouten_bij_schrijven_worden_nooit_succes(
    admin: Any, app: Any, dienst: Netwerkdienst, reply: Reply, status: int
) -> None:
    dienst.antwoord = reply
    r = admin.post(f"{NET}/bevindingen/{BEV}/voorstellen", json=MAATREGEL, headers=idem())
    assert r.status_code == status
    if status == 200:
        assert r.json()["status"] == "onbekend"
    with app.state.sessionmaker() as db:
        assert not [e for e in db.query(AuditEvent).all() if e.action.startswith("netwerk.")]


def test_dienst_5xx_onbereikbaar_of_redirect_is_onbekend(admin: Any, dienst: Netwerkdienst) -> None:
    dienst.antwoord = Reply(503, {"code": "dependency_unavailable"})
    r = admin.get(f"{NET}/dns").json()
    assert r["status"] == "onbekend" and r["detail"] == "http_503"
    dienst.antwoord = None
    dienst.redirect_to = "http://127.0.0.1:1/elders"
    r = admin.get(f"{NET}/apparaten").json()
    assert r["status"] == "onbekend" and r["detail"] == "redirect_niet_gevolgd"
    dienst.redirect_to = None
    dienst.stop()
    for pad in LEESPADEN:
        assert admin.get(NET + pad).json()["reden"] == "bron_niet_bereikbaar"
