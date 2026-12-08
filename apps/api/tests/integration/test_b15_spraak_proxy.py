"""Spraak in de chat (S-P5-59; B15-001..B15-007, EX49, kant van de Hub).

De nagebootste ``zoeken-en-persoonlijke-ai`` heeft de antwoordvormen van ``search_ai/voice/router.py`` (S-P5-20/21/22):
sessies, getypte beurten, ``speech-turns`` (403 ``toestemming_ontbreekt`` en daarna 501 ``capability_unavailable``,
BG-06), intentie, bevestigen, uitspraak (audio/wav of 501) en toestemmingen. Alleen simulators.
"""

import hashlib
from collections.abc import Iterator
from typing import Any

import jwt
import pytest
from conftest import idem, login_as, make_user
from fakes.fake_http import FakeHTTP, Reply, Seen

from hub import registry
from hub.keys import TOKEN_USE_USER
from hub.models import AuditEvent, IdempotencyRecord, Service
from hub.routers.zoekbronnen import APP_ID

pytestmark = pytest.mark.integration
SES = "11111111-1111-4111-8111-111111111111"
TR = "22222222-2222-4222-8222-222222222222"
S = "/api/v1/spraak"
WAV = b"RIFF\x00\x00\x00\x00WAVEfmt "


class Spraakdienst(FakeHTTP):
    def __init__(self, publiek: Any) -> None:
        super().__init__()
        self.publiek = publiek
        self.claims: list[dict[str, Any]] = []
        self.antwoord: Reply | None = None
        self.tts = True
        self.toestemming = True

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
        if (m, p) == ("GET", "/voice/v1/status"):
            tts = "available" if self.tts else "capability_unavailable"
            return Reply(
                200, {"capabilities": {"typed_chat": "available", "stt": "capability_unavailable", "tts": tts}}
            )
        if (m, p) == ("GET", "/voice/v1/sessions"):
            return Reply(200, {"items": [], "next_cursor": None})
        if (m, p) == ("POST", "/voice/v1/sessions"):
            return Reply(201, {"id": SES, "status": "active", "input_mode": "push_to_talk"})
        if (m, p) == ("DELETE", f"/voice/v1/sessions/{SES}"):
            return Reply(200, {"id": SES, "verwijderd": True})
        if (m, p) == ("DELETE", f"/voice/v1/sessions/{SES}/transcripts"):
            return Reply(200, {"id": SES, "gewist": 2})
        if (m, p) == ("POST", f"/voice/v1/sessions/{SES}/turns"):
            return Reply(201, {"id": TR, "origin": "typed", "confirmed": True})
        if (m, p) == ("POST", f"/voice/v1/sessions/{SES}/speech-turns"):
            if not self.toestemming:
                return Reply(403, {"code": "toestemming_ontbreekt", "message": "Voor spraak is toestemming nodig."})
            return Reply(501, {"code": "capability_unavailable", "message": "Spraakherkenning is niet beschikbaar."})
        if (m, p) == ("POST", f"/voice/v1/sessions/{SES}/transcripts/{TR}/confirm"):
            return Reply(200, {"id": TR, "confirmed": True})
        if (m, p) == ("POST", f"/voice/v1/sessions/{SES}/transcripts/{TR}/intent"):
            return Reply(201, {"decision": "proposal", "proposal_ref": "/api/v1/actions/x", "intent_name": "herstart"})
        if (m, p) == ("POST", f"/voice/v1/sessions/{SES}/transcripts/{TR}/speech"):
            if not self.tts:
                return Reply(501, {"code": "capability_unavailable", "message": "Uitspraak is niet beschikbaar."})
            return Reply(200, WAV, {"Content-Type": "audio/wav"})
        if (m, p) == ("GET", "/voice/v1/consents"):
            return Reply(200, {"items": []})
        if (m, p) == ("POST", "/voice/v1/consents"):
            return Reply(201, {"id": TR, "kind": "microphone"})
        return Reply(404, {"code": "not_found"})


@pytest.fixture
def dienst(admin: Any, app: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Spraakdienst]:
    bron = Spraakdienst(app.state.keyring().jwt_signing.public_key())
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


