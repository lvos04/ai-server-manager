"""Van beheer via de lokale TLS-plugin tot de blijvende event-inbox."""

import re
import secrets
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import jwt
import pytest
from conftest import idem, login_as, make_user
from fakes.fake_http import Reply
from fakes.fake_jelly_leon import HOST, Plugin, pluginserver
from sqlalchemy import Text, cast, func, select, text

from hub import outbound
from hub.adapters import jelly_leon
from hub.adapters import jelly_projectie as projectie
from hub.catalog.discovery import discover
from hub.inventory.collector import CollectResult, KindResult
from hub.inventory.store import save_run
from hub.models import (
    AdapterLink,
    AuditEvent,
    Decision,
    IdempotencyRecord,
    InboxEvent,
    Incident,
    LogEntry,
    OutboxEvent,
    ServiceToken,
    VaultSecret,
)
from hub.monitoring import periodic
from hub.registry import expected_repository
from hub.timeutil import iso, utcnow
from hub.truenas import normalize
from hub.truenas.connection import current_target

ROUTE = "/api/v1/adapterkoppelingen"
PLUGIN = ROUTE + "/jelly-leon/registraties"


@dataclass
class Sim:
    plugin: Plugin
    app: Any
    doel: dict[str, Any]
    token: str = field(default_factory=secrets.token_urlsafe, repr=False)
    user_id: UUID = field(default_factory=uuid4)
    beheer: bool = False
    actief: bool | None = True
    soorten: set[str] = field(default_factory=lambda: {"quality_summary", "backups"})
    link: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    na: str | None = None
    data: dict[str, Any] = field(default_factory=lambda: {"id": "totaal", "scans": 4, "onbekend_extra": 99})
    resultaat: Reply | None = None
    bewijs_extra: dict[str, Any] = field(default_factory=dict)
    jtis: set[str] = field(default_factory=set)
    rijen: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # per itemtype, met paginering
    meettijd: dict[str, str | None] = field(default_factory=dict)  # per itemtype; standaard nu

    def antwoord(self, path: str, auth: str) -> Reply:
        if path in ("/Users/Me", "/Items/Counts"):
            if auth != f'MediaBrowser Token="{self.token}"':
                return Reply(401)
            if path == "/Users/Me":
                beleid = {"IsAdministrator": self.beheer}
                if self.actief is not None:
                    beleid["IsDisabled"] = not self.actief
                return Reply(200, {"Id": str(self.user_id), "Policy": beleid, "Name": "Proeflezer"})
            return Reply(200, {"MovieCount": 3, "SeriesCount": 2, "onbekend_extra": 99})
        try:
            claims = jwt.decode(
                auth.removeprefix("Bearer "),
                self.app.state.keyring().jwt_signing.public_key(),
                algorithms=["EdDSA"],
                audience="jelly-leon",
                issuer="hub",
                options={"strict_aud": True},
            )
        except jwt.PyJWTError:
            return Reply(401)
        if (
            claims["service_id"] != self.link
            or claims["roles"] != ["service"]
            or claims["token_use"] != "hub_service"
            or claims["sub"] != "hub"
            or claims["jti"] in self.jtis
        ):
            return Reply(401)
        self.jtis.add(claims["jti"])
        if self.resultaat:
            return self.resultaat
        route = urlsplit(path)
        query = parse_qs(route.query)
        if route.path == "/connector/v1/discover":
            return Reply(
                200,
                {
                    "app_id": "jelly-leon",
                    "schema_version": "1.0",
                    "source_version": "1.2.3-jl.4",
                    "capabilities": ["read"],
                    "permissions": ["health:read", "events:read", *(f"items:{s}:read" for s in self.soorten)],
                    "limits": {"max_age_s": dict.fromkeys(["health", *self.soorten], 90)},
                    "timestamp_utc": iso(utcnow()),
                },
            )
        if route.path == "/connector/v1/items" and query["type"][0] in self.rijen:
            begin, limit = int(query.get("cursor", ["0"])[0]), int(query["limit"][0])
            alle = self.rijen[query["type"][0]]
            na = str(begin + limit) if begin + limit < len(alle) else None
            pagina = {"items": alle[begin : begin + limit], "next_cursor": na}
            tijd = self.meettijd.get(query["type"][0], iso(utcnow()))
            return Reply(200, {"type": query["type"][0], "observed_at": tijd, **pagina})
        if route.path == "/connector/v1/items":
            return Reply(
                200, {"type": query["type"][0], "items": [self.data], "observed_at": iso(utcnow()), "next_cursor": None}
            )
        if route.path == "/connector/v1/events":
            return Reply(200, {"items": self.events, "next_cursor": self.na})
        if route.path == "/connector/v1/health":
            return Reply(
                200,
                {
                    "status": "healthy",
                    "observed_at": iso(utcnow()),
                    "checks": [{"name": "database", "status": "healthy", "observed_at": iso(utcnow())}],
                },
            )
        if route.path.startswith("/connector/v1/evidence/"):
            bewijs_id = route.path.rsplit("/", 1)[1]
            return Reply(
                200,
                {
                    "id": bewijs_id,
                    "finding_id": bewijs_id,
                    "observed_at": iso(utcnow()),
                    "windows": [{"start_s": 10, "end_s": 12.5}],
                    "measurements": {"offset_s": 1.5, "regels": ["tekst"]},
                    "detector": {"name": "quality.1", "version": "1", "thresholds": {"stil_db": -50}},
                    "verification": {"reproduced": True, "runs": 2},
                    **self.bewijs_extra,
                },
            )
        return Reply(404)

    def koppel(self, admin: Any) -> str:
        response = admin.post(ROUTE, json=self.doel, headers={**idem(), "X-Adapter-Credential": self.token})
        assert response.status_code == 201, response.text
        self.link = response.json()["id"]
        return f"{ROUTE}/{self.link}"


