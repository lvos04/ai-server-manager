"""Executor voert ondertekende acties uit tegen de fake TrueNAS (contract 1.3 §8, ADR-0030; Sim-getest).

Positief én negatief: handtekening, vervaltijd, policy-hash, nonce, gebonden goedkeuring (EX19, EX20), allowlist
(EX17), pool niet gezond (EX11), nooit custom compose (EX47), container-only verwijderen, terugzetten met de bewaarde
vorige waarden, before/after-hash en readback; afwijking → de executor stopt.
"""

from __future__ import annotations

import copy
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from asm_policy import execreq
from asm_policy.etag import ABSENT, app_etag, dataset_etag, snapshot_etag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from executorhelpers import (
    NAS_HOST,
    POLICY,
    READ_KEY,
    WRITE_KEY,
    Hub,
    approved,
    auth,
    checkpoint,
    execute,
    nas_hub,
    set_write_key,
    signed,
    write_nas,
)
from executorhelpers import client as hub_client
from fakes.fake_truenas import FakeTrueNAS, _app
from fastapi.testclient import TestClient
from policyhelpers import DIGEST, DIGEST_B, HOST, approval_for, execution_request, install_params, proposal

from executor.journal import Journal
from executor.naslink import NasLinkStore
from executor.truenas import NasClient, NasFout
from executor.uitvoeren import NAS_MELDINGEN, Uitvoerder, pools_gezond

REPO = "ghcr.io/voorbeeld/demo-app"
Stack = tuple[Hub, TestClient, FakeTrueNAS]


@pytest.fixture
def nas() -> Iterator[FakeTrueNAS]:
    fake = write_nas().start()
    yield fake
    fake.stop()


@pytest.fixture
def stack(tmp_path: Path, nas: FakeTrueNAS) -> Stack:
    hub = nas_hub(tmp_path / "appdata", nas)
    set_write_key(hub, nas)
    return hub, hub_client(hub), nas


def app_target(name: str) -> dict[str, Any]:
    return {"host_id": HOST, "app_id": name}


def etag(nas: FakeTrueNAS, name: str) -> str:
    return app_etag(nas.app(name), nas.data["app.image.query"])


def app_prop(nas: FakeTrueNAS, action: str, name: str, parameters: dict[str, Any] | None = None) -> dict[str, Any]:
    return proposal(action, app_target(name), parameters, expected_version=etag(nas, name))


def install_prop(name: str = "demo-app", **values: Any) -> dict[str, Any]:
    return proposal("app.install", app_target(name), install_params(name, **values), expected_version=ABSENT)


def writes(nas: FakeTrueNAS) -> list[str]:
    """Schrijfaanroepen die TrueNAS heeft gekregen (zonder het lezen van de app-configuratie)."""
    return [m for m in nas.mutations if m != "app.config"]


def journaal(c: TestClient, hub: Hub, request_id: str) -> dict[str, Any]:
    r = c.get(f"/api/v1/executions/{request_id}", headers=auth(hub.jwt()))
    assert r.status_code == 200, r.text
    return dict(r.json())


@pytest.mark.parametrize(
    ("geval", "status", "code"),
    [
        ("ongetekend", 422, "execution_request_ongeldig"),
        ("ongekeurd", 403, "goedkeuring_ontbreekt"),
        ("verlopen", 403, "goedkeuring_verlopen"),
        ("ander_verzoek", 409, "goedkeuring_past_niet"),
    ],
)
def test_r1_herstart_weigert_voor_elk_contact_met_truenas(stack: Stack, geval: str, status: int, code: str) -> None:
    hub, c, nas = stack
    prop = app_prop(nas, "app.restart", "my-house")
    if geval == "ongekeurd":
        req = signed(hub, prop, risk_class="R1")
    elif geval == "verlopen":
        req = approved(hub, prop, risk_class="R1", now=datetime.now(UTC) - timedelta(hours=1))
    elif geval == "ander_verzoek":
        req = approved(hub, prop, risk_class="R1", request_id=str(uuid.uuid4()))
    else:
        req = approved(hub, prop, risk_class="R1")
        del req["signature"]
    r = execute(c, hub, req)
    assert (r.status_code, r.json()["code"]) == (status, code), r.text
    assert nas.calls == [] and nas.logins == 0 and writes(nas) == []


def test_herstart_uitgevoerd_met_hashes_readback_en_journaal(stack: Stack) -> None:
    hub, c, nas = stack
    st = c.get("/api/v1/status").json()
    assert st["uitvoeren"] == {"mogelijk": True, "reden": None}
    assert st["schrijfsleutel"]["ingesteld"] is True and st["schrijfsleutel"]["laatste4"] == WRITE_KEY[-4:]
    assert st["truenas"]["adres"] == NAS_HOST and st["truenas"]["poort"] == nas.port
    assert WRITE_KEY not in str(st)

    prop = app_prop(nas, "app.restart", "my-house")
    r = execute(c, hub, approved(hub, prop, risk_class="R1"))
    assert r.status_code == 200, r.text
    uit = r.json()
    assert uit["status"] == "uitgevoerd" and uit["methode"] == "app.redeploy" and uit["action_id"] == "app.restart"
    assert uit["before_hash"] == prop["expected_version"] and uit["after_hash"] == uit["resource_etag"]
    assert uit["readback"]["staat"] == "RUNNING" and uit["policy_hash"] == POLICY.hash
    assert uit["request_id"] == prop["idempotency_key"] and uit["waarschuwingen"] == []
    assert writes(nas) == ["app.redeploy"] and ("app.redeploy", ["my-house"]) in nas.calls

    j = journaal(c, hub, prop["idempotency_key"])
    assert j["gestopt"] is False and len(j["uitvoeringen"]) == 1
    rij = j["uitvoeringen"][0]
    assert rij["status"] == "uitgevoerd" and rij["methode"] == "app.redeploy" and "nonce" not in rij
    assert rij["target"] == app_target("my-house") and rij["before_hash"] == uit["before_hash"]
    assert rij["after_hash"] == uit["after_hash"] and rij["finished_at"] is not None


