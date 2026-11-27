"""MSO-acties via de Hub met native goedkeuring, ondertekende toepassing en onafhankelijke teruglezing."""

from __future__ import annotations

import json
import secrets
import uuid

import pytest
from actiehelpers import ALLE_BESLUITEN, haal, hashes, keur_goed, stel_voor, voer_uit
from apps.api.tests.integration.test_adapterkoppelingen import PEER, ROUTE, URL, wissel_catalogusinstallatie
from apps.api.tests.integration.test_adapterkoppelingen import doel as doel
from apps.api.tests.integration.test_adapterkoppelingen import onderbreek_inventaris as onderbreek_inventaris
from asm_policy import execreq
from asm_policy.canonical import canonical_sha256
from backupfixtures import groene_appmetingen
from conftest import idem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from hub import outbound
from hub.actions import blokkades, mso, service
from hub.models import AuditEvent, OutboxEvent, VaultSecret
from hub.onboarding.gates import GateInputs
from hub.timeutil import utcnow

pytestmark = [pytest.mark.integration, pytest.mark.parametrize("doel", [mso.APP_ID], indirect=True)]
TARGET = {"app_id": mso.APP_ID, "change_id": 17}


class MsoBron:
    def __init__(self, beleidssleutel):
        self.key = "mso_mk_" + uuid.uuid4().hex + "_" + secrets.token_urlsafe(32)
        self.beleidssleutel = beleidssleutel
        self.getekend = []
        self.staat = "preview"
        self.actie = mso.SAB
        self.meetwaarde = 1
        self.nieuw = 2
        self.modus = ""
        self.koppeling = ""
        self.verzoeken: list[str] = []
        self.postkeys: list[uuid.UUID] = []

    def wijziging(self):
        sab = self.actie == mso.SAB
        op = {"path": "servers/proef/priority" if sab else "pref:dl_limit", "before": 1, "after": self.nieuw}
        bron = {"target": "sabnzbd" if sab else "qbittorrent", "risk": "toestemming_nodig", "ops": [op]}
        ph = canonical_sha256(bron)
        if self.staat == "applied":
            op.update(
                observed_before=1, observed_after=self.meetwaarde, checked_at="2026-01-02T01:00:00Z", result="toegepast"
            )
            if self.modus == "afwijkend_begin":
                op["observed_before"] = 7
            if self.modus == "ongeldige_meettijd":
                op["checked_at"] = "onbekend"
        return {
            **bron,
            "id": 17,
            "status": self.staat,
            "preview_hash": ph,
            "resource_etag": ph if self.staat != "applied" else canonical_sha256(self.meetwaarde),
        }

    def toepassen(self, verzoek):
        if "signature" not in verzoek:
            return 422, {"code": "validation_error"}
        if not execreq.verify_signature(verzoek, [self.beleidssleutel]):
            return 401, {"code": "unauthorized"}
        self.getekend.append(verzoek)
        if self.modus == "apply":
            self.nieuw += 1
        if verzoek["proposal"]["parameters"]["expected_preview_hash"] != self.wijziging()["preview_hash"]:
            return 409, {"code": "preview_changed"}
        assert self.staat == "approved"
        self.meetwaarde, self.staat = self.nieuw, "applied"
        row = self.wijziging()
        op = row["ops"][0]
        return 200, {
            "change_id": row["id"],
            "status": row["status"],
            "preview_hash": row["preview_hash"],
            "resource_etag": row["resource_etag"],
            "before_hash": canonical_sha256([op["observed_before"]]),
            "after_hash": canonical_sha256([op["observed_after"]]),
            "readback": {"verified": True, "results": [op["result"]]},
        }

    def request(self, base, method, path, *, headers, policy, query, json_body, max_bytes):
        assert base == URL
        if path == "/connector/v1/apply":
            assert set(headers) == {"Idempotency-Key"}
        else:
            assert headers["X-Api-Key"] == self.key
        assert policy.allowed_peer_addresses == frozenset({PEER}) and not policy.allow_loopback
        assert "Authorization" not in headers and "Cookie" not in headers
        self.verzoeken.append(method + " " + path)
        cid = f"{len(self.verzoeken):012x}"
        status = 200
        if method == "GET" and path == "/api/v1/changes":
            assert query == {"status": "preview", "limit": "500"} and json_body is None
            body = {"items": [self.wijziging()] if self.staat == "preview" else []}
        elif method == "GET" and path == "/api/v1/changes/17":
            assert json_body is None
            body = self.wijziging()
            if self.staat == "applied" and self.modus == "onzekere_readback":
                body["status"] = "applying"
            if self.staat == "applied" and self.modus == "afwijkende_meting":
                body["ops"][0]["observed_after"] = self.nieuw + 1
            if self.staat == "applied" and self.modus == "afwijkende_etag":
                body["resource_etag"] = body["preview_hash"]
        else:
            assert path in ("/api/v1/changes/17/approve", "/connector/v1/apply") and method == "POST"
            key = uuid.UUID(headers["Idempotency-Key"])
            assert key not in self.postkeys
            self.postkeys.append(key)
            if path == "/connector/v1/apply":
                status, body = self.toepassen(json_body)
            else:
                assert set(headers) == {"X-Api-Key", "Idempotency-Key"} and set(json_body) == {"expected_preview_hash"}
                if self.modus == "approve":
                    self.nieuw += 1
                if self.modus == "alleen_lezen":
                    status, body = 403, {"code": "forbidden", "correlation_id": cid}
                elif json_body["expected_preview_hash"] != self.wijziging()["preview_hash"]:
                    status, body = 409, {"code": "preview_changed", "correlation_id": cid}
                else:
                    assert self.staat == "preview"
                    self.staat = "approved"
                    body = self.wijziging()
        return outbound.Response(status, json.dumps(body).encode(), {"x-correlation-id": cid})

    def voorstel(self, admin, *, risk_claim="R0", **velden):
        lijst = admin.get(f"{ROUTE}/{self.koppeling}/mso-wijzigingen")
        assert lijst.status_code == 200
        assert len(lijst.json()["items"]) == 1
        w = lijst.json()["items"][0]
        r = stel_voor(
            admin,
            w["action_id"],
            TARGET,
            {"expected_preview_hash": w["preview_hash"]},
            risk_claim=risk_claim,
            adapter_link_id=self.koppeling,
            **velden,
        )
        assert r.status_code == 201, r.text
        assert r.json()["risk_class"] == "R2"
        return r.json()


