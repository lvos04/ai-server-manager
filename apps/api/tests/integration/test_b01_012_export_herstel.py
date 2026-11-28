"""B01-012/EX50. Twee echte lokale Hub-API's, eigen PostgreSQL-databases en gegenereerde testsleutels."""

from __future__ import annotations

import base64
import copy
import json
import secrets
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from conftest import ADMIN_URL, STRONG_PASSWORD, dienstheaders, enroll_body, idem, login_as, make_user
from fakes.fake_http import FakeHTTP, Reply, Seen
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from hub import audit, firststart, migrations, worker
from hub.app import create_app
from hub.backup import bundelformaat, bundeljob, draagbaar, overdrachtsleutels
from hub.catalog.discovery import discover
from hub.inventory.collector import CollectResult, KindResult
from hub.inventory.store import save_run
from hub.models import (
    AdapterLink,
    AuditEvent,
    CatalogApp,
    Decision,
    EnrollmentGrant,
    HubSetting,
    IdempotencyRecord,
    Job,
    MonitorSource,
    NotificationChannel,
    OidcConfig,
    OidcIdentity,
    Service,
    ServiceToken,
    User,
    VaultSecret,
    WebSession,
)
from hub.registry import expected_repository, service_base_url
from hub.timeutil import utcnow
from hub.truenas.connection import current_target
from hub.vault import make_ref

pytestmark = pytest.mark.integration
PAD = "/api/v1/backups/draagbaar"
DOEL = {"nas_adres": "nieuwe-testhost.invalid", "https_poort": 443}
WACHTZIN = STRONG_PASSWORD


@pytest.fixture
def tweede(settings: Any, tmp_path: Path) -> Iterator[Any]:
    naam = "asm_test_verhuizing_" + uuid.uuid4().hex
    with psycopg.connect(ADMIN_URL, autocommit=True) as pg:
        pg.execute(f'CREATE DATABASE "{naam}"')
    url = ADMIN_URL.rsplit("/", 1)[0] + "/" + naam
    doel = settings.model_copy(
        update={
            "data_dir": tmp_path / "tweede",
            "database_url": url.replace("postgresql://", "postgresql+psycopg://", 1),
        }
    )
    try:
        migrations.upgrade(doel.database_url)
        setup = firststart.ensure_secrets(doel.secrets_dir).setup_code
        assert setup
        app = create_app(doel)
        with TestClient(app, base_url="https://testserver") as client:
            yield app, client, {"X-Hub-Setupcode": setup}
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as pg:
            pg.execute(f'DROP DATABASE "{naam}" WITH (FORCE)')


