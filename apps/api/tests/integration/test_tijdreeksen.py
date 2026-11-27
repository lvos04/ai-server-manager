"""Integratie: tijdreeksen in PostgreSQL (B09-003) — grenzen, aggregatie ruw → 5 min → 1 uur, retentie en API."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import dienstheaders, login_as, make_user
from fastapi.testclient import TestClient
from sqlalchemy import select

from hub.models import AuditEvent, MetricRollup, MetricSample, MetricSeries, MonitorSource
from hub.monitoring import timeseries
from hub.monitoring.timeseries import Sample
from hub.timeutil import iso, utcnow
from hub.truenas.realtime import BRON

pytestmark = pytest.mark.integration

T0 = datetime(2026, 11, 9, 10, 0, tzinfo=UTC)


def S(v: float, ts: datetime, oid: str = "nas", metriek: str = "cpu.gebruik", bron: str = "test") -> Sample:
    return Sample("nas" if oid == "nas" else "app", oid, metriek, "%", bron, ts, v)


def test_grenzen_en_dedupe(app: Any, settings: Any) -> None:
    settings.metrics_max_series = 3
    with app.state.sessionmaker() as db:
        res = timeseries.record(
            db,
            settings,
            [
                S(10, T0),
                S(10, T0),  # dubbel → één meting
                S(math.nan, T0 + timedelta(seconds=1)),
                S(math.inf, T0 + timedelta(seconds=2)),
                Sample("nas", "nas", "cpu.gebruik", "%", "test", T0.replace(tzinfo=None), 1),
                S(1, T0 + timedelta(hours=1), metriek="x.toekomst"),
                Sample("raar", "x", "a.b", "%", "test", T0, 1),
                Sample("nas", "nas", "a.b", "furlong", "test", T0, 1),
                S(1, T0, oid="a1"),
                S(1, T0, oid="a2"),
                S(1, T0, oid="a3"),  # 4e reeks → geweigerd (max 3)
            ],
            now=T0,
        )
        db.commit()
        assert res.opgeslagen == 3 and res.nieuwe_reeksen == 3
        assert res.redenen == {
            "geen_eindige_waarde": 2,
            "ongeldige_tijd": 2,
            "onbekend_onderwerp_of_eenheid": 2,
            "max_reeksen_bereikt": 1,
        }
        assert db.query(MetricSeries).count() == 3


def test_aggregatie_en_retentie(app: Any, settings: Any) -> None:
    with app.state.sessionmaker() as db:
        samples = [S(float(i % 10), T0 + timedelta(seconds=30 * i)) for i in range(240)]  # 2 uur, elke 30 s
        timeseries.record(db, settings, samples, now=T0 + timedelta(hours=2))
        out = timeseries.rollup(db, since=T0)
        db.commit()
        assert out["vijf_minuten"] == 24 and out["uur"] == 2
        five = db.query(MetricRollup).filter_by(resolutie=300).order_by(MetricRollup.bucket).all()
        assert len(five) == 24 and five[0].n == 10 and five[0].min == 0 and five[0].max == 9
        assert five[0].som == 45 and five[0].laatste == 9
        hour = db.query(MetricRollup).filter_by(resolutie=3600).order_by(MetricRollup.bucket).all()
        assert [h.n for h in hour] == [120, 120] and hour[0].som == 12 * 45
        # Idempotent: opnieuw aggregeren verandert niets.
        timeseries.rollup(db, since=T0)
        db.commit()
        assert db.query(MetricRollup).filter_by(resolutie=300).count() == 24

        # Retentie per reeks: ruw 48 u → na 3 dagen zijn de ruwe metingen weg, de aggregaten blijven.
        res = timeseries.prune(db, now=T0 + timedelta(days=3))
        db.commit()
        assert res["ruw"] == 240 and db.query(MetricSample).count() == 0
        assert db.query(MetricRollup).count() == 26
        # Na 31 dagen ook de 5-minutenaggregaten; na 401 dagen alles inclusief de reeks.
        timeseries.prune(db, now=T0 + timedelta(days=31))
        assert db.query(MetricRollup).filter_by(resolutie=300).count() == 0
        res = timeseries.prune(db, now=T0 + timedelta(days=401))
        db.commit()
        assert res["reeksen"] == 1 and db.query(MetricSeries).count() == 0


def test_api_reeksen_en_punten(admin: Any, app: Any, settings: Any) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    with app.state.sessionmaker() as db:
        timeseries.record(db, settings, [S(float(i), now - timedelta(minutes=60 - i)) for i in range(60)], now=now)
        timeseries.record(db, settings, [S(1.0, now - timedelta(hours=2), metriek="cpu.oud")], now=now)
        timeseries.rollup(db, since=now - timedelta(hours=3))
        db.commit()
    make_user(admin, "kijker", "viewer")
    viewer = login_as(app, "kijker")
    r = viewer.get("/api/v1/metrics/series", params={"onderwerp_type": "nas"})
    assert r.status_code == 200, r.text
    items = {s["metriek"]: s for s in r.json()["items"]}
    assert items["cpu.gebruik"]["status"] == "ok" and items["cpu.gebruik"]["laatste_waarde"] == 59
    # Verouderd: geen waarde (unknown), wel de laatst bekende met tijd.
    old = items["cpu.oud"]
    assert old["status"] == "unknown" and old["laatste_waarde"] is None and old["laatst_bekend"]["waarde"] == 1
    sid = items["cpu.gebruik"]["id"]
    r = viewer.get("/api/v1/metrics/query", params={"series": sid})
    body = r.json()
    assert r.status_code == 200 and body["resolutie"] == "ruw" and len(body["punten"]) == 60
    r = viewer.get("/api/v1/metrics/query", params={"series": sid, "resolutie": "5m"})
    assert r.json()["resolutie"] == "5m" and all("gemiddelde" in p for p in r.json()["punten"])
    van = (now - timedelta(days=10)).isoformat()
    r = viewer.get("/api/v1/metrics/query", params={"series": sid, "van": van})
    assert r.json()["resolutie"] == "1u"
    assert viewer.get("/api/v1/metrics/query", params={"series": 999999}).status_code == 404
    bad = viewer.get("/api/v1/metrics/query", params={"series": sid, "van": now.isoformat(), "tot": van})
    assert bad.status_code == 422
    make_user(admin, "kleintje", "kind")
    assert login_as(app, "kleintje").get("/api/v1/metrics/series").status_code == 403


def test_werklast_witte_lijst_geldt_voor_meting_paginering_en_directe_query(
    app: Any,
    admin: Any,
    settings: Any,
) -> None:
    now = utcnow() - timedelta(seconds=5)
    prive = "intern-veld-van-de-testbron"
    headers = dienstheaders(admin, "home-control-hub")
    with app.state.sessionmaker.begin() as db:
        bron = MonitorSource(
            soort="beszel", naam=prive, basis_url="https://bron.example", aangemaakt_door="test", bijgewerkt_door="test"
        )
        db.add(bron)
        db.flush()
        bron_id = bron.id
        beszel = f"beszel:{bron_id}"
        cpu = Sample("nas", "nas", "cpu.gebruik", "%", BRON, now, 25, {"intern": prive})
        ram = Sample("nas", "nas", "geheugen.beschikbaar_pct", "%", BRON, now, 40)
        gpu = Sample("gpu", "0000:01:00.0", "gpu.gebruik", "%", beszel, now, 50)
        buiten = [
            S(3, now, oid="andere-app", bron=BRON),
            Sample("nas", "ander-systeem", "cpu.gebruik", "%", BRON, now, 5),
            S(7, now, metriek="cpu.temperatuur", bron=BRON),
            S(8, now, bron="andere-bron"),
            Sample("gpu", "gpu", "gpu.vermogen", "W", beszel, now, 10),
            Sample("gpu", "gpu", "gpu.gebruik", "%", BRON, now, 20),
        ]
        samples = [*buiten, cpu, ram, gpu]
        assert timeseries.record(db, settings, samples, now=now).opgeslagen == len(samples)
        timeseries.rollup(db, since=now - timedelta(hours=1))
        ids = dict(db.execute(select(MetricSeries.sleutel, MetricSeries.id)).tuples().all())
    toegestaan = {ids[s.sleutel] for s in (cpu, ram, gpu)}
    seriepad, querypad = "/api/v1/metrics/series", "/api/v1/metrics/query"
    with TestClient(app, base_url="https://testserver", headers=headers) as dienst:
        registratie = dienst.get("/api/v1/services/self").json()["service_id"]
        nas = dienst.get("/api/v1/observability/nas")
        assert nas.status_code == 200 and nas.headers["Cache-Control"] == "no-store"
        meting = nas.json()
        assert set(meting) == {"items", "onbekend", "ttl_seconden"}
        assert meting["onbekend"] == [] and meting["ttl_seconden"] == settings.nas_metrics_ttl_seconds
        assert {s["id"] for s in meting["items"]} == toegestaan
        assert {s["laatste_waarde"] for s in meting["items"]} == {25, 40, 50}
        assert all(s["status"] == "ok" and s["observed_at"] == iso(now) for s in meting["items"])
        for s in meting["items"]:
            assert set(s) == {"id", "metriek", "eenheid", "bron", "status", "laatste_waarde", "observed_at"}
            assert s["bron"] in (BRON, "beszel")
        assert prive not in nas.text and str(bron_id) not in nas.text

        verwacht_audit = {nas.headers["X-Trace-Id"]: ("observability.nas.read", {})}
        params = {"limit": "1"}
        for verwacht in meting["items"]:
            r = dienst.get(seriepad, params=params)
            assert r.status_code == 200 and r.json()["items"] == [verwacht]
            verwacht_audit[r.headers["X-Trace-Id"]] = ("metrics.series.read", {})
            cursor = r.json()["next_cursor"]
            if cursor:
                params["cursor"] = cursor
        assert cursor is None
        assert dienst.get(seriepad, params={"onderwerp_type": "app"}).json()["items"] == []
        assert dienst.get(seriepad, params={"metriek": "cpu.temperatuur"}).json()["items"] == []
        assert dienst.get(seriepad, params={"bron": beszel}).status_code == 422
        assert dienst.get(seriepad + "?metriek=cpu.gebruik&metriek=gpu.gebruik").status_code == 422

        for s in meting["items"]:
            for resolutie in ("ruw", "5m", "1u"):
                r = dienst.get(querypad, params={"series": s["id"], "resolutie": resolutie})
                assert r.status_code == 200 and r.json()["reeks"] == s
                veld = "waarde" if resolutie == "ruw" else "gemiddelde"
                assert r.json()["punten"][0][veld] == s["laatste_waarde"]
                assert prive not in r.text and str(bron_id) not in r.text
                verwacht_audit[r.headers["X-Trace-Id"]] = ("metrics.query.read", {"reeks_id": s["id"]})
        for nummer in [*(ids[s.sleutel] for s in buiten), max(ids.values()) + 1]:
            r = dienst.get(querypad, params={"series": nummer})
            assert r.status_code == 404 and r.json()["code"] == "not_found"
        assert admin.get(querypad, params={"series": ids[buiten[0].sleutel]}).status_code == 200
        with app.state.sessionmaker.begin() as db:
            bron = db.get_one(MonitorSource, bron_id)
            bron.ingeschakeld = False
            for rij in db.scalars(select(MetricSeries).where(MetricSeries.bron == BRON)):
                rij.laatste_op = now + timedelta(hours=1) if rij.metriek == cpu.metriek else now - timedelta(hours=1)
            for trace_id, (actie, doel) in verwacht_audit.items():
                e = db.scalars(select(AuditEvent).where(AuditEvent.trace_id == trace_id)).one()
                assert (e.actor_type, e.actor_id, e.target_id) == ("service", "home-control-hub", registratie)
                assert (e.action, e.details) == (actie, {"scope": "werklast.lezen", **doel})
        assert dienst.get(querypad, params={"series": ids[gpu.sleutel]}).status_code == 404
        oud = dienst.get("/api/v1/observability/nas").json()
        assert set(oud["onbekend"]) == {cpu.metriek, ram.metriek, gpu.metriek}
        assert all(s["status"] == "unknown" and s["laatste_waarde"] is None for s in oud["items"])