@pytest.fixture
def bron(admin, app, doel, monkeypatch):
    bron = MsoBron(app.state.keyring().policy_signing.public_key())
    monkeypatch.setattr(outbound, "request", bron.request)
    now = utcnow()
    metingen = GateInputs(
        decisions=ALLE_BESLUITEN,
        pools_state={"status": "ok", "data": [{"naam": "proef", "gezond": True, "status": "ONLINE"}]},
        eigen_backup={"finished_at": now},
        eigen_backup_max_age_seconds=3600,
        executor_gekoppeld=True,
        extern_backup={"status": "ok"},
        app_bronnen=groene_appmetingen(now),
    )
    monkeypatch.setattr(blokkades, "gate_inputs", lambda *_: metingen)
    koppeling = admin.post(ROUTE, json=doel, headers=idem())
    assert koppeling.status_code == 201
    bron.koppeling = koppeling.json()["id"]
    pad = f"{ROUTE}/{bron.koppeling}/mso-actiesleutel"
    antwoord = admin.put(
        pad, headers={**idem(), "X-Adapter-Credential": bron.key, "If-Match": koppeling.headers["etag"]}
    )
    assert antwoord.status_code == 200
    return bron


@pytest.mark.parametrize("actie", [mso.SAB, mso.QB])
def test_gebonden_uitvoering_readback_en_herhaling(admin, app, bron, actie):
    bron.actie = actie
    voor = bron.meetwaarde
    v = bron.voorstel(admin)
    assert v["resource_etag"] == bron.wijziging()["preview_hash"]
    assert bron.postkeys == [] and bron.meetwaarde == voor
    goed = keur_goed(admin, v)
    assert goed.status_code == 200, goed.text
    assert goed.json()["goedkeuring"]["resource_etag"] == v["resource_etag"]
    headers = idem()
    pad = f"/api/v1/actions/{v['request_id']}/execute"
    r = admin.post(pad, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "uitgevoerd" and r.json()["resultaat"]["readback"]["status"] == "applied"
    assert bron.verzoeken[-3:] == [
        "POST /api/v1/changes/17/approve",
        "POST /connector/v1/apply",
        "GET /api/v1/changes/17",
    ]
    aantal = len(bron.verzoeken)
    replay = admin.post(pad, headers=headers)
    assert replay.headers["Idempotent-Replay"] == "true" and replay.json() == r.json()
    assert len(bron.verzoeken) == aantal and bron.meetwaarde == 2 and len(bron.postkeys) == 2
    (verzoek,) = bron.getekend
    params = {"expected_preview_hash": v["resource_etag"]}
    assert verzoek["proposal"]["parameters"] == params and verzoek["proposal"]["target"] == TARGET
    assert verzoek["approval"]["action_scope"] == execreq.action_scope(actie, TARGET, params)
    assert verzoek["proposal"]["expected_version"] == verzoek["approval"]["preview_hash"] == v["resource_etag"]
    terug = admin.get(f"/api/v1/actions/{v['request_id']}/open-in-mso", follow_redirects=False)
    assert terug.status_code == 303 and terug.headers["location"] == URL + "/automatisering?tab=wijzigingen&change=17"
    with app.state.sessionmaker() as db:
        audit = db.scalars(select(AuditEvent.details).where(AuditEvent.action == "action.execution.succeeded")).one()
        journaal = db.scalars(select(OutboxEvent.payload).where(OutboxEvent.event_type == "action.run.succeeded")).one()
    assert audit["mso_correlation_ids"] == r.json()["resultaat"]["mso_correlation_ids"]
    assert journaal["mso_correlation_ids"] == audit["mso_correlation_ids"]
    assert set(audit["mso_correlation_ids"]) == {"approve", "apply", "readback"}
    assert bron.key not in repr((audit, v, r.json()))


@pytest.mark.parametrize(("claim", "claim_voor_mso"), [("R0", "R0"), ("onbekend", None)])
def test_mso_ondertekent_getoonde_voorsteltekst_en_herkende_claim(admin, app, bron, claim, claim_voor_mso):
    markering = uuid.uuid4().hex
    v = bron.voorstel(
        admin,
        risk_claim=claim,
        reason=f"Limiet bijstellen voor Bearer {markering}",
        evidence_ids=["meting-voor", f"https://bewijs.invalid/meting?token={markering}", "meting-na"],
    )
    assert v["reason"] == "Limiet bijstellen voor Bearer ***"
    assert v["evidence_ids"] == ["meting-voor", "https://bewijs.invalid/meting?token=***", "meting-na"]
    assert v["risk_claim"] == claim and v["risk_claim_genegeerd"]
    assert voer_uit(admin, v).json()["code"] == "goedkeuring_nodig" and not bron.postkeys
    assert keur_goed(admin, v).status_code == 200
    assert voer_uit(admin, v).status_code == 200

    (verzoek,) = bron.getekend
    voorstel = verzoek["proposal"]
    assert verzoek["policy_decision"]["risk_class"] == verzoek["approval"]["risk_class"] == "R2"
    assert voorstel["risk_claim"] == claim_voor_mso
    bevat_markering = markering in json.dumps(verzoek)
    assert not bevat_markering
    assert (voorstel["reason"], voorstel["evidence_ids"]) == (v["reason"], v["evidence_ids"])
    with app.state.sessionmaker() as db:
        audit = db.scalars(select(AuditEvent.details).where(AuditEvent.action == "action.proposal.created")).one()
    assert audit["risk_claim"] == claim


@pytest.mark.parametrize("moment", ["voor_uitvoeren", "approve", "apply"])
def test_veranderde_preview_vervalt(admin, bron, moment):
    v = bron.voorstel(admin)
    assert keur_goed(admin, v).status_code == 200
    if moment == "voor_uitvoeren":
        bron.nieuw += 1
    bron.modus = moment
    r = voer_uit(admin, v)
    assert r.status_code == 409 and r.json()["code"] == "preview_changed"
    ap = haal(admin, v)["goedkeuring"]
    assert ap["vervallen_op"] and ap["vervallen_reden"] == "preview_changed"
    assert bron.meetwaarde == 1
    assert len(bron.postkeys) == {"voor_uitvoeren": 0, "approve": 1, "apply": 2}[moment]


@pytest.mark.parametrize(
    ("modus", "verwacht", "code"),
    [
        ("alleen_lezen", "mislukt", 403),
        ("onzekere_readback", "onbekend", 502),
        ("afwijkende_meting", "onbekend", 502),
        ("afwijkende_etag", "onbekend", 502),
        ("afwijkend_begin", "onbekend", 502),
        ("ongeldige_meettijd", "onbekend", 502),
    ],
)
def test_ontbrekend_recht_en_onbevestigd_resultaat(admin, bron, modus, verwacht, code):
    v = bron.voorstel(admin)
    assert keur_goed(admin, v).status_code == 200
    bron.modus = modus
    assert voer_uit(admin, v).status_code == code
    r = haal(admin, v)
    assert r["status"] == verwacht and r["resultaat"]["code"]
    if modus == "alleen_lezen":
        assert r["resultaat"]["code"] == "mso_recht_geweigerd" and bron.meetwaarde == 1 and len(bron.postkeys) == 1
    assert r["uitgevoerd_op"] is None


@pytest.mark.parametrize("handtekening", ["ontbreekt", "vreemde_sleutel"])
def test_mso_weigert_opdracht_zonder_geldige_handtekening(admin, app, bron, monkeypatch, handtekening):
    v = bron.voorstel(admin)
    assert keur_goed(admin, v).status_code == 200
    origineel = outbound.request
    ontvangen = []

    def verstuur(base, method, path, **opties):
        if path == "/connector/v1/apply":
            body = dict(opties["json_body"])
            if handtekening == "ontbreekt":
                del body["signature"]
            else:
                body = execreq.sign(body, Ed25519PrivateKey.generate())
            opties["json_body"] = body
        antwoord = origineel(base, method, path, **opties)
        if path.endswith("/apply"):
            ontvangen.append(antwoord.status)
        return antwoord

    monkeypatch.setattr(outbound, "request", verstuur)
    antwoord = voer_uit(admin, v)
    assert ontvangen == [422 if handtekening == "ontbreekt" else 401]
    assert antwoord.status_code == 403 and antwoord.json()["code"] == "mso_uitvoeringsverzoek_geweigerd"
    assert haal(admin, v)["status"] == "mislukt"
    assert bron.meetwaarde == 1 and bron.staat == "approved"
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "action.execution.succeeded")) is None