def _audio(sleutel: dict[str, str] | None = None, data: bytes = b"\x01\x02" * 100) -> dict[str, Any]:
    return {"content": data, "headers": {**(sleutel or idem()), "Content-Type": "audio/webm"}}


def test_niet_gekoppeld_is_onbekend_nooit_een_500(admin: Any) -> None:
    for pad in (f"{S}/status", f"{S}/sessies", f"{S}/toestemmingen", f"{S}/sessies/{SES}/transcripten"):
        r = admin.get(pad)
        assert r.status_code == 200 and r.json()["status"] == "onbekend" and r.json()["reden"] == "bron_niet_gekoppeld"
    r = admin.post(f"{S}/sessies", json={"device_id": "tel", "input_mode": "push_to_talk"}, headers=idem())
    assert r.status_code == 200 and r.json()["reden"] == "bron_niet_gekoppeld"
    assert admin.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio()).json()["reden"] == "bron_niet_gekoppeld"
    assert admin.post(f"{S}/sessies/{SES}/transcripten/{TR}/uitspraak", headers=idem()).json()["status"] == "onbekend"


def test_lezen_geeft_gebruikerscontext_door_en_status_toont_tts(admin: Any, app: Any, dienst: Spraakdienst) -> None:
    st = admin.get(f"{S}/status").json()
    assert st["status"] == "ok" and st["resultaat"]["capabilities"]["stt"] == "capability_unavailable"
    assert admin.get(f"{S}/sessies").json()["status"] == "ok"
    assert admin.get(f"{S}/toestemmingen").json()["status"] == "ok"
    make_user(admin, "kijker", "viewer")
    with login_as(app, "kijker") as viewer:
        assert viewer.get(f"{S}/status").json()["status"] == "ok"
    assert [c["roles"] for c in dienst.claims] == [["admin"]] * 3 + [["viewer"]]
    assert all(c["aud"] == APP_ID and c["exp"] - c["iat"] <= 120 for c in dienst.claims)


def test_sessie_starten_met_idempotency_audit_en_herhaling(admin: Any, app: Any, dienst: Spraakdienst) -> None:
    sleutel, body = idem(), {"device_id": "telefoon", "input_mode": "push_to_talk"}
    r = admin.post(f"{S}/sessies", json=body, headers=sleutel)
    assert r.status_code == 200 and r.json()["resultaat"]["id"] == SES
    assert admin.post(f"{S}/sessies", json=body, headers=sleutel).headers["idempotent-replay"] == "true"
    posts = [q for q in dienst.requests if q.method == "POST"]
    assert len(posts) == 1 and posts[0].headers["idempotency-key"] == sleutel["Idempotency-Key"]
    with app.state.sessionmaker() as db:
        assert [e.action for e in db.query(AuditEvent).all()].count("spraak.sessie_gestart") == 1
    assert admin.post(f"{S}/sessies", json=body).status_code == 400  # zonder sleutel
    assert admin.post(f"{S}/sessies", json={**body, "extra": 1}, headers=idem()).status_code == 422


def test_ongeldig_sessie_id_bereikt_de_dienst_niet(admin: Any, dienst: Spraakdienst) -> None:
    for slecht in ("..%2F..%2Fconnector", "geen-uuid"):
        assert admin.get(f"{S}/sessies/{slecht}/transcripten").status_code in (404, 422)
        assert admin.delete(f"{S}/sessies/{slecht}", headers=idem()).status_code in (404, 422)
    assert dienst.requests == []


def test_kind_krijgt_403_en_de_dienst_wordt_niet_geraakt(admin: Any, app: Any, dienst: Spraakdienst) -> None:
    make_user(admin, "kleintje", "kind")
    with login_as(app, "kleintje") as kind:
        assert kind.get(f"{S}/status").status_code == 403
        assert kind.post(f"{S}/sessies", json={"device_id": "x"}, headers=idem()).status_code == 403
        assert kind.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio()).status_code == 403
    assert dienst.requests == []