@pytest.fixture
def sim(admin: Any, app: Any, settings: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sim]:
    with pluginserver(tmp_path) as plugin:
        # Alleen de fictieve naam van de simulator wordt naar zijn lokale testsocket gebonden.
        def resolve(host: str, port: int, allow_loopback: bool) -> frozenset[str]:
            assert host == HOST and port == urlsplit(plugin.url).port and not allow_loopback
            return frozenset({plugin.peer})

        monkeypatch.setattr(outbound, "resolve_peer_addresses", resolve)
        settings.outbound_extra_ca_file = plugin.ca
        with app.state.sessionmaker.begin() as db:
            d03 = db.get(Decision, "D03")
            d03.status, d03.waarde = "Ingevuld", {"nas_adres": HOST}
            nas = current_target(db)
            assert nas is not None
            port = urlsplit(plugin.url).port
            apps = normalize.apps(
                [
                    {
                        "name": jelly_leon.APP_ID,
                        "state": "RUNNING",
                        "portals": {"Web": plugin.url},
                        "active_workloads": {
                            "images": [expected_repository(jelly_leon.APP_ID) + ":test"],
                            "used_ports": [
                                {"protocol": "tcp", "host_ports": [{"host_ip": plugin.peer, "host_port": port}]}
                            ],
                        },
                    }
                ]
            )
            save_run(
                db,
                CollectResult(
                    "ok", None, nas.url, kinds=[KindResult("apps", "ok", None, "", "app.query", apps, utcnow())]
                ),
                trigger="test",
            )
            assert discover(db, settings).nieuw == 1
            catalog_id = db.scalar(text("SELECT id FROM catalog_app"))
        proef = Sim(
            plugin,
            app,
            {
                "app_id": jelly_leon.APP_ID,
                "catalog_app_id": str(catalog_id),
                "basis_url": plugin.url,
                "doel_bevestigd": True,
            },
        )
        plugin.antwoord = proef.antwoord
        yield proef


