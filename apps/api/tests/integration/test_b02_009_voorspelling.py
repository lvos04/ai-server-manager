"""B02-009: verwachtingen uit echte tijdreeksen in de database, storing, onterecht-terugkoppeling en rechten."""

from datetime import timedelta
from typing import Any

import pytest
from asm_policy import load_policy
from conftest import idem, login_as, make_user
from sqlalchemy import func, select

from hub.models import AuditEvent, HubSetting, Notification, NotificationChannel
from hub.monitoring import forecast
from hub.monitoring.timeseries import Sample, record, rollup
from hub.timeutil import utcnow

pytestmark = pytest.mark.integration
URL = "/api/v1/monitoring/voorspellingen"


def _vul(app: Any, uren: int, *, begin: float = 40.0, per_dag: float = 0.5, eind_geleden: int = 0) -> None:
    nu = utcnow()
    with app.state.sessionmaker() as db:
        samples = [
            Sample(
                "pool",
                "tank",
                "pool.gebruik",
                "%",
                "truenas",
                nu - timedelta(hours=eind_geleden + uren - 1 - h, minutes=m),
                begin + per_dag * h / 24,
            )
            for h in range(uren)
            for m in (0, 30)
        ]
        assert record(db, app.state.settings, samples, now=nu).afgewezen == 0
        rollup(db, since=nu - timedelta(hours=uren + eind_geleden + 2))
        db.commit()


def _ververs(app: Any, **kw: Any) -> dict[str, Any]:
    with app.state.sessionmaker() as db:
        uit = forecast.ververs(db, app.state.settings, **kw)
        db.commit()
        return uit


def _instellingen(db: Any) -> dict[str, Any]:
    return {r.sleutel: r.waarde for r in db.scalars(select(HubSetting)) if r.sleutel != forecast.OPSLAG_SLEUTEL}


def _kanaal(app: Any) -> None:
    with app.state.sessionmaker() as db:
        db.add(
            NotificationChannel(
                soort="gotify", naam="test", basis_url="http://127.0.0.1:1", token_ref="vault:x", min_ernst="info",
                max_per_venster=10, venster_s=60, aangemaakt_door="t", bijgewerkt_door="t",
            )
        )  # fmt: skip
        db.commit()


def test_lijst_en_melding_via_bestaand_pad_en_weinig_gegevens(admin: Any, app: Any) -> None:
    assert admin.get(URL).json() == {"items": [], "berekend_op": None}
    _kanaal(app)
    _vul(app, 3)
    assert _ververs(app)["verwachtingen"] == 1
    item = admin.get(URL).json()["items"][0]
    assert item["reden"] == "te_weinig_gegevens"
    assert item["verwachte_datum"] is None and item["verwachte_waarde"] is None
    assert item["reeksen"][0]["sleutel"] == "pool|tank|pool.gebruik|truenas" and item["berekend_op"].endswith("Z")
    with app.state.sessionmaker() as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 0  # geen voorspelling, geen melding


def test_voorspelling_30_dagen_meldt_een_keer_per_week(admin: Any, app: Any) -> None:
    _kanaal(app)
    _vul(app, 14 * 24, begin=60, per_dag=2.0)
    assert _ververs(app)["meldingen"] == 1
    assert _ververs(app)["meldingen"] == 0
    item = admin.get(URL).json()["items"][0]
    assert item["status"] == "verwacht" and item["methode"] == "lineaire_trend_naar_grens"
    assert item["zekerheid"] in ("middel", "hoog") and item["aantal_meetpunten"] == 14 * 24 * 2
    with app.state.sessionmaker() as db:
        n = db.scalars(select(Notification)).one()
        assert n.bron == "voorspelling" and "lineaire_trend_naar_grens" in n.bericht


def test_bron_in_storing_geen_nieuwe_verwachting_oude_verouderd(admin: Any, app: Any) -> None:
    _vul(app, 14 * 24, begin=60, per_dag=2.0)
    _ververs(app)
    oud = admin.get(URL).json()["items"][0]
    assert oud["verouderd"] is False
    later = utcnow() + timedelta(hours=5)  # ruim boven alert_stale_seconds zonder verse meting
    _ververs(app, now=later)
    nu = admin.get(URL).json()["items"][0]
    assert nu["verouderd"] is True and nu["reden"] == "bron_in_storing"
    assert nu["verwachte_datum"] == oud["verwachte_datum"] and nu["berekend_op"] == oud["berekend_op"]


def test_storing_zonder_eerdere_verwachting_geeft_er_geen(admin: Any, app: Any) -> None:
    _vul(app, 14 * 24, eind_geleden=5)
    _ververs(app)
    item = admin.get(URL).json()["items"][0]
    assert item["reden"] == "bron_in_storing" and item["verwachte_datum"] is None
    assert item["status"] == "geen_voorspelling"


def test_onterecht_viewer_en_operator_403_admin_ok_drempel_hoger_beleid_ongemoeid(admin: Any, app: Any) -> None:
    _vul(app, 14 * 24, begin=60, per_dag=1.0)  # grens over ~ 26 dagen: binnen de horizon van 30
    _ververs(app)
    sleutel = admin.get(URL).json()["items"][0]["sleutel"]
    assert admin.get(URL).json()["items"][0]["status"] == "verwacht"
    make_user(admin, "kijker", "viewer")
    make_user(admin, "operatortje", "operator")
    make_user(admin, "beheertje", "admin")
    with login_as(app, "kijker") as viewer:
        assert viewer.post(f"{URL}/onterecht", json={"sleutel": sleutel}, headers=idem()).status_code == 403
        assert viewer.get(URL).status_code == 200
    with login_as(app, "operatortje") as op:
        assert op.post(f"{URL}/onterecht", json={"sleutel": sleutel}, headers=idem()).status_code == 403
    with app.state.sessionmaker() as db:
        audit_voor = db.scalar(select(func.count()).select_from(AuditEvent))
        setting_voor = _instellingen(db)
        beleid_voor = load_policy().hash
    sleutel_idem = idem()
    with login_as(app, "beheertje") as op:
        assert op.post(f"{URL}/onterecht", json={"sleutel": "bestaat-niet"}, headers=idem()).status_code == 404
        assert op.post(f"{URL}/onterecht", json={"sleutel": sleutel, "reden": "gepland"}).status_code in (400, 422)
        r = op.post(f"{URL}/onterecht", json={"sleutel": sleutel, "reden": "gepland"}, headers=sleutel_idem)
        assert r.status_code == 201 and r.json()["drempelfactor"] == 1.25
        again = op.post(f"{URL}/onterecht", json={"sleutel": sleutel, "reden": "gepland"}, headers=sleutel_idem)
        assert again.headers["Idempotent-Replay"] == "true"
    _ververs(app)
    with app.state.sessionmaker() as db:
        onterecht = select(func.count()).select_from(AuditEvent).where(AuditEvent.action == forecast.ONTERECHT_ACTIE)
        assert db.scalar(onterecht) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent)) >= audit_voor + 1
        assert _instellingen(db) == setting_voor
        assert load_policy().hash == beleid_voor
    item = admin.get(URL).json()["items"][0]
    assert item["drempelfactor"] == 1.25 and item["status"] == "binnen_norm"  # 26 dagen > 30 / 1,25 = 24