def test_b15_wissen_van_eigen_sessie_en_transcripten_met_audit(admin: Any, app: Any, dienst: Spraakdienst) -> None:
    assert admin.delete(f"{S}/sessies/{SES}/transcripten", headers=idem()).json()["resultaat"]["gewist"] == 2
    assert admin.delete(f"{S}/sessies/{SES}", headers=idem()).json()["resultaat"]["verwijderd"] is True
    assert [(q.method, q.path) for q in dienst.requests] == [
        ("DELETE", f"/voice/v1/sessions/{SES}/transcripts"),
        ("DELETE", f"/voice/v1/sessions/{SES}"),
    ]
    with app.state.sessionmaker() as db:
        acties = [e.action for e in db.query(AuditEvent).all()]
    assert "spraak.transcripten_gewist" in acties and "spraak.sessie_verwijderd" in acties


def test_bg06_spraakbeurt_geeft_501_eerlijk_door_en_audio_wordt_niet_bewaard(
    admin: Any, app: Any, dienst: Spraakdienst
) -> None:
    audio = bytes(range(256)) * 4
    r = admin.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio(data=audio))
    j = r.json()
    assert r.status_code == 200 and j["status"] == "onbekend" and j["reden"] == "capability_unavailable"
    assert "Spraakherkenning" in j["melding_nl"]
    assert dienst.requests[-1].body == audio and dienst.requests[-1].headers["content-type"] == "audio/webm"
    with app.state.sessionmaker() as db:
        assert db.query(IdempotencyRecord).count() == 0  # niets gelukt: niets bewaard
        assert not [e for e in db.query(AuditEvent).all() if e.action == "spraak.spraakbeurt"]


def test_spraakbeurt_zonder_toestemming_is_403_met_code(admin: Any, dienst: Spraakdienst) -> None:
    dienst.toestemming = False
    r = admin.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio())
    assert r.status_code == 403 and r.json()["code"] == "toestemming_ontbreekt"


def test_spraakbeurt_vraagt_audio_content_type_en_geen_lege_body(admin: Any, dienst: Spraakdienst) -> None:
    r = admin.post(f"{S}/sessies/{SES}/spraakbeurten", content=b"x", headers={**idem(), "Content-Type": "text/plain"})
    assert r.status_code == 422
    assert admin.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio(data=b"")).status_code == 422
    assert dienst.requests == []


def test_v039_meer_dan_1_mib_is_413_voor_routering_en_de_dienst_ziet_niets(admin: Any, dienst: Spraakdienst) -> None:
    r = admin.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio(data=b"\x00" * (1024 * 1024 + 1)))
    assert r.status_code == 413 and r.json()["code"] == "payload_too_large"
    assert dienst.requests == []
    assert admin.post(f"{S}/sessies/{SES}/spraakbeurten", **_audio(data=b"\x00" * 4096)).status_code == 200


def test_beurt_bevestigen_en_intentie_geven_een_voorstel_door_nooit_uitvoering(
    admin: Any, dienst: Spraakdienst
) -> None:
    assert admin.post(f"{S}/sessies/{SES}/beurten", json={"text": "herstart de app"}, headers=idem()).status_code == 200
    assert admin.post(f"{S}/sessies/{SES}/transcripten/{TR}/bevestigen", headers=idem()).json()["resultaat"][
        "confirmed"
    ]
    r = admin.post(f"{S}/sessies/{SES}/transcripten/{TR}/intentie", headers=idem()).json()["resultaat"]
    assert r["decision"] == "proposal" and r["proposal_ref"].startswith("/api/v1/actions/")
    assert not [q for q in dienst.requests if "/actions" in q.path]  # de Hub voert niets uit


def test_uitspraak_geeft_audio_door_zonder_bewaren(admin: Any, app: Any, dienst: Spraakdienst) -> None:
    sleutel = idem()
    r = admin.post(f"{S}/sessies/{SES}/transcripten/{TR}/uitspraak", headers=sleutel)
    assert r.status_code == 200 and r.content == WAV and r.headers["content-type"] == "audio/wav"
    assert r.headers["cache-control"] == "no-store"
    assert dienst.requests[-1].headers["idempotency-key"] == sleutel["Idempotency-Key"]
    with app.state.sessionmaker() as db:
        assert db.query(IdempotencyRecord).count() == 0
        assert [e.action for e in db.query(AuditEvent).all()].count("spraak.uitspraak") == 1