def test_beide_leeswegen_rol_privacy_en_kluis(admin: Any, app: Any, sim: Sim, caplog: pytest.LogCaptureFixture) -> None:
    assert admin.get(PLUGIN).json()["items"] == []
    for soort in ("enrollment-tokens", "pairing-codes"):
        assert admin.post(f"/api/v1/services/{soort}", json={"app_id": "jelly-leon"}).status_code == 422
    sim.beheer = True
    response = admin.post(ROUTE, json=sim.doel, headers={**idem(), "X-Adapter-Credential": sim.token})
    assert response.status_code == 422 and response.json()["details"]["reason"] == "bron_recht_ongeldig"
    sim.beheer = False
    for actief in (None, False):
        sim.actief = actief
        response = admin.post(ROUTE, json=sim.doel, headers={**idem(), "X-Adapter-Credential": sim.token})
        assert response.status_code == 422 and response.json()["details"]["reason"] == "bron_recht_ongeldig"
    sim.actief = True
    pad = sim.koppel(admin)
    assert admin.get(PLUGIN).json()["items"] == [{"installatie": "jelly-leon", "service_id": sim.link}]
    assert admin.get(pad + "/jelly-leon/bibliotheek").json() == {"MovieCount": 3, "SeriesCount": 2}
    sim.beheer = True
    begin = len(sim.plugin.verzoeken)
    assert admin.get(pad + "/jelly-leon/bibliotheek").status_code == 502
    assert sim.plugin.verzoeken[begin:] == [("GET", "/Users/Me")]
    sim.beheer = False
    lees = pad + "/jelly-leon/items?type=quality_summary"
    assert admin.get(lees).json()["items"] == [{"id": "totaal", "scans": 4}]
    assert admin.post(pad + "/test", headers=idem()).status_code == 200
    assert admin.get(pad).json()["gezondheid"]["status"] == "healthy"
    with app.state.sessionmaker() as db:
        assert db.get(AdapterLink, UUID(sim.link)).max_age_s == 90
    assert admin.get(pad + "/jelly-leon/items?type=device").status_code == 501
    assert not any("type=device" in path for _, path in sim.plugin.verzoeken)
    sim.data["observed_at"] = None
    assert admin.get(lees).json()["meting"]["reason_code"] == "meettijd_onbekend"
    sim.data["observed_at"] = iso(utcnow() + timedelta(minutes=3))
    assert admin.get(lees).json()["meting"]["reason_code"] == "meettijd_onbekend"
    sim.data["observed_at"] = iso(utcnow() - timedelta(minutes=2))
    assert admin.get(lees).json()["meting"]["status"] == "unknown"
    for key in ("title", "path", "DeviceName", "ip_address"):
        sim.data["extra"] = [{"detail": {key: "verboden-proefwaarde"}}]
        response = admin.get(lees)
        assert response.status_code == 502 and response.json()["details"]["reason"] == "bron_privacyveld"
        assert "verboden-proefwaarde" not in response.text
    del sim.data["extra"]
    bewijs = uuid4()
    antwoord = admin.get(pad + f"/jelly-leon/evidence/{bewijs}").json()
    assert antwoord["measurements"] == {"offset_s": 1.5} and antwoord["id"] == str(bewijs)
    voor = len(sim.plugin.verzoeken)
    assert admin.get(pad + "/jelly-leon/items?type=propose").status_code == 501
    assert admin.get(pad + "/jelly-leon/items?type=backups&cursor=ongeldig").status_code >= 400
    assert len(sim.plugin.verzoeken) == voor
    antwoorden = [admin.get(url).text for url in [pad, ROUTE, PLUGIN, lees]]
    with app.state.sessionmaker() as db:
        secret = db.scalars(select(VaultSecret).where(VaultSecret.ref.contains("jelly-leon"))).one()
        assert sim.token.encode() not in bytes(secret.ciphertext)
        assert db.scalar(select(ServiceToken.id)) is None
        for model in (AuditEvent, InboxEvent, OutboxEvent, IdempotencyRecord, AdapterLink, LogEntry):
            table = model.__table__
            rows = db.scalars(select(cast(func.row_to_json(table.table_valued()), Text))).all()
            if model is AuditEvent:
                assert rows
            antwoorden.extend(rows)
    assert sim.token not in "".join(antwoorden) + caplog.text
    assert "verboden-proefwaarde" not in "".join(antwoorden) + caplog.text
    assert admin.delete(pad, headers=idem()).status_code == 200
    with app.state.sessionmaker() as db:
        assert db.scalar(select(VaultSecret).where(VaultSecret.ref.contains("jelly-leon"))) is None
    assert admin.get(PLUGIN).json()["items"] == []
    assert {method for method, _ in sim.plugin.verzoeken} == {"GET"}


def test_watch_together_item_van_de_plugin_wordt_gelezen_en_weigert_een_naam(admin: Any, sim: Sim) -> None:
    sim.soorten = {"watch_together_stats"}
    sim.data = {
        "id": "watch_together_stats", "type": "watch_together_stats", "observed_at": iso(utcnow()), "active_groups": 1,
        "participants": 4, "followers": 1, "vpn_participants": 1, "external_participants": 1,
        "transcoding_participants": 1, "p95_drift_ms_24h": None, "laggard_events_24h": 0,
        "decorator_active": True, "decorator_status": "healthy",
    }  # fmt: skip
    lees = sim.koppel(admin) + "/jelly-leon/items?type=watch_together_stats"
    antwoord = admin.get(lees).json()
    assert antwoord["items"][0]["participants"] == 4 and antwoord["items"][0]["p95_drift_ms_24h"] is None
    assert antwoord["meting"]["status"] == "healthy"
    sim.data["group_name"] = "verboden-proefwaarde"
    response = admin.get(lees)
    assert response.status_code == 502 and response.json()["details"]["reason"] == "bron_privacyveld"
    assert "verboden-proefwaarde" not in response.text


