"""Beheer, kluis en contact van koppelingen tegen lokale testgegevens."""

import asyncio
import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from conftest import dienstheaders, enroll_body, idem, login_as, make_user
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import event, select, text, update
from sqlalchemy.orm import Session

from hub import migrations, outbound
from hub.adapters import basis, mediaguard, my_house
from hub.catalog.discovery import discover, is_inventory_fresh
from hub.config import Settings
from hub.deps import get_db
from hub.incidents.rules import ADAPTER_HEALTH_FAILED, ADAPTER_HEALTH_RECOVERED
from hub.inventory import store
from hub.inventory.collector import CollectResult, KindResult, _collect_kind
from hub.inventory.store import prune_runs, save_run
from hub.models import (
    AdapterHouseSnapshot,
    AdapterLink,
    AuditEvent,
    CatalogApp,
    Decision,
    HealthObservation,
    IdempotencyRecord,
    Incident,
    IncidentEvent,
    InventoryRun,
    InventorySnapshot,
    OutboxEvent,
    VaultSecret,
    WebSession,
)
from hub.monitoring import kuma, monitorplan, sources, timeseries
from hub.monitoring.sources import upsert_observation
from hub.registry import expected_repository
from hub.routers import adapterkoppelingen, catalog
from hub.security import new_token, sha256_hex
from hub.servicecalls import CallResult
from hub.timeutil import iso, utcnow
from hub.truenas import normalize
from hub.truenas.capabilities import build_capability_map
from hub.truenas.connection import current_target
from hub.vault import Vault, VaultError

ROUTE = "/api/v1/adapterkoppelingen"
APP_ID = "mediaguard"
ANDERE_APP_ID = "media-source-optimizer"
URL = "https://adapter.example"
TWEEDE_BASIS = f"{URL}:8443"
PEER = str(IPv4Address(bytes((192, 0, 2, 1))))


