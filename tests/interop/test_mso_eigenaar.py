"""Hub en MSO met eigen testdatabases en een nagebootste qBittorrent-schrijver.

Draai dit bestand met de MSO-kern en zijn Python-afhankelijkheden op het importpad.
Beide HTTP-API's lopen in het testproces. De beheerder pint vooraf de beleidssleutel van de test-Hub.
"""

import json
import uuid

import pytest
from actiehelpers import haal, keur_goed, stel_voor
from apps.api.tests.integration.test_mso_acties import ROUTE
from apps.api.tests.integration.test_mso_acties import bron as bron
from apps.api.tests.integration.test_mso_acties import doel as doel
from asm_policy import execreq
from conftest import idem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from interop.test_keten_echt import _database

from hub import outbound
from hub.actions import mso
from hub.actions.beleid import get_policy

pytestmark = [pytest.mark.integration, pytest.mark.parametrize("doel", [mso.APP_ID], indirect=True)]


@pytest.fixture
def eigenaar(admin, app, bron, tmp_path):
    from mso import config, state
    from mso.app import create_app
    from mso.auth import Principal
    from mso.machine_keys import MachineKeyCreate, create_key

    with _database("mso") as url:
        publiek = app.state.keyring().policy_signing.public_key().public_bytes_raw()
        config.set_settings(
            config.Settings(
                database_url=url.replace("postgresql+psycopg:", "postgresql:"),
                data_dir=tmp_path / "data",
                work_dir=tmp_path / "werk",
                testing=True,
                hub_policy_public_key=json.dumps({"kty": "OKP", "crv": "Ed25519", "x": execreq.b64url(publiek)}),
                hub_policy_hash=get_policy().hash,
            )
        )
        with TestClient(create_app()) as client:
            sleutel = create_key(
                MachineKeyCreate(name="Test-Hub", scopes=["read", "changes:approve"]),
                Principal(username="testbeheerder", role="admin"),
            )["key"]
            pad = f"{ROUTE}/{bron.koppeling}"
            headers = {**idem(), "X-Adapter-Credential": sleutel, "If-Match": admin.get(pad).headers["etag"]}
            assert admin.put(pad + "/mso-actiesleutel", headers=headers).status_code == 200
            state.set_state("mode", "manage")
            yield client


@pytest.mark.parametrize("handtekening", ["geldig", "ontbreekt", "vreemde_sleutel"])
def test_mso_verifieert_voor_de_bronwijziging(admin, bron, eigenaar, monkeypatch, handtekening):
    from mso import changes
    from mso.db import get_db

    waarden = [1024]
    monkeypatch.setitem(
        changes.APPLIERS,
        "qbittorrent",
        lambda: changes.Applier(read=lambda _pad: waarden[-1], write=lambda _pad, waarde: waarden.append(waarde)),
    )
    wijziging = changes.create(
        "qbittorrent",
        "Testlimiet",
        [{"path": "pref:dl_limit", "before": 1024, "after": 2048}],
        risk="toestemming_nodig",
    )
    markering = uuid.uuid4().hex
    toepassingen = []

    def naar_mso(base, method, path, *, headers, query, json_body, **opties):
        if path == "/connector/v1/apply":
            if handtekening == "ontbreekt":
                json_body = {k: v for k, v in json_body.items() if k != "signature"}
            if handtekening == "vreemde_sleutel":
                json_body = execreq.sign(json_body, Ed25519PrivateKey.generate())
        antwoord = eigenaar.request(method, path, headers=headers, params=query, json=json_body)
        if path.endswith("/apply"):
            toepassingen.append((path, antwoord.status_code, markering.encode() in antwoord.request.content))
        return outbound.Response(antwoord.status_code, antwoord.content, dict(antwoord.headers))

    monkeypatch.setattr(outbound, "request", naar_mso)
    (item,) = admin.get(f"{ROUTE}/{bron.koppeling}/mso-wijzigingen").json()["items"]
    doelwit = {"app_id": mso.APP_ID, "change_id": wijziging["id"]}
    voorstel = stel_voor(
        admin,
        item["action_id"],
        doelwit,
        {"expected_preview_hash": item["preview_hash"]},
        reason=f"Testlimiet voor Bearer {markering}",
        evidence_ids=[f"https://bewijs.invalid/meting?token={markering}"],
        adapter_link_id=bron.koppeling,
    )
    assert voorstel.status_code == 201
    v = voorstel.json()
    assert keur_goed(admin, v).status_code == 200
    pad = f"/api/v1/actions/{v['request_id']}/execute"
    headers = idem()
    antwoord = admin.post(pad, headers=headers)
    geldig = handtekening == "geldig"
    assert toepassingen == [
        ("/connector/v1/apply", {"geldig": 200, "ontbreekt": 422, "vreemde_sleutel": 401}[handtekening], False)
    ]
    assert antwoord.status_code == (200 if geldig else 403)
    assert haal(admin, v)["status"] == ("uitgevoerd" if geldig else "mislukt")
    replay = admin.post(pad, headers=headers)
    assert replay.json() == antwoord.json() and replay.headers["Idempotent-Replay"] == "true"
    assert len(toepassingen) == 1 and waarden == ([1024, 2048] if geldig else [1024])
    assert get_db().scalar(
        "SELECT count(*) FROM audit_log WHERE change_id=%s AND action='change.applied'", (wijziging["id"],)
    ) == int(geldig)