def test_segment_coverage_wordt_gelezen_en_weigert_een_titel(admin: Any, sim: Sim) -> None:
    sim.soorten = {"segment_coverage"}
    sim.data = {
        "id": "o_" + "a" * 32, "observed_at": iso(utcnow()), "library_id": "o_" + "a" * 32,
        "episodes": 80, "with_intro": 60,
        "with_outro": 40, "with_recap": 5, "review_open": 7, "backlog": 12, "backlog_estimate_days": 2.5,
        "backlog_estimate_kind": "schatting", "publication": "shadow", "last_run_utc": iso(utcnow()),
    }  # fmt: skip
    lees = sim.koppel(admin) + "/jelly-leon/items?type=segment_coverage"
    antwoord = admin.get(lees).json()
    rij = antwoord["items"][0]
    gelezen = (rij["episodes"], rij["review_open"], rij["backlog"], rij["backlog_estimate_kind"])
    assert gelezen == (80, 7, 12, "schatting")
    assert rij["backlog_estimate_days"] == 2.5
    assert antwoord["meting"]["status"] == "healthy"
    sim.data["backlog_estimate_kind"] = "gemeten"
    assert admin.get(lees).json()["details"]["reason"] == "bron_antwoord_ongeldig"
    sim.data["backlog_estimate_kind"] = "schatting"
    sim.data["episode_title"] = "verboden-proefwaarde"
    response = admin.get(lees)
    assert response.status_code == 502 and response.json()["details"]["reason"] == "bron_privacyveld"
    assert "verboden-proefwaarde" not in response.text


def test_apparaten_afspelen_en_gpubanen_vaste_woorden_en_nooit_group_by(admin: Any, app: Any, sim: Sim) -> None:
    """S-G4-37 (B03-069): echte pluginvorm; geen group_by in elk verzoek; 403 blijft 403; kind ziet niets."""
    sim.soorten = {"device", "playback_stats", "gpu_lane"}
    nu = iso(utcnow())
    sim.data = {
        "id": "o_" + "c" * 32,
        "observed_at": nu,
        "device_class": "tv",
        "role": "stock_native",
        "devices": 3,
        "inactive": 1,
    }
    pad = sim.koppel(admin)
    antwoord = admin.get(pad + "/jelly-leon/items?type=device").json()
    assert antwoord["items"][0] == {**sim.data}
    sim.data = {
        "id": "o_" + "d" * 32, "observed_at": nu, "device_class": "browser", "role": "jelly_leon_web", "window": "24h",
        "sessies": 5, "actief": 1, "direct_play": 3, "direct_stream": 0, "transcodes": 2, "hardware_transcodes": 1,
    }  # fmt: skip
    assert admin.get(pad + "/jelly-leon/items?type=playback_stats").json()["items"][0]["direct_play"] == 3
    sim.data = {
        "id": "a310_class", "observed_at": nu, "topologie": "two_gpu", "live": 1, "mediaguard": None,
        "capaciteit": None,
        "stand": "unknown",
    }  # fmt: skip
    rij = admin.get(pad + "/jelly-leon/items?type=gpu_lane").json()["items"][0]
    assert rij["capaciteit"] is None and rij["mediaguard"] is None and rij["stand"] == "unknown"
    # Vrije tekst in een vast-woordveld wordt geweigerd; een apparaatnaam komt er niet door.
    for veld, waarde in (("topologie", "Woonkamer-TV"), ("stand", "gemeten")):
        sim.data[veld] = waarde
        assert admin.get(pad + "/jelly-leon/items?type=gpu_lane").status_code == 502
    sim.data.update(topologie="two_gpu", stand="ok", device_name="verboden-proefwaarde")
    assert admin.get(pad + "/jelly-leon/items?type=gpu_lane").json()["details"]["reason"] == "bron_privacyveld"
    # De adapter vraagt nooit een uitsplitsing per apparaat; ook niet als de beller er zelf om vraagt.
    admin.get(pad + "/jelly-leon/items?type=device&group_by=device")
    assert not any("group_by" in p for _, p in sim.plugin.verzoeken)
    # Een 403 van de plugin blijft 403 (de UI toont "fout", niet leeg).
    sim.resultaat = Reply(403, {"code": "forbidden", "details": {"reason": "group_by_device"}})
    assert admin.get(pad + "/jelly-leon/items?type=device").status_code == 403
    make_user(admin, "apparaatkind", "kind")
    with login_as(app, "apparaatkind") as kind:
        for soort in ("device", "playback_stats", "gpu_lane"):
            assert kind.get(pad + f"/jelly-leon/items?type={soort}").status_code == 403