def test_force_en_voorstel_zonder_menselijke_goedkeuring(admin, app, bron, settings):
    params = {"expected_preview_hash": bron.wijziging()["preview_hash"]}
    assert stel_voor(admin, mso.SAB, TARGET, {**params, "force": True}).status_code == 422
    voorstel = {"action_id": mso.SAB, "target": TARGET, "parameters": params, "reason": "Testvoorstel"}
    assert admin.post("/api/v1/actions?force=true", json=voorstel, headers=idem()).status_code == 422
    assert bron.verzoeken == []
    with app.state.sessionmaker.begin() as db:
        v = service.stel_voor(
            db,
            settings,
            app.state.vault(),
            None,
            request_id=uuid.uuid4(),
            action_id=mso.SAB,
            target=TARGET,
            parameters=params,
            reason="Testvoorstel",
            risk_claim="R0",
            evidence_ids=[],
            expected_version=None,
            expires_in_seconds=300,
            trace_id=str(uuid.uuid4()),
            actor=("ai", "testadviseur"),
        )
    assert v["status"] == "wacht_op_goedkeuring"
    weiger = voer_uit(admin, v)
    assert weiger.status_code == 409 and weiger.json()["code"] == "goedkeuring_nodig" and bron.postkeys == []
    goedpad = f"/api/v1/actions/{v['request_id']}/approve"
    headers = idem()
    assert admin.post(goedpad, json=hashes(v), headers=headers).status_code == 200
    aantal = len(bron.verzoeken)
    pad = f"/api/v1/actions/{v['request_id']}/execute"
    for antwoord in (
        admin.post(goedpad + "?force=true", json=hashes(v), headers=headers),
        admin.post(pad, json={"force": True}, headers=idem()),
        admin.post(pad + "?force=true", headers=idem()),
    ):
        assert antwoord.status_code == 422
    assert bron.meetwaarde == 1 and len(bron.verzoeken) == aantal