@pytest.fixture(autouse=True)
def _monitor_bevestigd(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deze tests gaan over adaptergezondheid; de gate van het monitorplan (C1.3-ASM-20) staat hier open en wordt in
    test_monitorplan.py en tests/e2e/test_monitoring_bronnen.py zelf getest."""
    monkeypatch.setattr(monitorplan, "bewaakt", lambda *_a: True)


def _bewaar_apps(db: Session, apps: dict[str, tuple[int, ...]]) -> None:
    nas = current_target(db)
    assert nas is not None
    data = normalize.apps(
        [
            {
                "name": app_id,
                "state": "RUNNING",
                "portals": {f"Web {port}": f"{URL}:{port}/" for port in ports},
                "active_workloads": {
                    "used_ports": [
                        {"protocol": "tcp", "host_ports": [{"host_port": port, "host_ip": PEER}]} for port in ports
                    ],
                },
            }
            for app_id, ports in apps.items()
        ]
    )
    meting = KindResult("apps", "ok", None, "", "app.query", data, utcnow())
    save_run(db, CollectResult("ok", None, nas.url, kinds=[meting]), trigger="test")


@pytest.fixture
def doel(
    app: Any, settings: Settings, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> dict[str, Any]:
    app_id = getattr(request, "param", APP_ID)
    monkeypatch.setattr(outbound, "resolve_peer_addresses", lambda *_args: frozenset({PEER}))
    with app.state.sessionmaker.begin() as db:
        besluit = db.get(Decision, "D03")
        assert besluit is not None
        besluit.status = "Ingevuld"
        besluit.waarde = {"nas_adres": "adapter.example"}
        _bewaar_apps(db, {app_id: (443, 8443)})
        assert discover(db, settings).nieuw == 1
        row = db.scalars(select(CatalogApp)).one()
        assert row.app_id == app_id
        return {"app_id": app_id, "catalog_app_id": str(row.id), "basis_url": URL, "doel_bevestigd": True}


def invoer(waarde: str) -> dict[str, str]:
    return {**idem(), "X-Adapter-Credential": waarde}


@pytest.fixture
def poolkoppeling(admin: Any, doel: dict[str, Any]) -> str:
    gemaakt = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert gemaakt.status_code == 201
    return f"{ROUTE}/{gemaakt.json()['id']}"


def _poolrecht(admin: Any, koppeling: str) -> dict[str, str]:
    uitgifte = admin.put(koppeling + "/poolleesrecht", json={"ingeschakeld": True}, headers=idem())
    assert uitgifte.status_code == 200
    return {"Authorization": f"Bearer {uitgifte.json()['pool_token']}"}


@pytest.mark.parametrize(
    "bronrij",
    [
        {"name": False, "status": "ONLINE", "healthy": True},
        {"name": "proef", "status": "ONLINE"},
        {"name": "proef", "status": "ONLINE", "healthy": "onbekend"},
        {"name": "proef", "status": {"value": "ONLINE"}, "healthy": True},
    ],
    ids=["naam-geen-tekst", "gezondheid-ontbreekt", "gezondheid-geen-boolean", "status-geen-tekst"],
)
def test_poolleesrecht_een_ongeldige_bronrij_maakt_de_hele_meting_onbekend(
    admin: Any, app: Any, poolkoppeling: str, bronrij: dict[str, Any]
) -> None:
    lezer = _poolrecht(admin, poolkoppeling)
    bron = AsyncMock()
    bron.call.return_value = [{"name": "eerste", "status": "ONLINE", "healthy": True}, bronrij]
    meting = asyncio.run(_collect_kind(bron, build_capability_map({"pool.query"}, None), "pools"))
    with app.state.sessionmaker.begin() as db:
        nas = current_target(db)
        assert nas is not None
        save_run(db, CollectResult("ok", None, nas.url, kinds=[meting]), trigger="test")

    antwoord = admin.get("/api/v1/inventory/pools", headers=lezer)
    assert antwoord.status_code == 200
    assert antwoord.json() == {
        "kind": "pools",
        "status": "unknown",
        "reason_code": "meting_onvolledig",
        "observed_at": iso(meting.observed_at),
        "geldig_tot": None,
        "items": [],
    }


@pytest.mark.parametrize("ontdek_afwezigheid", [True, False], ids=["catalogus-bijgewerkt", "tussen-discoveryrondes"])
def test_poolleesrecht_vergt_een_nieuwe_toekenning_na_terugkeer(
    admin: Any,
    app: Any,
    settings: Settings,
    poolkoppeling: str,
    ontdek_afwezigheid: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bronverkeer = Mock(side_effect=AssertionError("Voor dit leesrecht volstaat de opgeslagen inventaris."))
    monkeypatch.setattr(outbound, "request", bronverkeer)
    pools = "/api/v1/inventory/pools"
    oud = _poolrecht(admin, poolkoppeling)
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443, 8443)})
        assert discover(db, settings).ongewijzigd == 1
    assert admin.get(pools, headers=oud).status_code == 200

    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {})
        if ontdek_afwezigheid:
            assert discover(db, settings).verdwenen == 1
    assert admin.get(pools, headers=oud).status_code == 403
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443, 8443)})
        discover(db, settings)
    geweigerd = admin.get(pools, headers=oud)
    assert geweigerd.status_code == 403 and "items" not in geweigerd.json()
    nieuw = _poolrecht(admin, poolkoppeling)
    assert admin.get(pools, headers=oud).status_code == 401
    assert admin.get(pools, headers=nieuw).status_code == 200
    bronverkeer.assert_not_called()


def test_poolleesrecht_zonder_vastgelegde_installatie_wordt_geweigerd(admin: Any, app: Any, poolkoppeling: str) -> None:
    # Een bestaande toekenning van vóór het vastleggen van de installatie bevat alleen de tokenhash.
    token = new_token(mediaguard.POOL_TOKEN_PREFIX)
    with app.state.sessionmaker.begin() as db:
        link = db.scalars(select(AdapterLink)).one()
        link.pool_token_hash = sha256_hex(token)
    pools = "/api/v1/inventory/pools"
    oud = {"Authorization": f"Bearer {token}"}
    antwoord = admin.get(pools, headers=oud)
    assert antwoord.status_code in (401, 403) and "items" not in antwoord.json()
    assert admin.get(pools, headers=_poolrecht(admin, poolkoppeling)).status_code == 200
    assert admin.get(pools, headers=oud).status_code == 401


def test_inventarisonderbreking_oude_opslag_vergt_een_meting_en_herbevestiging(admin, app, settings, werklastbron):
    pad, spoor = werklastbron
    koppeling = pad.removesuffix("/mediaguard")
    dienst = dienstheaders(admin, "home-control-hub")
    pools = "/api/v1/inventory/pools"
    with app.state.sessionmaker.begin() as db:
        inventaris = is_inventory_fresh(db, settings)
        doel = db.scalars(select(CatalogApp)).one()
        link = db.scalars(select(AdapterLink)).one()
        # Formaat van de opgeslagen identiteit, adapterbevestiging en pooltoekenning vóór de verwerkingsvolgorde.
        grens = inventaris["identiteit_sinds"]
        moment = db.scalars(select(InventorySnapshot).where(InventorySnapshot.kind == "catalogus_identiteit")).one()
        moment.data = grens
        oud = sha256_hex(
            json.dumps(
                [str(doel.id), current_target(db).url, grens[doel.runtime_id], doel.bron.get("identiteit_sinds")]
            )
        )
        link.bevestigde_installatie = oud
        token = new_token(f"{mediaguard.POOL_TOKEN_PREFIX}_{oud}")
        link.pool_token_hash = sha256_hex(token)
    pool = {"Authorization": f"Bearer {token}"}
    assert admin.get(pad, headers=dienst).status_code == 403
    assert admin.get(pools, headers=pool).status_code == 403
    assert admin.put(koppeling + "/poolleesrecht", json={"ingeschakeld": True}, headers=idem()).status_code == 409

    with app.state.sessionmaker.begin() as db:
        bewaar_inventaris(db, inventaris["data"])
    assert admin.get(pad, headers=dienst).status_code == 403 and not spoor
    assert admin.get(pools, headers=pool).status_code == 403
    herbevestig_mediaguard(admin, app, koppeling)
    assert admin.get(pad, headers=dienst).json()["status"] == "gemeten"
    assert admin.get(pools, headers=pool).status_code == 401
    assert admin.get(pools, headers=_poolrecht(admin, koppeling)).status_code == 200


def test_poolleesrecht_vergelijkt_ook_de_catalogusgrens_bij_een_klokcorrectie(
    admin: Any, app: Any, poolkoppeling: str
) -> None:
    oud = _poolrecht(admin, poolkoppeling)
    with app.state.sessionmaker.begin() as db:
        doel = db.scalars(select(CatalogApp)).one()
        doel.bron = {**doel.bron, "identiteit_sinds": (utcnow() - timedelta(minutes=1)).isoformat()}
    pools = "/api/v1/inventory/pools"
    assert admin.get(pools, headers=oud).status_code == 403
    assert admin.get(pools, headers=_poolrecht(admin, poolkoppeling)).status_code == 200


def test_poolleesrecht_uitgifte_lezen_en_intrekken(admin: Any, app: Any, doel: dict[str, Any]) -> None:
    sleutel = secrets.token_urlsafe()
    created = admin.post(ROUTE, json=doel, headers=invoer(sleutel))
    assert created.status_code == 201
    link_id = created.json()["id"]
    koppeling = f"{ROUTE}/{link_id}"
    beheer = koppeling + "/poolleesrecht"
    pools = "/api/v1/inventory/pools"
    assert admin.get(koppeling).json()["poolleesrecht"] is False
    assert admin.get(pools, headers={"Authorization": f"Bearer {sleutel}"}).status_code == 401
    for dienst in ("mediaguard", "jelly-leon-platform"):
        grant = admin.post("/api/v1/services/enrollment-tokens", json={"app_id": dienst}).json()
        diensttoken = admin.post("/api/v1/services/enroll", json=enroll_body(dienst, token=grant["enrollment_token"]))
        assert diensttoken.status_code == 200
        geweigerd = admin.get(pools, headers={"Authorization": f"Bearer {diensttoken.json()['service_token']}"})
        assert geweigerd.status_code == 403 and geweigerd.json()["details"] == {"vereiste_scope": "poolstatus.lezen"}

    aanvraag = {**idem(), "If-Match": created.headers["ETag"]}
    uitgifte = admin.put(beheer, headers=aanvraag, json={"ingeschakeld": True})
    assert uitgifte.status_code == 200 and uitgifte.headers["Cache-Control"] == "no-store"
    token = uitgifte.json()["pool_token"]
    replay = admin.put(beheer, headers=aanvraag, json={"ingeschakeld": True})
    assert replay.status_code == 200 and replay.headers["ETag"] == uitgifte.headers["ETag"]
    assert replay.json() == {"id": link_id, "version": uitgifte.json()["version"]}
    assert admin.get(koppeling).json()["poolleesrecht"] is True

    gemeten = utcnow() - timedelta(seconds=30)
    with app.state.sessionmaker.begin() as db:
        nas = current_target(db)
        assert nas is not None
        rijen = normalize.pools(
            [{"name": f"testpool-{i}", "status": "ONLINE", "healthy": True} for i in range(201)]
            + [{"name": "testpool-laatste", "status": "DEGRADED", "healthy": False}]
        )
        save_run(
            db,
            CollectResult(
                "ok", None, nas.url, kinds=[KindResult("pools", "ok", None, "", "pool.query", rijen, gemeten)]
            ),
            trigger="test",
        )
    with TestClient(app, base_url="https://testserver") as dienst:
        assert dienst.get(pools).status_code == 401
        dienst.headers["Authorization"] = f"Bearer {token}"
        meting = dienst.get(pools)
        assert meting.status_code == 200 and meting.headers["Cache-Control"] == "no-store"
        assert meting.json() == {
            "kind": "pools",
            "status": "ok",
            "reason_code": None,
            "observed_at": iso(gemeten),
            "geldig_tot": iso(gemeten + timedelta(seconds=900)),
            "items": [{"status": "ONLINE", "gezond": True}] * 201 + [{"status": "DEGRADED", "gezond": False}],
        }
        opnieuw = dienst.get(pools)
        assert opnieuw.json() == meting.json()
        aanvragen = {meting.headers["X-Trace-Id"], opnieuw.headers["X-Trace-Id"]}
        kijker = admin.get(pools, params={"limit": 1}).json()
        assert kijker["totaal"] == 202 and len(kijker["items"]) == 1 and kijker["next_cursor"]
        assert dienst.get(pools, params={"limit": 1}).status_code == 400
        for pad in (
            "/api/v1/inventory",
            "/api/v1/inventory/datasets",
            "/api/v1/observability/nas",
            "/api/v1/metrics/series",
            "/api/v1/metrics/query?series=1",
            f"{koppeling}/mediaguard",
            "/api/v1/ai/providers",
            "/api/v1/apps",
            "/api/v1/services/self",
            "/connector/v1/discover",
            "/connector/v1/items?type=decision",
            koppeling,
        ):
            assert dienst.get(pad).status_code == 403, pad
        for pad in (
            "/api/v1/inventory/refresh",
            "/api/v1/events/inbox",
            "/api/v1/services/self/rotate",
            "/api/v1/ai/plan",
        ):
            assert dienst.post(pad, headers=idem(), json={}).status_code == 403, pad
        for methode in ("POST", "PUT", "PATCH", "DELETE"):
            assert dienst.request(methode, pools).status_code == 405
        assert dienst.put(beheer, json={"ingeschakeld": True}, headers=idem()).status_code == 403
        assert admin.put(beheer, json={"ingeschakeld": False}, headers=idem()).status_code == 200
        assert dienst.get(pools).status_code == 401
        assert admin.put(beheer, headers=aanvraag, json={"ingeschakeld": True}).json() == replay.json()
        assert dienst.get(pools).status_code == 401

    with app.state.sessionmaker() as db:
        gebruik = db.scalars(select(AuditEvent).where(AuditEvent.action == "inventory.pools.read")).all()
        assert len(gebruik) == 2
        assert {e.trace_id for e in gebruik} == aanvragen
        assert all(
            (e.actor_type, e.actor_id, e.target_id, e.details)
            == ("service", "mediaguard", link_id, {"scope": "poolstatus.lezen"})
            for e in gebruik
        )
        assert token not in str(db.scalars(select(IdempotencyRecord.response_body)).all())
    assert token not in admin.get(koppeling).text and token not in admin.get("/api/v1/audit").text


def test_poolleesrecht_vervanging_doelbinding_en_ontkoppeling(admin: Any, app: Any, doel: dict[str, Any]) -> None:
    created = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    koppeling = f"{ROUTE}/{created.json()['id']}"
    beheer = koppeling + "/poolleesrecht"
    pools = "/api/v1/inventory/pools"

    def uitgeven() -> dict[str, str]:
        antwoord = admin.put(beheer, json={"ingeschakeld": True}, headers=idem())
        assert antwoord.status_code == 200
        return {"Authorization": f"Bearer {antwoord.json()['pool_token']}"}

    oud, nieuw = uitgeven(), uitgeven()
    assert admin.get(pools, headers=oud).status_code == 401
    bereikbaar = admin.get(pools, headers=nieuw)
    assert bereikbaar.status_code == 200 and bereikbaar.json()["status"] == "unknown"
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {ANDERE_APP_ID: (443,)})
    assert admin.get(pools, headers=nieuw).status_code == 403
    assert admin.put(beheer, json={"ingeschakeld": True}, headers=idem()).status_code == 409
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443, 8443)})
    gewijzigd = admin.patch(koppeling, json={"doel_bevestigd": True}, headers=invoer(secrets.token_urlsafe()))
    assert gewijzigd.status_code == 200 and admin.get(pools, headers=nieuw).status_code == 401
    laatst = uitgeven()
    assert admin.delete(koppeling, headers=idem()).status_code == 200
    assert admin.get(pools, headers=laatst).status_code == 401


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_poolleesrecht_niet_op_een_andere_adapter(admin: Any, doel: dict[str, Any]) -> None:
    created = admin.post(ROUTE, json=doel, headers=idem())
    assert created.status_code == 201
    beheer = f"{ROUTE}/{created.json()['id']}/poolleesrecht"
    assert admin.put(beheer, json={"ingeschakeld": True}, headers=idem()).status_code == 403


def test_beheer_kluis_replay_redactie_en_ontkoppelen(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    waarde = secrets.token_urlsafe()
    headers = invoer(waarde)
    response = admin.post(ROUTE, json=doel, headers=headers)
    assert response.status_code == 201, response.json()
    receipt = response.json()
    path = f"{ROUTE}/{receipt['id']}"
    detail = admin.get(path)
    assert detail.status_code == 200
    data = detail.json()
    assert data["laatste4"] == waarde[-4:]
    assert data["ingevoerd_op"]
    assert waarde not in detail.text
    assert "geheim_ref" not in data
    assert response.headers["ETag"]
    replay = admin.post(ROUTE, json=doel, headers=headers)
    assert replay.headers["Idempotent-Replay"] == "true"
    assert replay.json() == receipt

    make_user(admin, "lezer", "viewer")
    viewer = login_as(app, "lezer")
    assert viewer.get(path).status_code == 200
    assert viewer.get(ROUTE).json()["items"] == [data]
    assert viewer.post(ROUTE, json=doel, headers=invoer(waarde)).status_code == 403
    assert viewer.patch(path, json={}, headers=idem()).status_code == 403
    assert viewer.post(f"{path}/test", headers=idem()).status_code == 403
    assert viewer.delete(path, headers=idem()).status_code == 403
    invalid = admin.post(ROUTE, json={**doel, "credential": waarde}, headers=idem())
    assert invalid.status_code == 422
    assert waarde not in invalid.text

    probe = Mock(side_effect=AssertionError("MediaGuard heeft een verzoek ontvangen."))
    monkeypatch.setattr(outbound, "request", probe)
    getest = admin.post(f"{path}/test", headers=idem())
    assert getest.status_code == 200
    contact = admin.get(path)
    assert contact.json()["verbinding"]["status"] == "unknown"
    assert contact.json()["verbinding"]["reason_code"] == "geen_alleen_lezen_bron"
    assert contact.json()["gezondheid"]["status"] == "unknown"
    assert waarde not in contact.text

    with app.state.sessionmaker() as db:
        opgeslagen = db.scalar(select(AdapterLink))
        assert opgeslagen is not None
        ref = opgeslagen.geheim_ref
        kluis = db.scalar(select(VaultSecret).where(VaultSecret.ref == ref))
        assert kluis and waarde.encode() not in kluis.ciphertext
        assert waarde not in json.dumps(list(db.scalars(select(AuditEvent.details))))
        rec = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.key == uuid.UUID(headers["Idempotency-Key"])))
        assert rec
        canonical = json.dumps(doel, sort_keys=True, separators=(",", ":"))
        assert rec.request_hash == hashlib.sha256(f"{ROUTE}\n{canonical}".encode()).hexdigest()
        assert rec.response_body == receipt
        assert opgeslagen.observed_at is None
        assert opgeslagen.laatste_status is None
        opgeslagen.observed_at = utcnow() - timedelta(seconds=901)
        opgeslagen.laatste_status = "healthy"
        db.commit()
    assert waarde not in caplog.text
    verouderd = admin.get(path).json()["verbinding"]
    assert verouderd["status"] == "unknown"
    assert verouderd["reason_code"] == "geen_alleen_lezen_bron"
    assert verouderd["laatste_status"] == "healthy"
    assert verouderd["observed_at"] is not None

    assert admin.delete(path, headers=idem()).status_code == 200
    assert admin.get(path).status_code == 404
    probe.assert_not_called()
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterLink)) is None
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref == ref)) is None
        for recorded in db.scalars(select(IdempotencyRecord).where(IdempotencyRecord.scope.contains(ROUTE))):
            assert set(recorded.response_body) in ({"id", "version"}, {"verwijderd"})


@pytest.mark.parametrize("adres", ["localhost", str(IPv4Address(bytes((169, 254, 169, 254))))])
def test_verboden_basisadres(admin: Any, doel: dict[str, Any], adres: str) -> None:
    response = admin.post(
        ROUTE, json={**doel, "basis_url": f"https://{adres}"}, headers=invoer(secrets.token_urlsafe())
    )
    assert response.status_code == 422
    assert response.json()["details"]["reason"] == "adres_niet_toegestaan"


def test_strijdige_catalogusbestemming(
    admin: Any, app: Any, settings: Settings, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443, 8443), ANDERE_APP_ID: (9443,)})
        assert discover(db, settings).nieuw == 1
    transport = Mock()
    monkeypatch.setattr(outbound, "request", transport)
    for bestemming in (f"{URL}:9443", f"{URL}/andere-app", "https://andere-instantie.example"):
        response = admin.post(ROUTE, json={**doel, "basis_url": bestemming}, headers=invoer(secrets.token_urlsafe()))
        assert response.status_code == 409
        assert response.json()["details"]["reason"] == "doelbinding"
    transport.assert_not_called()
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterLink)) is None
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None


def test_binding_volgt_de_laatst_vastgelegde_poorteigenaar(
    admin: Any, app: Any, settings: Settings, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Mock(side_effect=AssertionError("Deze proef gebruikt geen netwerktransport"))
    monkeypatch.setattr(outbound, "request", transport)
    waarde = secrets.token_urlsafe()
    aangemaakt = admin.post(ROUTE, json=doel, headers=invoer(waarde))
    assert aangemaakt.status_code == 201
    pad = f"{ROUTE}/{aangemaakt.json()['id']}"
    assert admin.post(f"{pad}/test", headers=idem()).status_code == 200
    versie = admin.get(pad).json()["version"]

    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {ANDERE_APP_ID: (443,)})
    with app.state.sessionmaker() as db:
        inventaris = is_inventory_fresh(db, settings)
        assert inventaris["status"] == "ok"
        (eigenaar,) = inventaris["data"]
        assert eigenaar["runtime_id"] == ANDERE_APP_ID
        assert eigenaar["poorten"][0]["host_poort"] == 443
        assert db.scalars(select(CatalogApp)).one().aanwezig

    # De inventaris is vastgelegd. De catalogus bevat nog de vorige poorteigenaar.
    geweigerd = [
        admin.post(f"{pad}/test", headers=idem()),
        admin.patch(pad, json={"doel_bevestigd": True}, headers=invoer(secrets.token_urlsafe())),
        admin.patch(pad, json={}, headers=invoer(secrets.token_urlsafe())),
    ]
    for antwoord in geweigerd:
        assert antwoord.status_code == 409
        assert antwoord.json()["details"]["reason"] == "doelbinding"
    with app.state.sessionmaker() as db:
        link = db.scalars(select(AdapterLink)).one()
        assert link.version == versie
        assert app.state.vault().get(db, link.geheim_ref) == waarde

    assert admin.delete(pad, headers=idem()).status_code == 200
    achterhaalde_koppeling = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert achterhaalde_koppeling.status_code == 409
    assert achterhaalde_koppeling.json()["details"]["reason"] == "doelbinding"
    with app.state.sessionmaker.begin() as db:
        assert db.scalar(select(AdapterLink)) is None
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None
        resultaat = discover(db, settings)
        assert resultaat.nieuw == 1 and resultaat.verdwenen == 1
        opvolger = db.scalars(select(CatalogApp).where(CatalogApp.app_id == ANDERE_APP_ID)).one()
        nieuw_doel = {**doel, "app_id": ANDERE_APP_ID, "catalog_app_id": str(opvolger.id)}
    assert admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe())).status_code == 409
    assert admin.post(ROUTE, json=nieuw_doel, headers=idem()).status_code == 201
    transport.assert_not_called()


def test_herbevestiging_en_wijziging_van_de_catalogusinstantie(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = invoer(secrets.token_urlsafe())
    assert admin.post(ROUTE, json={**doel, "app_id": "my_house"}, headers=headers).status_code == 409
    created = admin.post(ROUTE, json=doel, headers=headers)
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"
    probe = Mock(side_effect=AssertionError("MediaGuard heeft een verzoek ontvangen."))
    monkeypatch.setattr(outbound, "request", probe)
    assert admin.post(f"{path}/test", headers=idem()).status_code == 200
    detail = admin.get(path).json()
    assert detail["verbinding"]["status"] == "unknown"
    assert detail["verbinding"]["reason_code"] == "geen_alleen_lezen_bron"
    ander = {"basis_url": TWEEDE_BASIS, "doel_bevestigd": True}
    assert admin.patch(path, json=ander, headers=idem()).status_code == 422
    afwijkend = {**ander, "basis_url": f"{URL}:9443"}
    geweigerd = admin.patch(path, json=afwijkend, headers=invoer(secrets.token_urlsafe()))
    assert geweigerd.status_code == 409
    assert geweigerd.json()["details"]["reason"] == "doelbinding"
    assert admin.get(path).json() == detail
    with app.state.sessionmaker() as db:
        link = db.scalar(select(AdapterLink))
        assert link is not None
        assert app.state.vault().get(db, link.geheim_ref) == headers["X-Adapter-Credential"]
    updated = admin.patch(path, json=ander, headers=invoer(secrets.token_urlsafe()))
    assert updated.status_code == 200
    assert admin.get(path).json()["basis_url"] == ander["basis_url"]
    with app.state.sessionmaker() as db:
        instance = db.scalar(select(CatalogApp))
        assert instance
        instance.app_id = "my_house"
        db.commit()
    assert admin.post(f"{path}/test", headers=idem()).status_code == 409
    probe.assert_not_called()


@pytest.mark.parametrize(
    "wijziging",
    [
        {"aanwezig": False},
        {"poorten": []},
        {"poorten": [{"protocol": "tcp", "host_poort": 443, "host_ip": str(IPv4Address(bytes((192, 0, 2, 2))))}]},
    ],
    ids=["afwezig", "poort-verdwenen", "ander-netwerkadres"],
)
def test_weggevallen_binding_blokkeert_contact_en_toont_laatst_bekende_meting(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch, wijziging: dict[str, Any]
) -> None:
    created = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"
    probe = Mock(side_effect=AssertionError("MediaGuard heeft een verzoek ontvangen."))
    monkeypatch.setattr(outbound, "request", probe)

    with app.state.sessionmaker.begin() as db:
        link = db.scalars(select(AdapterLink)).one()
        link.observed_at = utcnow()
        link.laatste_status = "healthy"
    meting = admin.get(path).json()["verbinding"]
    assert meting["status"] == "unknown"
    assert meting["laatste_status"] == "healthy"

    with app.state.sessionmaker.begin() as db:
        instance = db.get(CatalogApp, uuid.UUID(doel["catalog_app_id"]))
        assert instance is not None
        for veld, waarde in wijziging.items():
            setattr(instance, veld, waarde)

    status = {
        "status": "unknown",
        "reason_code": "doelbinding",
        "observed_at": meting["observed_at"],
        "laatste_status": "healthy",
    }
    assert admin.get(path).json()["verbinding"] == status
    assert admin.get(ROUTE).json()["items"][0]["verbinding"] == status
    geweigerd = admin.post(f"{path}/test", headers=idem())
    assert geweigerd.status_code == 409
    assert geweigerd.json()["details"]["reason"] == "doelbinding"
    assert admin.patch(path, json={}, headers=invoer(secrets.token_urlsafe())).status_code == 409
    probe.assert_not_called()


def test_mediaguard_toont_alle_metingen_als_onbekend_zonder_bronverkeer(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Mock(side_effect=AssertionError("MediaGuard heeft een verzoek ontvangen."))
    monkeypatch.setattr(outbound, "request", transport)
    gemaakt = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert gemaakt.status_code == 201
    pad = f"{ROUTE}/{gemaakt.json()['id']}"
    headers = idem()
    getest = admin.post(f"{pad}/test", headers=headers)
    assert getest.status_code == 200
    assert set(getest.json()) == {"id", "version"}
    assert admin.post(f"{pad}/test", headers=headers).json() == getest.json()

    detail = admin.get(pad).json()
    assert admin.get(ROUTE).json()["items"] == [detail]
    assert detail["verbinding"]["observed_at"] is None
    assert detail["gezondheid"]["status"] == "unknown"
    onbekend = {
        "status": "unknown",
        "observed_at": None,
        "reason_code": "geen_alleen_lezen_bron",
        "reason": "geen alleen-lezen bron",
    }
    assert detail["mediaguard"] == dict.fromkeys(
        ("wanted", "status", "downloads", "av1", "incidenten", "mediaservers", "noodstop", "opslagprognose", "backups"),
        onbekend,
    )
    assert admin.delete(pad, headers=idem()).status_code == 200
    assert admin.get(pad).status_code == 404
    transport.assert_not_called()
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterLink)) is None
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_koppelcode_wordt_zonder_server_id_geweigerd(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Mock(side_effect=AssertionError("Geen transport zonder bevestigde server-ID."))
    monkeypatch.setattr(outbound, "request", transport)
    waarde = secrets.token_urlsafe()
    response = admin.post(ROUTE, json=doel, headers=invoer(waarde))
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert waarde not in response.text
    transport.assert_not_called()
    with app.state.sessionmaker() as db:
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None


def test_downgrade_wist_alleen_adapteropslag(admin: Any, app: Any, doel: dict[str, Any], settings: Any) -> None:
    from sqlalchemy import inspect

    from hub.vault import make_ref

    created = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert created.status_code == 201
    other_ref = make_ref("monitoring", "testbron")
    other_value = secrets.token_urlsafe()
    vault = app.state.vault()
    with app.state.sessionmaker() as db:
        link = db.scalar(select(AdapterLink))
        assert link
        link_ref = link.geheim_ref
        vault.put(db, other_ref, other_value, actor="test")
        db.commit()

    try:
        migrations.downgrade(settings.database_url, "0016")
        assert "adapter_link" not in inspect(app.state.engine).get_table_names()
        with app.state.sessionmaker() as db:
            assert db.get(CatalogApp, uuid.UUID(doel["catalog_app_id"]))
            assert vault.get(db, other_ref) == other_value
            assert vault.get(db, link_ref) is None
    finally:
        migrations.upgrade(settings.database_url)
    assert "adapter_link" in inspect(app.state.engine).get_table_names()


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_mso_openbare_probes(admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    buiten_witte_lijst = secrets.token_urlsafe()
    responses = {
        "/healthz": {"status": "ok", "version": "1.6.0", "extra": buiten_witte_lijst},
        "/api/v1/setup/status": {
            "setup_required": False,
            "completed": True,
            "version": "1.6.0",
            "admin_exists": True,
            "connectors": {"voorbeeld": {"configured": True, "status": "auth_failed", "url": buiten_witte_lijst}},
        },
    }

    def fake_mso(base: str, method: str, path: str, **options: Any) -> outbound.Response:
        assert base == URL
        assert method == "GET"
        assert set(options) == {"policy", "max_bytes"}
        assert options["policy"].allowed_peer_addresses == frozenset({PEER})
        assert not options["policy"].allow_loopback
        assert options["max_bytes"] == basis.MAX_RESPONSE_BYTES
        return outbound.Response(200, json.dumps(responses[path]).encode())

    transport = Mock(side_effect=fake_mso)
    monkeypatch.setattr(outbound, "request", transport)
    created = admin.post(ROUTE, json=doel, headers=idem())
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"
    headers = idem()
    tested = admin.post(f"{path}/test", headers=headers)
    assert tested.status_code == 200
    assert tested.json()["probes"] == {
        "healthz": {"status": "ok", "version": "1.6.0"},
        "setup": {"setup_required": False, "completed": True, "version": "1.6.0"},
    }
    replay = admin.post(f"{path}/test", headers=headers)
    assert replay.headers["Idempotent-Replay"] == "true"
    assert replay.json() == tested.json()
    assert [call.args[2] for call in transport.call_args_list] == list(responses)
    detail = admin.get(path).json()
    assert detail["verbinding"]["status"] == "healthy"
    assert detail["gezondheid"]["status"] == "unknown"
    assert detail["gezondheid"]["reason_code"] == "capability_unavailable"
    assert "mediaguard" not in detail
    assert detail["laatste4"] == ""
    assert detail["ingevoerd_op"] is None

    with app.state.sessionmaker() as db:
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None
        assert buiten_witte_lijst not in json.dumps(list(db.scalars(select(IdempotencyRecord.response_body))))
        _bewaar_apps(db, {APP_ID: (443,)})
        db.commit()
    assert admin.post(f"{path}/test", headers=idem()).status_code == 409
    assert transport.call_count == 2


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_timeout_na_succes_toont_laatst_bekende_contactmeting(
    admin: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = Mock(
        side_effect=[
            outbound.Response(200, b'{"status":"ok","version":"1.6.0"}'),
            outbound.Response(200, b'{"setup_required":false,"completed":true,"version":"1.6.0"}'),
            outbound.OutboundError("tijdslimiet"),
            outbound.OutboundError("tijdslimiet"),
        ]
    )
    monkeypatch.setattr(outbound, "request", transport)
    gemaakt = admin.post(ROUTE, json=doel, headers=idem())
    assert gemaakt.status_code == 201
    pad = f"{ROUTE}/{gemaakt.json()['id']}"
    assert admin.post(f"{pad}/test", headers=idem()).status_code == 200
    bekend = admin.get(pad).json()["verbinding"]
    assert bekend["status"] == "healthy"
    assert bekend["observed_at"] is not None

    assert admin.post(f"{pad}/test", headers=idem()).status_code == 200
    detail = admin.get(pad).json()
    assert detail["verbinding"] == {
        "status": "unknown",
        "reason_code": "tijdslimiet",
        "observed_at": bekend["observed_at"],
        "laatste_status": "healthy",
    }
    assert admin.get(ROUTE).json()["items"] == [detail]


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_poorteigenaar_per_probe(admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    created = admin.post(ROUTE, json=doel, headers=idem())
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"

    def wissel_poorteigenaar(_base: str, method: str, probe_path: str, **_options: Any) -> outbound.Response:
        assert method == "GET"
        if probe_path == "/healthz":
            with app.state.sessionmaker.begin() as db:
                _bewaar_apps(db, {APP_ID: (443,)})
            return outbound.Response(200, b'{"status":"ok","version":"1.6.0"}')
        raise outbound.OutboundError("doelbinding")

    transport = Mock(side_effect=wissel_poorteigenaar)
    monkeypatch.setattr(outbound, "request", transport)
    tested = admin.post(f"{path}/test", headers=idem())
    assert [call.args[2] for call in transport.call_args_list] == ["/healthz"]
    assert tested.status_code == 409
    assert tested.json()["details"]["reason"] == "doelbinding"
    detail = admin.get(path).json()
    assert detail["verbinding"]["status"] == "unknown"
    assert detail["verbinding"]["reason_code"] == "doelbinding"


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
@pytest.mark.parametrize("herbevestig", [False, True])
def test_herstelsignaal_vereist_eerdere_storing(
    herbevestig: bool, admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    created = admin.post(ROUTE, json=doel, headers=idem())
    assert created.status_code == 201
    link_id = created.json()["id"]
    path = f"{ROUTE}/{link_id}"
    healthz = outbound.Response(200, b'{"status":"ok","version":"1.6.0"}')
    setup = outbound.Response(200, b'{"setup_required":false,"completed":true,"version":"1.6.0"}')
    geweigerd = outbound.Response(403, b'{"code":"forbidden"}')
    antwoorden = [healthz, setup] * 2 + [healthz, geweigerd] + [healthz, setup] * 2
    monkeypatch.setattr(outbound, "request", Mock(side_effect=antwoorden))

    for status in ("healthy", "healthy", "unknown", "healthy", "healthy"):
        assert admin.post(f"{path}/test", headers=idem()).status_code == 200
        assert admin.get(path).json()["verbinding"]["status"] == status
        if herbevestig and status == "unknown":
            etag = admin.get(path).headers["ETag"]
            assert (
                admin.patch(path, json={"doel_bevestigd": True}, headers={**idem(), "If-Match": etag}).status_code
                == 200
            )

    with app.state.sessionmaker() as db:
        events = db.scalars(
            select(OutboxEvent.event_type)
            .where(OutboxEvent.entity_id == link_id, OutboxEvent.event_type.startswith("monitoring.mso_probe."))
            .order_by(OutboxEvent.seq)
        ).all()
    assert events == ["monitoring.mso_probe.failed", "monitoring.mso_probe.recovered"]


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_bevestigingsmelding_voor_mso(admin: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    transport = Mock(side_effect=AssertionError("Een wijziging hoort geen MSO-verzoek te sturen"))
    monkeypatch.setattr(outbound, "request", transport)
    created = admin.post(ROUTE, json=doel, headers=idem())
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"
    wijziging = {"basis_url": TWEEDE_BASIS}
    zonder = admin.patch(path, json=wijziging, headers=idem())
    assert zonder.status_code == 422
    assert zonder.json()["message"] == "Bevestig de nieuwe bestemming."
    bevestigd = {**wijziging, "doel_bevestigd": True}
    geweigerd = admin.patch(path, json=bevestigd, headers=invoer(secrets.token_urlsafe()))
    assert geweigerd.status_code == 422
    assert admin.patch(path, json=bevestigd, headers=idem()).status_code == 200
    transport.assert_not_called()


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_mso_weigert_credentials(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    transport = Mock(side_effect=AssertionError("Een koppelverzoek hoort geen MSO-verzoek te sturen"))
    monkeypatch.setattr(outbound, "request", transport)
    waarde = secrets.token_urlsafe()
    headers = idem()
    for response in (
        admin.post(ROUTE, json={**doel, "username": "voorbeeld", "password": waarde}, headers=headers),
        admin.post(ROUTE, json={**doel, "scopes": ["read"]}, headers=headers),
        admin.post(ROUTE, json=doel, headers={**headers, "X-Adapter-Credential": waarde}),
    ):
        assert response.status_code == 422
        assert waarde not in response.text
    created = admin.post(ROUTE, json=doel, headers=headers)
    assert created.status_code == 201
    assert admin.post(ROUTE, json=doel, headers={**headers, "X-Adapter-Credential": waarde}).status_code == 422
    path = f"{ROUTE}/{created.json()['id']}"
    keuze = {"doel_bevestigd": True}
    patch_headers = idem()
    assert admin.patch(path, json=keuze, headers=patch_headers).status_code == 200
    geweigerd = admin.patch(path, json=keuze, headers={**patch_headers, "X-Adapter-Credential": waarde})
    assert geweigerd.status_code == 422
    assert waarde not in geweigerd.text
    transport.assert_not_called()
    with app.state.sessionmaker() as db:
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None
        assert waarde not in json.dumps(list(db.scalars(select(AuditEvent.details))))
    assert waarde not in caplog.text


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_mso_probeweigering_maakt_geschoond_incident(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch, periodic_run: Any, caplog: Any
) -> None:
    brontekst = secrets.token_urlsafe()
    correlation_id = uuid.uuid4().hex[:12]
    responses = [
        outbound.Response(200, b'{"status":"ok","version":"1.6.0"}'),
        outbound.Response(
            403, json.dumps({"detail": brontekst, "code": "forbidden", "correlation_id": correlation_id}).encode()
        ),
    ]
    monkeypatch.setattr(outbound, "request", Mock(side_effect=responses))
    created = admin.post(ROUTE, json=doel, headers=idem())
    path = f"{ROUTE}/{created.json()['id']}"
    tested = admin.post(f"{path}/test", headers=idem())
    assert tested.status_code == 200
    assert tested.json()["probes"]["setup"] is None
    detail = admin.get(path).json()
    assert detail["verbinding"]["status"] == "unknown"
    assert detail["verbinding"]["reason_code"] == "bron_credential_geweigerd"
    periodic_run("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        incident = db.scalars(select(Incident).where(Incident.onderwerp_id == created.json()["id"])).one()
        assert incident.correlatie_ids == [correlation_id]
        assert brontekst not in json.dumps(list(db.scalars(select(OutboxEvent.payload))))
    assert brontekst not in tested.text
    assert brontekst not in caplog.text


@pytest.mark.parametrize("doel", [ANDERE_APP_ID], indirect=True)
def test_mso_oude_kluiswaarde_is_overbodig(
    admin: Any, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    created = admin.post(ROUTE, json=doel, headers=idem())
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"
    with app.state.sessionmaker.begin() as db:
        link = db.scalars(select(AdapterLink)).one()
        ref = link.geheim_ref
        meta = app.state.vault().put(db, ref, secrets.token_urlsafe(), actor="system:test")
        link.laatste4, link.ingevoerd_op = meta.last4, meta.updated_at

    read_secret = Mock(side_effect=AssertionError("Een openbare probe leest de kluis niet"))
    monkeypatch.setattr("hub.vault.Vault.get", read_secret)
    transport = Mock(
        side_effect=[
            outbound.Response(200, b'{"status":"ok","version":"1.6.0"}'),
            outbound.Response(200, b'{"setup_required":false,"completed":true,"version":"1.6.0"}'),
        ]
    )
    monkeypatch.setattr(outbound, "request", transport)
    assert admin.post(f"{path}/test", headers=idem()).status_code == 200
    assert admin.get(path).json()["verbinding"]["status"] == "healthy"
    assert admin.get(path).json()["laatste4"] == ""
    read_secret.assert_not_called()
    assert admin.patch(path, json={"doel_bevestigd": True}, headers=idem()).status_code == 200
    with app.state.sessionmaker() as db:
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref == ref)) is None


@pytest.fixture
def huis_simulatie(
    doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> tuple[str, dict[str, Any], list[tuple[str, str]]]:
    from hmac import digest

    doel["server_id"], client_id, home_id = (str(uuid.uuid4()) for _ in range(3))
    zone_id, integration_id = (str(uuid.uuid4()) for _ in range(2))
    tekens = [secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8)]
    code = "".join(tekens[:4]) + "-" + "".join(tekens[4:])
    toestand: dict[str, Any] = {
        "token": "shc_" + secrets.token_urlsafe(32),
        "rol": "viewer",
        "purpose": "hub",
        "status": 200,
        "server_id": doel["server_id"],
        "renew_status": 200,
        "worker": {"key": "worker", "state": "ok", "age_s": 0},
        "extra_check": [],
    }
    calls: list[tuple[str, str]] = []

    def transport(base: str, method: str, path: str, **options: Any) -> outbound.Response:
        assert base == URL
        assert options["policy"].allowed_peer_addresses == frozenset({PEER})
        calls.append((method, path))
        headers = options.get("headers") or {}
        status = 200
        if path == "/api/v1/pairing/identity":
            assert "Authorization" not in headers
            body: Any = {"server_id": toestand["server_id"]}
            query = options.get("query")
            if query:
                assert query["client_id"] == client_id
                message = f"shc-identity-v1\n{toestand['server_id']}\n{query['nonce']}"
                key = hashlib.sha256(toestand["token"].encode()).hexdigest()
                body.update(proof_alg="hmac-sha256-v1", proof=digest(key.encode(), message.encode(), "sha256").hex())
        elif path == "/api/v1/pairing/redeem":
            assert method == "POST" and not headers
            assert options["json_body"] == {"code": toestand.get("code", code), "device_name": "Hub"}
            body = {
                "token": toestand["token"],
                "client": {
                    "id": client_id,
                    "role": toestand["rol"],
                    "purpose": toestand["purpose"],
                    "expires_at": (utcnow() + timedelta(days=179)).isoformat(),
                    "revoked": False,
                    "expired": False,
                },
                "server": {"server_id": doel["server_id"], "lan_url": code},
                "user": {"name": code},
            }
        elif path == "/api/v1/health":
            assert method == "GET" and not headers
            body = {"status": "ok", "version": "1.0.0", "detail": code}
        else:
            assert headers == {"Authorization": f"Bearer {toestand['token']}"}
            if path == "/api/v1/clients/self/refresh":
                assert method == "POST"
                status = toestand["renew_status"]
                if status == 200:
                    toestand["token"] = "shc_" + secrets.token_urlsafe(32)
                body = {"token": toestand["token"], "expires_at": (utcnow() + timedelta(days=180)).isoformat()}
            else:
                assert method == "GET"
                status = toestand["status"]
                body = {
                    "/api/v1/system/status": {
                        "version": "1.0.0",
                        "checks": [
                            {"key": "database", "state": "ok", "detail": code},
                            toestand["worker"],
                            *(
                                [{"key": f"integration:{integration_id}", **toestand["extra_check"]}]
                                if toestand["extra_check"]
                                else []
                            ),
                            *toestand.get("extra_checks", []),
                        ],
                    },
                    "/api/v1/homes": [
                        {"id": home_id, "name": "Proefwoning", "timezone": "Europe/Amsterdam", "active": True}
                    ],
                    f"/api/v1/homes/{home_id}/zones": [
                        {
                            "id": zone_id,
                            "name": code,
                            "unit_status": "not_linked",
                            "online": False,
                            "mode": "off",
                            "policy": {"stale_after_s": 420},
                            "target_c": 21,
                            "target_at": utcnow().isoformat(),
                            "temperature": {
                                "value": 18.5,
                                "unit": "°C",
                                "at": (utcnow() - timedelta(hours=1)).isoformat(),
                                "quality": "measured",
                                "stale": False,
                                "detail": toestand["token"],
                            },
                            "humidity": {
                                "value": 42.5,
                                "unit": "%",
                                "at": utcnow().isoformat(),
                                "quality": "measured",
                                "stale": False,
                            },
                        }
                    ],
                    f"/api/v1/homes/{home_id}/lights": {"groups": [], "scenes": [], "lights": []},
                    f"/api/v1/homes/{home_id}/alerts": [],
                    f"/api/v1/homes/{home_id}/devices": [],
                    "/api/v1/system/settings": {
                        "lan_url": "javascript:open()",
                        "remote_url": toestand.get("app_link"),
                        "safe_mode": False,
                        "maintenance": False,
                    },
                }[path]
        if status != 200:
            body = {"detail": {"code": "token_expired" if status == 401 else "unavailable", "message": code}}
        return outbound.Response(status, json.dumps(body).encode())

    monkeypatch.setattr(outbound, "request", transport)
    return code, toestand, calls


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize(("rol", "purpose"), [("admin", "hub"), ("control", "phone"), ("viewer", "phone")])
def test_my_house_weigert_onjuist_recht(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, rol: str, purpose: str
) -> None:
    code, toestand, calls = huis_simulatie
    toestand.update(rol=rol, purpose=purpose)
    denied = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert denied.status_code == 422
    assert denied.json()["details"]["reason"] == "bron_recht_ongeldig"
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterLink)) is None
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.startswith("vault://adapters/"))) is None
    assert calls == [("GET", "/api/v1/pairing/identity"), ("POST", "/api/v1/pairing/redeem")]


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_weigert_gewisselde_server(admin: Any, doel: dict[str, Any], huis_simulatie: Any) -> None:
    code, toestand, calls = huis_simulatie
    toestand["server_id"] = str(uuid.uuid4())
    denied = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert denied.status_code == 422
    assert calls == [("GET", "/api/v1/pairing/identity")]


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_projectie_en_verlopen_token(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, periodic_run: Any, caplog: Any
) -> None:
    code, toestand, _ = huis_simulatie
    headers = invoer(code)
    created = admin.post(ROUTE, json=doel, headers=headers)
    assert created.status_code == 201
    assert admin.post(ROUTE, json=doel, headers=headers).headers["Idempotent-Replay"] == "true"
    link_id = created.json()["id"]
    path = f"{ROUTE}/{link_id}"
    tested = admin.post(f"{path}/test", headers=idem())
    assert tested.status_code == 200
    data = tested.json()["my_house"]
    assert data["systeem"]["checks"] == [{"key": "database", "state": "ok"}, {"key": "worker", "state": "ok"}]
    instellingen = data["instellingen"]
    assert instellingen["observed_at"] is not None
    assert instellingen == {
        "link": None,
        "safe_mode": False,
        "maintenance": False,
        "observed_at": instellingen["observed_at"],
    }
    assert len(data["woningen"]) == 1
    assert data["woningen"][0]["meldingen"]["open"] == 0
    zone = data["woningen"][0]["zones"][0]
    assert zone["name"] is None
    assert zone["temperature"]["value"] is None and zone["temperature"]["stale"] is True
    assert zone["humidity"]["value"] == 42.5
    assert admin.get(path).json()["gezondheid"]["status"] == "healthy"

    toestand["extra_check"] = {"state": "error", "details": {"checked_at": utcnow().isoformat(), "text": code}}
    assert admin.post(f"{path}/test", headers=idem()).status_code == 200
    assert admin.get(path).json()["gezondheid"]["status"] == "down"
    toestand["extra_check"]["details"]["checked_at"] = (utcnow() - timedelta(hours=1)).isoformat()
    assert admin.post(f"{path}/test", headers=idem()).status_code == 200
    assert admin.get(path).json()["gezondheid"]["status"] == "unknown"

    toestand["status"] = 401
    failed = admin.post(f"{path}/test", headers=idem())
    assert failed.status_code == 200
    assert failed.json()["my_house"] is None
    health = admin.get(path).json()["gezondheid"]
    assert health["status"] == "unknown" and health["reason_code"] == "bron_token_verlopen"
    periodic_run("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        incident = db.scalars(select(Incident).where(Incident.onderwerp_id == link_id)).one()
        event = db.scalars(select(IncidentEvent).where(IncidentEvent.incident_id == incident.id)).one()
        assert event.details["reason_code"] == "bron_token_verlopen"
        row = db.scalars(select(AdapterLink)).one()
        kluis = db.scalars(select(VaultSecret).where(VaultSecret.ref == row.geheim_ref)).one()
        assert toestand["token"].encode() not in kluis.ciphertext
        payloads = [
            *db.scalars(select(AuditEvent.details)),
            *db.scalars(select(OutboxEvent.payload)),
            *db.scalars(select(IdempotencyRecord.response_body)),
            *db.scalars(select(AdapterHouseSnapshot.measurement)),
        ]
    for geheim in (code, toestand["token"]):
        assert geheim not in tested.text and geheim not in failed.text
        assert geheim not in caplog.text and geheim not in json.dumps(payloads)


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_catalogus_leest_adaptergezondheid_en_incident_volgt_op_derde_meting(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, periodic_run: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, toestand, _ = huis_simulatie
    app_id = doel["catalog_app_id"]
    path = f"/api/v1/apps/{app_id}"

    health = admin.get(path).json()["gezondheid"]
    assert health["status"] == "unknown" and health["reason_code"] == "adapter_niet_gekoppeld"
    assert "Instellingen → Diensten" in health["melding"]

    response = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert response.status_code == 201
    link = f"{ROUTE}/{response.json()['id']}"
    assert admin.post(f"{link}/test", headers=idem()).status_code == 200

    with monkeypatch.context() as isolated:
        call = Mock(side_effect=AssertionError("De appcatalogus mag de adapterbron niet aanroepen."))
        isolated.setattr(outbound, "request", call)
        view = admin.get(path).json()["gezondheid"]
        assert view["status"] == "healthy"
        assert admin.get("/api/v1/apps").json()["items"][0]["gezondheid"]["status"] == "healthy"
        assert view["observed_at"] == admin.get(link).json()["gezondheid"]["observed_at"]
        call.assert_not_called()

    toestand["extra_check"] = {"state": "error", "details": {"checked_at": (utcnow() - timedelta(hours=1)).isoformat()}}
    first = idem()
    assert admin.post(f"{link}/test", headers=first).status_code == 200
    assert admin.post(f"{link}/test", headers=first).headers["Idempotent-Replay"] == "true"
    health = admin.get(path).json()["gezondheid"]
    assert (health["status"], health["reason_code"]) == ("unknown", "meting_verouderd")
    assert health["observed_at"] == admin.get(link).json()["gezondheid"]["observed_at"]

    def incidents() -> list[Incident]:
        periodic_run("incidenten_bijwerken")
        with app.state.sessionmaker() as db:
            return list(db.scalars(select(Incident).where(Incident.soort == "monitoring.adapter_health")))

    assert incidents() == []
    toestand["extra_check"]["details"]["checked_at"] = utcnow().isoformat()
    assert admin.post(f"{link}/test", headers=idem()).status_code == 200
    assert admin.get(path).json()["gezondheid"]["status"] == "down"
    assert incidents() == []
    assert admin.post(f"{link}/test", headers=idem()).status_code == 200
    [incident] = incidents()
    assert (incident.status, incident.onderwerp_id) == ("open", app_id)
    assert admin.post(f"{link}/test", headers=idem()).status_code == 200
    [incident] = incidents()
    assert incident.aantal == 1

    toestand["extra_check"] = None
    assert admin.post(f"{link}/test", headers=idem()).status_code == 200
    [incident] = incidents()
    assert incident.status == "opgelost"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_vernieuwing_door_worker(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, periodic_run: Any
) -> None:
    code, toestand, calls = huis_simulatie
    created = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert created.status_code == 201
    path = f"{ROUTE}/{created.json()['id']}"
    with app.state.sessionmaker.begin() as db:
        db.scalars(select(AdapterLink)).one().my_house_expires_at = utcnow() + timedelta(days=12)
    toestand["renew_status"] = 503
    periodic_run("my_house_vernieuwen")
    assert admin.get(path).json()["gezondheid"]["reason_code"] == "bron_vernieuwing_mislukt"
    periodic_run("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        assert db.scalars(select(Incident).where(Incident.onderwerp_id == created.json()["id"])).one().status == "open"
    toestand["renew_status"] = 200
    oud = toestand["token"]
    periodic_run("my_house_vernieuwen")
    assert toestand["token"] != oud
    assert calls.count(("POST", "/api/v1/clients/self/refresh")) == 2
    assert admin.post(f"{path}/test", headers=idem()).json()["my_house"]["systeem"]["version"] == "1.0.0"
    assert admin.get(path).json()["laatste4"] == toestand["token"][-4:]
    periodic_run("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        incident = db.scalars(select(Incident).where(Incident.onderwerp_id == created.json()["id"])).one()
        assert incident.status == "opgelost"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_downgrade_verwijdert_eigen_kluiswaarde(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, settings: Settings
) -> None:
    from hub.vault import make_ref

    code, _, _ = huis_simulatie
    response = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert response.status_code == 201
    ref = make_ref("adapters", f"my_house.{response.json()['id']}")
    vault = app.state.vault()
    other_ref = make_ref("monitoring", "andere-proef")
    other_value = secrets.token_urlsafe()
    with app.state.sessionmaker.begin() as db:
        vault.put(db, other_ref, other_value, actor="test")
        assert vault.get(db, ref) is not None
    try:
        migrations.downgrade(settings.database_url, "0018")
        with app.state.sessionmaker() as db:
            assert vault.get(db, ref) is None
            assert vault.get(db, other_ref) == other_value
            assert db.get(CatalogApp, uuid.UUID(doel["catalog_app_id"])) is not None
    finally:
        migrations.upgrade(settings.database_url)
    assert admin.get(f"{ROUTE}/{response.json()['id']}").status_code == 404


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize("terugrol", [None, "0019", "0018"])
def test_my_house_wist_metingen_en_behoudt_bevestigingen(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, settings: Settings, terugrol: str | None
) -> None:
    code, _, calls = huis_simulatie
    link_id = admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"]
    path = f"{ROUTE}/{link_id}"
    eerdere_sleutel, laatste_sleutel = idem(), idem()
    eerste = admin.post(f"{path}/test", headers=eerdere_sleutel)
    tweede = admin.post(f"{path}/test", headers=laatste_sleutel)
    assert eerste.json()["my_house"]["woningen"] and tweede.json()["my_house"]["woningen"]
    calls_voor = list(calls)
    replay = admin.post(f"{path}/test", headers=eerdere_sleutel)
    assert replay.json() == eerste.json()
    assert replay.headers["Idempotent-Replay"] == "true" and replay.headers["ETag"] == eerste.headers["ETag"]
    with app.state.sessionmaker.begin() as db:
        snapshots = db.scalars(select(AdapterHouseSnapshot).where(AdapterHouseSnapshot.link_id == uuid.UUID(link_id)))
        assert len(snapshots.all()) == 2
        record = db.scalar(
            select(IdempotencyRecord).where(IdempotencyRecord.key == uuid.UUID(eerdere_sleutel["Idempotency-Key"]))
        )
        assert record.response_body == {**eerste.json(), "my_house": None}
        # Een bevestiging zoals die vóór het herstel werd opgeslagen.
        record.response_body = eerste.json()
    if terugrol is None:
        assert admin.delete(path, headers=idem()).status_code == 200
    else:
        migrations.downgrade(settings.database_url, terugrol)
    try:
        with app.state.sessionmaker() as db:
            records = db.scalars(select(IdempotencyRecord).where(IdempotencyRecord.scope.endswith("/test"))).all()
            assert len(records) == 2 and all(record.response_body.get("my_house") is None for record in records)
    finally:
        if terugrol is not None:
            migrations.upgrade(settings.database_url)
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterHouseSnapshot).where(AdapterHouseSnapshot.link_id == uuid.UUID(link_id))) is None
    for sleutel, antwoord in ((eerdere_sleutel, eerste), (laatste_sleutel, tweede)):
        replay = admin.post(f"{path}/test", headers=sleutel)
        assert replay.json() == {**antwoord.json(), "my_house": None}
        assert replay.headers["ETag"] == antwoord.headers["ETag"]
        assert replay.headers["Idempotent-Replay"] == "true"
    assert calls == calls_voor


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize(
    ("microseconde", "verwacht"),
    [
        (0, "2026-01-02T03:04:05.000Z"),
        (999, "2026-01-02T03:04:05.000Z"),
        (123_999, "2026-01-02T03:04:05.123Z"),
    ],
)
def test_my_house_meettijd_heeft_vaste_milliseconden_bij_herhaling(
    admin: TestClient,
    doel: dict[str, Any],
    huis_simulatie: Any,
    monkeypatch: pytest.MonkeyPatch,
    microseconde: int,
    verwacht: str,
) -> None:
    code, _, _ = huis_simulatie
    pad = maak_koppeling(admin, doel, code) + "/test"
    klok = datetime(2026, 1, 2, 3, 4, 5, microseconde, tzinfo=UTC)
    monkeypatch.setattr(my_house, "utcnow", lambda: klok)
    sleutel = idem()

    eerste = admin.post(pad, headers=sleutel)
    eerste.raise_for_status()
    assert eerste.json()["my_house"]["observed_at"] == verwacht
    herhaling = admin.post(pad, headers=sleutel)
    herhaling.raise_for_status()
    assert herhaling.headers["Idempotent-Replay"] == "true"
    assert herhaling.json()["my_house"]["observed_at"] == verwacht


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_upgrade_wist_oude_herhalingen_en_status_zonder_meettijd(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, settings: Settings
) -> None:
    code, _, calls = huis_simulatie
    link_id = admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"]
    path = f"{ROUTE}/{link_id}"
    headers = idem()
    antwoord = admin.post(f"{path}/test", headers=headers).json()
    assert antwoord["my_house"]["woningen"]
    assert admin.delete(path, headers=idem()).status_code == 200
    actieve_link = uuid.UUID(admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"])
    migrations.downgrade(settings.database_url, "0019")
    try:
        with app.state.sessionmaker.begin() as db:
            record = db.scalar(
                select(IdempotencyRecord).where(IdempotencyRecord.key == uuid.UUID(headers["Idempotency-Key"]))
            )
            record.response_body = antwoord
            db.execute(text("UPDATE adapter_link SET my_house_status = 'healthy' WHERE id = :id"), {"id": actieve_link})
    finally:
        migrations.upgrade(settings.database_url)
    calls_voor = list(calls)
    with app.state.sessionmaker() as db:
        record = db.scalar(
            select(IdempotencyRecord).where(IdempotencyRecord.key == uuid.UUID(headers["Idempotency-Key"]))
        )
        assert record.response_body == {**antwoord, "my_house": None}
        assert db.get(AdapterLink, actieve_link).my_house_status is None
    assert admin.get(f"{ROUTE}/{actieve_link}").json()["gezondheid"]["status"] == "unknown"
    assert admin.post(f"{path}/test", headers=headers).json() == {**antwoord, "my_house": None}
    assert calls == calls_voor


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_bronmeettijd_bepaalt_gezondheid_en_herhaling(
    admin: Any, doel: dict[str, Any], huis_simulatie: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, toestand, calls = huis_simulatie
    link_id = admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"]
    path = f"{ROUTE}/{link_id}"
    klok = [utcnow().replace(microsecond=0)]
    monkeypatch.setattr(my_house, "utcnow", lambda: klok[0])
    monkeypatch.setattr(adapterkoppelingen, "utcnow", lambda: klok[0])
    gemeten = klok[0] - timedelta(seconds=895)
    toestand["extra_check"] = {"state": "ok", "details": {"checked_at": gemeten.isoformat()}}
    headers = idem()
    eerste = admin.post(f"{path}/test", headers=headers).json()
    assert admin.get(path).json()["gezondheid"]["status"] == "healthy"
    klok[0] += timedelta(seconds=5)
    assert admin.get(path).json()["gezondheid"]["status"] == "healthy"
    klok[0] += timedelta(seconds=5)
    calls_voor = list(calls)
    replay = admin.post(f"{path}/test", headers=headers).json()
    assert replay["my_house"]["observed_at"] == eerste["my_house"]["observed_at"]
    assert replay["my_house"]["systeem"]["checks"][-1]["state"] == "unknown"
    assert calls == calls_voor
    for _ in range(2):
        detail = admin.get(path).json()
        assert detail["verbinding"]["status"] == "healthy"
        health = detail["gezondheid"]
        assert (health["status"], health["reason_code"]) == ("unknown", "meting_verouderd")
        assert health["observed_at"] == gemeten.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        assert admin.get(ROUTE).json()["items"][0]["gezondheid"] == health
        admin.post(f"{path}/test", headers=idem()).raise_for_status()
    toestand["extra_checks"] = [
        {"key": f"integration:{uuid.uuid4()}", "state": "error", "details": {"checked_at": klok[0].isoformat()}}
    ]
    admin.post(f"{path}/test", headers=idem()).raise_for_status()
    assert admin.get(path).json()["gezondheid"]["status"] == "down"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
# Vaste regressiegevallen uit de werkerversheidsproef van R-VEILIG-2.
@pytest.mark.parametrize(
    ("bronleeftijd", "transport_ms", "na_ontvangst_ms"),
    [(118, 0, 2500), (None, 0, 121_000), (118, 1750, 750)],
    ids=["direct", "zonder_leeftijd", "vertraagd"],
)
def test_my_house_workerhartslag_vervalt_bij_detail_lijst_en_herhaling(
    admin: Any,
    doel: dict[str, Any],
    huis_simulatie: Any,
    monkeypatch: pytest.MonkeyPatch,
    bronleeftijd: int | None,
    transport_ms: int,
    na_ontvangst_ms: int,
) -> None:
    code, toestand, calls = huis_simulatie
    koppeling = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert koppeling.status_code == 201
    path = f"{ROUTE}/{koppeling.json()['id']}"
    klok = utcnow().replace(microsecond=0)
    monkeypatch.setattr(my_house, "utcnow", lambda: klok)
    monkeypatch.setattr(adapterkoppelingen, "utcnow", lambda: klok)
    if bronleeftijd is None:
        del toestand["worker"]["age_s"]
    else:
        toestand["worker"]["age_s"] = bronleeftijd
    transport = outbound.request

    def vertraagd_antwoord(base: str, method: str, route: str, **options: Any) -> outbound.Response:
        nonlocal klok
        antwoord = transport(base, method, route, **options)
        if route == my_house.Route.SYSTEM:
            klok += timedelta(milliseconds=transport_ms)
        return antwoord

    monkeypatch.setattr(outbound, "request", vertraagd_antwoord)
    headers = idem()
    eerste = admin.post(f"{path}/test", headers=headers)
    assert eerste.status_code == 200
    if bronleeftijd is not None and transport_ms == 0:
        assert eerste.json()["my_house"]["systeem"]["checks"][1]["state"] == "ok"
        detail = admin.get(path).json()["gezondheid"]
        assert detail["status"] == "healthy"
        assert admin.get(ROUTE).json()["items"][0]["gezondheid"] == detail

    aantal = len(calls)
    klok += timedelta(milliseconds=na_ontvangst_ms)
    detail = admin.get(path).json()
    lijst = admin.get(ROUTE).json()["items"][0]
    herhaling = admin.post(f"{path}/test", headers=headers)
    assert herhaling.status_code == 200 and herhaling.headers["Idempotent-Replay"] == "true"
    assert herhaling.json()["my_house"]["systeem"]["checks"][1] == {"key": "worker", "state": "unknown"}
    assert len(calls) == aantal
    assert detail["verbinding"]["status"] == "healthy"
    assert detail["gezondheid"] == lijst["gezondheid"]
    reden = "meting_verouderd" if bronleeftijd is not None else "meettijd_onbekend"
    assert (detail["gezondheid"]["status"], detail["gezondheid"]["reason_code"]) == ("unknown", reden)


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_workeruitval_heeft_eigen_vervalgrens(
    admin: Any, doel: dict[str, Any], huis_simulatie: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, toestand, calls = huis_simulatie
    koppeling = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert koppeling.status_code == 201
    path = f"{ROUTE}/{koppeling.json()['id']}"
    klok = utcnow().replace(microsecond=0)
    monkeypatch.setattr(my_house, "utcnow", lambda: klok)
    monkeypatch.setattr(adapterkoppelingen, "utcnow", lambda: klok)

    def gezondheid(status: str, reden: str | None = None) -> dict[str, Any]:
        detail = admin.get(path).json()["gezondheid"]
        assert (detail["status"], detail["reason_code"]) == (status, reden)
        assert admin.get(ROUTE).json()["items"][0]["gezondheid"] == detail
        return detail

    def workerstatus(antwoord: Any) -> str:
        antwoord.raise_for_status()
        checks = antwoord.json()["my_house"]["systeem"]["checks"]
        return next(check["state"] for check in checks if check["key"] == "worker")

    # De bronproef in R-VEILIG-3 mat dezelfde hartslag op 118 en 120,5 seconden.
    worker = toestand["worker"]
    worker.update(state="ok", age_s=118)
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "ok"
    gezondheid("healthy")
    klok += timedelta(milliseconds=2500)
    gezondheid("unknown", "meting_verouderd")

    worker.update(state="error", age_s=120)
    headers = idem()
    assert workerstatus(admin.post(f"{path}/test", headers=headers)) == "error"
    fout = gezondheid("down")
    assert fout["observed_at"] == klok.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    klok += timedelta(seconds=120)
    worker["age_s"] += 120
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "error"
    assert gezondheid("down") == fout
    aantal = len(calls)
    replay = admin.post(f"{path}/test", headers=headers)
    assert replay.headers["Idempotent-Replay"] == "true" and workerstatus(replay) == "error"
    assert len(calls) == aantal

    klok += timedelta(microseconds=1)
    verlopen = gezondheid("unknown", "meting_verouderd")
    assert verlopen["observed_at"] == fout["observed_at"] and verlopen["laatste_status"] == "down"
    replay = admin.post(f"{path}/test", headers=headers)
    assert replay.headers["Idempotent-Replay"] == "true" and workerstatus(replay) == "unknown"
    assert len(calls) == aantal
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "unknown"
    assert gezondheid("unknown", "meting_verouderd") == verlopen

    del worker["age_s"]
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "unknown"
    gezondheid("unknown", "meettijd_onbekend")
    worker["age_s"] = 240
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "unknown"
    assert gezondheid("unknown", "meting_verouderd") == verlopen

    worker.update(state="ok", age_s=0)
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "ok"
    gezondheid("healthy")
    klok += timedelta(seconds=120)
    worker.update(state="error", age_s=120)
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "error"
    assert gezondheid("down")["observed_at"] != fout["observed_at"]
    assert workerstatus(admin.post(f"{path}/test", headers=headers)) == "unknown"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize(
    ("bronleeftijd", "tweede_uitval", "verstreken_ms"),
    [(421, False, 300500), (120, True, 300500), (120, True, 121000)],
    ids=["doorlopend", "tweede_uitval", "secondegrens"],
)
def test_my_house_herkent_volgende_uitval_aan_de_hartslag(
    admin: Any,
    doel: dict[str, Any],
    huis_simulatie: Any,
    monkeypatch: pytest.MonkeyPatch,
    bronleeftijd: int,
    tweede_uitval: bool,
    verstreken_ms: int,
) -> None:
    code, toestand, oproepen = huis_simulatie
    koppeling = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert koppeling.status_code == 201
    path = f"{ROUTE}/{koppeling.json()['id']}"
    begin = utcnow().replace(microsecond=0)
    klok = begin - timedelta(milliseconds=2500)
    monkeypatch.setattr(my_house, "utcnow", lambda: klok)
    monkeypatch.setattr(adapterkoppelingen, "utcnow", lambda: klok)

    def workerstatus(antwoord: Any) -> str:
        assert antwoord.status_code == 200
        checks = antwoord.json()["my_house"]["systeem"]["checks"]
        return next(check["state"] for check in checks if check["key"] == "worker")

    worker = toestand["worker"]
    worker.update(state="ok", age_s=118)
    assert workerstatus(admin.post(f"{path}/test", headers=idem())) == "ok"
    assert admin.get(path).json()["gezondheid"]["status"] == "healthy"

    klok = begin
    worker.update(state="error", age_s=120)
    eerste_sleutel = idem()
    assert workerstatus(admin.post(f"{path}/test", headers=eerste_sleutel)) == "error"
    eerste = admin.get(path).json()["gezondheid"]
    assert eerste["status"] == "down"

    # De Hub pollt tussendoor niet. Bij de tweede uitval meldt de bron de
    # leeftijd van een hartslag die 180 s na de eerste uitval is gemeten.
    klok += timedelta(milliseconds=verstreken_ms)
    worker["age_s"] = bronleeftijd
    laatste_sleutel = idem()
    laatste = admin.post(f"{path}/test", headers=laatste_sleutel)
    assert laatste.headers.get("Idempotent-Replay") != "true"
    nieuw = workerstatus(laatste)
    assert oproepen.count(("GET", my_house.Route.SYSTEM)) == 3
    aantal = len(oproepen)
    detail = admin.get(path).json()["gezondheid"]
    assert admin.get(ROUTE).json()["items"][0]["gezondheid"] == detail

    oude_herhaling = admin.post(f"{path}/test", headers=eerste_sleutel)
    assert oude_herhaling.headers["Idempotent-Replay"] == "true"
    assert workerstatus(oude_herhaling) == "unknown"
    herhaling = admin.post(f"{path}/test", headers=laatste_sleutel)
    assert herhaling.headers["Idempotent-Replay"] == "true"
    herhaald = workerstatus(herhaling)
    assert len(oproepen) == aantal
    if tweede_uitval:
        assert (nieuw, detail["status"], detail["reason_code"], herhaald) == ("error", "down", None, "error")
        assert detail["observed_at"] == klok.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    else:
        assert (nieuw, detail["status"], detail["reason_code"], herhaald) == (
            "unknown",
            "unknown",
            "meting_verouderd",
            "unknown",
        )
        assert detail["observed_at"] == eerste["observed_at"]
        assert detail["laatste_status"] == "down"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_my_house_nieuwe_code_herstelt_na_verloren_vernieuwingsantwoord(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any, periodic_run: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, toestand, calls = huis_simulatie
    link_id = admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"]
    path = f"{ROUTE}/{link_id}"
    assert admin.post(f"{path}/test", headers=idem()).json()["my_house"] is not None
    with app.state.sessionmaker.begin() as db:
        db.get(AdapterLink, uuid.UUID(link_id)).my_house_expires_at = utcnow() + timedelta(days=12)
    transport = outbound.request

    def verloren_antwoord(base: str, method: str, route: str, **options: Any) -> outbound.Response:
        response = transport(base, method, route, **options)
        if route == my_house.Route.REFRESH:
            raise outbound.OutboundError("tijdslimiet")
        return response

    with monkeypatch.context() as context:
        context.setattr(outbound, "request", verloren_antwoord)
        periodic_run("my_house_vernieuwen")
    periodic_run("my_house_vernieuwen")
    periodic_run("incidenten_bijwerken")
    assert calls.count(("POST", my_house.Route.REFRESH)) == 1
    assert admin.get(path).json()["gezondheid"]["reason_code"] == "bron_vernieuwing_mislukt"
    with app.state.sessionmaker() as db:
        assert db.scalars(select(Incident.status).where(Incident.onderwerp_id == link_id)).one() == "open"

    toestand["code"] = ("B" if code[0] == "A" else "A") + code[1:]
    toestand["token"] = "shc_" + secrets.token_urlsafe(32)
    assert admin.patch(path, json={}, headers=invoer(toestand["code"])).status_code == 200
    periodic_run("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        assert db.scalars(select(Incident.status).where(Incident.onderwerp_id == link_id)).one() == "open"
    assert admin.post(f"{path}/test", headers=idem()).json()["my_house"] is not None
    periodic_run("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        assert db.scalars(select(Incident.status).where(Incident.onderwerp_id == link_id)).one() == "opgelost"
        hersteld = select(OutboxEvent).where(
            OutboxEvent.entity_id == link_id, OutboxEvent.event_type == "monitoring.my_house.recovered"
        )
        assert len(db.scalars(hersteld).all()) == 1


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_huis_overzicht_leest_als_kijker_zonder_bronmutaties(
    admin: Any, app: Any, doel: dict[str, Any], huis_simulatie: Any
) -> None:
    code, toestand, calls = huis_simulatie
    toestand["app_link"] = URL
    toestand["extra_checks"] = [{"key": "backup", "state": "ok", "age_h": 2.5, "detail": code}]
    created = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert created.status_code == 201
    link_id = created.json()["id"]
    path = f"{ROUTE}/{link_id}/huis"
    make_user(admin, "huiskijker", "viewer")
    make_user(admin, "huiskind", "kind")
    viewer = login_as(app, "huiskijker")
    child = login_as(app, "huiskind")
    calls.clear()
    assert child.get(f"{ROUTE}/my-house").status_code == 403
    assert child.get(path).status_code == 403
    assert viewer.get(f"{ROUTE}/my-house").json() == {"items": [link_id], "next_cursor": None}
    assert viewer.get(f"{ROUTE}/my-house", params={"cursor": link_id}).json() == {"items": [], "next_cursor": None}
    assert viewer.get(f"{ROUTE}/my-house", params={"cursor": "ongeldig"}).status_code == 400
    assert viewer.post(path, headers=idem()).status_code == 405
    assert calls == []

    # De bestaande achtergrondtaak beheert vernieuwing. De schermroute leest ook nabij de vernieuwingsgrens alleen.
    with app.state.sessionmaker.begin() as db:
        row = db.get(AdapterLink, uuid.UUID(link_id))
        row.my_house_expires_at = utcnow() + timedelta(days=1)
    response = viewer.get(path)
    assert response.status_code == 200
    assert response.json()["laatste_backup"]["age_h"] == 2.5
    assert response.json()["instellingen"]["link"] == URL
    assert response.headers["Cache-Control"] == "no-store"
    zone = response.json()["woningen"][0]["zones"][0]
    assert zone["temperature"]["value"] is None
    assert zone["temperature"]["max_age_s"] == 420
    assert zone["target_c"] == 21
    assert "policy" not in zone
    assert code not in response.text and toestand["token"] not in response.text
    assert calls and {method for method, _ in calls} == {"GET"}

    calls.clear()
    with app.state.sessionmaker.begin() as db:
        db.get(AdapterLink, uuid.UUID(link_id)).my_house_expires_at = utcnow() - timedelta(seconds=1)
    response = viewer.get(path)
    assert response.status_code == 409
    assert response.json()["code"] == "bron_token_verlopen"
    assert calls == []


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_huis_deeluitval_en_weigering(
    admin: Any, doel: dict[str, Any], huis_simulatie: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, _, _ = huis_simulatie
    link_id = admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"]
    path = f"{ROUTE}/{link_id}/huis"
    transport = outbound.request

    def opvragen(onderdeel: str, status: int) -> Response:
        def met_storing(base: str, method: str, route: str, **kwargs: Any) -> outbound.Response:
            assert method == "GET"
            if route.rsplit("/", 1)[-1] == onderdeel:
                return outbound.Response(status, b"")
            return transport(base, method, route, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(outbound, "request", met_storing)
            return admin.get(path)

    for onderdeel, veld in (
        ("health", "databaseprobe"),
        ("status", "systeem"),
        ("homes", "woningen"),
        ("settings", "instellingen"),
        ("zones", "zones"),
        ("lights", "licht"),
        ("alerts", "meldingen"),
        ("devices", "apparaten"),
    ):
        response = opvragen(onderdeel, 503)
        assert response.status_code == 200
        body = response.json()
        deel = body["woningen"][0] if onderdeel in {"zones", "lights", "alerts", "devices"} else body
        assert deel[veld] is None
        if onderdeel != "settings":
            assert body["instellingen"]["safe_mode"] is False
        if onderdeel != "status":
            assert body["systeem"]["checks"]
        for status in (401, 403):
            response = opvragen(onderdeel, status)
            assert response.status_code == 409
            assert "woningen" not in response.json() and "instellingen" not in response.json()


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize(("status", "body", "verwacht"), [(503, b"", 503), (200, b"{}", 409)])
def test_huis_zonder_bronverbinding_of_identiteitsbewijs(
    admin: Any,
    doel: dict[str, Any],
    huis_simulatie: Any,
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    body: bytes,
    verwacht: int,
) -> None:
    code, _, _ = huis_simulatie
    link_id = admin.post(ROUTE, json=doel, headers=invoer(code)).json()["id"]
    path = f"{ROUTE}/{link_id}/huis"
    transport = outbound.request
    gezien: list[str] = []

    def ontbrekende_bron(base: str, method: str, route: str, **kwargs: Any) -> outbound.Response:
        assert method == "GET" and not (kwargs.get("headers") or {}).get("Authorization")
        gezien.append(route)
        if route == my_house.Route.HEALTH:
            return transport(base, method, route, **kwargs)
        assert route == my_house.Route.IDENTITY
        return outbound.Response(status, body)

    monkeypatch.setattr(outbound, "request", ontbrekende_bron)
    antwoord = admin.get(path)
    assert antwoord.status_code == verwacht
    assert "woningen" not in antwoord.json() and "instellingen" not in antwoord.json()
    assert gezien == [my_house.Route.HEALTH, my_house.Route.IDENTITY]


def inventariseer(app: Any, settings: Settings, staat: str, *, werk_catalogus_bij: bool) -> str | None:
    with app.state.sessionmaker.begin() as db:
        eerdere = is_inventory_fresh(db, settings)
        assert eerdere["status"] == "ok" and len(eerdere["data"]) == 1
        data = [{**eerdere["data"][0], "staat": staat}]
        nu = utcnow()
        snapshot = KindResult("apps", "ok", None, "", "app.query", data, nu)
        save_run(db, CollectResult("ok", None, current_target(db).url, kinds=[snapshot]), trigger="test")
        if werk_catalogus_bij:
            assert discover(db, settings).status == "ok"
        assert is_inventory_fresh(db, settings)["data"][0]["staat"] == staat
        return iso(nu)


def toestanden(client: TestClient, doel: dict[str, Any], *, alleen_aanwezig: bool = True) -> tuple[str, str]:
    detail = client.get("/api/v1/apps/" + doel["catalog_app_id"])
    lijst = client.get("/api/v1/apps", params={"alleen_aanwezig": alleen_aanwezig})
    assert detail.status_code == lijst.status_code == 200
    (item,) = lijst.json()["items"]
    assert lijst.json()["per_status"][item["gezondheid"]["status"]] == 1
    assert item["runtime_staat"] == detail.json()["runtime_staat"]
    return detail.json()["gezondheid"]["status"], item["gezondheid"]["status"]


def maak_koppeling(admin: TestClient, doel: dict[str, Any], code: str) -> str:
    antwoord = admin.post(ROUTE, json=doel, headers=invoer(code))
    assert antwoord.status_code == 201
    return f"{ROUTE}/{antwoord.json()['id']}"


def meet(admin: TestClient, koppeling: str) -> None:
    assert admin.post(f"{koppeling}/test", headers=idem()).status_code == 200


@pytest.mark.parametrize("doel", ["emby", "my_house", "mediaguard"], indirect=True)
def test_crash_gaat_meteen_voor_op_eerdere_meting(
    admin: TestClient, app: Any, settings: Settings, doel: dict[str, Any], huis_simulatie: Any
) -> None:
    code, _, _ = huis_simulatie
    naam = doel["app_id"]
    inventariseer(app, settings, "RUNNING", werk_catalogus_bij=True)
    if naam == "my_house":
        meet(admin, maak_koppeling(admin, doel, code))
    nu = utcnow()
    with app.state.sessionmaker.begin() as db:
        row = db.scalars(select(CatalogApp)).one()
        upsert_observation(
            db,
            bron_type="uptime_kuma",
            bron_id="proef",
            naam="Buitenkant",
            status="healthy",
            observed_at=nu,
            ttl_seconds=300,
            details={},
            reason_code=None,
            subject_app_id=row.id,
            now=nu,
        )
    verwacht = "unknown" if naam == "mediaguard" else "healthy"
    assert toestanden(admin, doel) == (verwacht, verwacht)
    meettijd = inventariseer(app, settings, "CRASHED", werk_catalogus_bij=False)
    tijdens = toestanden(admin, doel)
    detail = admin.get("/api/v1/apps/" + doel["catalog_app_id"]).json()
    assert detail["runtime_staat"] == "CRASHED"
    assert detail["gezondheid"]["observed_at"] == meettijd
    assert all(c["status"] != "healthy" for c in detail["gezondheid"]["componenten"])
    with app.state.sessionmaker.begin() as db:
        assert discover(db, settings).status == "ok"
    na = toestanden(admin, doel)
    assert na == ("down", "down")
    assert tijdens == ("down", "down")


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize("al_verwerkt", [True, False], ids=["open", "nog_in_outbox"])
def test_eerste_gezonde_meting_na_herkoppeling_sluit_incident(
    admin: TestClient,
    app: Any,
    settings: Settings,
    doel: dict[str, Any],
    huis_simulatie: Any,
    periodic_run: Any,
    al_verwerkt: bool,
) -> None:
    code, simulator, _ = huis_simulatie
    inventariseer(app, settings, "RUNNING", werk_catalogus_bij=True)
    koppeling = maak_koppeling(admin, doel, code)
    simulator["worker"] = {"key": "worker", "state": "error", "age_s": my_house.WORKER_OK_S + 5}
    for _ in range(3):
        meet(admin, koppeling)
    assert toestanden(admin, doel) == ("down", "down")

    def incidentstatus() -> tuple[str, str]:
        periodic_run("incidenten_bijwerken")
        with app.state.sessionmaker() as db:
            incident = db.scalars(select(Incident).where(Incident.soort == "monitoring.adapter_health")).one()
            return incident.onderwerp_id, incident.status

    if al_verwerkt:
        assert incidentstatus() == (doel["catalog_app_id"], "open")
    assert admin.delete(koppeling, headers=idem()).status_code == 200
    assert toestanden(admin, doel) == ("unknown", "unknown")
    # Nieuwe synthetische koppelcode via dezelfde simulator, voor dezelfde catalogusinstantie.
    simulator["code"] = code[5:] + "-" + code[:4]
    opnieuw = maak_koppeling(admin, doel, simulator["code"])
    assert opnieuw != koppeling
    if not al_verwerkt:
        for _ in range(3):
            meet(admin, opnieuw)
    simulator["worker"] = {"key": "worker", "state": "ok", "age_s": 0}
    meet(admin, opnieuw)
    assert toestanden(admin, doel) == ("healthy", "healthy")
    meet(admin, opnieuw)
    onderwerp, status = incidentstatus()
    with app.state.sessionmaker() as db:
        events = list(
            db.scalars(
                select(OutboxEvent.event_type)
                .where(
                    OutboxEvent.entity_id == doel["catalog_app_id"],
                    OutboxEvent.event_type.in_((ADAPTER_HEALTH_FAILED, ADAPTER_HEALTH_RECOVERED)),
                )
                .order_by(OutboxEvent.seq)
            )
        )
        assert events == [ADAPTER_HEALTH_FAILED, ADAPTER_HEALTH_RECOVERED]
    assert onderwerp == doel["catalog_app_id"] and status == "opgelost"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_verlopen_storing_behoudt_bronmeettijd_zonder_bronverkeer(
    admin: TestClient,
    app: Any,
    settings: Settings,
    doel: dict[str, Any],
    huis_simulatie: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, simulator, aanvragen = huis_simulatie
    inventariseer(app, settings, "RUNNING", werk_catalogus_bij=True)
    koppeling = maak_koppeling(admin, doel, code)
    simulator["worker"] = {"key": "worker", "state": "error", "age_s": my_house.WORKER_OK_S + 5}
    meet(admin, koppeling)
    aantal = len(aanvragen)

    def kluis_gesloten(*args, **kwargs):
        pytest.fail("De catalogus probeert de kluis te openen.")

    monkeypatch.setattr(Vault, "get", kluis_gesloten)
    pad = "/api/v1/apps/" + doel["catalog_app_id"]
    assert toestanden(admin, doel) == ("down", "down")
    meettijd = admin.get(pad).json()["gezondheid"]["observed_at"]
    assert meettijd
    later = utcnow() + timedelta(seconds=my_house.WORKER_OK_S + 1)
    monkeypatch.setattr(catalog, "utcnow", lambda: later)
    assert toestanden(admin, doel) == ("unknown", "unknown")
    uitkomst = admin.get(pad).json()["gezondheid"]
    (adapter,) = [c for c in uitkomst["componenten"] if c["bron"] == "adapter_p3"]
    assert adapter["observed_at"] == uitkomst["observed_at"] == meettijd
    assert adapter["laatste_status"] == "down" and adapter["reason_code"] == "meting_verouderd"
    for antwoord in (admin.get(pad), admin.get("/api/v1/apps")):
        assert code not in antwoord.text and simulator["token"] not in antwoord.text
    assert len(aanvragen) == aantal


def test_rechten_en_onbeschikbare_database(
    admin: TestClient, app: Any, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pad = "/api/v1/apps/" + doel["catalog_app_id"]
    paden = ["/api/v1/apps", pad]
    uitgaand = []
    monkeypatch.setattr(outbound, "request", lambda *args, **kwargs: uitgaand.append(True))
    with TestClient(app, base_url="https://testserver") as anoniem:
        assert [anoniem.get(p).status_code for p in paden] == [401, 401]
    for rol, verwacht in [("kind", 403), ("viewer", 200)]:
        make_user(admin, "proef-" + rol, rol)
        with login_as(app, "proef-" + rol) as gebruiker:
            assert [gebruiker.get(p).status_code for p in paden] == [verwacht, verwacht]
            assert gebruiker.post("/api/v1/apps/discover", headers=idem()).status_code == 403

    def database_weg():
        raise ConnectionError("Lokale testdatabase niet beschikbaar")

    assert [admin.get(p).status_code for p in paden] == [200, 200]
    with monkeypatch.context() as lokaal:
        lokaal.setitem(app.dependency_overrides, get_db, database_weg)
        with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as los:
            los.cookies.update(admin.cookies)
            fouten = [los.get(p) for p in paden]
            assert all(r.status_code >= 500 and "gezondheid" not in r.text for r in fouten)
    with app.state.sessionmaker.begin() as db:
        db.execute(update(WebSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    assert [admin.get(p).status_code for p in paden] == [401, 401]
    assert not uitgaand


@pytest.mark.parametrize("doel", ["emby"], indirect=True)
@pytest.mark.parametrize(
    "geval",
    [
        "vers",
        "verversing_mislukt",
        "verlopen",
        "verdwenen",
        "dubbel",
        "ander_profiel",
        "andere_instantie",
        "ander_doel",
        "nieuwe_poort",
    ],
)
def test_catalogus_toestandstabel(
    admin: TestClient, app: Any, settings: Settings, doel: dict[str, Any], monkeypatch: pytest.MonkeyPatch, geval: str
) -> None:
    with app.state.sessionmaker.begin() as db:
        inv = is_inventory_fresh(db, settings)
        (origineel,) = inv["data"]
        row = db.scalars(select(CatalogApp)).one()
        nu = utcnow()
        upsert_observation(
            db,
            bron_type="uptime_kuma",
            bron_id="proef",
            naam="Buitenkant",
            status="healthy",
            observed_at=nu,
            ttl_seconds=300,
            details={},
            reason_code=None,
            subject_app_id=row.id,
            now=nu,
        )
        data = [origineel]
        if geval == "dubbel":
            data = [origineel, origineel]
        if geval == "verdwenen":
            data = []
        if geval == "ander_profiel":
            data = [{**origineel, "herkend_als": "my_house"}]
        if geval == "ander_doel":
            row.bron = {**row.bron, "nas": "https://vorige.example"}
        if geval == "nieuwe_poort":
            data = [{**origineel, "poorten": []}]
        if geval == "andere_instantie":
            data = [{**origineel, "runtime_id": "andere-instantie"}]
        mislukt = geval == "verversing_mislukt"
        status = "unknown" if mislukt else "ok"
        reden = "unreachable" if mislukt else None
        snapshot = KindResult("apps", status, reden, "", "app.query", None if mislukt else data, nu)
        save_run(db, CollectResult(status, reden, current_target(db).url, kinds=[snapshot]), trigger="test")
    if geval == "verlopen":
        monkeypatch.setattr(catalog, "utcnow", lambda: nu + timedelta(seconds=settings.inventory_max_age_seconds + 1))
    verwacht = "healthy" if geval == "vers" else "unknown"
    assert toestanden(admin, doel) == (verwacht, verwacht)
    detail = admin.get("/api/v1/apps/" + doel["catalog_app_id"]).json()
    (runtime,) = [c for c in detail["gezondheid"]["componenten"] if c["soort"] == "truenas"]
    if geval in ("vers", "verlopen", "verversing_mislukt", "nieuwe_poort"):
        assert runtime["observed_at"] == (inv["observed_at"] if mislukt else iso(nu))
    else:
        assert runtime["observed_at"] is None
    if geval != "vers":
        assert all(c["status"] != "healthy" for c in detail["gezondheid"]["componenten"])
    if geval in ("ander_doel", "nieuwe_poort"):
        with app.state.sessionmaker.begin() as db:
            assert discover(db, settings).status == "ok"
        assert toestanden(admin, doel) == ("unknown", "unknown")
        with app.state.sessionmaker.begin() as db:
            obs = db.scalars(select(HealthObservation)).one()
            obs.observed_at = utcnow()
        assert toestanden(admin, doel) == ("healthy", "healthy")


def bewaar_inventaris(db: Session, data: list[dict[str, Any]], *, gestart: datetime | None = None) -> None:
    meting = KindResult("apps", "ok", None, "", "app.query", data, gestart or utcnow())
    save_run(db, CollectResult("ok", None, current_target(db).url, kinds=[meting]), trigger="test", started_at=gestart)


@pytest.fixture
def onderbreek_inventaris(app, settings, doel, monkeypatch):
    with app.state.sessionmaker() as db:
        aanwezig = is_inventory_fresh(db, settings)["data"]
    assert aanwezig
    begin = utcnow()

    def meet(seconden, data):
        tijd = begin + timedelta(seconds=seconden)
        monkeypatch.setattr(store, "utcnow", lambda: tijd)
        with app.state.sessionmaker.begin() as db:
            bewaar_inventaris(db, data, gestart=tijd)

    def onderbreek(teruggezet):
        meet(10, aanwezig)
        meet(20, aanwezig)
        weg = 5 if teruggezet else 25
        meet(weg, [])
        yield "afwezig"
        meet(weg + 1, aanwezig)
        yield "terug"
        meet(35, aanwezig)
        with app.state.sessionmaker.begin() as db:
            assert prune_runs(db, keep=1) > 0
        yield "na retentie"

    return onderbreek


@pytest.mark.parametrize("teruggezet", [False, True], ids=["oplopend", "klok-terug"])
def test_inventarisonderbreking_verbreekt_beide_leesrechten(
    admin, app, werklastbron, onderbreek_inventaris, monkeypatch, teruggezet
):
    pad, spoor = werklastbron
    koppeling = pad.removesuffix("/mediaguard")
    dienst = dienstheaders(admin, "home-control-hub")
    pools = "/api/v1/inventory/pools"
    pool = _poolrecht(admin, koppeling)
    lezer = Mock(wraps=adapterkoppelingen.mediaguard_lezen.lees_encodeerstatus)
    monkeypatch.setattr(adapterkoppelingen.mediaguard_lezen, "lees_encodeerstatus", lezer)
    assert admin.get(pad, headers=dienst).json()["status"] == "gemeten"
    assert admin.get(pools, headers=pool).status_code == 200

    # Ook de tweede onderbreking op exact dezelfde kloktijden moet de nieuwe bevestiging verbreken.
    for _ in range(2 if teruggezet else 1):
        lezer.reset_mock()
        spoor.clear()
        for fase in onderbreek_inventaris(teruggezet):
            werklast = admin.get(pad, headers=dienst)
            poolantwoord = admin.get(pools, headers=pool)
            assert (werklast.status_code, poolantwoord.status_code) == (403, 403), fase
            assert "banen" not in werklast.json() and "items" not in poolantwoord.json()
            if fase == "afwezig":
                poging = admin.put(koppeling + "/poolleesrecht", json={"ingeschakeld": True}, headers=idem())
                assert poging.status_code == 409
        lezer.assert_not_called()
        assert not spoor
        herbevestig_mediaguard(admin, app, koppeling)
        assert admin.get(pad, headers=dienst).json()["status"] == "gemeten"
        assert admin.get(pools, headers=pool).status_code == 401
        pool = _poolrecht(admin, koppeling)
        assert admin.get(pools, headers=pool).status_code == 200


@pytest.mark.parametrize("doel", ["home-control-hub"], indirect=True)
@pytest.mark.parametrize("positie", [1, 21])
@pytest.mark.parametrize("status", ["healthy", "down"])
@pytest.mark.parametrize("algemeen", [False, True])
def test_connector_vervalt_op_lijst_en_detail(admin, app, settings, doel, monkeypatch, positie, status, algemeen):
    naam = doel["app_id"]
    uitgifte = admin.post("/api/v1/services/enrollment-tokens", json={"app_id": naam})
    assert uitgifte.status_code == 201
    inschrijving = enroll_body(naam, token=uitgifte.json()["enrollment_token"])
    assert admin.post("/api/v1/services/enroll", json=inschrijving).status_code == 200
    with app.state.sessionmaker.begin() as db:
        (item,) = is_inventory_fresh(db, settings)["data"]
        bewaar_inventaris(db, [{**item, "images": [{"repository": expected_repository(naam), "tag": "test"}]}])
        assert discover(db, settings).status == "ok"

    op = utcnow()
    namen = [f"controle_{i}" for i in range(20)]
    namen.insert(positie - 1, "worker")
    controles = [{"name": n, "status": "healthy", "observed_at": iso(op), "detail": ""} for n in namen]

    def lees_bron(_basis, methode, pad, **_opties):
        assert methode == "GET"
        if pad == "/connector/v1/discover":
            termijnen = {"health": 120} if algemeen else dict.fromkeys(namen, 120)
            return CallResult(200, {"app_id": naam, "limits": {"max_age_s": {**termijnen, "worker": 5}}})
        assert pad == "/connector/v1/health"
        return CallResult(200, {"status": "healthy", "observed_at": iso(op), "reason_code": None, "checks": controles})

    monkeypatch.setattr(sources, "call", lees_bron)
    poll = admin.post("/api/v1/monitoring/poll", headers=idem())
    assert poll.status_code == 200 and poll.json()["diensten"]["diensten"] == 1
    beginstatus = "healthy" if algemeen else "unknown"
    assert toestanden(admin, doel) == (beginstatus, beginstatus)
    if not algemeen and status == "healthy":
        return
    if status == "down":
        controles[positie - 1]["status"] = "down"
        assert admin.post("/api/v1/monitoring/poll", headers=idem()).status_code == 200
    assert toestanden(admin, doel) == (status, status)
    detail = admin.get("/api/v1/apps/" + doel["catalog_app_id"]).json()["gezondheid"]
    (bron,) = [c for c in detail["componenten"] if c["bron"].startswith("connector:")]
    assert bron["geldig_tot"] == iso(op + timedelta(seconds=5))
    with monkeypatch.context() as klok:
        klok.setattr(catalog, "utcnow", lambda: op + timedelta(seconds=6))
        assert toestanden(admin, doel) == ("unknown", "unknown")

    # De oude opslag bevatte slechts twintig details en kon de workertermijn hebben gemist.
    with app.state.sessionmaker.begin() as db:
        obs = db.scalars(select(HealthObservation).where(HealthObservation.bron_type == "connector")).one()
        oud = {k: v for k, v in obs.details.items() if k != "aantal_controles"}
        obs.details = {**oud, "geldig_tot": iso(op + timedelta(seconds=120))}
    assert toestanden(admin, doel) == ("unknown", "unknown")
    assert admin.post("/api/v1/monitoring/poll", headers=idem()).status_code == 200
    assert toestanden(admin, doel) == (status, status)


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize("omgekeerd", [False, True], ids=["op-volgorde", "vertraagd"])
@pytest.mark.parametrize("eerste_meting", ["gelijk", "afwezig", "andere_bestemming"])
def test_inventarisvolgorde_behoudt_de_juiste_bevestiging(
    admin, app, settings, doel, huis_simulatie, omgekeerd, eerste_meting
):
    code, _, _ = huis_simulatie
    pad = maak_koppeling(admin, doel, code)
    meet(admin, pad)
    assert toestanden(admin, doel) == ("healthy", "healthy")
    with app.state.sessionmaker() as db:
        (origineel,) = is_inventory_fresh(db, settings)["data"]
    eerste = {
        "gelijk": [origineel],
        "afwezig": [],
        "andere_bestemming": [{**origineel, "portals": [], "poorten": []}],
    }[eerste_meting]
    laatste = utcnow()
    pogingen = [(eerste, laatste - timedelta(milliseconds=1)), ([origineel], laatste)]
    if omgekeerd:
        pogingen.reverse()
    for data, start in pogingen:
        with app.state.sessionmaker.begin() as db:
            bewaar_inventaris(db, data, gestart=start)

    verwacht = "healthy" if eerste_meting == "gelijk" else "unknown"
    assert toestanden(admin, doel) == (verwacht, verwacht)
    with app.state.sessionmaker.begin() as db:
        inventaris = is_inventory_fresh(db, settings)
        assert (inventaris["observed_at"], inventaris["data"]) == (iso(laatste), [origineel])
        prune_runs(db, keep=1)
    assert toestanden(admin, doel) == (verwacht, verwacht)
    meet(admin, pad)
    assert toestanden(admin, doel) == ("healthy", "healthy")


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize("zelfde_doel", [True, False])
def test_oude_identiteitsopslag_vereist_dezelfde_inventaris_en_hetzelfde_doel(
    admin, app, settings, doel, huis_simulatie, zelfde_doel
):
    code, _, _ = huis_simulatie
    meet(admin, maak_koppeling(admin, doel, code))
    assert toestanden(admin, doel) == ("healthy", "healthy")
    with app.state.sessionmaker.begin() as db:
        huidig = is_inventory_fresh(db, settings)
        gestart = utcnow() - timedelta(minutes=1)
        doel_url = current_target(db).url if zelfde_doel else "https://ander.example"
        # In de vorige opslag had ook het late antwoord een eigen identiteitsrij.
        laat = InventoryRun(started_at=gestart, status="ok", target_url=doel_url, trigger="test")
        db.add(laat)
        db.flush()
        for soort, data, tijd in (
            ("apps", huidig["data"], gestart),
            ("catalogus_identiteit", huidig["identiteit_sinds"], utcnow()),
        ):
            db.add(InventorySnapshot(run_id=laat.id, kind=soort, status="ok", message="", data=data, observed_at=tijd))
    verwacht = "healthy" if zelfde_doel else "unknown"
    assert toestanden(admin, doel) == (verwacht, verwacht)
    with app.state.sessionmaker.begin() as db:
        prune_runs(db, keep=1)
    assert toestanden(admin, doel) == (verwacht, verwacht)


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize("tussenupdate", [True, False], ids=["bijgewerkt", "overgeslagen"])
@pytest.mark.parametrize("onderbreking", ["afwezig", "bestemming"])
def test_terugkeer_andere_instantie(admin, app, settings, doel, huis_simulatie, tussenupdate, onderbreking):
    code, simulator, aanvragen = huis_simulatie
    pad = maak_koppeling(admin, doel, code)
    meet(admin, pad)
    assert toestanden(admin, doel) == ("healthy", "healthy")
    with app.state.sessionmaker.begin() as db:
        origineel = is_inventory_fresh(db, settings)["data"]
        if onderbreking == "afwezig":
            bewaar_inventaris(db, [])
        else:
            _bewaar_apps(db, {"my_house": (9443,)})
        if tussenupdate:
            assert discover(db, settings).status == "ok"
    assert toestanden(admin, doel, alleen_aanwezig=False) == ("unknown", "unknown")
    with app.state.sessionmaker.begin() as db:
        bewaar_inventaris(db, origineel)
        assert discover(db, settings).status == "ok"
    aantal = len(aanvragen)
    assert toestanden(admin, doel) == ("unknown", "unknown")
    # De buitenkant kan op het teruggekeerde adres al een andere server bereiken.
    with app.state.sessionmaker.begin() as db:
        row = db.scalars(select(CatalogApp)).one()
        nu = utcnow()
        upsert_observation(
            db,
            bron_type="uptime_kuma",
            bron_id="proef",
            naam="Buitenkant",
            status="healthy",
            observed_at=nu,
            ttl_seconds=300,
            details={},
            reason_code=None,
            subject_app_id=row.id,
            now=nu,
        )
    inventariseer(app, settings, "CRASHED", werk_catalogus_bij=False)
    assert toestanden(admin, doel) == ("unknown", "unknown")
    inventariseer(app, settings, "RUNNING", werk_catalogus_bij=False)
    assert len(aanvragen) == aantal
    server_id = simulator["server_id"]
    simulator["server_id"] = str(uuid.uuid4())
    meet(admin, pad)
    gezondheid = admin.get("/api/v1/apps/" + doel["catalog_app_id"]).json()["gezondheid"]
    assert (gezondheid["status"], gezondheid["reason_code"]) == ("unknown", "bron_identiteit_gewijzigd")
    simulator["server_id"] = server_id
    meet(admin, pad)
    assert toestanden(admin, doel) == ("healthy", "healthy")


@pytest.mark.parametrize("doel", ["emby"], indirect=True)
@pytest.mark.parametrize("staat", ["RUNNING", "CRASHED"])
def test_gewijzigde_bestemming_voor_catalogusupdate(admin, app, settings, doel, staat):
    with app.state.sessionmaker.begin() as db:
        row = db.scalars(select(CatalogApp)).one()
        nu = utcnow()
        upsert_observation(
            db,
            bron_type="uptime_kuma",
            bron_id="proef",
            naam="Buitenkant",
            status="healthy",
            observed_at=nu,
            ttl_seconds=300,
            details={},
            reason_code=None,
            subject_app_id=row.id,
            now=nu,
        )
    assert toestanden(admin, doel) == ("healthy", "healthy")
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {"emby": (9443,)})
        (andere,) = is_inventory_fresh(db, settings)["data"]
        assert andere["poorten"] and andere["portals"]
        bewaar_inventaris(db, [{**andere, "staat": staat}])
    assert toestanden(admin, doel) == ("unknown", "unknown")


@pytest.fixture
def catalogusmonitor(admin, doel, settings, monkeypatch):
    aangemaakt = admin.post(
        "/api/v1/monitoring/sources",
        json={
            "soort": "uptime_kuma",
            "naam": "Testmonitor",
            "basis_url": "https://monitor.example",
            "api_key": uuid.uuid4().hex,
        },
        headers=idem(),
    )
    assert aangemaakt.status_code == 201
    pad = "/api/v1/monitoring/sources/" + aangemaakt.json()["id"] + "/test"

    def peil(*args, now, **kwargs):
        monitor = kuma.KumaMonitor("id:1", "Buitenkant", url=doel["basis_url"], status="healthy", observed_at=now)
        return kuma.KumaResult(ok=True, monitors={monitor.sleutel: monitor})

    monkeypatch.setattr(kuma, "fetch", peil)
    monkeypatch.setattr(settings, "monitor_ttl_seconds", 30)
    assert admin.post(pad, headers=idem()).json()["resultaat"]["gekoppeld"] == 1
    assert toestanden(admin, doel) == ("healthy", "healthy")
    return pad


def kluis_gesloten(*args):
    raise VaultError("De testkluis is onbeschikbaar.")


@pytest.mark.parametrize("doel", ["emby"], indirect=True)
def test_vertraagde_inventaris_herstelt_geen_oude_bevestiging(admin, app, settings, doel, catalogusmonitor):
    with app.state.sessionmaker.begin() as db:
        origineel = is_inventory_fresh(db, settings)["data"]
        bewaar_inventaris(db, [])
        eerder = utcnow() - timedelta(seconds=5)
        vertraagd = KindResult("apps", "ok", None, "", "app.query", origineel, eerder)
        save_run(
            db, CollectResult("ok", None, current_target(db).url, kinds=[vertraagd]), trigger="test", started_at=eerder
        )
        bewaar_inventaris(db, origineel)
    assert toestanden(admin, doel) == ("unknown", "unknown")
    assert admin.post(catalogusmonitor, headers=idem()).json()["resultaat"]["status"] == "ok"
    assert toestanden(admin, doel) == ("healthy", "healthy")


@pytest.mark.parametrize("doel", ["emby"], indirect=True)
@pytest.mark.parametrize("poging_ok", [False, True], ids=["kluisfout", "poging-ok"])
@pytest.mark.parametrize("vers", [False, True], ids=["verlopen", "vers"])
@pytest.mark.parametrize("bevestigd", [False, True], ids=["onderbroken", "bevestigd"])
def test_groen_vereist_drie_bewijzen(
    admin, app, settings, doel, monkeypatch, catalogusmonitor, poging_ok, vers, bevestigd
):
    pad = catalogusmonitor
    if not poging_ok:
        with monkeypatch.context() as fout:
            fout.setattr(Vault, "get", kluis_gesloten)
            assert admin.post(pad, headers=idem()).json()["resultaat"]["status"] == "fout"
    if not bevestigd:
        with app.state.sessionmaker.begin() as db:
            origineel = is_inventory_fresh(db, settings)["data"]
            bewaar_inventaris(db, [])
            bewaar_inventaris(db, origineel)
    with monkeypatch.context() as klok:
        if not vers:
            later = utcnow() + timedelta(seconds=31)
            klok.setattr(catalog, "utcnow", lambda: later)
        verwacht = "healthy" if poging_ok and vers and bevestigd else "unknown"
        assert toestanden(admin, doel) == (verwacht, verwacht)
    assert admin.post(pad, headers=idem()).json()["resultaat"]["status"] == "ok"
    assert toestanden(admin, doel) == ("healthy", "healthy")


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
@pytest.mark.parametrize("bron", ["inventaris", "adapter"])
def test_kluisfout_na_gezonde_adapter_of_inventaris(admin, app, doel, huis_simulatie, monkeypatch, worker_once, bron):
    code, _, _ = huis_simulatie
    pad = maak_koppeling(admin, doel, code)
    meet(admin, pad)
    assert toestanden(admin, doel) == ("healthy", "healthy")

    with monkeypatch.context() as fout:
        fout.setattr(Vault, "get", kluis_gesloten)
        if bron == "inventaris":
            assert admin.post("/api/v1/inventory/refresh", headers=idem()).status_code == 202
            assert len(worker_once()) == 1
        else:
            meet(admin, pad)
    assert toestanden(admin, doel) == ("unknown", "unknown")
    if bron == "inventaris":
        with app.state.sessionmaker.begin() as db:
            _bewaar_apps(db, {"my_house": (443, 8443)})
    else:
        meet(admin, pad)
    assert toestanden(admin, doel) == ("healthy", "healthy")


@pytest.mark.parametrize("doel", ["emby"], indirect=True)
@pytest.mark.parametrize("fout", ["onbereikbaar", "kluis", "na_opslag"])
def test_mislukte_laatste_monitorpoging(admin, app, doel, catalogusmonitor, monkeypatch, fout):
    with app.state.sessionmaker.begin() as db:
        tijd = db.scalars(select(HealthObservation)).one().observed_at
    with monkeypatch.context() as storing:
        if fout == "kluis":
            storing.setattr(Vault, "get", kluis_gesloten)
        elif fout == "onbereikbaar":
            storing.setattr(kuma, "fetch", lambda *a, **kw: kuma.KumaResult(ok=False, reden="niet_bereikbaar"))
        else:
            storing.setattr(timeseries, "record", Mock(side_effect=RuntimeError("Tijdreeksopslag onbeschikbaar")))
        resultaat = admin.post(catalogusmonitor, headers=idem()).json()
        assert resultaat["resultaat"]["status"] == "fout"
        bronstatus = resultaat["bron"]["status"]
        assert bronstatus["laatste_poging"] and bronstatus["status"] == "fout"
    assert toestanden(admin, doel) == ("unknown", "unknown")
    with app.state.sessionmaker.begin() as db:
        obs = db.scalars(select(HealthObservation)).one()
        assert obs.observed_at == tijd and obs.details["bron_fout"]
    assert admin.post(catalogusmonitor, headers=idem()).json()["resultaat"]["status"] == "ok"
    assert toestanden(admin, doel) == ("healthy", "healthy")


# Incidentketen over dezelfde lokale MediaGuard- en MSO-installaties als de adapterproeven.
KETEN = "/api/v1/incidents/downloadketen/17"


@pytest.fixture
def ketenbronnen(admin, app, settings, doel, monkeypatch):
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443,), ANDERE_APP_ID: (8443,)})
        discover(db, settings)
        mso_id = db.scalars(select(CatalogApp.id).where(CatalogApp.app_id == ANDERE_APP_ID)).one()
    sleutel = "mgk_" + secrets.token_urlsafe(32)
    assert admin.post(ROUTE, json=doel, headers=invoer(sleutel)).status_code == 201
    mso = {**doel, "app_id": ANDERE_APP_ID, "catalog_app_id": str(mso_id), "basis_url": TWEEDE_BASIS}
    assert admin.post(ROUTE, json=mso, headers=idem()).status_code == 201

    spoor = []
    tijd = iso(utcnow())
    prive = secrets.token_urlsafe()
    verboden = dict.fromkeys(("sessions", "actions", "tests", "last"), prive) | {"hold": {"reason": prive}}
    antwoorden = {
        "/api/v1/auth/me": {"username": "apikey:hub", "role": "viewer", "scopes": None},
        "/api/v1/wanted/17/diagnosis": {"wanted_id": 17, "primary_code": "import-failed", "ts": tijd, **verboden},
        "/api/v1/downloads/failures": {"groups": [{"reason_nl": prive, "count": 7}], "by_source": {}, **verboden},
        "/healthz": {"status": "ok", "version": "1.6.0"},
    }

    def transport(base, method, path, *, headers, policy, query=None, **options):
        assert policy.allowed_peer_addresses == frozenset({PEER})
        assert not policy.allow_loopback and method == "GET" and "json_body" not in options
        assert query == ({"cached": "true"} if path.endswith("/diagnosis") else None)
        assert set(headers) == ({"X-Api-Key", "X-Correlation-Id"} if base == URL else {"X-Correlation-Id"})
        if base == URL:
            assert headers["X-Api-Key"] == sleutel
        else:
            assert base == TWEEDE_BASIS and path == "/healthz"
        spoor.append((path, uuid.UUID(headers["X-Correlation-Id"])))
        body = antwoorden[path]
        if isinstance(body, Exception):
            raise body
        if isinstance(body, outbound.Response):
            return body
        return outbound.Response(200, json.dumps(body).encode())

    monkeypatch.setattr(outbound, "request", transport)
    return antwoorden, spoor, tijd, prive


@pytest.mark.parametrize("mso_uit", [False, True], ids=["mso-bereikbaar", "mso-onbereikbaar"])
def test_downloadketen_als_kijker(admin, app, ketenbronnen, caplog, mso_uit):
    antwoorden, spoor, tijd, prive = ketenbronnen
    if mso_uit:
        antwoorden["/healthz"] = outbound.OutboundError("tijdslimiet", prive)
    make_user(admin, "ketenkijker", "viewer")
    viewer = login_as(app, "ketenkijker")
    correlatie = uuid.uuid4()
    sql = []

    def noteer_opdracht(conn, cursor, statement, parameters, context, executemany):
        sql.append(statement.lstrip().split(maxsplit=1)[0].upper())

    event.listen(app.state.engine, "before_cursor_execute", noteer_opdracht)
    try:
        response = viewer.get(KETEN, params={"mso_change_id": 23}, headers={"X-Correlation-Id": str(correlatie)})
    finally:
        event.remove(app.state.engine, "before_cursor_execute", noteer_opdracht)
    assert set(sql) == {"SELECT"}
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Correlation-Id"] == str(correlatie)
    body = response.json()
    assert set(body) == {"wanted_id", "mso_change_id", "correlation_id", "schakels"}
    assert (body["wanted_id"], body["mso_change_id"], body["correlation_id"]) == (17, 23, str(correlatie))
    schakels = body["schakels"]
    assert len(schakels) == 5
    for schakel in schakels:
        assert set(schakel) == {
            "onderdeel",
            "eigenaar",
            "href",
            "status",
            "oorzaakcode",
            "bronstatus",
            "observed_at",
            "reden",
        }
    assert schakels[0] == {
        "onderdeel": "wanted_diagnose",
        "eigenaar": APP_ID,
        "href": f"{URL}/ontbrekend",
        "status": "bekend",
        "bronstatus": None,
        "oorzaakcode": "import-failed",
        "observed_at": tijd,
        "reden": None,
    }
    assert schakels[1]["status"] == "onbekend"
    assert schakels[1]["reden"] == "downloadgroepen zonder verwijzing naar deze aflevering"
    assert schakels[1]["href"] == f"{URL}/downloads"
    assert [s["onderdeel"] for s in schakels[2:]] == ["foutredenen", "categoriediagnose", "compatibiliteit"]
    for s in schakels[2:]:
        assert s["eigenaar"] == ANDERE_APP_ID and s["href"].startswith(TWEEDE_BASIS + "/")
        assert s["status"] == "onbekend" and s["oorzaakcode"] is None and s["observed_at"] is None
    assert schakels[2]["reden"] == ("bron onbereikbaar" if mso_uit else "leesrecht niet bevestigd")
    assert schakels[3]["reden"] == "geen leesrecht"
    assert schakels[4]["reden"] == schakels[2]["reden"]
    assert [p for p, _ in spoor] == list(antwoorden)
    assert {i for _, i in spoor} == {correlatie}
    assert prive not in response.text and prive not in caplog.text
    with app.state.sessionmaker() as db:
        for column in (AuditEvent.details, IdempotencyRecord.response_body, IncidentEvent.details, OutboxEvent.payload):
            assert prive not in json.dumps(list(db.scalars(select(column))))
        assert all(r.observed_at is None for r in db.scalars(select(AdapterLink)))


@pytest.mark.parametrize(
    ("pad", "antwoord", "verwacht", "overgeslagen"),
    [
        ("/api/v1/auth/me", {"role": "admin"}, "geen leesrecht", True),
        (
            "/api/v1/auth/me",
            {"username": "apikey:hub", "role": "viewer", "scopes": ["emergency_stop:on"]},
            "geen leesrecht",
            True,
        ),
        ("/api/v1/auth/me", outbound.Response(401, b"{}"), "sleutel geweigerd", True),
        ("/api/v1/wanted/17/diagnosis", outbound.Response(404, b"{}"), "geen gecachte diagnose", False),
        ("/api/v1/wanted/17/diagnosis", outbound.Response(200, b"[]"), "ongeldig bronantwoord", False),
    ],
)
def test_downloadketen_weigering_en_lege_cache(admin, ketenbronnen, pad, antwoord, verwacht, overgeslagen):
    antwoorden, spoor, _, _ = ketenbronnen
    antwoorden[pad] = antwoord
    response = admin.get(KETEN)
    assert response.status_code == 200
    schakel = response.json()["schakels"][0]
    assert (schakel["status"], schakel["oorzaakcode"], schakel["reden"]) == ("onbekend", None, verwacht)
    assert ("/api/v1/downloads/failures" not in [p for p, _ in spoor]) == overgeslagen
    assert {i for _, i in spoor} == {uuid.UUID(response.headers["X-Correlation-Id"])}


def test_downloadketen_geen_koppeling_of_aanmelding(app, admin, monkeypatch):
    transport = Mock(side_effect=AssertionError("Zonder koppeling hoort de Hub geen bron te benaderen."))
    monkeypatch.setattr(outbound, "request", transport)
    with TestClient(app, base_url="https://testserver") as gast:
        assert gast.get(KETEN).status_code == 401
    make_user(admin, "ketenkind", "kind")
    assert login_as(app, "ketenkind").get(KETEN).status_code == 403
    assert admin.post(KETEN, headers=idem()).status_code == 405
    assert admin.get(KETEN.replace("/17", "/0")).status_code == 422
    assert admin.get(KETEN, params={"mso_change_id": -1}).status_code == 422
    assert admin.get(KETEN, headers={"X-Correlation-Id": "geen-uuid"}).status_code == 422
    response = admin.get(KETEN)
    assert response.status_code == 200 and response.json()["mso_change_id"] is None
    for s in response.json()["schakels"]:
        assert s["status"] == "onbekend" and s["reden"] == "geen koppeling"
        assert s["href"] == "/instellingen/diensten"
    transport.assert_not_called()


@pytest.mark.parametrize("omslag", ["/api/v1/auth/me", "/api/v1/wanted/17/diagnosis"])
def test_downloadketen_hercontroleert_doel_per_verzoek(admin, app, ketenbronnen, monkeypatch, omslag):
    _, spoor, _, _ = ketenbronnen
    fake = outbound.request

    def wissel(base, method, path, **opties):
        response = fake(base, method, path, **opties)
        if path == omslag:
            with app.state.sessionmaker.begin() as db:
                _bewaar_apps(db, {ANDERE_APP_ID: (443, 8443)})
        return response

    monkeypatch.setattr(outbound, "request", wissel)
    r = admin.get(KETEN)
    assert r.status_code == 200
    for s in r.json()["schakels"][:2]:
        assert (s["reden"], s["href"]) == ("doelbinding vervallen", "/instellingen/diensten")
        assert s["oorzaakcode"] is None and s["observed_at"] is None
    verwacht = ["/api/v1/auth/me", "/api/v1/wanted/17/diagnosis"]
    assert [p for p, _ in spoor] == verwacht[: verwacht.index(omslag) + 1]


def test_downloadketen_gewijzigde_peer_verbergt_oude_eigenaarslink(admin, ketenbronnen):
    antwoorden, _, _, _ = ketenbronnen
    antwoorden["/api/v1/downloads/failures"] = outbound.OutboundError("doelbinding_gewijzigd")
    response = admin.get(KETEN)
    assert response.status_code == 200
    for s in response.json()["schakels"][:2]:
        assert (s["reden"], s["href"]) == ("doelbinding vervallen", "/instellingen/diensten")
        assert s["oorzaakcode"] is None and s["observed_at"] is None


def test_downloadketen_selecteert_uitsluitend_de_opgegeven_eigenaar(admin, app, ketenbronnen):
    _, spoor, _, _ = ketenbronnen
    with app.state.sessionmaker() as db:
        links = {r.app_id: str(r.id) for r in db.scalars(select(AdapterLink))}
    r = admin.get(KETEN, params={"mediaguard_link_id": links[ANDERE_APP_ID], "mso_link_id": links[APP_ID]})
    assert r.status_code == 200
    assert {s["reden"] for s in r.json()["schakels"]} == {"geen koppeling"}
    assert not spoor
    r = admin.get(KETEN, params={"mediaguard_link_id": links[APP_ID], "mso_link_id": links[ANDERE_APP_ID]})
    assert r.status_code == 200
    assert r.json()["schakels"][0]["oorzaakcode"] == "import-failed"


# MediaGuard-overzicht (S-P3-082): nagebootste connector in de vorm van mediaguard.openapi.json (/connector/v1).
def _mg_pagina(kind: str, items: list[dict[str, Any]], tijd: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": kind,
        "items": items,
        "status": "ok",
        "reason_code": None,
        "snapshot_id": "s1",
        "observed_at": tijd,
        "total": len(items),
        "next_cursor": None,
    } | extra


@pytest.fixture
def mgbron(admin, app, doel, monkeypatch):
    sleutel = "mgk_" + secrets.token_urlsafe(32)
    link = admin.post(ROUTE, json=doel, headers=invoer(sleutel)).json()["id"]
    tijd = iso(utcnow())
    prive = secrets.token_urlsafe()
    verboden = dict.fromkeys(("sessions", "actions", "tests", "last"), prive) | {"hold": {"reason": prive}}
    systeem = {
        "id": "status:installation",
        "observed_at": tijd,
        "deep_link": "/",
        "emergency_stop_active": True,
        "emergency_stop_since": tijd,
        "jobs_queued": 5,
        "jobs_running": 1,
        "jobs_failed": 2,
        "unread_notifications": 9,
        **verboden,
    }
    banen = [
        {"id": b, "lane": b, "running": n, "slots": 2, "desired_slots": 2, "paused": False, "deep_link": "/av1"}
        for b, n in (("cpu", 1), ("gpu", 3))
    ]
    antwoorden: dict[str, Any] = {
        "/api/v1/auth/me": {"username": "apikey:hub", "role": "viewer", "scopes": None},
        "/connector/v1/discover": {
            "app_id": "media-guard-ultimate",
            "schema_version": "1.0",
            "capabilities": ["read"],
            "item_types": ["wanted", "status", "downloads", "av1_lanes", "incidents", "backups"],
            "actions": [],
        },
        "wanted": _mg_pagina("wanted", [{"id": "wanted:1", **verboden}], tijd, total=17, next_cursor="c"),
        "status": _mg_pagina("status", [systeem], tijd, **verboden),
        "av1_lanes": _mg_pagina("av1_lanes", banen, tijd),
        "incidents": _mg_pagina("incidents", [{"id": "i1"}], tijd, total=6, next_cursor="c"),
    }
    spoor: list[tuple[str, Any, uuid.UUID]] = []

    def transport(base, method, path, *, headers, policy, query=None, **options):
        assert base == URL and method == "GET" and "json_body" not in options
        assert policy.allowed_peer_addresses == frozenset({PEER}) and not policy.allow_loopback
        assert set(headers) == {"X-Api-Key", "X-Correlation-Id"} and headers["X-Api-Key"] == sleutel
        spoor.append((path, query, uuid.UUID(headers["X-Correlation-Id"])))
        if path == "/connector/v1/items":
            assert set(query) == {"type", "limit"}
            body = antwoorden[query["type"]]
        else:
            assert query is None
            body = antwoorden[path]
        if isinstance(body, Exception):
            raise body
        if isinstance(body, outbound.Response):
            return body
        return outbound.Response(200, json.dumps(body).encode())

    monkeypatch.setattr(outbound, "request", transport)
    return f"{ROUTE}/{link}/mediaguard", antwoorden, spoor, tijd, prive


def test_werklast_leest_uitsluitend_de_av1_banen(admin, app, mgbron):
    pad, antwoorden, spoor, tijd, prive = mgbron
    link_id = pad.split("/")[-2]
    pagina = antwoorden["av1_lanes"]
    gemeten = iso(utcnow() - timedelta(seconds=15))
    for item in pagina["items"]:
        item.update(observed_at=gemeten, paused=item["lane"] == "gpu", wachtrede=prive)
    antwoorden["/connector/v1/discover"]["limits"] = {"max_age_s": {"av1_lanes": 60}}
    with TestClient(app, base_url="https://testserver", headers=dienstheaders(admin, "home-control-hub")) as dienst:
        registratie = dienst.get("/api/v1/services/self").json()["service_id"]
        r = dienst.get(pad)
        assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
        assert r.json() == {
            "status": "gemeten",
            "observed_at": gemeten,
            "max_age_s": 60,
            "banen": [{"lane": "cpu", "running": 1, "paused": False}, {"lane": "gpu", "running": 3, "paused": True}],
        }
        assert prive not in r.text
        assert [(p, q) for p, q, _ in spoor] == [
            ("/api/v1/auth/me", None),
            ("/connector/v1/discover", None),
            ("/connector/v1/items", {"type": "av1_lanes", "limit": "200"}),
        ]
        assert {str(cid) for _, _, cid in spoor} == {r.headers["X-Trace-Id"]}
        with app.state.sessionmaker() as db:
            e = db.scalars(select(AuditEvent).where(AuditEvent.trace_id == r.headers["X-Trace-Id"])).one()
            assert (e.action, e.actor_type, e.actor_id, e.target_id) == (
                "mediaguard.encoding.read",
                "service",
                "home-control-hub",
                registratie,
            )
            assert e.details == {"scope": "werklast.lezen", "link_id": link_id}

        # Een lezende dienst mag de koppeling of brongegevens niet opvragen of wijzigen.
        spoor.clear()
        assert dienst.get(pad, params={"type": "wanted"}).status_code == 422
        assert dienst.get(f"{ROUTE}/{link_id}").status_code == 403
        assert dienst.delete(f"{ROUTE}/{link_id}", headers=idem()).status_code == 403
        assert not spoor
        for item in pagina["items"]:
            item["running"] = 0
        assert all(b["running"] == 0 for b in dienst.get(pad).json()["banen"])
        pagina["items"][0]["paused"] = prive
        assert dienst.get(pad).json() == {"status": "onbekend", "banen": None, "observed_at": tijd, "max_age_s": 60}
        pagina["items"][0].update(paused=False, observed_at=iso(utcnow() - timedelta(minutes=5)))
        assert dienst.get(pad).json()["banen"] is None
        antwoorden["av1_lanes"] = outbound.Response(503, b"")
        assert dienst.get(pad).json()["status"] == "onbekend"

        spoor.clear()
        with app.state.sessionmaker.begin() as db:
            _bewaar_apps(db, {ANDERE_APP_ID: (443, 8443)})
        assert dienst.get(pad).status_code == 403
        assert admin.delete(f"{ROUTE}/{link_id}", headers=idem()).status_code == 200
        assert dienst.get(pad).status_code == 404
        assert not spoor


def wissel_catalogusinstallatie(app, minuten):
    with app.state.sessionmaker.begin() as db:
        koppeling = db.scalars(select(AdapterLink)).one()
        doel = db.get_one(CatalogApp, koppeling.catalog_app_id)
        grens = koppeling.ingevoerd_op + timedelta(minutes=minuten)
        doel.bron = {**doel.bron, "identiteit_sinds": grens.isoformat()}


def herbevestig_mediaguard(admin, app, koppelpad):
    with app.state.sessionmaker() as db:
        koppeling = db.get_one(AdapterLink, uuid.UUID(koppelpad.rsplit("/", 1)[1]))
        testsleutel = app.state.vault().get(db, koppeling.geheim_ref)
    assert testsleutel
    antwoord = admin.patch(koppelpad, json={"doel_bevestigd": True}, headers=invoer(testsleutel))
    assert antwoord.status_code == 200


@pytest.fixture
def werklastbron(mgbron):
    pad, antwoorden, spoor, tijd, _ = mgbron
    for baan in antwoorden["av1_lanes"]["items"]:
        baan["observed_at"] = tijd
    return pad, spoor


@pytest.mark.parametrize("minuten", [-1, 1], ids=["klok-terug", "klok-vooruit"])
def test_werklast_installatiebinding_vergt_herbevestiging(admin, app, werklastbron, minuten):
    pad, spoor = werklastbron
    koppelpad = pad.removesuffix("/mediaguard")
    dienst = dienstheaders(admin, "home-control-hub")
    assert admin.get(pad, headers=dienst).json()["status"] == "gemeten"
    spoor.clear()
    wissel_catalogusinstallatie(app, minuten)
    geweigerd = admin.get(pad, headers=dienst)
    assert geweigerd.status_code == 403 and "banen" not in geweigerd.json()
    # Alleen een andere sleutel invoeren is geen bevestiging van een gewijzigde installatie.
    assert admin.patch(koppelpad, json={}, headers=invoer(secrets.token_urlsafe())).status_code == 409
    assert not spoor
    herbevestig_mediaguard(admin, app, koppelpad)
    herstel = admin.get(pad, headers=dienst)
    assert herstel.status_code == 200 and herstel.json()["status"] == "gemeten" and spoor


def test_werklast_installatiebinding_ontbreekt_bij_oude_koppeling(admin, app, werklastbron):
    pad, spoor = werklastbron
    with app.state.sessionmaker.begin() as db:
        db.scalars(select(AdapterLink)).one().bevestigde_installatie = None
    dienst = dienstheaders(admin, "home-control-hub")
    assert admin.get(pad, headers=dienst).status_code == 403 and not spoor
    herbevestig_mediaguard(admin, app, pad.removesuffix("/mediaguard"))
    assert admin.get(pad, headers=dienst).json()["status"] == "gemeten"


def test_werklast_installatiebinding_vergt_bronbewijs_bij_bevestigen(admin, app, doel):
    with app.state.sessionmaker.begin() as db:
        identiteit = db.scalars(select(InventorySnapshot).where(InventorySnapshot.kind == "catalogus_identiteit")).one()
        db.delete(identiteit)
    antwoord = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert antwoord.status_code == 409 and antwoord.json()["details"]["reason"] == "doelbinding"
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterLink.id)) is None
        assert db.scalar(select(VaultSecret.id).where(VaultSecret.ref.startswith("vault://adapters/"))) is None


def test_werklast_installatiebinding_hoort_bij_de_gecontroleerde_inventaris(admin, app, settings, doel, monkeypatch):
    bepaal_peers = basis.resolve_binding

    def inventaris_verandert(base):
        # Een inventarisronde kan afronden terwijl de beheerroute de gepubliceerde bestemming controleert.
        with app.state.sessionmaker.begin() as db:
            inventaris = is_inventory_fresh(db, settings)
            assert APP_ID in inventaris["identiteit_sinds"]
            bewaar_inventaris(db, [])
            bewaar_inventaris(db, inventaris["data"])
        return bepaal_peers(base)

    monkeypatch.setattr(basis, "resolve_binding", inventaris_verandert)
    gemaakt = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert gemaakt.status_code == 201
    pad = f"{ROUTE}/{gemaakt.json()['id']}/mediaguard"
    lezer = Mock(side_effect=AssertionError("De later gemelde installatie heeft geen bevestiging."))
    monkeypatch.setattr(adapterkoppelingen.mediaguard_lezen, "lees_encodeerstatus", lezer)
    assert admin.get(pad, headers=dienstheaders(admin, "home-control-hub")).status_code == 403
    lezer.assert_not_called()


@pytest.mark.parametrize("moment", ["voor-kluis", "na-kluis", "na-rolcontrole"])
def test_werklast_installatiebinding_bij_ieder_sleutelgebruik(admin, app, werklastbron, monkeypatch, moment):
    from hub.adapters import mediaguard_lezen
    from hub.incidents import downloadketen

    pad, spoor = werklastbron
    dienst = dienstheaders(admin, "home-control-hub")
    lees_status = mediaguard_lezen.lees_encodeerstatus
    lees_sleutel = downloadketen._sleutel
    transport = outbound.request
    kluislezingen = []

    def na_toelating(*args):
        if moment == "voor-kluis":
            wissel_catalogusinstallatie(app, -1)
        return lees_status(*args)

    def kluis(*args):
        kluislezingen.append(True)
        waarde = lees_sleutel(*args)
        if moment == "na-kluis":
            wissel_catalogusinstallatie(app, -1)
        return waarde

    def na_verzoek(base, method, path, **opties):
        antwoord = transport(base, method, path, **opties)
        if moment == "na-rolcontrole" and path == "/api/v1/auth/me":
            wissel_catalogusinstallatie(app, -1)
        return antwoord

    monkeypatch.setattr(mediaguard_lezen, "lees_encodeerstatus", na_toelating)
    monkeypatch.setattr(downloadketen, "_sleutel", kluis)
    monkeypatch.setattr(outbound, "request", na_verzoek)
    antwoord = admin.get(pad, headers=dienst)
    assert antwoord.status_code == 403 and "banen" not in antwoord.json()
    assert len(kluislezingen) == (0 if moment == "voor-kluis" else 1)
    assert [p for p, _, _ in spoor] == (["/api/v1/auth/me"] if moment == "na-rolcontrole" else [])
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AuditEvent.id).where(AuditEvent.action == "mediaguard.encoding.read")) is None


def test_mediaguard_overzicht_als_kijker(admin, app, mgbron, caplog):
    pad, _, spoor, tijd, prive = mgbron
    make_user(admin, "mgkijker", "viewer")
    viewer = login_as(app, "mgkijker")
    sql = []

    def noteer(conn, cursor, statement, parameters, context, executemany):
        sql.append(statement.lstrip().split(maxsplit=1)[0].upper())

    event.listen(app.state.engine, "before_cursor_execute", noteer)
    try:
        response = viewer.get(pad)
    finally:
        event.remove(app.state.engine, "before_cursor_execute", noteer)
    assert set(sql) == {"SELECT"}
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    body = response.json()
    gemeten = {"status": "gemeten", "observed_at": tijd, "reden": None}
    assert body["wanted"] == {**gemeten, "waarde": 17}
    assert body["status"] == {**gemeten, "waarde": 2}
    # R-VEILIG-1: het item downloads heeft bijwerkingen in MediaGuard en wordt nooit opgevraagd.
    assert body["downloads"] == {"status": "onbekend", "waarde": None, "observed_at": None, "reden": DOWNLOADS}
    assert body["av1"] == {**gemeten, "waarde": 4}
    assert body["incidenten"] == {**gemeten, "waarde": 6}
    assert body["noodstop"] == {**gemeten, "actief": True, "sinds": tijd}
    assert body["mediaservers"] == {
        "status": "onbekend",
        "servers": None,
        "reden": "MediaGuard heeft nog geen bijwerkingsvrije mediaserverbron",
    }
    assert [p for p, _, _ in spoor] == ["/api/v1/auth/me", "/connector/v1/discover"] + ["/connector/v1/items"] * 4
    assert [q["type"] for _, q, _ in spoor[2:]] == ["wanted", "status", "av1_lanes", "incidents"]
    assert {c for _, _, c in spoor} == {uuid.UUID(body["correlation_id"])}
    # Veldenwitte lijst (S-P3-030 a): niets uit sessions, hold.reason, actions, tests of last komt door.
    assert prive not in response.text and prive not in caplog.text
    with app.state.sessionmaker() as db:
        for column in (AuditEvent.details, IdempotencyRecord.response_body, IncidentEvent.details, OutboxEvent.payload):
            assert prive not in json.dumps(list(db.scalars(select(column))))


DOWNLOADS = "MediaGuard heeft nog geen bijwerkingsvrije downloadbron"


def _alles_onbekend(body: dict[str, Any], reden: str) -> None:
    for naam in ("wanted", "status", "av1", "incidenten", "noodstop"):
        assert body[naam]["status"] == "onbekend" and body[naam]["reden"] == reden, naam
        assert body[naam].get("waarde") is None and body[naam].get("actief") is None
    assert body["downloads"]["status"] == "onbekend" and body["downloads"]["reden"] == DOWNLOADS


@pytest.mark.parametrize(
    ("pad", "antwoord", "reden"),
    [
        ("/api/v1/auth/me", {"username": "apikey:hub", "role": "operator", "scopes": None}, "geen leesrecht"),
        (
            "/api/v1/auth/me",
            {"username": "apikey:hub", "role": "viewer", "scopes": ["emergency_stop:on"]},
            "geen leesrecht",
        ),
        ("/api/v1/auth/me", outbound.Response(401, b"{}"), "sleutel geweigerd"),
        ("/api/v1/auth/me", outbound.OutboundError("tijdslimiet"), "bron onbereikbaar"),
        ("/connector/v1/discover", outbound.Response(404, b"{}"), "bronroute ontbreekt"),
        (
            "/connector/v1/discover",
            {"app_id": "iets-anders", "schema_version": "1.0"},
            "connectorversie niet bevestigd",
        ),
    ],
)
def test_mediaguard_overzicht_zonder_bevestigde_bron(admin, mgbron, pad, antwoord, reden):
    route, antwoorden, spoor, _, _ = mgbron
    antwoorden[pad] = antwoord
    response = admin.get(route)
    assert response.status_code == 200
    _alles_onbekend(response.json(), reden)
    assert "/connector/v1/items" not in [p for p, _, _ in spoor]


def test_mediaguard_overzicht_per_gegeven_onbekend(admin, mgbron):
    route, antwoorden, _, tijd, _ = mgbron
    antwoorden["wanted"] = outbound.OutboundError("tijdslimiet")
    antwoorden["status"] = _mg_pagina("status", [], tijd, status="unknown", reason_code="bron_onbereikbaar", total=None)
    antwoorden["/connector/v1/discover"]["item_types"] = ["wanted", "status", "downloads", "incidents"]
    body = admin.get(route).json()
    assert (body["wanted"]["status"], body["wanted"]["reden"]) == ("onbekend", "bron onbereikbaar")
    assert body["status"] == {"status": "onbekend", "waarde": None, "observed_at": tijd, "reden": "bron onbereikbaar"}
    assert body["noodstop"]["actief"] is None and body["noodstop"]["reden"] == "bron onbereikbaar"
    assert body["downloads"]["reden"] == DOWNLOADS
    assert body["av1"]["reden"] == "bron levert dit gegeven niet"
    assert body["incidenten"]["waarde"] == 6


@pytest.mark.parametrize(
    "capaciteiten", [{"read": False}, {"read": True}, True, "read", None, [], ["read", False], ["read", None]]
)
def test_mediaguard_overzicht_leesrecht_alleen_als_lijst(app, admin, mgbron, capaciteiten):
    # R-VEILIG-2: alleen een lijst met 'read' telt; elke andere vorm geeft onbekend, nooit HTTP 500 of itemverzoeken.
    route, antwoorden, spoor, _, _ = mgbron
    antwoorden["/connector/v1/discover"]["capabilities"] = capaciteiten
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as client:
        client.cookies.update(admin.cookies)
        response = client.get(route)
    assert response.status_code == 200
    _alles_onbekend(response.json(), "connectorversie niet bevestigd")
    assert "/connector/v1/items" not in [p for p, _, _ in spoor]


def test_mediaguard_overzicht_tegenstrijdige_pagina_en_geldige_nul(admin, mgbron):
    # R-VEILIG-3: één incident bij totaal nul is tegenstrijdig; een lege, volledige pagina is een gemeten nul.
    route, antwoorden, _, tijd, _ = mgbron
    antwoorden["incidents"].update(total=0, next_cursor=None)
    assert len(antwoorden["incidents"]["items"]) == 1
    cijfer = admin.get(route).json()["incidenten"]
    assert cijfer == {"status": "onbekend", "waarde": None, "observed_at": tijd, "reden": "tegenstrijdige bronpagina"}
    antwoorden["incidents"].update(items=[])
    assert admin.get(route).json()["incidenten"] == {
        "status": "gemeten",
        "waarde": 0,
        "observed_at": tijd,
        "reden": None,
    }


@pytest.mark.parametrize("cursor", ["ontbrekend", False, True, 0])
def test_mediaguard_overzicht_ongeldige_vervolgcursor(admin, mgbron, cursor):
    # R-VEILIG-3: ontbrekend is geen null en een booleaan geen cursor; nooit een gemeten aantal.
    route, antwoorden, _, _, _ = mgbron
    antwoorden["incidents"].update(total=1, next_cursor=cursor)
    if cursor == "ontbrekend":
        del antwoorden["incidents"]["next_cursor"]
    response = admin.get(route)
    assert response.status_code == 200
    cijfer = response.json()["incidenten"]
    assert (cijfer["status"], cijfer["waarde"], cijfer["reden"]) == ("onbekend", None, "ongeldig bronantwoord")


@pytest.mark.parametrize("termijnen", [60, None, [60], {"status": "60"}, {"status": True}, {"status": -1}])
def test_mediaguard_overzicht_ongeldige_brontermijn(admin, mgbron, termijnen):
    # R-VEILIG-4: een verkeerd gevormde termijn wordt niet genegeerd; geen itemverzoeken, nooit 'noodstop uit'.
    route, antwoorden, spoor, _, _ = mgbron
    oud = iso(utcnow() - timedelta(seconds=120))
    antwoorden["/connector/v1/discover"]["limits"] = {"max_age_s": termijnen}
    antwoorden["status"]["observed_at"] = oud
    antwoorden["status"]["items"][0].update(observed_at=oud, emergency_stop_active=False, emergency_stop_since=None)
    response = admin.get(route)
    assert response.status_code == 200
    _alles_onbekend(response.json(), "connectorversie niet bevestigd")
    assert response.json()["max_age_s"] == {}
    assert "/connector/v1/items" not in [p for p, _, _ in spoor]


def test_mediaguard_overzicht_levert_brontermijn_aan_scherm(admin, mgbron):
    # Het scherm rekent de ouderdom zelf mee; daarvoor levert de Hub per gegeven de strengste termijn.
    route, antwoorden, _, _, _ = mgbron
    antwoorden["/connector/v1/discover"]["limits"] = {"max_age_s": {"status": 60, "wanted": 3600}}
    assert admin.get(route).json()["max_age_s"] == {"wanted": 900, "status": 60, "av1": 900, "incidenten": 900}


def test_mediaguard_overzicht_kortere_brontermijn_noodstop(admin, mgbron):
    # R-VEILIG-4: de kortere bronwaarde uit discover (§6.2) geldt; verouderd is nooit 'noodstop uit'.
    route, antwoorden, _, _, _ = mgbron
    oud = iso(utcnow() - timedelta(seconds=120))
    antwoorden["/connector/v1/discover"]["limits"] = {"max_age_s": {"status": 60}}
    antwoorden["status"]["observed_at"] = oud
    antwoorden["status"]["items"][0].update(observed_at=oud, emergency_stop_active=False, emergency_stop_since=None)
    body = admin.get(route).json()
    assert body["wanted"]["status"] == "gemeten"
    assert body["noodstop"] == {
        "status": "onbekend",
        "actief": None,
        "sinds": None,
        "observed_at": oud,
        "reden": "meting verouderd",
    }
    assert body["status"]["status"] == "onbekend" and body["status"]["waarde"] is None


def test_mediaguard_overzicht_oud_statusitem_op_verse_pagina(admin, mgbron):
    # R-VEILIG-4: de eigen meettijd van het statusitem telt, niet alleen die van de pagina.
    route, antwoorden, _, _, _ = mgbron
    oud = iso(utcnow() - timedelta(minutes=20))
    antwoorden["status"]["items"][0].update(observed_at=oud, emergency_stop_active=False, emergency_stop_since=None)
    stop = admin.get(route).json()["noodstop"]
    assert stop == {
        "status": "onbekend",
        "actief": None,
        "sinds": None,
        "observed_at": oud,
        "reden": "meting verouderd",
    }


@pytest.mark.parametrize("oudste", ["pagina", "item"])
def test_mediaguard_overzicht_verse_status_met_oudste_meettijd(admin, mgbron, oudste):
    # R-VEILIG-4: het scherm laat noodstop en nul verlopen zodra de eerste van beide bronmetingen verloopt.
    route, antwoorden, _, tijd, _ = mgbron
    oud = iso(datetime.fromisoformat(tijd) - timedelta(seconds=30))
    antwoorden["/connector/v1/discover"]["limits"] = {"max_age_s": {"status": 60}}
    antwoorden["status"]["observed_at"] = oud if oudste == "pagina" else tijd
    antwoorden["status"]["items"][0].update(
        observed_at=tijd if oudste == "pagina" else oud, emergency_stop_active=False, emergency_stop_since=None
    )
    body = admin.get(route).json()
    assert (body["status"]["status"], body["status"]["observed_at"]) == ("gemeten", oud)
    assert (body["noodstop"]["status"], body["noodstop"]["actief"], body["noodstop"]["observed_at"]) == (
        "gemeten",
        False,
        oud,
    )
    assert body["max_age_s"]["status"] == 60


def test_mediaguard_overzicht_toegang_en_doel(app, admin, mgbron, monkeypatch):
    route, _, spoor, _, _ = mgbron
    with TestClient(app, base_url="https://testserver") as gast:
        assert gast.get(route).status_code == 401
    make_user(admin, "mgkind", "kind")
    assert login_as(app, "mgkind").get(route).status_code == 403
    assert admin.post(route, headers=idem()).status_code == 405
    assert admin.get(f"{ROUTE}/{uuid.uuid4()}/mediaguard").status_code == 404
    assert not spoor
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {ANDERE_APP_ID: (443, 8443)})
    response = admin.get(route)
    assert response.status_code == 200
    _alles_onbekend(response.json(), "doelbinding vervallen")
    assert not spoor


def test_mediaguard_overzicht_alleen_voor_mediaguard(admin, app, settings, doel, monkeypatch):
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443,), ANDERE_APP_ID: (8443,)})
        discover(db, settings)
        mso_id = db.scalars(select(CatalogApp.id).where(CatalogApp.app_id == ANDERE_APP_ID)).one()
    mso = {**doel, "app_id": ANDERE_APP_ID, "catalog_app_id": str(mso_id), "basis_url": TWEEDE_BASIS}
    link = admin.post(ROUTE, json=mso, headers=idem()).json()["id"]
    monkeypatch.setattr(outbound, "request", Mock(side_effect=AssertionError("geen bronverzoek")))
    assert admin.get(f"{ROUTE}/{link}/mediaguard").status_code == 404
    hch = dienstheaders(admin, "home-control-hub")
    ander = admin.get(f"{ROUTE}/{link}/mediaguard", headers=hch)
    ontbreekt = admin.get(f"{ROUTE}/{uuid.uuid4()}/mediaguard", headers=hch)
    assert ander.status_code == ontbreekt.status_code == 404
    assert ander.json()["message"] == ontbreekt.json()["message"]


def test_backupdekking_herstelrapport_uitval_en_oude_herhaling(admin, app, settings, mgbron, periodic_run, caplog):
    from backupfixtures import bevestig_herstelpagina, herstelpagina

    from hub.backup.bronmetingen import SLEUTEL, TAAK
    from hub.models import HubSetting

    pad, antwoorden, spoor, _, prive = mgbron
    pagina = herstelpagina(utcnow())
    pagina["items"][0]["vrije_tekst"] = prive
    bevestig_herstelpagina(pagina)
    antwoorden["backups"] = pagina

    def ronde():
        assert periodic_run(TAAK)[TAAK]["status"] == "ok"
        dekking = admin.get("/api/v1/backups/coverage").json()
        gate = admin.get("/api/v1/gates/backup_gate").json()
        with app.state.sessionmaker() as db:
            opslag = db.get(HubSetting, SLEUTEL).waarde
        assert prive not in str((opslag, gate, dekking)) and prive not in caplog.text
        assert gate["toegestaan"] is False
        assert any(r["id"] == "emby_exportarchief" for r in gate["redenen"])
        return dekking["app_backups"]["mediaguard"], {r["id"] for r in gate["redenen"]}

    rij, redenen = ronde()
    assert rij["status"] == "gedekt" and "mediaguard" not in redenen
    assert [call[0] for call in spoor] == ["/api/v1/auth/me", "/connector/v1/discover", "/connector/v1/items"]
    assert spoor[-1][1] == {"type": "backups", "limit": "1"}
    antwoorden["backups"] = outbound.Response(503, b"")
    assert ronde()[0]["status"] == "unknown"
    antwoorden["backups"] = pagina
    rij, redenen = ronde()
    assert rij["status"] == "unknown" and "mediaguard" in redenen
    antwoorden["backups"] = herstelpagina(utcnow())
    assert ronde()[0]["status"] == "gedekt"
    with app.state.sessionmaker.begin() as db:
        snapshot = db.scalars(select(InventorySnapshot).where(InventorySnapshot.kind == "apps")).one()
        snapshot.data = [{**entry, "catalogus_app": "mediapakket"} for entry in snapshot.data]
        einde_inventaris = utcnow() + timedelta(seconds=60)
        snapshot.observed_at = einde_inventaris - timedelta(seconds=settings.inventory_max_age_seconds)
    assert ronde()[0]["geldig_tot"] == iso(einde_inventaris)
    d16 = {"per_app": [{"app_id": "mediapakket", "rpo_uren": 0.25, "rto_uren": 1}]}
    assert admin.put("/api/v1/decisions/D16/waarde", json={"waarde": d16}, headers=idem()).status_code == 200
    assert ronde()[0]["status"] == "degraded"
    link_id = pad.split("/")[-2]
    assert admin.delete(f"{ROUTE}/{link_id}", headers=idem()).status_code == 200
    assert admin.get("/api/v1/backups/coverage").json()["app_backups"]["mediaguard"]["status"] == "unknown"


@pytest.mark.parametrize("doel", ["my_house"], indirect=True)
def test_backupdekking_huis_leest_alleen_backupcheck(admin, doel, huis_simulatie, periodic_run):
    from hub.backup.bronmetingen import TAAK

    code, toestand, calls = huis_simulatie
    assert admin.post(ROUTE, json=doel, headers=invoer(code)).status_code == 201
    toestand["extra_checks"] = [
        {"key": "backup", "state": "ok", "age_h": 2.5, "auto_failures": 0, "auto_last_error": None, "detail": code}
    ]
    calls.clear()
    assert periodic_run(TAAK)[TAAK]["status"] == "ok"
    rij = admin.get("/api/v1/backups/coverage").json()["app_backups"]["my_house"]
    assert rij["status"] == "gedekt" and code not in str(rij)
    assert calls == [("GET", "/api/v1/pairing/identity"), ("GET", "/api/v1/system/status")]
    toestand["extra_checks"][0]["state"] = "error"
    periodic_run(TAAK)
    assert admin.get("/api/v1/backups/coverage").json()["app_backups"]["my_house"]["status"] == "degraded"


def test_backupdekking_dubbele_instantie_sluit_poort_voor_bronverkeer(admin, app, mgbron, periodic_run):
    from backupfixtures import herstelpagina

    from hub.backup.bronmetingen import TAAK

    _, antwoorden, spoor, _, _ = mgbron
    antwoorden["backups"] = herstelpagina(utcnow())
    assert periodic_run(TAAK)[TAAK]["status"] == "ok"
    assert admin.get("/api/v1/backups/coverage").json()["app_backups"]["mediaguard"]["status"] == "gedekt"
    with app.state.sessionmaker.begin() as db:
        _bewaar_apps(db, {APP_ID: (443, 8443), "mediaguard-tweede": (8444,)})
    spoor.clear()
    assert admin.get("/api/v1/backups/coverage").json()["app_backups"]["mediaguard"]["status"] == "unknown"
    assert periodic_run(TAAK)[TAAK]["status"] == "ok"
    assert not spoor


@pytest.fixture
def groene_backupbron(app, settings, mgbron, periodic_run):
    from backupfixtures import archiefopname, exportbewijs, herstelpagina, inventaris_referentie, schrijf_archiefpaar

    from hub.backup import bronmetingen
    from hub.models import Decision
    from hub.onboarding.gates import GateInputs, evaluate

    _, antwoorden, _, _, _ = mgbron
    opname = archiefopname(utcnow())
    settings.emby_inventaris_sha256 = inventaris_referentie(settings.data_dir)
    settings.emby_export_sha256 = schrijf_archiefpaar(settings.data_dir, opname)
    exportbewijs(settings.data_dir, opname, settings.emby_export_sha256, gelezen_sporen={"proef": ["film"]})
    antwoorden["backups"] = herstelpagina(utcnow())
    with app.state.sessionmaker.begin() as db:
        d16 = db.get(Decision, "D16")
        d16.status, d16.waarde = "Getest", {"per_app": [{"app_id": "emby", "rpo_uren": 1, "rto_uren": 1}]}

    def toegang():
        with app.state.sessionmaker() as db:
            bronnen = bronmetingen.lees(db, settings)
        nu = utcnow()
        inp = GateInputs(
            dict.fromkeys(("D04", "D05", "D16"), ("Getest", None)),
            {"status": "ok", "data": []},
            {"finished_at": nu},
            3600,
            extern_backup={"status": "ok"},
            app_bronnen=bronnen,
            now=nu,
        )
        return next(g["toegestaan"] for g in evaluate(inp) if g["id"] == "backup_gate")

    assert periodic_run(bronmetingen.TAAK)[bronmetingen.TAAK]["status"] == "ok"
    assert toegang()
    return toegang


def test_backupdekking_mislukte_meetpoging(admin, app, settings, mgbron, periodic_run, groene_backupbron):
    from backupfixtures import herstelpagina

    from hub.backup import bronmetingen
    from hub.backup.appdekking import EMBY, MG
    from hub.models import HubSetting

    _, antwoorden, _, _, _ = mgbron
    kopie = settings.backups_dir / "emby-export.json"
    inhoud = kopie.read_bytes()
    oud_rapport = antwoorden["backups"]
    kopie.unlink()
    antwoorden["backups"] = outbound.Response(503, b"")

    def schrijffout(sessie, *_args):
        if any(isinstance(r, HubSetting) and r.sleutel == bronmetingen.SLEUTEL for r in sessie.dirty):
            raise OSError("Schrijffout in de testopslag")

    event.listen(Session, "before_flush", schrijffout)
    try:
        assert periodic_run(bronmetingen.TAAK)[bronmetingen.TAAK]["status"] == "failed"
    finally:
        event.remove(Session, "before_flush", schrijffout)
    rijen = admin.get("/api/v1/backups/coverage").json()["app_backups"]
    assert not groene_backupbron() and rijen[EMBY]["status"] == rijen[MG]["status"] == "unknown"
    kopie.write_bytes(inhoud)
    antwoorden["backups"] = oud_rapport
    assert periodic_run(bronmetingen.TAAK)[bronmetingen.TAAK]["status"] == "ok"
    assert not groene_backupbron()
    antwoorden["backups"] = herstelpagina(utcnow())
    assert periodic_run(bronmetingen.TAAK)[bronmetingen.TAAK]["status"] == "ok" and groene_backupbron()


def test_backupdekking_bron_na_onderbreking(admin, app, settings, mgbron, periodic_run, groene_backupbron):
    from backupfixtures import herstelpagina

    from hub.backup import bronmetingen

    pad, antwoorden, verkeer, _, _ = mgbron
    with app.state.sessionmaker.begin() as db:
        origineel = is_inventory_fresh(db, settings)["data"]
        bewaar_inventaris(db, [])
        discover(db, settings)
    assert not groene_backupbron()
    with app.state.sessionmaker.begin() as db:
        bewaar_inventaris(db, origineel)
        discover(db, settings)
    verkeer.clear()
    assert not groene_backupbron() and not verkeer
    assert admin.get("/api/v1/backups/coverage").json()["app_backups"]["mediaguard"]["status"] == "unknown"
    periodic_run(bronmetingen.TAAK)
    assert not groene_backupbron() and not verkeer
    herbevestig_mediaguard(admin, app, pad.removesuffix("/mediaguard"))
    periodic_run(bronmetingen.TAAK)
    assert not groene_backupbron()
    antwoorden["backups"] = herstelpagina(utcnow())
    periodic_run(bronmetingen.TAAK)
    assert groene_backupbron()


@pytest.mark.parametrize(
    "mso",
    [
        {"id": "taak-a", "metadata": {"name": "media-source-optimizer"}},
        {"id": "mso", "name": "taak-a"},
        {"name": "mediaguard-twee", "active_workloads": {"images": ["test/mso:1"]}},
        {"id": "taak-a"},
    ],
)
def test_backupdekking_mso_identiteit(admin, app, settings, doel, mso):
    from backupfixtures import groene_appmetingen

    from hub.backup import bronmetingen
    from hub.backup.appdekking import MSO
    from hub.onboarding.gates import GateInputs, evaluate

    with app.state.sessionmaker.begin() as db:
        oude = is_inventory_fresh(db, settings)["data"]
        bewaar_inventaris(db, [*oude, *normalize.apps([{**mso, "state": "STOPPED"}])])
    with app.state.sessionmaker() as db:
        werkelijk = bronmetingen.lees(db, settings)
    nu = utcnow()
    bronnen = groene_appmetingen(nu)
    bronnen.afwezig = werkelijk.afwezig
    assert bronnen.item(MSO, nu)["vereist"]
    poort = GateInputs(
        dict.fromkeys(("D04", "D05", "D16"), ("Getest", None)),
        {"status": "ok", "data": []},
        {"finished_at": nu},
        3600,
        extern_backup={"status": "ok"},
        app_bronnen=bronnen,
        now=nu,
    )
    assert not next(g["toegestaan"] for g in evaluate(poort) if g["id"] == "backup_gate")


def test_backupdekking_inventaris_en_oude_meetrij(admin, app, settings, mgbron, periodic_run, groene_backupbron):
    from backupfixtures import herstelpagina

    from hub.backup import bronmetingen
    from hub.models import HubSetting, PeriodicTask

    pin = settings.emby_inventaris_sha256
    settings.emby_inventaris_sha256 = None
    assert not groene_backupbron()
    settings.emby_inventaris_sha256 = pin
    assert groene_backupbron()
    export_pin = settings.emby_export_sha256
    for referentie in (None, "0" * 64):
        settings.emby_export_sha256 = referentie
        assert not groene_backupbron()
    settings.emby_export_sha256 = export_pin
    assert groene_backupbron()

    with app.state.sessionmaker.begin() as db:
        bron = db.get(HubSetting, bronmetingen.SLEUTEL)
        geldige_ronde = bron.waarde["meetronde"]
        bron.waarde = {k: v for k, v in bron.waarde.items() if k != "meetronde"}
    assert not groene_backupbron()
    with app.state.sessionmaker.begin() as db:
        poging = db.get(PeriodicTask, bronmetingen.TAAK)
        poging.details, poging.laatste_status = {"meetronde": "nieuwere-poging"}, None
    with app.state.sessionmaker.begin() as db:
        # Een ingehaalde worker kan de nog lopende poging ook met de oude geldige meetrij niet voltooien.
        assert bronmetingen.verzamel(db, settings, app.state.vault(), geldige_ronde) == {"aantal": 0}
    assert not groene_backupbron()
    mgbron[1]["backups"] = herstelpagina(utcnow())
    assert periodic_run(bronmetingen.TAAK)[bronmetingen.TAAK]["status"] == "ok"
    assert groene_backupbron()


@pytest.mark.parametrize("andere_bron", [False, True], ids=["sporen_overgeslagen", "andere_bron"])
def test_backupdekking_vervangend_archief(admin, app, settings, periodic_run, groene_backupbron, andere_bron):
    from backupfixtures import archiefopname, exportbewijs, schrijf_archiefpaar

    from hub.backup import bronmetingen
    from hub.backup.appdekking import EMBY
    from hub.models import HubSetting

    opname = archiefopname(utcnow())
    gelezen = {}
    if andere_bron:
        opname["bron"]["server_id"] = "tweede-proefbron"
        opname["gebruikers"][0].update(id="andere-kijker", naam="tweede-testpersoon")
        gelezen = {"andere-kijker": ["film"]}
    else:
        opname["gebruikers"][0]["spoorkeuzes"] = {}
    digest = schrijf_archiefpaar(settings.data_dir, opname)
    exportbewijs(settings.data_dir, opname, digest, gelezen_sporen=gelezen)
    settings.emby_export_sha256 = digest
    assert periodic_run(bronmetingen.TAAK)[bronmetingen.TAAK]["status"] == "ok"
    dekking = admin.get("/api/v1/backups/coverage").json()
    poort = admin.get("/api/v1/gates/backup_gate").json()
    assert dekking["app_backups"][EMBY]["status"] == "unknown"
    assert EMBY in {reden["id"] for reden in poort["redenen"]} and not groene_backupbron()
    with app.state.sessionmaker() as db:
        meting = db.get(HubSetting, bronmetingen.SLEUTEL).waarde
    uitvoer = json.dumps([dekking, poort, meting])
    assert all(
        waarde not in uitvoer for waarde in ("tweede-proefbron", "andere-kijker", "tweede-testpersoon", "testpersoon")
    )


@pytest.mark.parametrize(
    ("historie", "leeftijd"),
    [
        (None, None),
        ("healthy", 10),
        ("down", 10),
        ("degraded", 10),
        ("unknown", 10),
        ("healthy", 901),
        ("down", 901),
        ("healthy", None),
        ("down", None),
        ("healthy", -600),
    ],
)
def test_mediaguard_contacthistorie(admin, app, doel, monkeypatch, historie, leeftijd):
    transport = Mock(side_effect=AssertionError("Ongeplande bronaanroep"))
    monkeypatch.setattr(outbound, "request", transport)
    gemaakt = admin.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert gemaakt.status_code == 201
    pad = f"{ROUTE}/{gemaakt.json()['id']}"
    tijd = utcnow() - timedelta(seconds=leeftijd) if leeftijd is not None else None
    with app.state.sessionmaker.begin() as db:
        rij = db.scalars(select(AdapterLink)).one()
        rij.laatste_status, rij.observed_at = historie, tijd
    headers = idem()
    for ronde in range(3):
        if ronde:
            reactie = admin.post(f"{pad}/test", headers=headers)
            assert reactie.status_code == 200
            assert (reactie.headers.get("Idempotent-Replay") == "true") == (ronde == 2)
        detail = admin.get(pad).json()
        assert admin.get(ROUTE).json()["items"] == [detail]
        assert detail["gezondheid"]["status"] == detail["verbinding"]["status"] == "unknown"
        geldig = leeftijd is not None and leeftijd >= 0
        assert detail["verbinding"]["laatste_status"] == (historie if geldig else None)
        assert detail["verbinding"]["observed_at"] == (iso(tijd) if geldig else None)
    transport.assert_not_called()


@pytest.mark.parametrize("bron", ["database", "kluis"])
def test_adapteropslag_onbeschikbaar(admin, app, doel, monkeypatch, bron):
    from sqlalchemy.exc import OperationalError

    if bron == "database":
        # FastAPI leest de signatuur van een dependency.
        def uitval():
            raise OperationalError(None, None, OSError())

        monkeypatch.setitem(app.dependency_overrides, get_db, uitval)
    else:
        monkeypatch.setattr(app.state, "vault", Mock(side_effect=FileNotFoundError()))
    with TestClient(
        app,
        base_url="https://testserver",
        raise_server_exceptions=False,
        cookies=admin.cookies,
        headers=dict(admin.headers),
    ) as client:
        antwoord = client.post(ROUTE, json=doel, headers=invoer(secrets.token_urlsafe()))
    assert antwoord.status_code == 503
    assert antwoord.json()["code"] == "dependency_unavailable"
    assert int(antwoord.headers["Retry-After"]) > 0
    with app.state.sessionmaker() as db:
        assert db.scalar(select(AdapterLink.id)) is None
        assert db.scalar(select(VaultSecret.ref).where(VaultSecret.ref.startswith("vault://adapters/"))) is None


def test_adapter_openapi_en_werkelijke_weigering(admin, app, doel):
    import jsonschema

    spec = app.openapi()
    for pad, methode in [
        (ROUTE, "post"),
        (ROUTE + "/{link_id}", "patch"),
        (ROUTE + "/{link_id}", "delete"),
        (ROUTE + "/{link_id}/test", "post"),
    ]:
        op = spec["paths"][pad][methode]
        (sleutel,) = [p for p in op["parameters"] if p["name"] == "Idempotency-Key"]
        assert sleutel["required"]
        verwijzing = op["responses"]["422"]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
        schema = spec["components"]["schemas"][verwijzing]
        assert set(schema["required"]) == {"code", "message", "details", "trace_id"}
    assert admin.post(ROUTE, json=doel).status_code == 400
    antwoord = admin.post(ROUTE, headers=idem(), json={})
    assert antwoord.status_code == 422
    jsonschema.validate(antwoord.json(), schema)


@pytest.mark.parametrize(
    ("codes", "retry", "wacht"),
    [
        ([503, 200], "1", 1),
        ([429, 429, 429], "1", 2),
        ([503], "9999", 0),
    ],
)
def test_tijdelijke_openbare_probe_hercontroleert_binding(monkeypatch, codes, retry, wacht):
    import time

    from hub.adapters import mso

    antwoord = b'{"status":"ok","version":"1.6.0"}'
    verzoek = Mock(side_effect=[outbound.Response(c, antwoord, {"retry-after": retry}) for c in codes])
    controle = Mock()
    slaap = Mock()
    monkeypatch.setattr(basis, "read_request", verzoek)
    monkeypatch.setattr(time, "sleep", slaap)
    resultaat = mso._read(AdapterLink(), mso.HEALTH_PATH, mso.Liveness, outbound.OutboundPolicy(), controle)
    assert isinstance(resultaat, mso.Liveness) == (codes[-1] == 200)
    assert controle.call_count == verzoek.call_count == len(codes)
    assert slaap.call_count == wacht
    assert all(1 <= aanroep.args[0] <= 5 for aanroep in slaap.call_args_list)