def test_aanbevelingen_status_en_evaluatie_echte_vorm_zonder_titels_en_bibliotheeknamen(
    admin: Any, app: Any, sim: Sim
) -> None:
    """S-G4-34 (B03-039): pluginvorm; geen evaluatie = null; vreemde velden weg; 401, 501 en kind blijven eerlijk."""
    sim.soorten = {"recommender_status", "recommender_evaluation", "backups"}
    nu = iso(utcnow())
    evaluatie = {
        "run_id": "eval-20261206120000-0a1b2c3d", "dataset": "local_holdout", "finished_at": nu, "ndcg10": 0.41,
        "recall10": 0.3, "baseline_best": {"name": "pop", "ndcg10": 0.35}, "users": "lt_3", "claim": "niet_aangetoond",
    }  # fmt: skip
    sim.data = {
        "id": "recommendations", "observed_at": nu, "status": "healthy", "reason_code": None,
        "model": {"version": "klassiek-1", "trained_at": nu, "items": 120, "users_warm": "lt_3", "users_cold": 4,
                  "last_rebuild_ms": 800, "pss_delta_mib": None},
        "embeddings": {"mode": "off", "status": "off", "model_name": None, "model_digest": None, "dim": None,
                       "coverage": None},
        "provider_order": [{"library_id": "o_" + "a" * 32, "library_kind": "movies", "type": "movie", "first": True}],
        "libraries_without_order": 0, "last_evaluation": None, "bibliotheken": ["Films van Leon"],
    }  # fmt: skip
    pad = sim.koppel(admin)
    lees = pad + "/jelly-leon/items?type=recommender_status"
    rij = admin.get(lees).json()["items"][0]
    assert rij["last_evaluation"] is None and rij["model"]["items"] == 120 and rij["model"]["users_warm"] == "lt_3"
    assert "Films van Leon" not in str(rij) and "provider_order" not in rij and "bibliotheken" not in rij
    sim.data = {**evaluatie, "id": evaluatie["run_id"], "observed_at": nu}
    run = admin.get(pad + "/jelly-leon/items?type=recommender_evaluation").json()["items"][0]
    assert run["baseline_best_ndcg10"] == 0.35 and run["users"] == "lt_3" and "baseline_best" not in run
    # Een bibliotheeknaam of titel als sleutel maakt het hele antwoord ongeldig: niets daarvan bereikt de UI.
    sim.data = {"id": "recommendations", "observed_at": nu, "library_name": "Films van Leon"}
    fout = admin.get(lees)
    assert fout.status_code == 502 and fout.json()["details"]["reason"] == "bron_privacyveld"
    assert "Films van Leon" not in fout.text
    sim.resultaat = Reply(401, {"code": "unauthorized", "details": {"reason": "not_linked"}})
    assert admin.get(lees).json()["code"] == "not_linked"
    sim.resultaat = Reply(501, {"code": "capability_unavailable"})
    assert admin.get(lees).status_code == 501
    sim.resultaat = Reply(403, {"code": "forbidden"})
    assert admin.get(lees).status_code == 403
    make_user(admin, "aanbevelingkind", "kind")
    with login_as(app, "aanbevelingkind") as kind:
        for soort in ("recommender_status", "recommender_evaluation"):
            assert kind.get(pad + f"/jelly-leon/items?type={soort}").status_code == 403


def test_ontbrekende_pin_kind_en_doelbinding(admin: Any, app: Any, sim: Sim) -> None:
    pad = sim.koppel(admin)
    lees = pad + "/jelly-leon/items?type=backups"
    sim.resultaat = Reply(401, {"code": "unauthorized", "details": {"reason": "not_linked"}})
    assert admin.get(lees).json()["code"] == "not_linked"
    assert admin.post(pad + "/test", headers=idem()).status_code == 200
    status = admin.get(pad).json()
    assert status["verbinding"]["status"] == status["gezondheid"]["status"] == "unknown"
    assert status["verbinding"]["reason_code"] == "not_linked"
    sim.resultaat = Reply(401, {"reason": "not_linked"})
    assert admin.get(lees).json()["code"] == "not_linked"
    sim.resultaat = Reply(501, {"code": "capability_unavailable"})
    assert admin.get(lees).status_code == 501
    sim.resultaat = Reply(403, {"code": "forbidden"})
    assert admin.get(lees).status_code == 403
    make_user(admin, "proefkijker", "viewer")
    make_user(admin, "proefkind", "kind")
    before = len(sim.plugin.verzoeken)
    with login_as(app, "proefkijker") as viewer, login_as(app, "proefkind") as kind:
        assert viewer.post(ROUTE, json=sim.doel, headers=idem()).status_code == 403
        assert viewer.delete(pad, headers=idem()).status_code == 403
        assert viewer.get(PLUGIN).status_code == 403
        assert kind.get(lees).status_code == 403
        assert kind.get(pad + "/jelly-leon/items?type=quality_summary").status_code == 403
        assert kind.get(pad + "/jelly-leon/items?type=quality_finding").status_code == 403
        assert kind.get(pad + "/jelly-leon/evidence/o_" + "b" * 32).status_code == 403
    geweigerd = {**sim.doel, "basis_url": "https://localhost"}
    assert admin.post(ROUTE, json=geweigerd, headers={**idem(), "X-Adapter-Credential": sim.token}).status_code == 422
    with app.state.sessionmaker.begin() as db:
        db.get(AdapterLink, UUID(sim.link)).bevestigde_installatie = None
    assert admin.get(lees).json()["details"]["reason"] == "doelbinding"
    assert admin.get(PLUGIN).json()["items"][0]["service_id"] is None
    assert len(sim.plugin.verzoeken) == before