def post(client: Any, route: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    return client.post(PAD + route, headers={**idem(), **(headers or {})}, json=body)


def export(client: Any) -> tuple[uuid.UUID, bytes]:
    r = post(client, "/export", {"wachtzin": WACHTZIN})
    assert r.status_code == 202
    job = uuid.UUID(r.json()["job_id"])
    download = client.get(f"{PAD}/export/{job}")
    assert download.status_code == 200, download.status_code
    assert download.headers["content-type"] == "application/octet-stream"
    return job, download.content


def invoer(data: bytes) -> dict[str, Any]:
    return {"wachtzin": WACHTZIN, "bundel": base64.b64encode(data).decode()}


def aantallen(app: Any) -> tuple[int, ...]:
    with app.state.sessionmaker() as db:
        return tuple(
            db.scalar(select(func.count()).select_from(t))
            for t in (User, CatalogApp, Service, AdapterLink, AuditEvent, IdempotencyRecord, VaultSecret, WebSession)
        )


@pytest.fixture
def mediabron() -> Iterator[FakeHTTP]:
    class Mediabron(FakeHTTP):
        def handle(self, seen: Seen) -> Reply:
            if seen.method == "GET" and seen.path == "/proefgegevens":
                return Reply(
                    200,
                    {
                        "kijkers": [{"gezien": True, "hervat": 0}, {"gezien": False, "hervat": 73}],
                        "mediaguard_taken": [{"taak": "a", "voortgang": 41}, {"taak": "b", "voortgang": 87}],
                    },
                )
            return Reply(404)

    bron = Mediabron().start()
    try:
        yield bron
    finally:
        bron.stop()


def lees_media(bron: FakeHTTP) -> dict[str, Any]:
    with httpx.Client(trust_env=False) as client:
        r = client.get(bron.url + "/proefgegevens")
        r.raise_for_status()
        return r.json()


def test_twee_hosts_herhaalbaar_met_ander_adres(
    admin: Any, app: Any, settings: Any, tweede: Any, mediabron: FakeHTTP
) -> None:
    doelapp, client, setup = tweede
    kijkgegevens = lees_media(mediabron)
    assert len(kijkgegevens["kijkers"]) == len(kijkgegevens["mediaguard_taken"]) == 2
    dienst = "home-control-hub"
    oud = dienstheaders(admin, dienst)
    make_user(admin, "lezer", "viewer")
    src_fp = app.state.keyring().keyset_fingerprint()
    oude_pins = doelapp.state.keyring().keyset_fingerprint()
    assert oude_pins != src_fp
    koppeling = uuid.uuid4()
    adaptergeheim = secrets.token_urlsafe(32)
    with app.state.sessionmaker.begin() as db:
        svc = db.scalars(select(Service).where(Service.app_id == dienst)).one()
        svc.base_url = "https://oude-dienst.invalid"
        svc.truenas_app_name = "huisbeheer"
        svc.truenas_app_name_confirmed_by, svc.truenas_app_name_confirmed_at = "beheerder", utcnow()
        service_id = str(svc.id)
        catalog = CatalogApp(
            runtime_id="huisbeheer",
            naam="Huisbeheer",
            app_id=dienst,
            adaptertype="connector",
            soort="eigen",
            installatiewijze="custom_app",
            service_id=svc.id,
        )
        media = CatalogApp(
            runtime_id="mediabeheer",
            naam="MediaGuard",
            app_id="mediaguard",
            adaptertype="mediaguard",
            soort="bestaand",
            installatiewijze="custom_app",
        )
        db.add_all([catalog, media])
        db.flush()
        ref = make_ref("adapters", f"mediaguard.{koppeling}")
        app.state.vault(db).put(db, ref, adaptergeheim, actor="test")
        db.add(
            AdapterLink(
                id=koppeling,
                app_id="mediaguard",
                catalog_app_id=media.id,
                basis_url=mediabron.url,
                peer_addresses=[],
                laatste4=adaptergeheim[-4:],
                geheim_ref=ref,
                ingevoerd_op=utcnow(),
            )
        )
        db.add(
            HubSetting(
                sleutel="kosten.stroombudget",
                waarde={"grens": "3.00", "valuta": "EUR", "periode": "dag"},
                gewijzigd_door="test",
            )
        )
        d03 = db.get_one(Decision, "D03")
        d03.waarde, d03.status = {"nas_adres": "oude-testhost.invalid"}, "Ingevuld"
    grant = admin.post("/api/v1/services/enrollment-tokens", json={"app_id": dienst}).json()["enrollment_token"]
    job, data = export(admin)
    assert data.startswith(bundelformaat.MAGIC)
    assert all(v.encode() not in data for v in (WACHTZIN, adaptergeheim, grant, "huisbeheer", "beheerder"))
    path = bundeljob.bestand(settings, job)
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    with app.state.sessionmaker() as db:
        historie = list(db.scalars(select(AuditEvent).order_by(AuditEvent.ketting_nr)))
        assert (
            historie[-2].action == "backup.draagbaar_aangevraagd"
            and historie[-1].action == "backup.draagbaar_geexporteerd"
        )
        origineel = [(r.id, r.hash) for r in historie[:-1]]
        assert len(origineel) >= 4
        jobrij = db.get_one(Job, job)
        assert jobrij.status == "done" and WACHTZIN not in json.dumps([jobrij.params, jobrij.result])
    payload = invoer(data)
    voor = aantallen(doelapp)
    assert voor[:5] == (0, 0, 0, 0, 0)
    assert worker.run_once(doelapp.state.sessionmaker, doelapp.state.settings) == []
    proef = post(client, "/proefherstel", payload, setup)
    assert proef.status_code == 200 and proef.json()["herstelbaar"] and proef.json()["doel_leeg"], proef.json()
    assert set(proef.json()["onderdelen"]) == set(draagbaar.WIJZIGING)
    assert all(
        o["aanwezig"] and o["leesbaar"] and o["schema_version"] == 1 and o["wijziging"]
        for o in proef.json()["onderdelen"].values()
    )
    assert aantallen(doelapp) == voor and doelapp.state.keyring().keyset_fingerprint() == oude_pins

    herstelbody = {**payload, "doeladres": DOEL}
    hersteld = post(client, "/herstel", herstelbody, setup)
    assert hersteld.status_code == 200 and hersteld.json() == {"status": "hersteld", "keyset_fingerprint": src_fp}, (
        hersteld.json()
    )
    assert aantallen(doelapp)[:5] == (2, 2, 1, 1, len(historie))
    with doelapp.state.sessionmaker() as db:
        assert audit.verify(db, doelapp.state.settings.data_dir)["status"] == "intact"
        doelrijen = list(db.scalars(select(AuditEvent).order_by(AuditEvent.ketting_nr)))
        assert [(r.id, r.hash) for r in doelrijen[:-1]] == origineel
        assert doelrijen[-1].action == "backup.draagbaar_hersteld"
        assert current_target(db).host == DOEL["nas_adres"]
        assert db.get_one(Decision, "D10").waarde == draagbaar.D10_VAST
        assert db.get_one(HubSetting, "kosten.stroombudget").waarde["grens"] == "3.00"
        svc = db.scalars(select(Service)).one()
        assert (
            str(svc.id) == service_id
            and svc.public_key_jwk is None
            and svc.base_url is None
            and svc.status == draagbaar.HERKOPPELEN
        )
        assert db.scalar(select(CatalogApp.runtime_id).where(CatalogApp.service_id == svc.id)) == "huisbeheer"
        link = db.get_one(AdapterLink, koppeling)
        assert link.laatste_fout == draagbaar.REDEN and not link.basis_url and link.pool_token_hash is None
        assert db.get_one(CatalogApp, link.catalog_app_id).runtime_id == "mediabeheer"
        assert all(
            not db.scalar(select(func.count()).select_from(t))
            for t in (WebSession, EnrollmentGrant, ServiceToken, VaultSecret)
        )
        assert doelapp.state.vault(db).get(db, ref) is None
    # Lees opnieuw via de normale ingang, ook in een nieuw API-proces. Sessies uit de bron werken hier niet.
    assert client.get("/api/v1/auth/jwks").json() == admin.get("/api/v1/auth/jwks").json()
    assert client.get("/api/v1/services/self", headers=oud).status_code == 401
    assert client.post("/api/v1/services/enroll", json=enroll_body(dienst, token=grant)).status_code == 401
    assert (
        client.get("/api/v1/auth/me", headers={"Cookie": f"hub_session={admin.cookies.get('hub_session')}"}).status_code
        == 401
    )
    with TestClient(create_app(doelapp.state.settings), base_url="https://testserver") as opnieuw:
        assert opnieuw.get("/api/v1/auth/jwks").json() == app.state.keyring().jwks()
    with login_as(doelapp, "beheerder") as beheer:
        assert beheer.get(f"/api/v1/services/{service_id}/koppelstatus").json()["status"] == draagbaar.REDEN
        assert (
            beheer.get(f"/api/v1/adapterkoppelingen/{koppeling}").json()["verbinding"]["reason_code"] == draagbaar.REDEN
        )
        assert beheer.post("/api/v1/auth/service-jwt", json={"audience": dienst}).status_code == 409
        aantallen_voor = aantallen(doelapp)
        nogmaals = post(beheer, "/herstel", herstelbody)
        assert nogmaals.status_code == 200 and nogmaals.json()["status"] == "al_hersteld"
        assert aantallen(doelapp) == aantallen_voor
        with doelapp.state.sessionmaker.begin() as db:
            gemeten = {
                "naam": "huisbeheer",
                "runtime_id": "huisbeheer",
                "images": [{"repository": expected_repository(dienst)}],
            }
            meting = KindResult("apps", "ok", None, "", "app.query", [gemeten], utcnow())
            save_run(db, CollectResult("ok", None, current_target(db).url, kinds=[meting]), trigger="test")
            assert discover(db, doelapp.state.settings).status == "ok"
            svc = db.scalars(select(Service)).one()
            assert db.scalar(select(CatalogApp.runtime_id).where(CatalogApp.service_id == svc.id)) == "huisbeheer"
            assert service_base_url(db, doelapp.state.settings, svc) == (None, draagbaar.REDEN)
        nieuw = dienstheaders(beheer, dienst)
        assert beheer.get("/api/v1/services/self", headers=nieuw).status_code == 200
        assert beheer.get("/api/v1/services/self", headers=oud).status_code == 401
        assert beheer.post("/api/v1/auth/service-jwt", json={"audience": dienst}).status_code == 200
    with app.state.sessionmaker() as db:
        assert current_target(db).host == "oude-testhost.invalid"
        assert app.state.vault(db).get(db, ref) == adaptergeheim
        assert audit.verify(db)["status"] == "intact"
    assert admin.get("/api/v1/services/self", headers=oud).status_code == 200
    assert lees_media(mediabron) == kijkgegevens
    assert [(r.method, r.path) for r in mediabron.requests] == [("GET", "/proefgegevens")] * 2


def test_ongeldig_of_niet_leeg_schrijft_niets(admin: Any, app: Any, tweede: Any) -> None:
    doelapp, client, setup = tweede
    _, data = export(admin)
    inhoud = bundelformaat.ontsleutel(data, WACHTZIN)
    voor = aantallen(doelapp), doelapp.state.keyring().keyset_fingerprint()

    def probeer(body: dict[str, Any], code: str) -> None:
        antwoord = post(client, "/herstel", {**body, "doeladres": DOEL}, setup)
        assert antwoord.status_code in (409, 422) and antwoord.json()["code"] == code
        assert (aantallen(doelapp), doelapp.state.keyring().keyset_fingerprint()) == voor
        assert firststart.setup_pending(doelapp.state.settings.secrets_dir)

    probeer({**invoer(data), "wachtzin": secrets.token_urlsafe()}, "bundel_ongeldig")
    probeer(invoer(data[:-1]), "bundel_ongeldig")
    nieuw = {**inhoud, "schema_version": 2}
    probeer(invoer(bundelformaat.versleutel(nieuw, WACHTZIN)), "bundelschema_onbekend")
    stuk = copy.deepcopy(inhoud)
    stuk["onderdelen"]["auditspoor"]["audit_event"][0]["action"] = "gewijzigd"
    probeer(invoer(bundelformaat.versleutel(stuk, WACHTZIN)), "auditketting_verbroken")
    del inhoud["onderdelen"]["diensten"]
    ontbreekt = invoer(bundelformaat.versleutel(inhoud, WACHTZIN))
    proef = post(client, "/proefherstel", ontbreekt, setup).json()
    assert not proef["herstelbaar"] and not proef["onderdelen"]["diensten"]["aanwezig"]
    probeer(ontbreekt, "bundel_ongeldig")
    with doelapp.state.sessionmaker.begin() as db:
        db.add(HubSetting(sleutel="eigen.instelling", waarde={"bewaard": True}, gewijzigd_door="test"))
    probeer(invoer(data), "hub_niet_leeg")
    assert post(admin, "/herstel", {**invoer(data), "doeladres": DOEL}).status_code == 409
    with doelapp.state.sessionmaker() as db:
        assert db.get_one(HubSetting, "eigen.instelling").waarde == {"bewaard": True}


def test_alle_routes_beheerder_en_recente_sessie(admin: Any, app: Any) -> None:
    make_user(admin, "lezer", "viewer")
    job, data = export(admin)
    payload = invoer(data)
    with login_as(app, "lezer") as lezer:
        for c, reden in [(lezer, "forbidden"), (admin, "recente_aanmelding_nodig")]:
            if c is admin:
                with app.state.sessionmaker.begin() as db:
                    db.execute(update(WebSession).values(created_at=utcnow() - timedelta(minutes=6)))
            routes = [
                post(c, "/export", {"wachtzin": WACHTZIN}),
                c.get(f"{PAD}/export/{job}"),
                post(c, "/proefherstel", payload),
                post(c, "/herstel", {**payload, "doeladres": DOEL}),
            ]
            assert [(r.status_code, r.json()["code"]) for r in routes] == [(403, reden)] * 4


def test_bestand_noodaccount_en_rollback_bij_databasecontrole(
    admin: Any, app: Any, tweede: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hub import breakglass

    doelapp, client, setup = tweede
    doel = doelapp.state.settings
    bg = "/api/v1/auth/break-glass"
    nieuw = admin.post(
        bg + "/setup",
        json={"huidig_wachtwoord": STRONG_PASSWORD, "username": "noodbeheer", "password": STRONG_PASSWORD},
    )
    assert nieuw.status_code == 201
    seed = nieuw.json()["totp"]["geheim"]
    code = breakglass.totp_at(seed, breakglass.time_step(utcnow()))
    assert admin.post(bg + "/confirm", json={"totp": code}).status_code == 200
    job, data = export(admin)
    assert seed.encode() not in data
    map_ = doel.backups_dir / "invoer"
    map_.mkdir(mode=0o700, parents=True)
    pad = map_ / f"{job}.hub"
    pad.write_bytes(data)
    pad.chmod(0o644)
    invoerbestand = {"wachtzin": WACHTZIN, "bestand_id": str(job)}
    assert post(client, "/proefherstel", invoerbestand, setup).json()["code"] == "bundelbestand_onleesbaar"
    assert pad.stat().st_mode & 0o777 == 0o644
    pad.chmod(0o600)
    assert post(client, "/proefherstel", invoerbestand, setup).json()["herstelbaar"]
    voor = aantallen(doelapp), doelapp.state.keyring().keyset_fingerprint()
    echt = audit.verify
    with monkeypatch.context() as m:

        def afgekeurd(db: Any, data_dir: Path) -> dict[str, Any]:
            result = echt(db, data_dir)
            assert result["gecontroleerd"] >= 5
            result["status"] = "verbroken"
            return result

        m.setattr(audit, "verify", afgekeurd)
        fout = post(client, "/herstel", {**invoerbestand, "doeladres": DOEL}, setup)
        assert fout.status_code == 422 and fout.json()["code"] == "auditketting_verbroken"
    assert (aantallen(doelapp), doelapp.state.keyring().keyset_fingerprint()) == voor
    assert post(client, "/herstel", {**invoerbestand, "doeladres": DOEL}, setup).status_code == 200
    with login_as(doelapp, "beheerder") as beheer:
        assert beheer.get(bg).json()["werkend"]
        _, dochter = export(beheer)
        assert dochter != data and seed.encode() not in dochter
        bronmateriaal = bundelformaat.ontsleutel(data, WACHTZIN)["onderdelen"]["hub_sleutels"]
        assert bundelformaat.ontsleutel(dochter, WACHTZIN)["onderdelen"]["hub_sleutels"] == bronmateriaal
    with doelapp.state.sessionmaker.begin() as db:
        ontvangst = db.get_one(HubSetting, overdrachtsleutels.ONTVANGST)
        ontvangst.waarde = {**ontvangst.waarde, "inhoud": "00"}
    assert client.get("/readyz").status_code == 503
    assert client.get("/api/v1/auth/jwks").status_code == 503


def test_configuratie_en_sso_identiteit_wachten_op_nieuwe_koppeling(admin: Any, app: Any, tweede: Any) -> None:
    doelapp, client, setup = tweede
    with app.state.sessionmaker.begin() as db:
        wie = User(username="externe-lezer", role="viewer", auth_bron="oidc", password_hash="!")
        db.add(wie)
        db.flush()
        db.add(
            OidcIdentity(issuer="https://identiteit.invalid", sub="proefsubject", user_id=wie.id, groepen=["lezers"])
        )
        db.add(
            OidcConfig(
                id=1,
                issuer="https://identiteit.invalid",
                client_id="hub-test",
                ingeschakeld=True,
                rolkoppelingen=[{"groep": "lezers", "rol": "viewer"}],
            )
        )
        db.add(
            MonitorSource(
                soort="beszel",
                naam="metingen",
                basis_url="https://monitor.invalid",
                aangemaakt_door="test",
                bijgewerkt_door="test",
            )
        )
        db.add(
            NotificationChannel(
                soort="gotify",
                naam="meldingen",
                basis_url="https://melding.invalid",
                token_ref=make_ref("test", "melding"),
                min_ernst="info",
                max_per_venster=4,
                venster_s=60,
                aangemaakt_door="test",
                bijgewerkt_door="test",
            )
        )
    _, data = export(admin)
    assert post(client, "/herstel", {**invoer(data), "doeladres": DOEL}, setup).status_code == 200
    with doelapp.state.sessionmaker() as db:
        extern = db.scalars(select(User).where(User.username == "externe-lezer")).one()
        identiteit = db.scalars(select(OidcIdentity)).one()
        assert (identiteit.user_id, identiteit.sub, identiteit.groepen) == (extern.id, "proefsubject", ["lezers"])
        assert extern.role == "viewer" and extern.auth_bron == "oidc"
        oidc = db.get_one(OidcConfig, 1)
        assert (oidc.client_id, oidc.rolkoppelingen) == ("hub-test", [{"groep": "lezers", "rol": "viewer"}])
        assert not oidc.ingeschakeld and oidc.issuer is None and oidc.client_secret_ref is None
        for bron in (db.scalars(select(MonitorSource)).one(), db.scalars(select(NotificationChannel)).one()):
            assert not bron.ingeschakeld and not bron.basis_url and bron.laatste_reden == draagbaar.REDEN


def test_gelijktijdig_herstel_en_gewijzigd_doel(admin: Any, tweede: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    doelapp, client, setup = tweede
    _, data = export(admin)
    body = {**invoer(data), "doeladres": DOEL}
    slagboom = Barrier(2, timeout=20)
    echt = draagbaar.herstel

    def tegelijk(*args: Any) -> bool:
        slagboom.wait()
        return echt(*args)

    with monkeypatch.context() as m, ThreadPoolExecutor(2) as pool:
        m.setattr(draagbaar, "herstel", tegelijk)
        requests = [pool.submit(post, client, "/herstel", body, setup) for _ in range(2)]
        antwoorden = [r.result(timeout=35) for r in requests]
    assert sorted(r.json().get("status") for r in antwoorden) == ["al_hersteld", "hersteld"]
    with login_as(doelapp, "beheerder") as beheer:
        na = aantallen(doelapp)
        fout = post(beheer, "/herstel", {**body, "doeladres": {"nas_adres": "andere-testhost.invalid"}})
        assert fout.status_code == 409 and fout.json()["code"] == "ander_hersteladres"
        assert aantallen(doelapp) == na


def test_bron_met_afwijkend_anker_levert_geen_bundel(admin: Any, app: Any, settings: Any) -> None:
    with app.state.sessionmaker() as db:
        audit.write_anchor(db, settings.data_dir)
    pad = audit.anchor_path(settings.data_dir)
    anker = json.loads(pad.read_text().splitlines()[-1])
    pad.write_text(json.dumps({**anker, "nr": anker["nr"] + 100}) + "\n")
    r = post(admin, "/export", {"wachtzin": WACHTZIN})
    assert r.status_code == 202
    job = uuid.UUID(r.json()["job_id"])
    download = admin.get(f"{PAD}/export/{job}")
    assert download.status_code == 409 and download.json()["details"]["reden"] == "auditketting_verbroken"
    assert not bundeljob.bestand(settings, job).exists()