def test_sleutelrotatie_verbreekt_eerdere_goedkeuring(admin, bron):
    v = bron.voorstel(admin)
    assert keur_goed(admin, v).status_code == 200
    bron.key = MsoBron(bron.beleidssleutel).key
    pad = f"{ROUTE}/{bron.koppeling}/mso-actiesleutel"
    vervang = admin.put(pad, headers={**idem(), "X-Adapter-Credential": bron.key, "If-Match": '"2"'})
    assert vervang.status_code == 200
    r = voer_uit(admin, v)
    assert r.status_code == 409 and r.json()["code"] == "goedkeuring_vervallen"
    assert haal(admin, v)["goedkeuring"]["vervallen_op"] and not bron.postkeys


def test_herbevestiging_wist_gebonden_actiesleutel(admin, app, bron):
    ref = mso.sleutelref(uuid.UUID(bron.koppeling))
    with app.state.sessionmaker() as db:
        assert db.scalar(select(VaultSecret.id).where(VaultSecret.ref == ref))
    pad = f"{ROUTE}/{bron.koppeling}"
    assert admin.patch(pad, headers=idem(), json={"doel_bevestigd": True}).status_code == 200
    assert admin.get(pad + "/mso-wijzigingen").json()["code"] == "mso_sleutel_ontbreekt"
    assert not bron.verzoeken