def _event(soort: str = "media.quality_scan.completed", entity: dict[str, str] | None = None) -> dict[str, Any]:
    eid = str(uuid4())
    return {
        "schema_version": "1.0",
        "event_id": eid,
        "source_app": "jelly-leon",
        "source_event_id": "jl-" + eid,
        "event_type": soort,
        "entity": entity or {"type": "quality_scan", "id": "scan-7"},
        "timestamp_utc": iso(utcnow()),
        "trace_id": str(uuid4()),
        "actor": {"type": "system", "id": "jelly-leon"},
        "classification": "internal",
        "payload": {"bestanden": 7, "onbekend": 8},
    }


def test_worker_cursor_en_inbox_zijn_een_transactie(admin: Any, app: Any, settings: Any, sim: Sim) -> None:
    sim.koppel(admin)

    def poll() -> dict[str, int]:
        task = next(task for task in periodic.TASKS if task.naam == "jelly_leon_events")
        with app.state.sessionmaker.begin() as db:
            return task.run(db, periodic.Context(settings, app.state.vault(), app.state.keyring(), utcnow()))

    eerste = _event()
    sim.events, sim.na = [eerste], "1"
    assert poll() == {"nieuw": 1, "mislukt": 0}
    sim.events, sim.na = [eerste, _event()], "3"
    assert poll() == {"nieuw": 1, "mislukt": 0}
    assert any(
        urlsplit(path).path == "/connector/v1/events"
        and parse_qs(urlsplit(path).query) == {"cursor": ["1"], "limit": ["100"]}
        for _, path in sim.plugin.verzoeken
    )
    tweede = _event()
    sim.events, sim.na = [tweede, {**_event(), "source_app": "andere"}], "5"
    assert poll() == {"nieuw": 0, "mislukt": 1}
    with app.state.sessionmaker() as db:
        events = db.scalars(select(InboxEvent)).all()
        assert len(events) == 2 and all(e.payload == {"bestanden": 7} for e in events)
        assert db.get(AdapterLink, UUID(sim.link)).jelly_event_cursor == "3"
    sim.events = [tweede, {**_event(), "payload": {"title": "verboden-proefwaarde"}}]
    assert poll()["mislukt"] == 1
    sim.events = [tweede]
    assert poll() == {"nieuw": 1, "mislukt": 0}
    sim.events = []
    assert poll() == {"nieuw": 0, "mislukt": 0}
    assert len(sim.jtis) == 6