def test_uitspraak_zonder_tts_is_onbekend_met_reden_501(admin: Any, dienst: Spraakdienst) -> None:
    dienst.tts = False
    r = admin.post(f"{S}/sessies/{SES}/transcripten/{TR}/uitspraak", headers=idem())
    assert r.status_code == 200 and r.json()["status"] == "onbekend" and r.json()["reden"] == "capability_unavailable"
    assert "Uitspraak" in r.json()["melding_nl"]


def test_toestemming_geven_valideert_en_de_dienst_antwoordt(admin: Any, dienst: Spraakdienst) -> None:
    body = {"device_id": "tel", "kind": "microphone", "consent_text_version": "b15-2026-12", "bevestiging": True}
    assert admin.post(f"{S}/toestemmingen", json=body, headers=idem()).json()["resultaat"]["kind"] == "microphone"
    assert admin.post(f"{S}/toestemmingen", json={**body, "bevestiging": False}, headers=idem()).status_code == 422
    dienst.antwoord = Reply(409, {"code": "toestemmingstekst_verouderd", "message": "Toon de huidige tekst."})
    r = admin.post(f"{S}/toestemmingen", json=body, headers=idem())
    assert r.status_code == 409 and r.json()["code"] == "toestemmingstekst_verouderd"


@pytest.mark.parametrize(("reply", "status"), [(Reply(404, {"code": "not_found"}), 404), (Reply(500, "storing"), 200)])
def test_fouten_van_de_dienst_worden_nooit_succes(
    admin: Any, app: Any, dienst: Spraakdienst, reply: Reply, status: int
) -> None:
    dienst.antwoord = reply
    r = admin.delete(f"{S}/sessies/{SES}", headers=idem())
    assert r.status_code == status
    if status == 200:
        assert r.json()["status"] == "onbekend"
    with app.state.sessionmaker() as db:
        assert not [e for e in db.query(AuditEvent).all() if e.action == "spraak.sessie_verwijderd"]


def test_dienst_onbereikbaar_of_redirect_is_onbekend(admin: Any, dienst: Spraakdienst) -> None:
    dienst.redirect_to = "http://127.0.0.1:1/elders"
    r = admin.get(f"{S}/status").json()
    assert r["status"] == "onbekend" and r["detail"] == "redirect_niet_gevolgd"
    dienst.redirect_to = None
    dienst.stop()
    assert admin.get(f"{S}/status").json()["reden"] == "bron_niet_bereikbaar"


def test_b15_transcripttekst_staat_nooit_in_idempotency_record(admin: Any, app: Any, dienst: Spraakdienst) -> None:
    geheim = "GEHEIME-TRANSCRIPTTEKST-7731"
    dienst.antwoord = Reply(
        201,
        {"id": TR, "text": geheim, "answer": geheim, "citations": [geheim], "message_nl": geheim, "decision": "answer"},
    )
    r = admin.post(f"{S}/sessies/{SES}/beurten", json={"text": geheim}, headers=idem())
    assert geheim in r.text  # de gebruiker krijgt de tekst wel
    r = admin.post(f"{S}/sessies/{SES}/transcripten/{TR}/intentie", headers=idem())
    assert geheim in r.text
    dienst.antwoord = None
    assert admin.delete(f"{S}/sessies/{SES}", headers=idem()).status_code == 200
    with app.state.sessionmaker() as db:
        rijen = db.query(IdempotencyRecord).all()
        assert len(rijen) == 3 and not [x for x in rijen if geheim in str(x.response_body)]
        assert any(x.response_body["resultaat"].get("id") == TR for x in rijen)
        # N-1: de bodyhash is een HMAC met de hostsleutel, niet de kale sha256 (offline te raden bij korte zinnen)
        kaal = hashlib.sha256(
            f"{S}/sessies/{SES}/beurten\n".encode() + b'{"text":"' + geheim.encode() + b'"}'
        ).hexdigest()
        assert all(x.request_hash != kaal for x in rijen)