def test_mso_installatiebinding_bij_insteken_en_gebruiken_actiesleutel(admin, app, bron):
    pad = f"{ROUTE}/{bron.koppeling}"
    wissel_catalogusinstallatie(app, -1)
    etag = admin.get(pad).headers["etag"]
    poging = admin.put(
        pad + "/mso-actiesleutel", headers={**idem(), "X-Adapter-Credential": bron.key, "If-Match": etag}
    )
    assert poging.status_code == 409 and poging.json()["details"]["reason"] == "doelbinding"
    geweigerd = admin.get(pad + "/mso-wijzigingen")
    assert geweigerd.status_code == 409 and geweigerd.json()["code"] == "mso_doelbinding_vervallen"
    assert not bron.verzoeken
    hersteld = admin.patch(pad, json={"doel_bevestigd": True}, headers=idem())
    assert hersteld.status_code == 200
    assert admin.get(pad + "/mso-wijzigingen").json()["code"] == "mso_sleutel_ontbreekt"
    ingesteld = admin.put(
        pad + "/mso-actiesleutel",
        headers={**idem(), "X-Adapter-Credential": bron.key, "If-Match": hersteld.headers["etag"]},
    )
    assert ingesteld.status_code == 200 and not bron.verzoeken
    assert admin.get(pad + "/mso-wijzigingen").status_code == 200
    assert bron.verzoeken == ["GET /api/v1/changes"]


@pytest.mark.parametrize("teruggezet", [False, True], ids=["oplopend", "klok-terug"])
def test_inventarisonderbreking_verbreekt_mso_doelbinding(admin, bron, onderbreek_inventaris, teruggezet):
    pad = f"{ROUTE}/{bron.koppeling}"
    wijzigingen = pad + "/mso-wijzigingen"
    assert admin.get(wijzigingen).status_code == 200
    bron.verzoeken.clear()
    etag = admin.get(pad).headers["etag"]
    for fase in onderbreek_inventaris(teruggezet):
        antwoord = admin.get(wijzigingen)
        assert (antwoord.status_code, antwoord.json().get("code")) == (409, "mso_doelbinding_vervallen"), fase
        sleutel = admin.put(
            pad + "/mso-actiesleutel", headers={**idem(), "X-Adapter-Credential": bron.key, "If-Match": etag}
        )
        assert sleutel.status_code == 409 and sleutel.json()["details"]["reason"] == "doelbinding"
    assert not bron.verzoeken
    hersteld = admin.patch(pad, json={"doel_bevestigd": True}, headers=idem())
    assert hersteld.status_code == 200
    assert admin.get(wijzigingen).json()["code"] == "mso_sleutel_ontbreekt"
    sleutel = admin.put(
        pad + "/mso-actiesleutel",
        headers={**idem(), "X-Adapter-Credential": bron.key, "If-Match": hersteld.headers["etag"]},
    )
    assert sleutel.status_code == 200
    assert admin.get(wijzigingen).status_code == 200 and bron.verzoeken == ["GET /api/v1/changes"]