def test_eventtypes_in_incidenten_onbekend_type_en_vreemd_veld(admin: Any, app: Any, settings: Any, sim: Sim) -> None:
    sim.koppel(admin)
    ctx = periodic.Context(settings, app.state.vault(), app.state.keyring(), utcnow())

    def taak(naam: str) -> dict[str, Any]:
        task = next(task for task in periodic.TASKS if task.naam == naam)
        with app.state.sessionmaker.begin() as db:
            return task.run(db, ctx)

    groep = {"type": "watch_group", "id": str(uuid4())}
    bekend = _event("media.watchgroup.degraded", groep)
    onbekend = _event("media.nieuw_ding.failed", {"type": "nieuw_ding", "id": str(uuid4())})
    app_zelf = _event("media.recommender.degraded", {"type": "recommender", "id": "jelly-leon"})
    sim.events, sim.na = [bekend, onbekend, app_zelf], "3"
    assert taak("jelly_leon_events") == {"nieuw": 3, "mislukt": 0}
    taak("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        assert onbekend["event_type"] in {e.event_type for e in db.scalars(select(InboxEvent))}
        titels = db.scalars(select(Incident.titel).where(Incident.bron == "jelly-leon")).all()
    assert sorted(titels) == [
        "Aanbevelingen verminderd",
        "Watch Together-groep haperde",
    ]  # het onbekende type is bewaard maar maakt geen incident
    # Ernst gaat alleen als vast woord door de projectie: kritiek geeft kritiek, een onbekende waarde de standaard.
    kritiek = {**_event("media.subtitle_store.frozen", {"type": "subtitle_store", "id": "jelly-leon"})}
    kritiek["payload"] = {"ernst": "kritiek"}
    vrij = _event("media.quality_repair.failed", {"type": "quality_repair", "id": "jelly-leon"})
    vrij["payload"] = {"ernst": "vrije tekst"}
    sim.events, sim.na = [kritiek, vrij], "5"
    assert taak("jelly_leon_events") == {"nieuw": 2, "mislukt": 0}
    taak("incidenten_bijwerken")
    with app.state.sessionmaker() as db:
        ernsten = dict(db.execute(select(Incident.titel, Incident.ernst).where(Incident.bron == "jelly-leon")).all())
    assert ernsten["Ondertitelopslag bevroren"] == "kritiek"
    assert ernsten["Kwaliteitsherstel mislukt"] == "waarschuwing"
    # (d) een veld buiten het schema weigert de hele pagina; de cursor blijft staan.
    sim.events, sim.na = [{**_event(), "titel": "verboden-proefwaarde"}], "6"
    assert taak("jelly_leon_events") == {"nieuw": 0, "mislukt": 1}
    with app.state.sessionmaker() as db:
        assert db.get(AdapterLink, UUID(sim.link)).jelly_event_cursor == "5"


def test_kwaliteit_samenvatting_bevinding_en_bewijs_zonder_privacyvelden(admin: Any, app: Any, sim: Sim) -> None:
    sim.soorten = {"quality_summary", "quality_finding"}
    sim.data = {
        "id": "totaal", "observed_at": iso(utcnow()), "files_known": 10, "validation": "niet_gevalideerd_nas",
        "open": {"hoog": 2, "middel": 1, "aanwijzing": 0, "onbekend": 0},
        "coverage": {"level0_pct": 100, "level1_pct": 50, "level1_5_pct": 0, "level2_pct": 0, "level3_pct": 0},
    }  # fmt: skip
    pad = sim.koppel(admin)
    rij = admin.get(pad + "/jelly-leon/items?type=quality_summary").json()["items"][0]
    assert (rij["files_known"], rij["open"]["hoog"], rij["validation"]) == (10, 2, "niet_gevalideerd_nas")
    fid = "o_" + "b" * 32
    sim.data = {
        "id": fid, "finding_id": fid, "observed_at": iso(utcnow()), "type": "storage_read_error", "category": "opslag",
        "severity": "hoog", "status": "open", "coverage_level": "1", "reason_code": None,
        "ranges": [{"start_s": 1, "end_s": 2}], "verification": {"reproduced": False, "runs": 1}, "has_evidence": True,
        "first_seen_at": iso(utcnow()), "last_seen_at": iso(utcnow()),
    }  # fmt: skip
    lees = pad + "/jelly-leon/items?type=quality_finding"
    bevinding = admin.get(lees).json()["items"][0]
    assert (bevinding["severity"], bevinding["type"], bevinding["has_evidence"]) == ("hoog", "storage_read_error", True)
    sim.data["type"] = "the.matrix.1999.1080p.mkv"
    assert admin.get(lees).json()["items"][0]["type"] is None
    sim.data["type"] = "storage_read_error"
    sim.data["title"] = "verboden-proefwaarde"
    assert admin.get(lees).json()["details"]["reason"] == "bron_privacyveld"
    # (c) ook als de nepserver privacyvelden in het bewijs meestuurt: de Hub weigert ze.
    for extra in (
        {"log_excerpt": [{"line": "verboden-proefwaarde"}]},
        {"file_name": "verboden-proefwaarde"},
        {"thumbnail": "x"},
    ):
        sim.bewijs_extra = extra
        antwoord = admin.get(pad + f"/jelly-leon/evidence/{fid}")
        assert antwoord.status_code == 502 and antwoord.json()["details"]["reason"] == "bron_privacyveld"
        assert "verboden-proefwaarde" not in antwoord.text
    sim.bewijs_extra = {}
    bewijs = admin.get(pad + f"/jelly-leon/evidence/{fid}").json()
    assert bewijs["windows"] == [{"start_s": 10, "end_s": 12.5}] and bewijs["detector"]["name"] == "quality.1"
    assert set(bewijs) == {"id", "finding_id", "observed_at", "windows", "measurements", "detector", "verification"}
    assert admin.get(pad + "/jelly-leon/evidence/ongeldig").status_code == 422


# S-G4-35: schemacontrole over alle leesroutes; de lijst is bewust los van het filter van de adapter.
VERBODEN_SLEUTELS = {
    "title", "titel", "name", "naam", "path", "pad", "filename", "bestandsnaam", "filepath", "username", "gebruiker",
    "device_name", "apparaatnaam", "address", "adres", "ip", "hostname", "url", "uri", "image", "thumbnail", "poster",
}  # fmt: skip


def privacyschema(waarde: Any, pad: str = "") -> None:
    """Faalt (AssertionError) bij een verboden sleutel of een tekst die op pad, adres of beeld lijkt."""
    if isinstance(waarde, dict):
        for sleutel, kind in waarde.items():
            if pad == "/detector" and sleutel == "name":  # vaste detectorcode (allowlist), geen naam van iets of iemand
                continue
            assert sleutel.lower() not in VERBODEN_SLEUTELS, f"verboden veld {pad}/{sleutel}"
            privacyschema(kind, f"{pad}/{sleutel}")
    elif isinstance(waarde, list):
        for kind in waarde:
            privacyschema(kind, pad)
    elif isinstance(waarde, str):
        assert not any(t in waarde for t in ("/", "\\", "://", "data:image")), f"pad, adres of beeld in {pad}"
        assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", waarde), f"IP-adres in {pad}"


def _leesrij(soort: str, nu: str) -> dict[str, Any]:
    """Geldige pluginrij met alle toegelaten velden, plus een onbekend veld dat de projectie moet laten vallen."""
    if soort == "recommender_evaluation":
        return {
            "id": "eval-20261206120000-0a1b2c3d", "run_id": "eval-20261206120000-0a1b2c3d", "dataset": "local_holdout",
            "observed_at": nu, "finished_at": nu, "ndcg10": 0.41, "recall10": 0.3, "users": "lt_3",
            "baseline_best": {"name": "pop", "ndcg10": 0.35}, "claim": "niet_aangetoond", "onbekend_extra": 99,
        }  # fmt: skip
    rij: dict[str, Any] = {"id": "o_" + "e" * 32, "observed_at": nu, "onbekend_extra": 99}
    rij.update(dict.fromkeys(projectie.GETALLEN[soort], 1))
    for (s, veld), waarden in projectie.VASTE_WAARDEN.items():
        if s == soort:
            rij[veld] = sorted(waarden)[0]
    return rij


def test_privacyschema_alle_leesroutes_geen_titel_naam_pad_adres_of_beeld(admin: Any, sim: Sim) -> None:
    nu = iso(utcnow())
    sim.soorten = set(projectie.GETALLEN)
    pad = sim.koppel(admin)
    # Het item bepaalt de pluginrij; alle itemtypen van de leesroute gaan een keer door de adapter.
    for soort in sorted(projectie.GETALLEN):
        sim.data = _leesrij(soort, nu)
        antwoord = admin.get(pad + f"/jelly-leon/items?type={soort}")
        assert antwoord.status_code == 200, (soort, antwoord.text)
        assert antwoord.json()["items"], soort
        assert "onbekend_extra" not in antwoord.text
        privacyschema(antwoord.json())
    fid = "o_" + "b" * 32
    for antwoord in (admin.get(pad + f"/jelly-leon/evidence/{fid}"), admin.get(pad + "/jelly-leon/bibliotheek")):
        assert antwoord.status_code == 200
        privacyschema(antwoord.json())


def test_privacyschema_faalt_op_een_title_en_de_adapter_blokkeert_hem(admin: Any, sim: Sim) -> None:
    """Negatief (c), eenmaal rood: de controle faalt op een nepantwoord met `title`; de adapter laat het nooit door."""
    sim.soorten = {"watch_together_stats", "segment_coverage"}
    nu = iso(utcnow())
    for fout in ({"items": [{"id": "x", "title": "verboden-proefwaarde"}]}, {"items": [{"pad": "/media/film.mkv"}]},
                 {"items": [{"id": "http://192.0.2.1/x"}]}, {"items": [{"id": "10.1.2.3"}]}):  # fmt: skip
        with pytest.raises(AssertionError):
            privacyschema(fout)
    pad = sim.koppel(admin)
    for soort in sim.soorten:
        sim.data = {**_leesrij(soort, nu), "title": "verboden-proefwaarde"}
        antwoord = admin.get(pad + f"/jelly-leon/items?type={soort}")
        assert antwoord.status_code == 502 and antwoord.json()["details"]["reason"] == "bron_privacyveld"
        assert "verboden-proefwaarde" not in antwoord.text