def test_stoppen_en_starten_geven_een_nieuwe_etag(stack: Stack) -> None:
    """Stoppen en weer starten geven elk een nieuwe ETag. Een catalogusapp blijft gestopt herkenbaar aan zijn
    catalogusnaam en start gewoon; een gestopte Custom App toont geen image meer, dus starten wordt dan geweigerd."""
    hub, c, nas = stack
    nas.data["app.query"].append(
        _app(
            "takenlijst", "RUNNING", "voorbeeld/takenlijst:1.0", 31240, 8080, "/mnt/t/f", "/c", catalog_app="takenlijst"
        )
    )
    voor = etag(nas, "takenlijst")
    r = execute(c, hub, signed(hub, app_prop(nas, "app.stop", "takenlijst"), risk_class="R1"))
    assert r.status_code == 200, r.text
    assert r.json()["readback"]["staat"] == "STOPPED" and r.json()["resource_etag"] != voor
    assert r.json()["resource_etag"] == etag(nas, "takenlijst")
    r = execute(c, hub, signed(hub, app_prop(nas, "app.start", "takenlijst"), risk_class="R1"))
    assert r.status_code == 200 and r.json()["resource_etag"] == voor, r.text
    r = execute(c, hub, approved(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R2"))
    assert r.status_code == 200 and r.json()["readback"]["staat"] == "STOPPED", r.text
    r = execute(c, hub, signed(hub, app_prop(nas, "app.start", "my-house"), risk_class="R1"))
    assert r.status_code == 403 and r.json()["details"]["blokkades"][0]["code"] == "doel_niet_herkenbaar", r.text
    assert writes(nas) == ["app.stop", "app.start", "app.stop"]


def test_stoppen_van_een_custom_app_alleen_met_goedkeuring_van_een_beheerder(stack: Stack) -> None:
    """Besluit van de gebruiker (2026-11-11; ADR-0030 besluit 21): een Custom App die het platform stopt, start het
    daarna niet meer (``doel_niet_herkenbaar``). De executor dwingt daarom zelf af dat ``app.stop`` op een Custom App
    R2 is: met R1 in het verzoek, met R2 zonder goedkeuring, of op voorstel van de AI zonder goedkeuring gebeurt er
    niets. Met een goedkeuring van een beheerder stopt de app. Een catalogusapp stopt als R1, zoals het was."""
    hub, c, nas = stack
    r = execute(c, hub, signed(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R1"))
    assert r.status_code == 403 and r.json()["code"] == "risicoklasse_te_laag", r.text
    r = execute(c, hub, signed(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R2"))
    assert r.status_code == 403 and r.json()["code"] == "goedkeuring_ontbreekt", r.text
    ai = app_prop(nas, "app.stop", "my-house")
    ai["actor"] = {"type": "ai", "id": "runner"}
    r = execute(c, hub, signed(hub, ai, risk_class="R2"))
    assert r.status_code == 403 and r.json()["code"] == "goedkeuring_ontbreekt", r.text
    app = nas.app("my-house")
    assert writes(nas) == [] and app is not None and app["state"] == "RUNNING"
    r = execute(c, hub, approved(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R2"))
    assert r.status_code == 200 and r.json()["readback"]["staat"] == "STOPPED", r.text
    assert r.json()["methode"] == "app.stop" and writes(nas) == ["app.stop"]
    nas.data["app.query"].append(
        _app(
            "takenlijst", "RUNNING", "voorbeeld/takenlijst:1.0", 31240, 8080, "/mnt/t/f", "/c", catalog_app="takenlijst"
        )
    )
    r = execute(c, hub, signed(hub, app_prop(nas, "app.stop", "takenlijst"), risk_class="R1"))
    assert r.status_code == 200 and r.json()["readback"]["staat"] == "STOPPED", r.text
    assert writes(nas) == ["app.stop", "app.stop"]


def test_exacte_herhaling_met_hetzelfde_token_geeft_hetzelfde_antwoord(stack: Stack) -> None:
    hub, c, nas = stack
    req = approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1")
    headers = auth(hub.jwt(), str(uuid.uuid4()))
    eerste = c.post("/api/v1/execute", json=req, headers=headers)
    tweede = c.post("/api/v1/execute", json=req, headers=headers)
    assert eerste.status_code == tweede.status_code == 200
    assert tweede.headers["Idempotent-Replay"] == "true" and tweede.json() == eerste.json()
    assert writes(nas) == ["app.redeploy"]  # één keer uitgevoerd


# ------------------------------------------------------------------ envelop: handtekening, tijden, policy-hash, nonce
def test_handtekening_tijden_en_policy_hash(stack: Stack) -> None:
    hub, c, nas = stack
    prop = app_prop(nas, "app.restart", "my-house")
    nu = datetime.now(UTC)

    vreemd = execution_request(Ed25519PrivateKey.generate(), prop, policy_hash=POLICY.hash, risk_class="R1")
    r = execute(c, hub, vreemd)
    assert r.status_code == 403 and r.json()["code"] == "handtekening_ongeldig", r.text

    # De JWT-sleutel van de Hub is niet de policy-sleutel: daarmee ondertekenen telt niet.
    r = execute(c, hub, execution_request(hub.key, prop, policy_hash=POLICY.hash, risk_class="R1"))
    assert r.status_code == 403 and r.json()["code"] == "handtekening_ongeldig", r.text

    geknoeid = signed(hub, prop, risk_class="R1")
    geknoeid["proposal"]["target"]["app_id"] = "mediaguard"
    r = execute(c, hub, geknoeid)
    assert r.status_code == 403 and r.json()["code"] == "handtekening_ongeldig", r.text

    r = execute(c, hub, signed(hub, prop, risk_class="R1", now=nu - timedelta(seconds=900), ttl=300))
    assert r.status_code == 403 and r.json()["code"] == "verzoek_verlopen", r.text
    r = execute(c, hub, signed(hub, prop, risk_class="R1", now=nu + timedelta(seconds=300)))
    assert r.status_code == 403 and r.json()["code"] == "verzoek_nog_niet_geldig", r.text
    r = execute(c, hub, signed(hub, prop, risk_class="R1", ttl=execreq.MAX_REQUEST_SECONDS + 60))
    assert r.status_code == 403 and r.json()["code"] == "verzoek_geldigheid_ongeldig", r.text

    ander = execution_request(hub.policy_key, prop, policy_hash="sha256:" + "0" * 64, risk_class="R1")
    r = execute(c, hub, ander)
    assert r.status_code == 409 and r.json()["code"] == "policy_hash_verschilt", r.text
    assert r.json()["details"]["eigen_policy_hash"] == POLICY.hash

    zonder = signed(hub, prop, risk_class="R1")
    del zonder["signature"]
    r = execute(c, hub, zonder)
    assert r.status_code == 422 and r.json()["code"] == "execution_request_ongeldig", r.text

    assert writes(nas) == [] and nas.logins == 0  # niets bereikte TrueNAS


def test_nonce_van_het_verzoek_is_eenmalig(stack: Stack) -> None:
    hub, c, nas = stack
    req = approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1")
    r = execute(c, hub, req)
    assert r.status_code == 200, r.text
    # Hetzelfde ondertekende verzoek met een nieuw token en een nieuwe Idempotency-Key: de executor kent de nonce.
    r = execute(c, hub, req)
    assert r.status_code == 409 and r.json()["code"] == "nonce_al_gebruikt", r.text
    assert writes(nas) == ["app.redeploy"]


def test_nonce_overleeft_een_herstart_van_de_executor(stack: Stack) -> None:
    hub, c, nas = stack
    req = approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1")
    r = execute(c, hub, req)
    assert r.status_code == 200, r.text
    r = execute(hub_client(hub), hub, req)  # nieuwe app-instantie, zelfde datamap
    assert r.status_code == 409 and r.json()["code"] == "nonce_al_gebruikt", r.text


# ------------------------------------------------------------------ risicoklasse en goedkeuring (EX18, EX19, EX20)
def test_kritieke_app_vraagt_r2_en_een_goedkeuring(stack: Stack) -> None:
    hub, c, nas = stack
    nas.data["app.query"].append(
        _app("authentik", "RUNNING", "ghcr.io/goauthentik/server:2025.2.4", 30140, 9000, "/mnt/testpool/a", "/data")
    )
    prop = app_prop(nas, "app.restart", "authentik")
    r = execute(c, hub, approved(hub, prop, risk_class="R1"))
    assert r.status_code == 403 and r.json()["code"] == "risicoklasse_te_laag", r.text
    assert r.json()["details"]["eigen_risk_class"] == "R2"
    r = execute(c, hub, signed(hub, prop, risk_class="R2"))
    assert r.status_code == 403 and r.json()["code"] == "goedkeuring_ontbreekt", r.text
    assert writes(nas) == []
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 200 and writes(nas) == ["app.redeploy"], r.text


def test_kritieke_app_onder_een_andere_naam_wordt_herkend_op_de_image(stack: Stack) -> None:
    """De executor herkent op de image uit zijn eigen readback, niet op de naam die de Hub noemt."""
    hub, c, nas = stack
    nas.data["app.query"].append(
        _app("dns", "RUNNING", "adguard/adguardhome:v0.107.52", 30053, 3000, "/mnt/testpool/a", "/data")
    )
    prop = app_prop(nas, "app.restart", "dns")
    r = execute(c, hub, approved(hub, prop, risk_class="R1"))
    assert r.status_code == 403 and r.json()["code"] == "risicoklasse_te_laag", r.text
    assert r.json()["details"]["eigen_risk_class"] == "R2" and writes(nas) == []
    assert execute(c, hub, approved(hub, prop)).status_code == 200


def test_goedkeuring_vervalt_bij_elk_gewijzigd_gebonden_veld(stack: Stack) -> None:
    """EX19: actie, doel, parameters, ETag, beleid en geldigheid zijn gebonden; één wijziging en de goedkeuring past
    niet meer."""
    hub, c, nas = stack
    prop = app_prop(nas, "app.uninstall", "my-house")
    ander_doel = app_prop(nas, "app.uninstall", "media-source-optimizer")
    nu = datetime.now(UTC)

    def met(**change: Any) -> dict[str, Any]:
        velden: dict[str, Any] = {"policy_hash": POLICY.hash, "risk_class": "R2", **change}
        return signed(hub, prop, risk_class="R2", approval=approval_for(prop, **velden))

    gevallen: list[tuple[dict[str, Any], int, str, list[str] | None]] = [
        (met(resource_etag="sha256:" + "1" * 64), 409, "goedkeuring_past_niet", ["resource_etag"]),
        (met(policy_hash="sha256:" + "2" * 64), 409, "goedkeuring_past_niet", ["policy_hash"]),
        (
            met(action_scope=execreq.action_scope("app.uninstall", ander_doel["target"], {})),
            409,
            "goedkeuring_past_niet",
            ["action_scope"],
        ),
        (
            met(action_scope=execreq.action_scope("app.stop", prop["target"], {})),
            409,
            "goedkeuring_past_niet",
            ["action_scope"],
        ),
        (met(risk_class="R1"), 409, "goedkeuring_past_niet", ["risk_class"]),
        (met(now=nu - timedelta(seconds=1200), ttl=600), 403, "goedkeuring_verlopen", None),
        (met(ttl=execreq.MAX_APPROVAL_SECONDS + 60), 403, "goedkeuring_ongeldig", None),
        (met(now=nu + timedelta(seconds=600)), 403, "goedkeuring_ongeldig", None),
    ]
    for req, status, code, gewijzigd in gevallen:
        r = execute(c, hub, req)
        assert (r.status_code, r.json()["code"]) == (status, code), r.text
        if gewijzigd is not None:
            assert r.json()["details"]["gewijzigd"] == gewijzigd
    assert writes(nas) == [] and nas.app("my-house") is not None


def test_doel_gewijzigd_sinds_de_goedkeuring_wordt_niet_uitgevoerd(stack: Stack) -> None:
    """EX19: de beheerder keurde een verwijdering goed; daarna veranderde de app. De executor leest zelf terug en
    weigert."""
    hub, c, nas = stack
    prop = app_prop(nas, "app.uninstall", "my-house")
    app = nas.app("my-house")
    assert app is not None
    nas._set_state(app, "CRASHED")  # wijziging buiten het platform om
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "doel_gewijzigd", r.text
    assert r.json()["details"] == {"verwacht": prop["expected_version"], "gevonden": etag(nas, "my-house")}
    assert writes(nas) == [] and nas.deleted == []
    # Buiten het platform om gestopt: dan is niet eens meer te zien wat erin draait, dus geweigerd.
    nas._set_state(app, "STOPPED")
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 403 and r.json()["details"]["blokkades"][0]["code"] == "doel_niet_herkenbaar", r.text
    # Een andere image telt net zo (de app draait weer).
    nas._set_state(app, "RUNNING")
    prop = app_prop(nas, "app.uninstall", "my-house")
    nas._set_image(app, {"repository": "ghcr.io/voorbeeld/anders", "tag": "9.9.9"})
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "doel_gewijzigd", r.text
    assert nas.deleted == []


def test_goedkeuring_is_eenmalig(stack: Stack) -> None:
    """EX20: dezelfde goedkeuring in een tweede (nieuw ondertekend) verzoek wordt geweigerd. (Herstarten: de app
    draait daarna weer en blijft dus herkenbaar; een gestopte Custom App wordt al eerder geweigerd.)"""
    hub, c, nas = stack
    prop = app_prop(nas, "app.restart", "my-house")
    approval = approval_for(prop, policy_hash=POLICY.hash, risk_class="R2")
    r = execute(c, hub, signed(hub, prop, risk_class="R2", approval=approval))
    assert r.status_code == 200, r.text
    assert r.json()["request_id"] == approval["request_id"]
    r = execute(c, hub, signed(hub, prop, risk_class="R2", approval=copy.deepcopy(approval)))
    assert r.status_code == 409 and r.json()["code"] == "goedkeuring_al_gebruikt", r.text
    assert writes(nas) == ["app.redeploy"]


def test_herstelpunt_verplicht_bij_update_en_terugzetten(stack: Stack) -> None:
    hub, c, nas = stack
    prop = app_prop(nas, "app.update", "my-house", {"image": {"repository": REPO, "tag": f"2.0.0@{DIGEST_B}"}})
    r = execute(c, hub, approved(hub, prop, backup_checkpoint_id=None))
    assert r.status_code == 409 and r.json()["code"] == "backup_checkpoint_ontbreekt", r.text
    assert writes(nas) == []


# ------------------------------------------------------------------ beschermde apps en verboden acties
def test_emby_wordt_nooit_geraakt(stack: Stack) -> None:
    hub, c, nas = stack
    nas.data["app.query"].append(_app("emby", "RUNNING", "emby/embyserver:4.8.10.0", 8096, 8096, "/mnt/t/e", "/c"))
    for action in ("app.stop", "app.restart", "app.uninstall", "app.update"):
        params = (
            {"image": {"repository": "emby/embyserver", "tag": f"4.9.0@{DIGEST}"}} if action == "app.update" else {}
        )
        r = execute(c, hub, approved(hub, app_prop(nas, action, "emby", params), risk_class="R3"))
        assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
        assert r.json()["details"]["blokkades"][0]["code"] == "emby_nooit_door_platform"
    assert writes(nas) == [] and nas.logins == 0


def test_emby_onder_een_andere_naam_wordt_herkend_op_de_image(stack: Stack) -> None:
    hub, c, nas = stack
    nas.data["app.query"].append(_app("films", "RUNNING", "emby/embyserver:4.8.10.0", 8096, 8096, "/mnt/t/e", "/c"))
    for action in ("app.stop", "app.restart", "app.uninstall"):
        r = execute(c, hub, approved(hub, app_prop(nas, action, "films"), risk_class="R3"))
        assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
        assert r.json()["details"]["blokkades"][0]["code"] == "emby_nooit_door_platform"
    app = nas.app("films")
    assert writes(nas) == [] and app is not None and app["state"] == "RUNNING"


def test_bekende_naam_met_emby_image_krijgt_ook_de_emby_regel(stack: Stack) -> None:
    """ADR-0030 besluit 21: de naam wijst naar MSO, de image naar Emby. Op naam alleen zou stoppen en herstarten
    mogelijk zijn; de executor leest zelf de image terug en weigert met de Emby-regel."""
    hub, c, nas = stack
    nas.data["app.query"] = [a for a in nas.data["app.query"] if a["name"] != "media-source-optimizer"]
    nas.data["app.query"].append(
        _app("media-source-optimizer", "RUNNING", "emby/embyserver:4.8.10.0", 8096, 8096, "/mnt/t/e", "/c")
    )
    for action in ("app.stop", "app.restart"):
        r = execute(c, hub, approved(hub, app_prop(nas, action, "media-source-optimizer"), risk_class="R1"))
        assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
        assert "emby_nooit_door_platform" in [b["code"] for b in r.json()["details"]["blokkades"]], r.text
    app = nas.app("media-source-optimizer")
    assert writes(nas) == [] and app is not None and app["state"] == "RUNNING"


@pytest.mark.parametrize(
    ("naam", "image", "catalogus", "code"),
    [
        pytest.param("mediaserver", "emby/embyserver:4.8.10.0", "emby", "emby_nooit_door_platform", id="cat-emby"),
        pytest.param("mediaserver", "emby/embyserver:4.8.10.0", "ix-app", "doel_niet_herkenbaar", id="custom-emby"),
        pytest.param("media-guard", "ghcr.io/lvos04/mediaguard-core:1.2.2", "ix-app", "doel_niet_herkenbaar", id="mg"),
        pytest.param("jellyleon", "ghcr.io/lvos04/jelly-leon:10.11.0", "ix-app", "doel_niet_herkenbaar", id="jl"),
        ("indexers", "voorbeeld/prowlarr:1", "prowlarr", "appbeheer_bij_eigenaar"),
        ("nieuws", "voorbeeld/sabnzbd:1", "sabnzbd", "appbeheer_bij_eigenaar"),
        ("torrents", "voorbeeld/qbittorrent:1", "qbittorrent", "appbeheer_bij_eigenaar"),
    ],
)
def test_gestopte_app_zonder_zichtbare_image_weigert_de_executor_zelf(
    stack: Stack, naam: str, image: str, catalogus: str, code: str
) -> None:
    """TrueNAS toont bij een gestopte app geen image. De executor herkent dan op de catalogusapp (``metadata.name``)
    en weigert anders elke actie op die app: het kan Emby, MediaGuard of de mediaserver zijn. Ook een door de Hub
    ondertekend en goedgekeurd verzoek (R3) haalt dat niet open."""
    hub, c, nas = stack
    nas.data["app.query"].append(_app(naam, "STOPPED", image, 8096, 8096, "/mnt/t/x", "/c", catalog_app=catalogus))
    acties: list[tuple[str, dict[str, Any]]] = [
        ("app.uninstall", {}),
        ("app.update", {"catalog_version": "1.4.15"}),
        ("app.rollback", {"catalog_version": "1.4.13"}),
        ("app.start", {}),
        ("app.restart", {}),
        ("app.stop", {}),
    ]
    for action, params in acties:
        r = execute(c, hub, approved(hub, app_prop(nas, action, naam, params), risk_class="R3"))
        assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", (action, r.text)
        assert code in [b["code"] for b in r.json()["details"]["blokkades"]], (action, r.text)
    app = nas.app(naam)
    assert writes(nas) == [] and app is not None and app["state"] == "STOPPED"


@pytest.mark.parametrize(
    "naam", ["emby", "mediaguard", "jelly-leon", "jellyfin", "ai-server-manager", "ai-server-manager-executor"]
)
def test_executor_weigert_beschermde_appacties_ook_met_goedkeuring(stack: Stack, naam: str) -> None:
    hub, client, nas = stack
    # Een vrije appnaam dwingt de executor zelf naar de teruggelezen image te kijken.
    alias = "doelapp"
    regel = next(b for b in POLICY.beschermd if b.app == naam)
    nas.data["app.query"].append(_app(alias, "RUNNING", f"voorbeeld/{naam}:1.0", 31241, 8080, "/mnt/t/doel", "/data"))
    acties = {
        "app.stop": {},
        "app.uninstall": {},
        "app.update": {"catalog_version": "1.4.15"},
        "app.rollback": {"catalog_version": "1.4.13"},
    }
    if naam in {"emby", "mediaguard", "jelly-leon", "jellyfin"}:
        acties["app.restart"] = {}
    for actie, parameters in acties.items():
        verzoek = approved(hub, app_prop(nas, actie, alias, parameters), risk_class="R3")
        antwoord = execute(client, hub, verzoek)
        assert antwoord.status_code == 403 and antwoord.json()["code"] == "actie_geweigerd", (
            naam,
            actie,
            antwoord.text,
        )
        assert regel.code in [b["code"] for b in antwoord.json()["details"]["blokkades"]]
        assert not writes(nas) and nas.app(alias)["state"] == "RUNNING"


def test_de_executor_wijzigt_zichzelf_niet(stack: Stack) -> None:
    hub, c, nas = stack
    nas.data["app.query"].append(
        _app("ai-server-manager-executor", "RUNNING", "ghcr.io/lvos04/asm-executor:0.1.0", 30410, 30410, "/m", "/a")
    )
    r = execute(c, hub, approved(hub, app_prop(nas, "app.stop", "ai-server-manager-executor"), risk_class="R3"))
    assert r.status_code == 403 and r.json()["details"]["blokkades"][0]["code"] == "executor_niet_zelf", r.text
    assert writes(nas) == []


# ------------------------------------------------------------------ installeren (B01-003, EX47)
def test_installeren_als_standaard_custom_app_nooit_compose(stack: Stack) -> None:
    hub, c, nas = stack
    prop = install_prop()
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 200, r.text
    uit = r.json()
    assert uit["methode"] == "app.create" and uit["readback"]["catalogus_app"] == "ix-app"
    assert uit["readback"]["custom_app"] is False and uit["readback"]["images"] == [f"{REPO}:1.2.3@{DIGEST}"]
    assert uit["readback"]["digests"] == [f"{REPO}@{DIGEST}"] and uit["waarschuwingen"] == []
    assert uit["before_hash"] != uit["after_hash"] and uit["resource_etag"] == etag(nas, "demo-app")
    # Precies de velden van een standaard Custom App; nooit een compose-veld (EX47).
    assert len(nas.created) == 1
    body = nas.created[0]
    assert set(body) == {"app_name", "custom_app", "catalog_app", "train", "version", "values"}
    assert body["custom_app"] is False and body["catalog_app"] == "ix-app" and body["app_name"] == "demo-app"
    assert body["values"] == prop["parameters"]["app_create"]["values"]
    assert "app.create(custom_compose)" not in nas.mutations and "compose" not in str(body)


@pytest.mark.parametrize(
    "wijziging",
    [
        {"custom_compose_config": {"services": {"x": {"image": "busybox"}}}},
        {"custom_compose_config_string": "services: {}"},
        {"custom_app": True},
    ],
    ids=["compose_config", "compose_string", "custom_app_true"],
)
def test_compose_installatie_wordt_geweigerd(stack: Stack, wijziging: dict[str, Any]) -> None:
    hub, c, nas = stack
    prop = install_prop()
    prop["parameters"]["app_create"].update(wijziging)
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0


@pytest.mark.parametrize(
    ("values", "code"),
    [
        ({"host_network": True}, "host_network_verboden"),
        ({"privileged": True}, "privileged_verboden"),
        ({"envs": [{"name": "API_TOKEN", "value": "prod"}]}, "secret_in_form"),
        ({"envs": [{"name": "N8N_BASIC_AUTH_PASSWORD", "value": "proefgeheim"}]}, "account_gegevens_verboden"),
        ({"envs": [{"name": "PASSWORD", "value": "vault://app/demo-app/voorbeeld"}]}, "account_gegevens_verboden"),
        ({"envs": [{"name": "APP_KEY", "value": "vault://app/demo-app/voorbeeld"}]}, "secret_in_form"),
    ],
)
def test_deel_c_weigert_ondertekende_installatiewaarden(stack: Stack, values: dict[str, Any], code: str) -> None:
    hub, c, nas = stack
    prop = install_prop(**values)
    prop["parameters"]["manifest"]["host_network_reason"] = "Synthetische toelichting voor deze proef."
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig"
    assert code in {f["code"] for f in r.json()["details"]["fouten"]}
    assert "proefgeheim" not in r.text
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0


def test_latest_tag_en_gevaarlijke_waarden_worden_geweigerd(stack: Stack) -> None:
    hub, c, nas = stack
    slecht: list[dict[str, Any]] = [
        {"image": {"repository": REPO, "tag": "latest"}},
        {"image": {"repository": REPO, "tag": "1.2.3"}, "privileged": True},
        {
            "storage": [
                {
                    "type": "host_path",
                    "mount_path": "/var/run/docker.sock",
                    "host_path_config": {"path": "/var/run/docker.sock"},
                }
            ]
        },
        {"storage": [{"type": "host_path", "mount_path": "/data", "host_path_config": {"path": "/etc"}}]},
    ]
    for values in slecht:
        r = execute(c, hub, approved(hub, install_prop(**values)))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
    assert nas.created == [] and nas.logins == 0


def test_een_tweede_emby_installeren_onder_een_andere_naam_weigert_de_executor_zelf(stack: Stack) -> None:
    """HARDE EIS (S-P2-010, bouwpunt 6g): de executor herkent een installatie ook op ``app_create.catalog_app``. Een
    door de Hub ondertekend en goedgekeurd verzoek (R3) voor ``catalog_app: "emby"`` onder een andere naam wordt
    geweigerd met de Emby-regel; TrueNAS krijgt niets."""
    hub, c, nas = stack
    params = install_params("mediaspeler")
    params["app_create"].update(catalog_app="emby", version="1.0.0", values={})
    params["manifest"] = {"app_id": "mediaspeler", "install_reason": "proef met een catalogusapp"}
    prop = proposal("app.install", app_target("mediaspeler"), params, expected_version=ABSENT)
    r = execute(c, hub, approved(hub, prop, risk_class="R3"))
    assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
    assert "emby_nooit_door_platform" in [b["code"] for b in r.json()["details"]["blokkades"]], r.text
    assert writes(nas) == [] and nas.created == [] and nas.app("mediaspeler") is None


def _nest(diepte: int, blad: Any) -> Any:
    v = blad
    for i in range(diepte):
        v = {f"k{i}": v}
    return v


def test_te_diep_geneste_waarden_weigert_de_executor_zelf(stack: Stack) -> None:
    """S-P2-010, R-VEILIG-1: een door de Hub ondertekend en goedgekeurd verzoek (R3) met een catalogusapp waarvan de
    waarden dieper genest zijn dan de grens (privileged, compose, docker.sock en hostpad "/" daaronder) wordt
    geweigerd (``te_diep_genest``); met de boiler diep genest is het een statische weigering (EX27). Vroeger kwam dit
    via ``app.create`` bij TrueNAS. TrueNAS krijgt niets, de schrijfsleutel wordt niet eens gebruikt."""
    from asm_policy.params import MAX_PARAMETER_DIEPTE

    hub, c, nas = stack

    def catalogus(naam: str, values: Any) -> dict[str, Any]:
        params = install_params(naam)
        params["app_create"].update(catalog_app="home-assistant", train="community", version="1.2.3", values=values)
        params["manifest"] = {"app_id": naam, "install_reason": "proef met een catalogusapp"}
        return proposal("app.install", app_target(naam), params, expected_version=ABSENT)

    blad = {
        "privileged": True,
        "host_path_config": {"path": "/"},
        "custom_compose_config": {"services": {}},
        "sock": "/var/run/docker.sock",
    }
    r = execute(c, hub, approved(hub, catalogus("huis-a", _nest(MAX_PARAMETER_DIEPTE, blad)), risk_class="R3"))
    assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
    assert "te_diep_genest" in [f["code"] for f in r.json()["details"]["fouten"]], r.text
    r = execute(
        c, hub, approved(hub, catalogus("huis-b", _nest(MAX_PARAMETER_DIEPTE, {"x": "boiler aan"})), risk_class="R3")
    )
    assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
    assert "boiler_verboden" in [b["code"] for b in r.json()["details"]["blokkades"]], r.text
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0


def test_losse_teksten_in_lijsten_weigert_de_executor_zelf(stack: Stack) -> None:
    """S-P2-010, herstelronde 2: een door de Hub ondertekend en goedgekeurd verzoek (R3) met een losse tekst in een
    lijst (Docker-socket, hostpad "/" in bindvorm, ``--privileged``, ``pid=host``, ongeldige kluisverwijzing) weigert
    de executor zelf met 422; TrueNAS krijgt niets. Een geldige kluisverwijzing in een lijst (``command`` van de
    standaard Custom App) wordt nu gevonden: 501 ``vault_verwijzingen`` en niets geïnstalleerd. Vroeger zag de
    executor geen van beide."""
    hub, c, nas = stack

    def catalogus(naam: str, values: Any) -> dict[str, Any]:
        params = install_params(naam)
        params["app_create"].update(catalog_app="home-assistant", train="community", version="1.2.3", values=values)
        params["manifest"] = {"app_id": naam, "install_reason": "proef met een catalogusapp"}
        return proposal("app.install", app_target(naam), params, expected_version=ABSENT)

    for naam, values, code in (
        ("huis-a", {"volumes": ["/var/run/docker.sock:/var/run/docker.sock"]}, "docker_socket_verboden"),
        ("huis-b", {"a": {"binds": ["/:/host"]}}, "hostpad_verboden"),
        ("huis-c", {"args": [["--privileged"]]}, "privileged_verboden"),
        ("huis-d", {"args": ["pid=host"]}, "host_pid_verboden"),
        ("huis-e", {"geheim": ["vault://ander/x"]}, "vault_ref_ongeldig"),
    ):
        r = execute(c, hub, approved(hub, catalogus(naam, values), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (naam, r.text)
        assert code in [f["code"] for f in r.json()["details"]["fouten"]], (naam, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    r = execute(c, hub, approved(hub, install_prop(command=["--token", "vault://app/demo-app/api_token"])))
    assert r.status_code == 501 and r.json()["code"] == "capability_unavailable", r.text
    assert r.json()["details"] == {"reden": "vault_verwijzingen"} and nas.created == [] and writes(nas) == []


def test_objectvormen_in_catalogusapp_waarden_weigert_de_executor_zelf(stack: Stack) -> None:
    """S-P2-010, herstelronde 3 (R-VEILIG-7, -8, -9; R-TECH-6, -7): een door de Hub ondertekend en goedgekeurd verzoek
    (R3) met in een object van de waarden ``privileged`` 1 of "true", een andere schrijfwijze (``Privileged``,
    ``hostNetwork``), een Docker-/compose-naam (``network_mode``, ``device``, ``Custom-Compose-Config``) of een tekst
    in vlag- of bindvorm (``extra_args``, ``volume``, ``mount.source``) weigert de executor zelf met 422; TrueNAS
    krijgt niets. Vroeger voerde de executor dit uit (``app.create``). Ook in een onderdeel van de standaard Custom
    App. Tegenproef: een gewone opdracht van de standaard Custom App wordt uitgevoerd."""
    hub, c, nas = stack

    def catalogus(naam: str, values: Any) -> dict[str, Any]:
        params = install_params(naam)
        params["app_create"].update(catalog_app="home-assistant", train="community", version="1.2.3", values=values)
        params["manifest"] = {"app_id": naam, "install_reason": "proef met een catalogusapp"}
        return proposal("app.install", app_target(naam), params, expected_version=ABSENT)

    for naam, values, code in (
        ("huis-a", {"a": {"privileged": 1}}, "privileged_verboden"),
        ("huis-b", {"b": {"privileged": "true"}}, "privileged_verboden"),
        ("huis-c", {"c": {"network_mode": "host"}}, "catalogus_waarde_verboden"),
        ("huis-d", {"d": {"device": "/dev/sda"}}, "devices_verboden"),
        ("huis-e", {"e": {"Privileged": True}}, "privileged_verboden"),
        ("huis-f", {"f": {"hostNetwork": True}}, "host_network_zonder_reden"),
        ("huis-g", {"g": {"Custom-Compose-Config": {"services": {}}}}, "compose_verboden"),
        ("huis-h", {"extra_args": "--privileged"}, "privileged_verboden"),
        ("huis-i", {"volume": "/:/host"}, "hostpad_verboden"),
        ("huis-j", {"mount": {"type": "bind", "source": "/etc", "target": "/e"}}, "hostpad_verboden"),
    ):
        r = execute(c, hub, approved(hub, catalogus(naam, values), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (naam, r.text)
        assert code in [f["code"] for f in r.json()["details"]["fouten"]], (naam, r.text)
    ix = install_prop("demo-ix", resources={"limits": {"cpus": 2, "memory": 1024}, "privileged": 1})
    r = execute(c, hub, approved(hub, ix, risk_class="R3"))
    assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
    assert "privileged_verboden" in [f["code"] for f in r.json()["details"]["fouten"]], r.text
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    opdracht = install_prop(command=["java", "-cp", "/app/lib/*:/app/classes", "nl.Main"])
    r = execute(c, hub, approved(hub, opdracht))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and len(nas.created) == 1
    assert nas.created[0]["values"]["command"] == ["java", "-cp", "/app/lib/*:/app/classes", "nl.Main"]


def test_zfs_eigenschappen_en_acl_blok_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-76 (KLEIN-75 A5 en A1): een ondertekend en goedgekeurd verzoek (R3) met ``ix_volume_config.properties``
    (``mountpoint`` /etc), of bij de standaard Custom App met een ``acl``-blok naast ``acl_enable: false``, weigert de
    executor zelf met 422; TrueNAS krijgt niets. Vroeger ging dit door tot ``app.create``."""
    hub, c, nas = stack
    ixvol = {
        "type": "ix_volume",
        "mount_path": "/config",
        "ix_volume_config": {"acl_enable": False, "dataset_name": "config", "properties": {"mountpoint": "/etc"}},
    }
    acl = {
        "type": "host_path",
        "mount_path": "/data",
        "host_path_config": {"path": "/mnt/testpool/apps/demo-app", "acl_enable": False, "acl": {"path": "/etc"}},
    }
    cat = install_params("huis-z")
    cat["app_create"].update(
        catalog_app="home-assistant", train="community", version="1.2.3", values={"storage": {"config": ixvol}}
    )
    cat["manifest"] = {"app_id": "huis-z", "install_reason": "proef met een catalogusapp"}
    for prop, codes in (
        (install_prop("demo-ix", storage=[ixvol]), {"zfs_eigenschappen_verboden", "hostpad_verboden"}),
        (install_prop("demo-acl", storage=[acl]), {"acl_verboden", "hostpad_verboden"}),
        (proposal("app.install", app_target("huis-z"), cat, expected_version=ABSENT), {"zfs_eigenschappen_verboden"}),
    ):
        r = execute(c, hub, approved(hub, prop, risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
        assert codes <= {f["code"] for f in r.json()["details"]["fouten"]}, r.text
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0  # fmt: skip


def test_acl_blok_in_een_opslagregel_van_een_ander_type_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-76, R-VEILIG-1: een ondertekend en goedgekeurd verzoek (R3) met ``host_path_config.acl`` in een
    opslagregel van type ix_volume of tmpfs weigert de executor zelf met 422 (``acl_verboden``, en
    ``hostpad_verboden`` op ``acl.path``); ook een ``ix_volume_config`` in een tmpfs-regel (``opslag_verboden``).
    TrueNAS krijgt niets. Vroeger ging dit door tot ``app.create``. Tegenproef: de opslagregels die appstore-en-fork
    maakt, met een lege config van een ander type ernaast, worden uitgevoerd."""
    hub, c, nas = stack
    acl = {"path": "/etc", "entries": [{"id_type": "USER", "id": 0, "access": "FULL_CONTROL"}]}
    acl["options"] = {"force": True}
    ixvol = {"type": "ix_volume", "mount_path": "/config"}
    ixvol["ix_volume_config"] = {"acl_enable": False, "dataset_name": "c"}
    tmpfs = {"type": "tmpfs", "mount_path": "/cache", "tmpfs_config": {"size": 100}}
    for naam, regel, codes in (
        ("demo-acl-ix", {**ixvol, "host_path_config": {"acl": acl}}, {"acl_verboden", "hostpad_verboden"}),
        ("demo-acl-tmpfs", {**tmpfs, "host_path_config": {"acl_enable": True, "acl": acl}}, {"acl_verboden"}),
        ("demo-vreemd", {**tmpfs, "ix_volume_config": {"acl_enable": False, "dataset_name": "x"}}, {"opslag_verboden"}),
    ):
        r = execute(c, hub, approved(hub, install_prop(naam, storage=[regel]), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (naam, r.text)
        assert codes <= {f["code"] for f in r.json()["details"]["fouten"]}, (naam, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    geldig = install_params()["app_create"]["values"]["storage"] + [{**ixvol, "host_path_config": None}, tmpfs]
    r = execute(c, hub, approved(hub, install_prop("demo-geldig", storage=geldig)))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == geldig  # fmt: skip


def test_smb_wachtwoord_en_datasetnaam_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-78 (KLEIN-75 A6 en A3): een ondertekend en goedgekeurd verzoek (R3) met bij een catalogusapp SMB-opslag
    (``opslag_verboden``, ook met een kluisverwijzing als wachtwoord; herstel R-VEILIG-1), of met een
    ``ix_volume_config.dataset_name`` die geen veilige ZFS-naam is (``patroon``; ook bij de standaard Custom App),
    weigert de executor zelf met 422; TrueNAS krijgt niets. Tegenproef: een kluisverwijzing buiten SMB-opslag geeft
    eerlijk 501, en een gewone datasetnaam wordt uitgevoerd."""
    hub, c, nas = stack

    def catalogus(naam: str, values: Any) -> dict[str, Any]:
        params = install_params(naam)
        params["app_create"].update(catalog_app="home-assistant", train="community", version="1.2.3", values=values)
        params["manifest"] = {"app_id": naam, "install_reason": "proef met een catalogusapp"}
        return proposal("app.install", app_target(naam), params, expected_version=ABSENT)

    def smb(wachtwoord: str) -> dict[str, Any]:
        cifs = {"server": "server.test", "path": "share", "username": "gast", "password": wachtwoord}
        return {"storage": {"smb": {"type": "cifs", "mount_path": "/smb", "cifs_config": cifs}}}

    def ixvol(naam: str) -> dict[str, Any]:
        cfg = {"acl_enable": False, "dataset_name": naam}
        return {"type": "ix_volume", "mount_path": "/config", "ix_volume_config": cfg}

    for prop, code in (
        (catalogus("huis-smb", smb("nep-wachtwoord-test")), "opslag_verboden"),
        (catalogus("huis-smb-kluis", smb("vault://app/huis-smb-kluis/smb")), "opslag_verboden"),
        (catalogus("huis-ds", {"storage": {"config": ixvol("../../x")}}), "patroon"),
        (install_prop("demo-ds", storage=[ixvol("/etc")]), "patroon"),
    ):
        r = execute(c, hub, approved(hub, prop, risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
        assert code in {f["code"] for f in r.json()["details"]["fouten"]}, r.text
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    kluis = {"app": {"wachtwoord": "vault://app/huis-kluis/x"}, "storage": {"config": ixvol("config")}}
    r = execute(c, hub, approved(hub, catalogus("huis-kluis", kluis), risk_class="R3"))
    assert r.status_code == 422 and r.json()["details"]["fouten"][0]["code"] == "catalogusversie_niet_toegelaten"
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    met_kluis = install_prop(envs=[{"name": "DB_PASSWORD", "value": "vault://app/demo-app/db_password"}])
    r = execute(c, hub, approved(hub, met_kluis))
    assert r.status_code == 501 and r.json()["details"] == {"reden": "vault_verwijzingen"}, r.text
    assert nas.created == [] and writes(nas) == []
    r = execute(c, hub, approved(hub, install_prop("demo-ds-goed", storage=[ixvol("config")])))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == [ixvol("config")]


def test_smb_opslag_van_een_catalogusapp_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-78, herstel R-VEILIG-1 (besluit van de regisseur: KLEIN-75 A6 optie b): een ondertekend en goedgekeurd
    verzoek (R3) voor een catalogusapp met SMB-opslag weigert de executor zelf met 422 (``opslag_verboden``), ook als
    het wachtwoord via ``cifs_config.options`` (pass=, password=, password2=, PASS=, credentials=) of via een komma in
    ``username`` of ``domain`` meegaat, in een andere schrijfwijze en in een lijst van opslagregels. TrueNAS krijgt
    niets: geen app.create en geen enkele schrijfaanroep. Alleen nep-testwaarden."""
    hub, c, nas = stack
    ref = "vault://app/huis/smb"
    vormen = [
        {"options": ["pass=nep-wachtwoord-test"]},
        {"options": ["password=nep-wachtwoord-test"]},
        {"options": ["password2=nep-wachtwoord-test"]},
        {"options": ["PASS=nep-wachtwoord-test"]},
        {"options": ["credentials=/x"]},
        {"password": ref, "options": ["pass=nep-wachtwoord-test"]},
        {"username": "gast,pass=nep-wachtwoord-test"},
        {"domain": "WG,pass=nep-wachtwoord-test"},
        {"password": "nep-wachtwoord-test"},
        {"password": ref},
    ]
    for i, extra in enumerate(vormen):
        cfg = {"server": "server.test", "path": "share", "username": "gast", **extra}
        for j, values in enumerate(
            (
                {"storage": {"smb": {"type": "cifs", "mount_path": "/smb", "cifs_config": cfg}}},
                {"storage": {"smb": {"Type": "CIFS", "mount_path": "/smb", "Cifs-Config": cfg}}},
                {"storage": {"additional_storage": [{"type": "cifs", "mount_path": "/smb", "cifs_config": cfg}]}},
            )
        ):
            naam = f"huis-smb-{i}-{j}"
            params = install_params(naam)
            params["app_create"].update(catalog_app="home-assistant", train="community", version="1.2.3", values=values)
            params["manifest"] = {"app_id": naam, "install_reason": "proef met een catalogusapp"}
            prop = proposal("app.install", app_target(naam), params, expected_version=ABSENT)
            r = execute(c, hub, approved(hub, prop, risk_class="R3"))
            assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (extra, j, r.text)
            assert "opslag_verboden" in {f["code"] for f in r.json()["details"]["fouten"]}, (extra, j, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0


def test_nfs_opslag_van_een_catalogusapp_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-83 (KLEIN-75 A7; besluit van de regisseur, zelfde lijn als SMB): een ondertekend en goedgekeurd verzoek
    (R3) voor een catalogusapp met NFS-opslag weigert de executor zelf met 422 (``opslag_verboden``, niet de
    misleidende ``hostpad_verboden`` op het exportpad), ook met een exportpad zonder "/" (dat ging eerder door tot
    TrueNAS), in een andere schrijfwijze en in een lijst van opslagregels. TrueNAS krijgt niets: geen app.create en
    geen enkele schrijfaanroep."""
    hub, c, nas = stack
    vormen = [
        {"server": "server.test", "path": "/export/media"},
        {"server": "server.test", "path": "export/media"},
        {"server": "server.test,nolock", "path": "export", "options": ["vers=4"]},
    ]
    for i, cfg in enumerate(vormen):
        for j, values in enumerate(
            (
                {"storage": {"media": {"type": "nfs", "mount_path": "/media", "nfs_config": cfg}}},
                {"storage": {"media": {"Type": "NFS", "mount_path": "/media", "Nfs-Config": cfg}}},
                {"storage": {"additional_storage": [{"type": "nfs", "mount_path": "/media", "nfs_config": cfg}]}},
            )
        ):
            naam = f"huis-nfs-{i}-{j}"
            params = install_params(naam)
            params["app_create"].update(catalog_app="home-assistant", train="community", version="1.2.3", values=values)
            params["manifest"] = {"app_id": naam, "install_reason": "proef met een catalogusapp"}
            prop = proposal("app.install", app_target(naam), params, expected_version=ABSENT)
            r = execute(c, hub, approved(hub, prop, risk_class="R3"))
            assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (cfg, j, r.text)
            codes = {f["code"] for f in r.json()["details"]["fouten"]}
            assert "opslag_verboden" in codes and "hostpad_verboden" not in codes, (cfg, j, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0


def test_onbekende_opslagsleutel_van_de_standaard_custom_app_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-80 (KLEIN-75 A2): een ondertekend en goedgekeurd verzoek (R3) voor de standaard Custom App met een
    opslagsleutel buiten de witte lijst (``create_host_path``, ``propagation``, ``auto_permissions``, tmpfs ``exec``,
    ``uid``, ``mode``, een onbekende sleutel op de regel) weigert de executor zelf met 422 (``onbekend_veld``);
    TrueNAS krijgt niets. Tegenproef: de opslagregels die appstore-en-fork maakt, worden uitgevoerd."""
    hub, c, nas = stack
    hostpad = {"type": "host_path", "read_only": False, "mount_path": "/data"}
    hostpad["host_path_config"] = {"acl_enable": False, "path": "/mnt/testpool/apps/demo-app"}
    ixvol = {"type": "ix_volume", "read_only": False, "mount_path": "/config"}
    ixvol["ix_volume_config"] = {"acl_enable": False, "dataset_name": "config"}
    tmpfs = {"type": "tmpfs", "read_only": False, "mount_path": "/cache", "tmpfs_config": {"size": 256}}
    for i, regel in enumerate(
        (
            {**hostpad, "host_path_config": {**hostpad["host_path_config"], "create_host_path": True}},
            {**hostpad, "host_path_config": {**hostpad["host_path_config"], "propagation": "rshared"}},
            {**ixvol, "ix_volume_config": {**ixvol["ix_volume_config"], "auto_permissions": True}},
            {**tmpfs, "tmpfs_config": {"size": 256, "exec": True, "uid": 0, "mode": "1777"}},
            {**tmpfs, "nocopy": True},
        )
    ):
        r = execute(c, hub, approved(hub, install_prop(f"demo-wl-{i}", storage=[regel]), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (i, r.text)
        assert "onbekend_veld" in {f["code"] for f in r.json()["details"]["fouten"]}, (i, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    r = execute(c, hub, approved(hub, install_prop("demo-wl-goed", storage=[hostpad, ixvol, tmpfs])))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == [hostpad, ixvol, tmpfs]


def test_mount_path_met_opties_en_acl_op_een_ixvolume_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-80, herstel R-VEILIG-1 en R-VEILIG-2: een ondertekend en goedgekeurd verzoek (R3) voor de standaard Custom
    App met een ``mount_path`` dat geen strikt containerpad is (tmpfs-opties na ":" of ",", of een "."-deel voor een
    verboden containerpad; ``mount_verboden``), met twee ix_volume-regels met dezelfde ``dataset_name`` waarvan één
    ``acl_entries`` met een eigen ``path`` en ``options.force`` draagt (``dubbel`` en ``acl_verboden``), of met een
    niet-lege ``acl_entries`` naast ``acl_enable: false`` (``acl_verboden``), weigert de executor zelf met 422;
    TrueNAS krijgt niets. Vroeger gingen deze verzoeken door tot ``app.create``. Tegenproef: alle koppelpaden uit de
    manifesten en de ix_volume-regels van appstore-en-fork worden uitgevoerd."""
    hub, c, nas = stack
    tmpfs = {"type": "tmpfs", "read_only": False, "mount_path": "/cache", "tmpfs_config": {"size": 256}}
    hostpad = {"type": "host_path", "read_only": False, "mount_path": "/data"}
    hostpad["host_path_config"] = {"acl_enable": False, "path": "/mnt/testpool/apps/demo-app"}
    acl = {"path": "/mnt/testpool/andere-app", "entries": [{"id_type": "USER", "id": 568, "access": "MODIFY"}]}
    acl["options"] = {"force": True}

    def ixvol(mount: str, naam: str, **extra: Any) -> dict[str, Any]:
        cfg = {"acl_enable": False, "dataset_name": naam, **extra}
        return {"type": "ix_volume", "read_only": False, "mount_path": mount, "ix_volume_config": cfg}

    gevallen: list[tuple[list[dict[str, Any]], set[str]]] = [
        ([{**tmpfs, "mount_path": m}], {"mount_verboden"})
        for m in ("/cache:exec,mode=1777,=", "/cache,exec", "/proc:=", "/proc/.", "/./proc")
    ]
    gevallen += [
        ([{**hostpad, "mount_path": "/./proc"}], {"mount_verboden"}),
        ([ixvol("/config", "config"), ixvol("/config2", "config", acl_enable=True, acl_entries=acl)],
         {"dubbel", "acl_verboden"}),
        ([ixvol("/config", "config", acl_entries=acl)], {"acl_verboden"}),
    ]  # fmt: skip
    for i, (opslag, codes) in enumerate(gevallen):
        r = execute(c, hub, approved(hub, install_prop(f"demo-mp-{i}", storage=opslag), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (i, r.text)
        assert codes <= {f["code"] for f in r.json()["details"]["fouten"]}, (i, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    mounts = ("/app/data", "/appdata", "/beszel_data", "/cache", "/certs", "/config", "/data", "/media", "/templates",
              "/var/lib/beszel-agent", "/var/lib/postgresql")  # fmt: skip
    geldig = [{**tmpfs, "mount_path": m} for m in mounts] + [ixvol("/x", "appdata"), ixvol("/y", "config"), hostpad]
    r = execute(c, hub, approved(hub, install_prop("demo-mp-goed", storage=geldig)))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == geldig


def test_mount_path_onder_een_verboden_containerpad_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-81: een ondertekend en goedgekeurd verzoek (R3) voor de standaard Custom App met een ``mount_path`` onder
    een verboden containerpad (``/proc/sys``, ``/dev/shm``, ``/sys/fs/cgroup``), bij elk opslagtype, weigert de
    executor zelf met 422 (``mount_verboden``); TrueNAS krijgt niets. Vroeger gingen deze verzoeken door tot
    ``app.create``. Tegenproef: paden die alleen als tekst beginnen met een verboden pad (``/process``,
    ``/devices/shm``) of andere hoofdletters hebben (``/PROC/sys``) worden uitgevoerd."""
    hub, c, nas = stack
    tmpfs = {"type": "tmpfs", "read_only": False, "mount_path": "/cache", "tmpfs_config": {"size": 256}}
    hostpad = {"type": "host_path", "read_only": False, "mount_path": "/data"}
    hostpad["host_path_config"] = {"acl_enable": False, "path": "/mnt/testpool/apps/demo-app"}
    ixvol = {"type": "ix_volume", "read_only": False, "mount_path": "/config"}
    ixvol["ix_volume_config"] = {"acl_enable": False, "dataset_name": "config"}
    gevallen = [{**regel, "mount_path": m} for m in ("/proc/sys", "/dev/shm", "/sys/fs/cgroup")
                for regel in (tmpfs, hostpad, ixvol)]  # fmt: skip
    for i, regel in enumerate(gevallen):
        r = execute(c, hub, approved(hub, install_prop(f"demo-onder-{i}", storage=[regel]), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (i, r.text)
        assert "mount_verboden" in {f["code"] for f in r.json()["details"]["fouten"]}, (i, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    geldig = [{**tmpfs, "mount_path": m} for m in ("/process", "/devices/shm", "/PROC/sys", "/var/run")]
    geldig += [{**hostpad, "mount_path": "/Sys/fs/cgroup"}, {**ixvol, "mount_path": "/proc_data"}]
    r = execute(c, hub, approved(hub, install_prop("demo-onder-goed", storage=geldig)))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == geldig


def test_mount_path_op_een_dockerbestand_of_run_secrets_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-88: een ondertekend en goedgekeurd verzoek (R3) voor de standaard Custom App met een ``mount_path`` op een
    bestand dat Docker zelf beheert (``/etc/hosts``, ``/etc/hostname``, ``/etc/resolv.conf``) of op of onder
    ``/run/secrets``, bij elk opslagtype, weigert de executor zelf met 422 (``mount_verboden``); TrueNAS krijgt niets.
    Vóór KLEIN-88 gingen deze verzoeken door tot ``app.create``. Tegenproef: ``/etc`` en ``/run`` zelf, en paden die
    alleen als tekst zo beginnen (``/etc/hostsx``, ``/run/secretsx``) of andere hoofdletters hebben, worden
    uitgevoerd."""
    hub, c, nas = stack
    tmpfs = {"type": "tmpfs", "read_only": False, "mount_path": "/cache", "tmpfs_config": {"size": 256}}
    hostpad = {"type": "host_path", "read_only": False, "mount_path": "/data"}
    hostpad["host_path_config"] = {"acl_enable": False, "path": "/mnt/testpool/apps/demo-app"}
    ixvol = {"type": "ix_volume", "read_only": False, "mount_path": "/config"}
    ixvol["ix_volume_config"] = {"acl_enable": False, "dataset_name": "config"}
    paden = ("/etc/hosts", "/etc/hostname", "/etc/resolv.conf", "/run/secrets", "/run/secrets/x")
    gevallen = [{**regel, "mount_path": m} for m in paden for regel in (tmpfs, hostpad, ixvol)]
    for i, regel in enumerate(gevallen):
        r = execute(c, hub, approved(hub, install_prop(f"demo-docker-{i}", storage=[regel]), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (i, r.text)
        assert "mount_verboden" in {f["code"] for f in r.json()["details"]["fouten"]}, (i, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    geldig = [{**tmpfs, "mount_path": m} for m in ("/etc", "/run", "/etc/hostsx", "/run/secretsx", "/ETC/hosts")]
    geldig += [{**hostpad, "mount_path": "/etc/resolv.confx"}, {**ixvol, "mount_path": "/Run/secrets"}]
    r = execute(c, hub, approved(hub, install_prop("demo-docker-goed", storage=geldig)))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == geldig


def test_mount_path_op_of_onder_var_run_secrets_weigert_de_executor_zelf(stack: Stack) -> None:
    """KLEIN-90: een ondertekend en goedgekeurd verzoek (R3) voor de standaard Custom App met een ``mount_path`` op of
    onder ``/var/run/secrets`` (in gangbare images via de symlink ``/var/run`` naar ``/run`` gelijk aan
    ``/run/secrets``), bij elk opslagtype, weigert de executor zelf met 422 (``mount_verboden``); TrueNAS krijgt niets.
    Vóór KLEIN-90 ging dit verzoek door tot ``app.create``. Tegenproef: ``/var/run`` zelf, een pad dat alleen als tekst
    zo begint (``/var/run/secretsx``) en andere hoofdletters worden uitgevoerd."""
    hub, c, nas = stack
    tmpfs = {"type": "tmpfs", "read_only": False, "mount_path": "/cache", "tmpfs_config": {"size": 256}}
    hostpad = {"type": "host_path", "read_only": False, "mount_path": "/data"}
    hostpad["host_path_config"] = {"acl_enable": False, "path": "/mnt/testpool/apps/demo-app"}
    ixvol = {"type": "ix_volume", "read_only": False, "mount_path": "/config"}
    ixvol["ix_volume_config"] = {"acl_enable": False, "dataset_name": "config"}
    paden = ("/var/run/secrets", "/var/run/secrets/x")
    gevallen = [{**regel, "mount_path": m} for m in paden for regel in (tmpfs, hostpad, ixvol)]
    for i, regel in enumerate(gevallen):
        r = execute(c, hub, approved(hub, install_prop(f"demo-varrun-{i}", storage=[regel]), risk_class="R3"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", (i, r.text)
        assert "mount_verboden" in {f["code"] for f in r.json()["details"]["fouten"]}, (i, r.text)
    assert nas.created == [] and writes(nas) == [] and nas.logins == 0
    geldig = [{**tmpfs, "mount_path": m} for m in ("/var/run", "/var/run/secretsx", "/VAR/run/secrets")]
    geldig += [{**hostpad, "mount_path": "/var/run/secret"}, {**ixvol, "mount_path": "/var/Run/secrets"}]
    r = execute(c, hub, approved(hub, install_prop("demo-varrun-goed", storage=geldig)))
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert writes(nas) == ["app.create"] and nas.created[0]["values"]["storage"] == geldig


def test_bijwerken_naar_een_emby_image_weigert_de_executor_zelf(stack: Stack) -> None:
    """S-P2-010, R-VEILIG-2 en R-TECH-1 (HARDE EIS): een bestaande Custom App omzetten naar een Emby-image maakt er een
    tweede Emby van. De executor herkent het doel ook op de image ná de actie en weigert een ondertekend en
    goedgekeurd verzoek (R3) met de Emby-regel; TrueNAS krijgt niets. Tegenproef: bijwerken binnen dezelfde
    repository blijft R2 en wordt uitgevoerd."""
    hub, c, nas = stack
    emby = {"image": {"repository": "emby/embyserver", "tag": f"4.8.10.0@{DIGEST}"}}
    r = execute(c, hub, approved(hub, app_prop(nas, "app.update", "my-house", emby), risk_class="R3"))
    assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
    assert "emby_nooit_door_platform" in [b["code"] for b in r.json()["details"]["blokkades"]], r.text
    assert writes(nas) == [] and nas.updated == []
    zelfde = {"image": {"repository": "ghcr.io/lvos04/my_house", "tag": f"0.2.0@{DIGEST_B}"}}
    cp = checkpoint(hub, nas=nas)  # de opslag van my-house is een eigen kinddataset
    r = execute(
        c, hub, approved(hub, app_prop(nas, "app.update", "my-house", zelfde), risk_class="R2", backup_checkpoint_id=cp)
    )
    assert r.status_code == 200 and r.json()["methode"] == "app.update", r.text
    assert writes(nas) == ["app.update"]


def test_terugzetten_naar_een_bewaarde_emby_image_weigert_de_executor_zelf(stack: Stack) -> None:
    """S-P2-010, R-VEILIG-2: bij ``app.rollback`` met ``herstel_van`` herkent de executor het doel ook op de image uit
    de bewaarde vorige waarden. Staat daar een Emby-image (bv. omdat het beleid sindsdien strenger is), dan wordt het
    terugzetten geweigerd met de Emby-regel; TrueNAS krijgt niets."""
    hub, c, nas = stack
    herstel_van = str(uuid.uuid4())
    vorige = {"image": {"repository": "emby/embyserver", "tag": f"4.8.10.0@{DIGEST}", "pull_policy": "missing"}}
    Journal(hub.settings.replay_db, hub.settings.secrets_dir).save_values(herstel_van, "my-house", vorige)
    prop = app_prop(nas, "app.rollback", "my-house", {"herstel_van": herstel_van})
    r = execute(c, hub, approved(hub, prop, risk_class="R3"))
    assert r.status_code == 403 and r.json()["code"] == "actie_geweigerd", r.text
    assert "emby_nooit_door_platform" in [b["code"] for b in r.json()["details"]["blokkades"]], r.text
    assert writes(nas) == [] and nas.updated == []


def test_installeren_over_een_bestaande_app_wordt_geweigerd(stack: Stack) -> None:
    hub, c, nas = stack
    r = execute(c, hub, approved(hub, install_prop("my-house")))
    assert r.status_code == 409 and r.json()["code"] == "doel_gewijzigd", r.text
    assert nas.created == []


def test_kluisverwijzingen_bij_installeren_nog_niet_beschikbaar(stack: Stack) -> None:
    hub, c, nas = stack
    prop = install_prop(envs=[{"name": "API_TOKEN", "value": "vault://app/demo-app/api_token"}])
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 501 and r.json()["code"] == "capability_unavailable", r.text
    assert r.json()["details"] == {"reden": "vault_verwijzingen"} and nas.created == []


def test_andere_digest_dan_goedgekeurd_is_een_afwijking_en_stopt_de_executor(stack: Stack) -> None:
    hub, c, nas = stack
    nas.digest_override[REPO] = DIGEST_B  # de registry levert iets anders dan de gepinde digest
    prop = install_prop()
    req = approved(hub, prop)
    r = execute(c, hub, req)
    assert r.status_code == 409 and r.json()["code"] == "afwijking", r.text
    d = r.json()["details"]
    assert d["reden"] == "digest_verschilt" and d["gestopt"] is True and d["methode"] == "app.create"
    assert d["afwijkingen"] == [
        {"code": "digest_verschilt", "verwacht": f"{REPO}@{DIGEST}", "gevonden": [f"{REPO}@{DIGEST_B}"]}
    ]
    assert d["before_hash"] != d["after_hash"] and d["request_id"] == req["approval"]["request_id"]

    st = c.get("/api/v1/status").json()
    assert st["gestopt"]["reden"] == "digest_verschilt" and st["gestopt"]["request_id"] == d["request_id"]
    assert st["uitvoeren"] == {"mogelijk": False, "reden": "executor_gestopt"}
    pagina = c.get("/").text
    assert "Gestopt" in pagina and "executor_gestopt" in pagina
    j = journaal(c, hub, d["request_id"])
    assert j["gestopt"] is True and j["uitvoeringen"][0]["status"] == "afwijking"

    # Gestopt: ook een onschuldige herstart wordt niet meer uitgevoerd, ook niet na een herstart van de executor.
    voor = list(nas.mutations)
    for client in (c, hub_client(hub)):
        r = execute(client, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"))
        assert r.status_code == 409 and r.json()["code"] == "executor_gestopt", r.text
        assert r.json()["details"]["reden"] == "digest_verschilt"
    assert nas.mutations == voor


# ------------------------------------------------------------------ verwijderen: alleen containers
def test_verwijderen_is_container_only_data_blijft(stack: Stack) -> None:
    hub, c, nas = stack
    datasets = sorted(nas.datasets())
    snapshots = copy.deepcopy(nas.data["snapshots"])
    r = execute(c, hub, approved(hub, app_prop(nas, "app.uninstall", "my-house")))
    assert r.status_code == 200, r.text
    assert r.json()["methode"] == "app.delete" and r.json()["resource_etag"] == ABSENT
    assert r.json()["readback"] == {"naam": "my-house", "afwezig": True}
    assert nas.deleted == [("my-house", {"remove_images": False, "remove_ix_volumes": False})]
    assert sorted(nas.datasets()) == datasets and nas.data["snapshots"] == snapshots
    assert writes(nas) == ["app.delete"]


def test_verwijderen_vraagt_altijd_een_goedkeuring(stack: Stack) -> None:
    hub, c, nas = stack
    prop = app_prop(nas, "app.uninstall", "my-house")
    r = execute(c, hub, signed(hub, prop, risk_class="R1"))
    assert r.status_code == 403 and r.json()["code"] == "risicoklasse_te_laag", r.text
    r = execute(c, hub, signed(hub, prop, risk_class="R2"))
    assert r.status_code == 403 and r.json()["code"] == "goedkeuring_ontbreekt", r.text
    assert nas.deleted == []


def test_verwijderen_van_een_app_die_er_niet_is(stack: Stack) -> None:
    hub, c, nas = stack
    prop = proposal("app.uninstall", app_target("bestaat-niet"), expected_version="sha256:" + "0" * 64)
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "doel_bestaat_niet", r.text
    assert writes(nas) == []


# ------------------------------------------------------------------ bijwerken en terugzetten
def test_bijwerken_en_terugzetten_met_de_bewaarde_vorige_waarden(stack: Stack) -> None:
    hub, c, nas = stack
    envs = [
        {"name": "APP_MODE", "value": "prod"},
        {"name": "PROEF_INSTELLING", "value": "waarde-alleen-in-de-kluis-417"},
    ]
    assert execute(c, hub, approved(hub, install_prop(envs=envs))).status_code == 200
    vorige = copy.deepcopy(nas.created[0]["values"])
    assert vorige["envs"] == envs

    prop = app_prop(nas, "app.update", "demo-app", {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}})
    req = approved(hub, prop)
    r = execute(c, hub, req)
    assert r.status_code == 200, r.text
    assert r.json()["methode"] == "app.update" and r.json()["readback"]["images"] == [f"{REPO}:1.2.4@{DIGEST_B}"]
    assert r.json()["readback"]["digests"] == [f"{REPO}@{DIGEST_B}"]
    naam, opties = nas.updated[-1]
    assert naam == "demo-app" and set(opties) == {"values"} and set(opties["values"]) == {"image"}
    assert opties["values"]["image"] == {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}", "pull_policy": "missing"}
    update_id = req["approval"]["request_id"]

    # Terugzetten = app.update met de waarden die de executor vóór de wijziging zelf uit app.config las.
    terug = app_prop(nas, "app.rollback", "demo-app", {"herstel_van": update_id})
    r = execute(c, hub, approved(hub, terug))
    assert r.status_code == 200, r.text
    assert r.json()["methode"] == "app.update" and r.json()["readback"]["images"] == [f"{REPO}:1.2.3@{DIGEST}"]
    naam, opties = nas.updated[-1]
    assert naam == "demo-app" and opties == {"values": vorige}
    assert writes(nas) == ["app.create", "app.update", "app.update"]
    assert "app.update(custom_compose)" not in nas.mutations
    # KLEIN-85: waarden die het huidige beleid toelaat geven bij de hercontrole geen melding; antwoord ongewijzigd.
    assert r.json()["waarschuwingen"] == [] and "hercontrole" not in r.json()

    # De vorige waarden staan alleen versleuteld in het journaal van de executor (ook niet in het WAL-bestand).
    ruw = b"".join(p.read_bytes() for p in hub.settings.replay_db.parent.glob(hub.settings.replay_db.name + "*"))
    assert b"SQLite format 3" in ruw
    assert b"PROEF_INSTELLING" not in ruw and b"waarde-alleen-in-de-kluis-417" not in ruw


def test_mislukte_rollback_blijft_zichtbaar_en_wordt_niet_herhaald(stack: Stack) -> None:
    hub, c, nas = stack
    assert execute(c, hub, approved(hub, install_prop())).status_code == 200
    nieuw = {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}}
    update = app_prop(nas, "app.update", "demo-app", nieuw)
    assert execute(c, hub, approved(hub, update)).status_code == 200
    terug = app_prop(nas, "app.rollback", "demo-app", {"herstel_van": update["idempotency_key"]})
    verzoek = approved(hub, terug)
    nas.fail["app.update"] = "Terugzetten mislukt in de simulator."
    antwoord = execute(c, hub, verzoek)
    assert antwoord.status_code == 502 and antwoord.json()["code"] == "uitvoering_mislukt"
    details = antwoord.json()["details"]
    assert details["reden"] == "job_mislukt" and details["before_hash"] == details["after_hash"]
    assert journaal(c, hub, terug["idempotency_key"])["uitvoeringen"][0]["status"] == "mislukt"
    assert c.get("/api/v1/status").status_code == 200
    assert execute(c, hub, verzoek).status_code == 409
    assert writes(nas) == ["app.create", "app.update", "app.update"]


def test_terugzetten_met_waarden_buiten_het_huidige_beleid_gaat_door_met_een_melding(
    stack: Stack, caplog: pytest.LogCaptureFixture
) -> None:
    """KLEIN-85 (besluit van de gebruiker 2026-11-14: hercontrole, alleen melden). Bewaarde vorige waarden die het
    huidige beleid niet meer toelaat (ZFS-eigenschappen en een ACL op een ixVolume) gaan bij het terugzetten door
    dezelfde ``validate_parameters``. Het terugzetten gaat door met precies dezelfde waarden en dezelfde aanroep naar
    TrueNAS; de overtreding staat als waarschuwing en ``hercontrole`` (alleen codes en aantal) in het antwoord, in het
    journaal en in één logregel, nooit met een waarde."""
    hub, c, nas = stack
    geheim = "waarde-alleen-in-de-kluis-858"
    assert execute(c, hub, approved(hub, install_prop(envs=[{"name": "PROEF", "value": geheim}]))).status_code == 200
    vorige = copy.deepcopy(nas.created[0]["values"])
    vorige["storage"].append(
        {
            "type": "ix_volume",
            "mount_path": "/cache",
            "ix_volume_config": {
                "dataset_name": "proefcache",
                "acl_enable": False,
                "acl_entries": {"path": "/mnt/testpool/andere-app", "entries": [], "options": {"force": True}},
                "properties": {"mountpoint": "/mnt/testpool/elders"},
            },
        }
    )
    # Het ixVolume uit de bewaarde waarden bestaat als dataset; het checkpoint dekt ook die bestemming (R-HARDE-EIS-4).
    mounts = "ix-apps/app_mounts"
    for ds in ("ix-apps", mounts, f"{mounts}/demo-app", f"{mounts}/demo-app/proefcache"):
        nas.add_dataset(f"testpool/{ds}")
    herstel_van = str(uuid.uuid4())
    Journal(hub.settings.replay_db, hub.settings.secrets_dir).save_values(herstel_van, "demo-app", vorige)
    terug = app_prop(nas, "app.rollback", "demo-app", {"herstel_van": herstel_van})
    req = approved(hub, terug, backup_checkpoint_id=checkpoint(hub, "testpool", "testpool@auto-latest", nas=nas))
    with caplog.at_level("INFO", logger="executor"):
        r = execute(c, hub, req)
    assert r.status_code == 200 and r.json()["status"] == "uitgevoerd", r.text
    assert r.json()["methode"] == "app.update"
    # Precies dezelfde aanroep als zonder hercontrole: app.update met de bewaarde waarden, ongewijzigd.
    assert writes(nas) == ["app.create", "app.update"] and nas.updated[-1] == ("demo-app", {"values": vorige})
    uit = r.json()
    assert "herstelwaarden_buiten_beleid" in uit["waarschuwingen"]
    controle = uit["hercontrole"]
    assert set(controle) == {"overtredingen", "codes"} and controle["overtredingen"] >= 2
    assert {"acl_verboden", "zfs_eigenschappen_verboden"} <= set(controle["codes"])
    assert controle["codes"] == sorted(set(controle["codes"]))
    # Nooit een waarde of geheim in de melding, de logregel of het journaal.
    meldingen = [rec.getMessage() for rec in caplog.records if "herstelwaarden_buiten_beleid" in rec.getMessage()]
    rij = journaal(c, hub, req["approval"]["request_id"])["uitvoeringen"][0]
    assert len(meldingen) == 1 and "acl_verboden" in meldingen[0] and "acl_verboden" in str(rij["detail"])
    for tekst in (str(controle), str(uit["waarschuwingen"]), meldingen[0], str(rij["detail"])):
        for waarde in (geheim, "/mnt/testpool", "proefcache", "/cache", "mountpoint", REPO):
            assert waarde not in tekst, (waarde, tekst)


def test_terugzetten_zonder_overtreding_geeft_geen_melding(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """KLEIN-85: bewaarde waarden die het huidige beleid toelaat: geen waarschuwing, geen ``hercontrole``-veld, geen
    logregel en geen aantekening in het journaal; het antwoord is zoals vóór de hercontrole."""
    hub, c, nas = stack
    assert execute(c, hub, approved(hub, install_prop())).status_code == 200
    vorige = copy.deepcopy(nas.created[0]["values"])
    herstel_van = str(uuid.uuid4())
    Journal(hub.settings.replay_db, hub.settings.secrets_dir).save_values(herstel_van, "demo-app", vorige)
    req = approved(hub, app_prop(nas, "app.rollback", "demo-app", {"herstel_van": herstel_van}))
    with caplog.at_level("INFO", logger="executor"):
        r = execute(c, hub, req)
    assert r.status_code == 200 and r.json()["waarschuwingen"] == [] and "hercontrole" not in r.json(), r.text
    assert nas.updated[-1] == ("demo-app", {"values": vorige})
    assert not [rec for rec in caplog.records if "herstelwaarden_buiten_beleid" in rec.getMessage()]
    assert journaal(c, hub, req["approval"]["request_id"])["uitvoeringen"][0]["detail"] in (None, "")


def test_terugzetten_gaat_door_als_de_hercontrole_zelf_faalt(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    """KLEIN-85, HARDE EIS: een fout in de hercontrole zelf houdt het terugzetten nooit tegen; alleen een melding."""
    hub, c, nas = stack
    assert execute(c, hub, approved(hub, install_prop())).status_code == 200
    vorige = copy.deepcopy(nas.created[0]["values"])
    herstel_van = str(uuid.uuid4())
    Journal(hub.settings.replay_db, hub.settings.secrets_dir).save_values(herstel_van, "demo-app", vorige)

    def kapot(*_a: Any, **_k: Any) -> list[Any]:
        raise RuntimeError("proef")

    monkeypatch.setattr("executor.uitvoeren.validate_parameters", kapot)
    tweede = approved(
        hub,
        app_prop(nas, "app.rollback", "demo-app", {"herstel_van": herstel_van}),
        backup_checkpoint_id=checkpoint(hub, "testpool", "testpool@na-terugzetten", nas=nas),
    )
    r = execute(c, hub, tweede)
    assert r.status_code == 200 and nas.updated[-1] == ("demo-app", {"values": vorige}), r.text
    assert r.json()["hercontrole"] == {"overtredingen": 1, "codes": ["hercontrole_niet_mogelijk"]}


def test_terugzetten_zonder_bekend_herstelpunt(stack: Stack) -> None:
    hub, c, nas = stack
    prop = app_prop(nas, "app.rollback", "my-house", {"herstel_van": str(uuid.uuid4())})
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "herstelpunt_onbekend", r.text
    assert writes(nas) == []


def test_herstelpunt_van_een_andere_app_telt_niet(stack: Stack) -> None:
    hub, c, nas = stack
    assert execute(c, hub, approved(hub, install_prop())).status_code == 200
    req = approved(
        hub, app_prop(nas, "app.update", "demo-app", {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}})
    )
    assert execute(c, hub, req).status_code == 200
    prop = app_prop(nas, "app.rollback", "my-house", {"herstel_van": req["approval"]["request_id"]})
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "herstelpunt_onbekend", r.text
    assert len(nas.updated) == 1


def test_catalogusapp_naar_een_vaste_versie_en_terug(stack: Stack) -> None:
    hub, c, nas = stack
    nas.data["app.query"].append(
        _app(
            "immich",
            "RUNNING",
            "ghcr.io/immich-app/server:1.0.0",
            2283,
            2283,
            "/mnt/testpool/apps/immich",
            "/d",
            catalog_app="immich",
        )
    )
    r = execute(c, hub, approved(hub, app_prop(nas, "app.update", "immich", {"catalog_version": "1.0.1"})))
    assert r.status_code == 200 and r.json()["methode"] == "app.upgrade", r.text
    assert r.json()["readback"]["versie"] == "1.0.1"
    r = execute(c, hub, approved(hub, app_prop(nas, "app.rollback", "immich", {"catalog_version": "1.0.0"})))
    assert r.status_code == 200 and r.json()["methode"] == "app.rollback", r.text
    assert r.json()["readback"]["versie"] == "1.0.0"
    assert ("app.rollback", ["immich", {"app_version": "1.0.0", "rollback_snapshot": False}]) in nas.calls
    # Een image wijzigen kan alleen bij een standaard Custom App.
    prop = app_prop(nas, "app.update", "immich", {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}})
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "doel_past_niet", r.text
    # En een catalogusversie kiezen niet bij een Custom App.
    r = execute(c, hub, approved(hub, app_prop(nas, "app.update", "my-house", {"catalog_version": "1.0.1"})))
    assert r.status_code == 409 and r.json()["code"] == "doel_past_niet", r.text


def test_compose_app_wordt_nooit_gewijzigd(stack: Stack) -> None:
    hub, c, nas = stack
    nas.data["app.query"].append(
        _app("yaml-app", "RUNNING", "ghcr.io/voorbeeld/yaml:1.0.0", 30999, 80, "/m", "/d", custom_app=True)
    )
    prop = app_prop(nas, "app.update", "yaml-app", {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}})
    r = execute(c, hub, approved(hub, prop))
    assert r.status_code == 409 and r.json()["code"] == "doel_past_niet", r.text
    assert nas.updated == [] and writes(nas) == []


# ------------------------------------------------------------------ pool niet gezond (EX11)
@pytest.mark.parametrize("toestand", ["DEGRADED", "FAULTED", "onbekend", "geen_pools", "niet_healthy"])
def test_pool_niet_gezond_of_onbekend_blokkeert_opslagmutaties(stack: Stack, toestand: str) -> None:
    hub, c, nas = stack
    pool = nas.data["pool.query"][0]
    if toestand == "geen_pools":
        nas.data["pool.query"] = []
    elif toestand == "onbekend":
        pool["status"] = None
    elif toestand == "niet_healthy":
        pool["healthy"] = False
    else:
        pool["status"] = toestand
    snap = proposal(
        "zfs.snapshot.create",
        {"host_id": HOST, "dataset": "testpool/apps/mediaguard"},
        {"naam": "asm-proef"},
        expected_version=dataset_etag("testpool/apps/mediaguard"),
    )
    upd = app_prop(nas, "app.update", "my-house", {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}})
    for req in (approved(hub, install_prop()), signed(hub, snap, risk_class="R1"), approved(hub, upd)):
        r = execute(c, hub, req)
        assert r.status_code == 409 and r.json()["code"] == "pool_niet_gezond", r.text
        assert isinstance(r.json()["details"]["pools"], list)
    assert writes(nas) == [] and nas.created == []
    # Geen opslagmutatie: een app herstarten mag nog wel.
    r = execute(c, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"))
    assert r.status_code == 200 and writes(nas) == ["app.redeploy"], r.text


def test_pools_gezond_telt_onbekend_nooit_als_gezond() -> None:
    assert pools_gezond([{"name": "p", "status": "ONLINE", "healthy": True}])[0] is True
    goed = {"name": "p", "status": "ONLINE", "healthy": True}
    for beeld in (
        None,
        [],
        "ONLINE",
        [{"name": "p", "status": "ONLINE"}],
        [{"name": "p", "healthy": True}],
        [{**goed, "status": "DEGRADED"}],  # tegenstrijdig (R-VEILIG-1)
        [{"status": "ONLINE", "healthy": True}],  # naamloos
        [goed, None],  # onleesbare tweede rij
        [goed, "ONLINE"],
    ):
        assert pools_gezond(beeld)[0] is False
    twee = [{"name": "a", "status": "ONLINE", "healthy": True}, {"name": "b", "status": "DEGRADED", "healthy": False}]
    assert pools_gezond(twee) == (
        False,
        [{"pool": "a", "status": "ONLINE", "healthy": True}, {"pool": "b", "status": "DEGRADED", "healthy": False}],
    )


# ------------------------------------------------------------------ snapshots en sandbox-kloon
@pytest.mark.parametrize(("versie", "prefix"), [("25.04.2", "pool"), ("24.10.2", "zfs")])
def test_snapshot_maken_en_klonen_naar_de_sandbox(tmp_path: Path, versie: str, prefix: str) -> None:
    nas = write_nas(version=versie).start()
    try:
        hub = nas_hub(tmp_path / "appdata", nas)
        set_write_key(hub, nas)
        c = hub_client(hub)
        ds = "testpool/apps/mediaguard"
        prop = proposal(
            "zfs.snapshot.create",
            {"host_id": HOST, "dataset": ds},
            {"naam": "asm-proef"},
            expected_version=dataset_etag(ds),
        )
        r = execute(c, hub, signed(hub, prop, risk_class="R1"))
        assert r.status_code == 200, r.text
        assert r.json()["methode"] == f"{prefix}.snapshot.create"
        assert r.json()["readback"] == {
            "snapshot": f"{ds}@asm-proef",
            "aanwezig": True,
            "createtxg": "1001",
            "leden": {ds: "1001"},
            "recursief": False,
        }
        assert r.json()["waarschuwingen"] == []  # vastgelegd als checkpoint (S-P2-050f)
        assert r.json()["before_hash"] != r.json()["after_hash"]
        # Dezelfde naam nogmaals: geweigerd vóór de aanroep.
        prop2 = proposal(prop["action_id"], prop["target"], prop["parameters"], expected_version=dataset_etag(ds))
        r = execute(c, hub, signed(hub, prop2, risk_class="R1"))
        assert r.status_code == 409 and r.json()["code"] == "doel_bestaat_al", r.text

        snap = f"{ds}@asm-proef"
        kloon = proposal(
            "zfs.snapshot.clone_to_sandbox",
            {"host_id": HOST, "snapshot": snap},
            {"doel_dataset": "testpool/asm-sandbox/proef"},
            expected_version=snapshot_etag(snap),
        )
        # De ouderdataset van de sandbox maakt de beheerder; ontbreekt die, dan faalt TrueNAS en is er niets veranderd.
        r = execute(c, hub, signed(hub, kloon, risk_class="R1"))
        assert r.status_code == 502 and r.json()["code"] == "uitvoering_mislukt", r.text
        nas.add_dataset("testpool/asm-sandbox")
        kloon2 = proposal(
            kloon["action_id"], kloon["target"], kloon["parameters"], expected_version=snapshot_etag(snap)
        )
        r = execute(c, hub, signed(hub, kloon2, risk_class="R1"))
        assert r.status_code == 200 and r.json()["methode"] == f"{prefix}.snapshot.clone", r.text
        assert r.json()["readback"] == {"dataset": "testpool/asm-sandbox/proef", "aanwezig": True}
        assert "testpool/asm-sandbox/proef" in nas.datasets()
        assert writes(nas) == [f"{prefix}.snapshot.create", f"{prefix}.snapshot.clone", f"{prefix}.snapshot.clone"]
    finally:
        nas.stop()


def test_snapshot_buiten_de_sandbox_of_op_een_onbekende_dataset(stack: Stack) -> None:
    hub, c, nas = stack
    snap = "testpool/apps@auto-latest"
    for doel in (
        "testpool/media/kloon",
        "testpool/asm-sandbox",
        "anderepool/asm-sandbox/x",
        "testpool/asm-sandbox/a/b",
    ):
        prop = proposal(
            "zfs.snapshot.clone_to_sandbox",
            {"host_id": HOST, "snapshot": snap},
            {"doel_dataset": doel},
            expected_version=snapshot_etag(snap),
        )
        r = execute(c, hub, signed(hub, prop, risk_class="R1"))
        assert r.status_code == 422 and r.json()["code"] == "parameters_ongeldig", r.text
    prop = proposal(
        "zfs.snapshot.create",
        {"host_id": HOST, "dataset": "testpool/bestaat-niet"},
        {"naam": "x"},
        expected_version=dataset_etag("testpool/bestaat-niet"),
    )
    r = execute(c, hub, signed(hub, prop, risk_class="R1"))
    assert r.status_code == 409 and r.json()["code"] == "doel_bestaat_niet", r.text
    assert writes(nas) == []


# ------------------------------------------------------------------ TrueNAS werkt niet mee
def test_methode_ontbreekt_in_deze_versie_capability_unavailable(stack: Stack) -> None:
    hub, c, nas = stack
    nas.hidden.add("app.redeploy")
    r = execute(c, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"))
    assert r.status_code == 501 and r.json()["code"] == "capability_unavailable", r.text
    assert r.json()["details"] == {"methoden": ["app.redeploy"]} and writes(nas) == []


def test_mislukte_job_zonder_wijziging_is_geen_afwijking(stack: Stack) -> None:
    hub, c, nas = stack
    nas.fail["app.redeploy"] = "image pull mislukt"
    prop = app_prop(nas, "app.restart", "my-house")
    r = execute(c, hub, approved(hub, prop, risk_class="R1"))
    assert r.status_code == 502 and r.json()["code"] == "uitvoering_mislukt", r.text
    d = r.json()["details"]
    assert d["reden"] == "job_mislukt" and d["before_hash"] == d["after_hash"]
    assert c.get("/api/v1/status").json()["gestopt"] is None
    rij = journaal(c, hub, prop["idempotency_key"])["uitvoeringen"][0]
    # Alleen de stabiele code en de jobstatus, nooit de vrije fouttekst van TrueNAS (R-VEILIG-4, S-P2-030).
    assert rij["status"] == "mislukt" and rij["detail"] == "job_mislukt [FAILED]"
    assert "image pull mislukt" not in str(journaal(c, hub, prop["idempotency_key"]))
    # Niet gestopt: de volgende actie loopt gewoon.
    del nas.fail["app.redeploy"]
    assert execute(c, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1")).status_code == 200


def test_job_die_slaagt_zonder_iets_te_doen_is_een_afwijking(stack: Stack) -> None:
    hub, c, nas = stack
    nas.silent_noop.add("app.stop")
    r = execute(c, hub, approved(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R2"))
    assert r.status_code == 409 and r.json()["code"] == "afwijking", r.text
    d = r.json()["details"]
    assert d["reden"] == "staat_verschilt" and d["gestopt"] is True
    assert d["afwijkingen"] == [{"code": "staat_verschilt", "verwacht": "STOPPED", "gevonden": "RUNNING"}]
    assert c.get("/api/v1/status").json()["gestopt"]["reden"] == "staat_verschilt"


def test_verwijderen_dat_niets_verwijdert_is_een_afwijking(stack: Stack) -> None:
    hub, c, nas = stack
    nas.silent_noop.add("app.delete")
    r = execute(c, hub, approved(hub, app_prop(nas, "app.uninstall", "my-house")))
    assert r.status_code == 409 and r.json()["details"]["reden"] == "nog_aanwezig", r.text


def test_mislukte_job_met_gewijzigde_toestand_is_een_afwijking(stack: Stack) -> None:
    """TrueNAS meldt een fout, maar de app is wel veranderd: de uitkomst is onbekend → stop."""
    hub, c, nas = stack
    echte = nas._write

    def half(method: str, params: list[Any]) -> Any:
        job_id = echte(method, params)
        if method == "app.stop":
            nas.jobs[job_id].update(state="FAILED", error="halverwege gestopt")
        return job_id

    nas._write = half  # type: ignore[method-assign]
    r = execute(c, hub, approved(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R2"))
    assert r.status_code == 409 and r.json()["code"] == "afwijking", r.text
    assert r.json()["details"]["reden"] == "uitkomst_onbekend" and r.json()["details"]["gestopt"] is True


def test_alleen_lezen_sleutel_kan_niets_uitvoeren(tmp_path: Path, nas: FakeTrueNAS) -> None:
    hub = nas_hub(tmp_path / "appdata", nas)
    set_write_key(hub, nas, READ_KEY, ["READONLY_ADMIN"])
    c = hub_client(hub)
    r = execute(c, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"))
    assert r.status_code == 502 and r.json()["code"] == "uitvoering_mislukt", r.text
    assert r.json()["details"]["reden"] == "truenas_geen_toegang"
    app = nas.app("my-house")
    assert app is not None and app["state"] == "RUNNING"


# ------------------------------------------------------------------ na een schrijfaanroep nooit "niets uitgevoerd"
NIETS_UITGEVOERD = "niets uitgevoerd"
NIET_UITGEVOERD = "niet uitgevoerd"


def test_geweigerde_app_update_na_het_lezen_van_de_config_geeft_nooit_503(stack: Stack) -> None:
    """app.config lukt, app.update wordt door TrueNAS geweigerd (EACCES). De schrijfaanroep heeft TrueNAS bereikt:
    het antwoord is dan nooit 503 met "er is niets uitgevoerd" (dat belooft alleen een fout vóór het schrijven), maar
    502 ``uitvoering_mislukt`` met de before/after-hash uit de eigen readback (S-P2-030)."""
    hub, c, nas = stack
    assert execute(c, hub, approved(hub, install_prop())).status_code == 200
    nas.keys[WRITE_KEY].deny.add("app.update")
    prop = app_prop(nas, "app.update", "demo-app", {"image": {"repository": REPO, "tag": f"1.2.4@{DIGEST_B}"}})
    req = approved(hub, prop)
    r = execute(c, hub, req)
    assert r.status_code != 503 and NIETS_UITGEVOERD not in r.json()["message"], r.text
    assert r.status_code == 502 and r.json()["code"] == "uitvoering_mislukt", r.text
    d = r.json()["details"]
    assert d["reden"] == "truenas_geen_toegang" and d["methode"] == "app.update"
    assert d["before_hash"] == d["after_hash"]
    # Beide aanroepen hebben TrueNAS bereikt; de fake heeft de geweigerde update niet toegepast.
    aanroepen = [m for m, _p in nas.calls]
    assert "app.config" in aanroepen and "app.update" in aanroepen
    assert writes(nas) == ["app.create", "app.update"] and nas.updated == []
    rij = journaal(c, hub, req["approval"]["request_id"])["uitvoeringen"][0]
    assert rij["status"] == "mislukt" and "truenas_geen_toegang" in rij["detail"]


@pytest.mark.parametrize("toegepast", [True, False], ids=["toegepast", "niet_toegepast"])
@pytest.mark.parametrize("code", sorted(NAS_MELDINGEN))
def test_fout_na_de_schrijfaanroep_belooft_nooit_dat_er_niets_is_uitgevoerd(
    stack: Stack, monkeypatch: pytest.MonkeyPatch, code: str, toegepast: bool
) -> None:
    """Elke foutcode die vóór het schrijven "er is niets uitgevoerd" geeft (``NAS_MELDINGEN``, waaronder alle 503's),
    komt hier pas NA de schrijfaanroep: TrueNAS heeft ``app.stop`` aangenomen (er is een job; wel of niet toegepast)
    en daarna faalt het opvragen van de jobstatus. De uitkomst is dan onbekend: altijd 409 ``afwijking`` met
    ``uitkomst_onbekend`` en de executor gestopt; nooit 503, nooit 502 en nooit "niets uitgevoerd" of "niet
    uitgevoerd" (S-P2-030, R-TECH-1; ADR-0030 besluit 14). 502 blijft alleen voor een aanroep die TrueNAS zelf weigert
    of een job die FAILED/ABORTED meldt (``test_geweigerde_app_update_na_het_lezen_van_de_config_geeft_nooit_503``,
    ``test_mislukte_job_zonder_wijziging_is_geen_afwijking``)."""
    hub, c, nas = stack
    if not toegepast:
        nas.silent_noop.add("app.stop")
    echte_call = NasClient.call

    def peilen_faalt(self: NasClient, method: str, *params: Any, timeout: float | None = None) -> Any:
        if method == "core.get_jobs":
            raise NasFout(code, method)
        return echte_call(self, method, *params, timeout=timeout)

    monkeypatch.setattr(NasClient, "call", peilen_faalt)
    req = approved(hub, app_prop(nas, "app.stop", "my-house"), risk_class="R2")
    r = execute(c, hub, req)
    melding = r.json()["message"]
    assert r.status_code != 503 and NIETS_UITGEVOERD not in melding and NIET_UITGEVOERD not in melding, r.text
    assert "app.stop" in writes(nas) and nas.jobs, "TrueNAS heeft de aanroep aangenomen (er is een job)"
    assert r.status_code == 409 and r.json()["code"] == "afwijking", r.text
    assert r.json()["details"]["reden"] == "uitkomst_onbekend" and r.json()["details"]["gestopt"] is True
    assert journaal(c, hub, req["approval"]["request_id"])["uitvoeringen"][0]["status"] == "afwijking"
    monkeypatch.undo()
    volgende = execute(c, hub, approved(hub, app_prop(nas, "app.restart", "media-source-optimizer"), risk_class="R1"))
    assert volgende.status_code == 409 and volgende.json()["code"] == "executor_gestopt", volgende.text


def test_ander_certificaat_dan_vastgelegd_de_sleutel_wordt_niet_verstuurd(tmp_path: Path, nas: FakeTrueNAS) -> None:
    hub = nas_hub(tmp_path / "appdata", nas)
    NasLinkStore(hub.settings.secrets_dir).save_key(NAS_HOST, nas.port, "0" * 64, WRITE_KEY, ["FULL_ADMIN"])
    c = hub_client(hub)
    r = execute(c, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"))
    assert r.status_code == 503 and r.json()["code"] == "certificaat_gewijzigd", r.text
    assert nas.logins == 0 and nas.calls == []


def test_truenas_onbereikbaar_of_sleutel_ingetrokken(stack: Stack) -> None:
    hub, c, nas = stack
    del nas.keys[WRITE_KEY]
    r = execute(c, hub, approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"))
    assert r.status_code == 503 and r.json()["code"] == "sleutel_geweigerd", r.text
    prop = app_prop(nas, "app.restart", "my-house")
    nas.offline()
    r = execute(c, hub, approved(hub, prop, risk_class="R1"))
    assert r.status_code == 503 and r.json()["code"] == "truenas_onbereikbaar", r.text
    assert writes(nas) == []


def test_trage_truenas_geeft_een_time_out_en_de_volgende_aanroep_klopt(nas: FakeTrueNAS) -> None:
    """De TrueNAS-client draait op een eigen event loop in een eigen thread. Antwoordt TrueNAS te laat, dan volgt
    binnen de tijdslimiet ``truenas_timeout``. Het late antwoord komt daarna nog binnen, maar hoort niet bij de
    volgende aanroep: die krijgt zijn eigen antwoord. Na het sluiten loopt de thread niet meer."""
    import threading
    import time

    from executor.truenas import NasClient, NasFout, fetch_fingerprint

    nas.delays["pool.query"] = 1.5
    client = NasClient(NAS_HOST, nas.port, fetch_fingerprint(NAS_HOST, nas.port), timeout=0.3)
    client.open()
    draad = client._thread
    try:
        assert isinstance(draad, threading.Thread) and draad.name == "nas-client" and draad.is_alive()
        client.login(WRITE_KEY)
        start = time.monotonic()
        with pytest.raises(NasFout) as fout:
            client.call("pool.query")
        assert fout.value.code == "truenas_timeout" and time.monotonic() - start < 1.0
        del nas.delays["pool.query"]
        time.sleep(1.5)  # het late antwoord op pool.query is nu verstuurd
        apps = client.call("app.query")
        assert isinstance(apps, list) and {a["name"] for a in apps} >= {"my-house", "mediaguard"}
        assert client.call("pool.query")[0]["name"] == "testpool"
    finally:
        client.close()
    assert not draad.is_alive() and client._thread is None


def test_onleesbare_sleutelopslag_voert_niets_uit(stack: Stack) -> None:
    hub, c, nas = stack
    prop = app_prop(nas, "app.restart", "my-house")
    (hub.settings.secrets_dir / "naslink.json").write_text("{kapot", encoding="utf-8")
    st = c.get("/api/v1/status").json()
    assert st["schrijfsleutel"] == {"ingesteld": False, "onleesbaar": True, "laatste4": None, "ingesteld_op": None}
    assert st["uitvoeren"] == {"mogelijk": False, "reden": "sleutelopslag_onleesbaar"}
    r = execute(c, hub, approved(hub, prop, risk_class="R1"))
    # ADR-0030 besluit 13 en docs/EXECUTION_REQUEST.md: onleesbare sleutelopslag = 503 schrijfsleutel_onleesbaar, nooit
    # "niet ingesteld" (R-TECH-3, S-P2-020).
    assert r.status_code == 503 and r.json()["code"] == "schrijfsleutel_onleesbaar", r.text
    assert writes(nas) == [] and nas.logins == 0
    pagina = c.get("/").text
    assert "sleutelopslag_onleesbaar" in pagina and 'name="truenas_sleutel"' not in pagina


# ------------------------------------------------------------------ één tegelijk, journaal
def test_een_uitvoering_tegelijk_en_de_nonce_blijft_bruikbaar(tmp_path: Path, nas: FakeTrueNAS) -> None:
    hub = nas_hub(tmp_path / "appdata", nas)
    set_write_key(hub, nas)
    uitvoerder = Uitvoerder(
        policy=POLICY,
        journal=Journal(hub.settings.replay_db, hub.settings.secrets_dir),
        naslink=NasLinkStore(hub.settings.secrets_dir),
        settle_seconds=0.5,
        poll_seconds=0.05,
        timeout=5,
    )
    keys = [hub.policy_key.public_key()]
    req = approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1")
    assert uitvoerder._bezig.acquire(blocking=False)
    try:
        uit = uitvoerder.run(req, keys)
        assert uit.status == 409 and uit.body["code"] == "executor_bezet"
    finally:
        uitvoerder._bezig.release()
    assert writes(nas) == []
    uit = uitvoerder.run(req, keys)  # dezelfde nonce: was nog niet verbruikt
    assert uit.status == 200 and uit.body["status"] == "uitgevoerd"


def test_onbruikbaar_journaal_voert_niets_uit(tmp_path: Path, nas: FakeTrueNAS) -> None:
    hub = nas_hub(tmp_path / "appdata", nas)
    set_write_key(hub, nas)
    kapot = tmp_path / "geen-map" / "executor.sqlite3"
    uitvoerder = Uitvoerder(
        policy=POLICY,
        journal=Journal(kapot, hub.settings.secrets_dir),
        naslink=NasLinkStore(hub.settings.secrets_dir),
    )
    uit = uitvoerder.run(
        approved(hub, app_prop(nas, "app.restart", "my-house"), risk_class="R1"), [hub.policy_key.public_key()]
    )
    assert uit.status == 503 and uit.body["code"] == "journaal_niet_beschikbaar"
    assert writes(nas) == [] and nas.logins == 0


def test_journaal_alleen_voor_de_hub(stack: Stack) -> None:
    hub, c, _nas = stack
    rid = str(uuid.uuid4())
    assert c.get(f"/api/v1/executions/{rid}").status_code == 401
    r = c.get(f"/api/v1/executions/{rid}", headers=auth(hub.user_jwt(["admin"])))
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    r = c.get("/api/v1/executions/geen-uuid", headers=auth(hub.jwt()))
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    assert journaal(c, hub, rid) == {"request_id": rid, "uitvoeringen": [], "gestopt": False}


def test_geen_enkele_route_voert_een_vrije_methode_uit(stack: Stack) -> None:
    """De client van de executor kent alleen leesmethoden en de methoden uit het beleid: er is geen doorgeefroute."""
    from executor.truenas import READ_METHODS, NasClient, NasFout

    toegestaan = {m for a in POLICY.acties.values() if a.uitvoerder == "executor" for m in a.truenas}
    assert toegestaan == {
        "app.redeploy",
        "app.stop",
        "app.start",
        "app.create",
        "app.update",
        "app.upgrade",
        "app.rollback",
        "app.delete",
        "pool.snapshot.create",
        "zfs.snapshot.create",
        "pool.snapshot.clone",
        "zfs.snapshot.clone",
    }
    assert not {m for m in READ_METHODS | toegestaan if "dataset.delete" in m or "snapshot.delete" in m}
    nas_client = NasClient(NAS_HOST, 1, "0" * 64, allowed=frozenset(toegestaan))
    for methode in ("pool.dataset.delete", "filesystem.put", "core.bulk", "system.shutdown", "user.create"):
        with pytest.raises(NasFout) as exc:
            nas_client.call(methode)
        assert exc.value.code == "methode_niet_toegestaan"
