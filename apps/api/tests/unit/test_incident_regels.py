"""Incidentregels (B01-005) en het strenge schoningsbeleid voor de log-index (B09-004): zuivere functies."""

from __future__ import annotations

import base64
import random
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fakes.adressen import LAN_CLIENT, ipv4

from hub import APP_ID
from hub.incidents.rules import EventIn, classify
from hub.redact import SecretMatcher, redact_log_text, redact_log_value

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)


def ev(
    source: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
    entity: tuple[str, str] = ("app", "x"),
    stroom: str = "inbox",
) -> EventIn:
    return EventIn(stroom, f"{stroom}:1", source, event_type, entity[0], entity[1], payload or {}, "internal", NOW)


@pytest.mark.parametrize(
    ("text", "absent", "present"),
    [
        (f"van {LAN_CLIENT} en {ipv4(8, 8, 8, 8)}", [LAN_CLIENT, ipv4(8, 8, 8, 8)], ["[ip-privé]", "[ip-publiek]"]),
        ("lokaal 127.0.0.1 en fe80::1", ["127.0.0.1", "fe80::1"], ["[ip-lokaal]"]),
        ("tijd 12:30:45 blijft", [], ["12:30:45"]),
        ("Authorization: Bearer abcdefghijklmnop", ["abcdefghijklmnop"], []),
        ('{"password": "Geheim-123", "x": 1}', ["Geheim-123"], []),
        ("wachtwoord=Hunter2-Hunter2 sleutel: abcd-efgh-1234", ["Hunter2-Hunter2", "abcd-efgh-1234"], []),
        ("?code=AbC&state=xy&nonce=n1", ["AbC", "=xy", "n1"], []),
        ("svc_" + "a" * 43 + " en enr_" + "b" * 43, ["a" * 43, "b" * 43], ["[token]"]),
        ("eyJhbGciOi.eyJzdWIiOiIx.c2ln", ["eyJzdWIiOiIx"], ["[jwt]"]),
        ("mail leon@example.org", ["leon@example.org"], ["[e-mail]"]),
        ("image x@sha256:" + "a" * 64, [], ["sha256:" + "a" * 64]),
        ("hex " + "0123456789abcdef" * 3, ["0123456789abcdef" * 3], ["[hex]"]),
        ("status code: 500 reason_code=auth_failed", [], ["code: 500", "reason_code=auth_failed"]),
        # KLEIN-89: bewust strenger; een naam met veel '_'/'-' en hoge entropie wordt ook geschoond (V-094).
        ("bestand TrueNAS_V2_Uitvoering_en_Afvinken_2026.xlsx", ["Uitvoering_en_Afvinken"], ["bestand [geheim?].xlsx"]),
    ],
)
def test_strenge_schoning(text: str, absent: list[str], present: list[str]) -> None:
    out = redact_log_text(text)
    for a in absent:
        assert a not in out, out
    for p in present:
        assert p in out, out


def test_willekeurig_token_en_bekend_geheim() -> None:
    tok = "Zz9" + secrets.token_urlsafe(32)
    assert tok not in redact_log_text(f"token {tok} einde")
    m = SecretMatcher([SecretMatcher.fingerprint("kort-maar-bekend!")])
    assert redact_log_text("gotify key kort-maar-bekend! lekt", m) == "gotify key *** lekt"
    assert "kort" not in str(m.fingerprints)  # alleen vingerafdrukken in het geheugen


def test_vaste_set_tokens_met_veel_scheidingstekens() -> None:
    """KLEIN-89: dezelfde vorm als de willekeurige test, maar deterministisch (vaste seed). Op de oude regel bleef een
    token met meer dan len//8 keer '_'/'-' staan (~0,18 %); nu wordt elk token geredigeerd (V-094)."""
    rng = random.Random(89)
    toks = ["Zz9" + base64.urlsafe_b64encode(rng.randbytes(32)).rstrip(b"=").decode() for _ in range(20000)]
    veel_sep = [t for t in toks if sum(c in "_-" for c in t) > len(t) // 8]
    assert len(veel_sep) >= 30  # de set bevat echt de vorm die eerder doorglipte
    assert max(sum(c in "_-" for c in t) for t in veel_sep) >= 8
    lek = [t for t in toks if t in redact_log_text(f"token {t} einde")]
    assert lek == []
    assert redact_log_text("x Zz9Dc-b4NTd_iuh_eHtJH-yTBGdjAPr_0A2IP16ctT-10Y y") == "x [geheim?] y"


def test_velden_en_grenzen() -> None:
    out = redact_log_value({"token": "x" * 10, "wachtwoord": "geheim", "nested": {"ip": ipv4(10, 0, 0, 1)}, "ok": True})
    assert out == {"token": "***", "wachtwoord": "***", "nested": {"ip": "[ip-privé]"}, "ok": True}
    assert len(redact_log_text("z " * 2500)) == 2000
    assert len(redact_log_value(list(range(100)))) == 50


def test_hub_events_zelfde_vingerafdruk_voor_probleem_en_herstel() -> None:
    f = classify(
        ev(
            APP_ID,
            "monitoring.source.failed",
            {"naam": "Kuma", "reden": "api_key_geweigerd"},
            ("monitor_source", "s1"),
            "outbox",
        )
    )
    r = classify(ev(APP_ID, "monitoring.source.recovered", {"naam": "Kuma"}, ("monitor_source", "s1"), "outbox"))
    assert f and r and f.rol == "probleem" and r.rol == "herstel" and f.vingerafdruk == r.vingerafdruk
    other = classify(ev(APP_ID, "monitoring.source.recovered", {}, ("monitor_source", "s2"), "outbox"))
    assert other and other.vingerafdruk != f.vingerafdruk
    a = classify(
        ev(
            APP_ID,
            "alert.instance.fired",
            {
                "regel_id": "r",
                "onderwerp_type": "app",
                "onderwerp_id": "1",
                "ernst": "kritiek",
                "regel_sleutel": "app-down",
            },
            stroom="outbox",
        )
    )
    b = classify(
        ev(
            APP_ID,
            "alert.instance.resolved",
            {"regel_id": "r", "onderwerp_type": "app", "onderwerp_id": "1"},
            stroom="outbox",
        )
    )
    assert a and b and a.vingerafdruk == b.vingerafdruk and a.meldt is False and a.ernst == "kritiek"
    assert a.soort == "alert.app-down"
    bg = classify(ev(APP_ID, "auth.break_glass.used", {}, ("user", "u1"), "outbox"))
    assert bg and bg.ernst == "kritiek" and bg.meldt_elke_keer
    # Een dienst kan zich niet als de Hub voordoen: zelfde event-type via de inbox valt onder de algemene regel.
    spoof = classify(ev("home-control-hub", "auth.break_glass.used", {}, ("user", "u1")))
    assert spoof is None


def test_algemene_regels_en_onbekend() -> None:
    # mediaguard bezit het domein media (via de Hub-adapter); jelly-leon ook, met eigen regels (eigenaar = paar).
    crash = classify(ev("mediaguard", "media.process.crashed"))
    rec = classify(ev("mediaguard", "media.process.recovered"))
    assert crash and rec and crash.ernst == "kritiek" and crash.vingerafdruk == rec.vingerafdruk
    jl = classify(ev("jelly-leon", "media.watchgroup.degraded"))
    assert jl and jl.vingerafdruk != crash.vingerafdruk  # (source_app, domein): twee bronnen, nooit samengevoegd
    assert classify(ev("mediaguard", "media.download.failed")).ernst == "waarschuwing"  # type: ignore[union-attr]
    assert classify(ev("mediaguard", "media.download.failed", {"severity": "critical"})).ernst == "kritiek"  # type: ignore[union-attr]
    assert classify(ev("mediaguard", "media.item.added")) is None
    unknown = classify(ev("x", "app.health.changed", {"status": "unknown"}))
    assert unknown and unknown.rol == "info"  # unknown is nooit een herstel
    down = classify(ev("x", "app.health.changed", {"status": "down"}))
    assert down and down.rol == "probleem" and down.ernst == "kritiek"
    long = classify(ev("jelly-leon-platform", "lifecycle.job.failed", {"naam": "A" * 500 + " token=geheim1234"}))
    assert long and len(long.titel) < 260 and "geheim1234" not in long.titel


@pytest.mark.parametrize(
    ("verb", "rol"),
    [
        *[(v, "probleem") for v in ("failed", "crashed", "down", "degraded", "stalled", "blocked", "rejected")],
        ("saturated", "probleem"),
        ("conflict", "probleem"),
        *[(v, "herstel") for v in ("recovered", "succeeded", "resolved", "restored")],
        # Contract 1.3 §7: andere werkwoorden zijn informatie (ook die de Hub vroeger als probleem las).
        *[(v, None) for v in ("error", "timeout", "offline", "expired", "unreachable", "healthy", "online", "added")],
    ],
)
def test_vaste_werkwoorden_voor_probleem_en_herstel(verb: str, rol: str | None) -> None:
    sig = classify(ev("appstore-en-fork", f"catalog.sync.{verb}", entity=("catalog_source", "s1")))
    assert (sig.rol if sig else None) == rol


@pytest.mark.parametrize(
    ("source", "event_type", "entity"),
    [
        ("appstore-en-fork", "lifecycle.job.failed", ("job", "j1")),  # domein van jelly-leon-platform
        ("home-control-hub", "media.download.failed", ("media_item", "m1")),  # domein van jelly-leon/mediaguard
        ("zoeken-en-persoonlijke-ai", "backup.run.failed", ("self_backup", "hub")),  # domein van de Hub
        ("onbekende-dienst", "catalog.sync.failed", ("x", "y")),  # geen eigen domein
        ("mediaguard", "app.health.changed", ("app", "jelly-leon")),  # app.* alleen over de eigen app
        ("home-control-hub", "app.process.crashed", ("app", "home-control-hub")),  # app: alleen health.changed
        ("home-control-hub", "service.hub_link.rejected", ("service", "home-control-hub")),  # niet in de vaste lijst
        ("home-control-hub", "service.key_rotation.rejected", ("service", "appstore-en-fork")),  # niet over zichzelf
    ],
)
def test_buiten_het_eigen_domein_alleen_informatie(source: str, event_type: str, entity: tuple[str, str]) -> None:
    assert classify(ev(source, event_type, entity=entity)) is None


def test_verouderde_eigen_backup_is_een_kritiek_incident() -> None:
    """EX12 (S-P2-060): verouderd → probleem met de hoogste ernst; weer vers → herstel op dezelfde vingerafdruk. Een
    andere dienst kan dit incident niet maken of sluiten (domein van de Hub)."""
    ent = ("self_backup", "hub")
    p = classify(ev(APP_ID, "backup.freshness.stale", {"max_leeftijd_s": 93600}, ent, "outbox"))
    h = classify(ev(APP_ID, "backup.freshness.recovered", {}, ent, "outbox"))
    assert p is not None and (p.rol, p.soort, p.ernst) == ("probleem", "backup.verouderd", "kritiek")
    assert "backup_gate_rood" in p.samenvatting and p.details == {"max_leeftijd_s": 93600}
    assert h is not None and h.rol == "herstel" and h.vingerafdruk == p.vingerafdruk
    assert classify(ev("zoeken-en-persoonlijke-ai", "backup.freshness.recovered", {}, ent)) is None


@pytest.mark.parametrize("status", ["verouderd", "aanmelding_verlopen"])
def test_verouderde_of_afgemelde_externe_backup_is_een_kritiek_incident(status: str) -> None:
    """B12-004 (S-P2-090): verouderde upload of verlopen OneDrive-aanmelding → probleem met hoge prioriteit; weer
    actueel → herstel op dezelfde vingerafdruk. Een andere dienst kan dit incident niet maken of sluiten."""
    ent = ("offsite_backup", "hub")
    p = classify(ev(APP_ID, "backup.offsite.stale", {"status": status, "reden": status}, ent, "outbox"))
    h = classify(ev(APP_ID, "backup.offsite.recovered", {"status": "ok"}, ent, "outbox"))
    assert p is not None and (p.rol, p.soort, p.ernst) == ("probleem", "backup.extern", "kritiek")
    assert "backup_gate_rood" in p.samenvatting and p.details["status"] == status
    assert ("aanmelding verlopen" in p.titel) is (status == "aanmelding_verlopen")
    assert h is not None and h.rol == "herstel" and h.vingerafdruk == p.vingerafdruk
    assert classify(ev("zoeken-en-persoonlijke-ai", "backup.offsite.stale", {"status": status}, ent)) is None


def test_vaste_service_events_en_oude_namen() -> None:
    rej = classify(ev("home-control-hub", "service.key_rotation.rejected", entity=("service", "home-control-hub")))
    assert rej and rej.rol == "probleem"
    for oud in ("service.enrollment.completed", "service.hub_link.paired", "service.hub_key.rotation_rejected"):
        assert classify(ev("home-control-hub", oud, entity=("service", "home-control-hub"))) is None


@pytest.mark.parametrize(
    ("payload", "ernst", "bron", "label"),
    [
        ({"ernst": "kritiek"}, "kritiek", "kritiek", "Kritiek"),
        ({"ernst": "hoog"}, "waarschuwing", "hoog", "Hoog"),  # hoog escaleert niet (alleen kritiek)
        ({"ernst": "middel"}, "waarschuwing", "middel", "Middel"),
        ({"ernst": "laag"}, "info", "laag", "Laag"),
        ({"ernst": "info"}, "info", "info", "Info"),
        ({"ernst": "KRITIEK"}, "waarschuwing", None, "Middel"),  # geen Peil-woord: de regel bepaalt
        ({"severity": "critical"}, "kritiek", "kritiek", "Kritiek"),  # overgang: severity
        ({"severity": "high"}, "waarschuwing", "hoog", "Hoog"),
        ({"ernst": "laag", "severity": "critical"}, "info", "laag", "Laag"),  # ernst wint van severity
        ({}, "waarschuwing", None, "Middel"),
    ],
)
def test_ernst_vijf_woorden_en_vaste_afbeelding(
    payload: dict[str, Any], ernst: str, bron: str | None, label: str
) -> None:
    from hub.incidents.rules import ernst_label

    sig = classify(ev("jelly-leon-platform", "lifecycle.job.failed", payload, ("job", "j1")))
    assert sig and (sig.ernst, sig.ernst_bron) == (ernst, bron)
    assert ernst_label(sig.ernst, sig.ernst_bron) == label


def test_sso_events_van_home_control_hub() -> None:
    hch = "home-control-hub"
    sync = classify(ev(hch, "sso.authentik_sync.failed", {"reason": "token_geweigerd"}))
    assert sync and sync.rol == "probleem" and sync.soort == "sso.authentik_sync"
    rood = classify(ev(hch, "sso.authentik_upgrade_gate.evaluated", {"outcome": "rood"}))
    ok = classify(ev(hch, "sso.authentik_upgrade_gate.evaluated", {"outcome": "ok_lokaal"}))
    onb = classify(ev(hch, "sso.authentik_upgrade_gate.evaluated", {"outcome": "onbekend"}))
    assert rood and ok and onb and (rood.rol, ok.rol, onb.rol) == ("probleem", "herstel", "info")
    afw = classify(ev(hch, "sso.authentik_restore_check.completed", {"outcome": "afwijking"}))
    assert afw and afw.ernst == "kritiek" and afw.rol == "probleem"
    an = classify(ev(hch, "sso.anomaly.detected", {"rule_id": "login_storm", "severity": "hoog"}, ("sso_anomaly", "a")))
    assert an and an.ernst == "waarschuwing" and an.ernst_bron == "hoog"  # 1.3: hoog → waarschuwing
    krit = classify(ev(hch, "sso.anomaly.detected", {"rule_id": "x", "ernst": "kritiek"}, ("sso_anomaly", "b")))
    assert krit and krit.ernst == "kritiek" and krit.ernst_bron == "kritiek"
    assert classify(ev(hch, "sso.access.revoked", {}, ("authentik_user", "leon"))) is None


def test_acties_afwijking_en_onbekende_uitkomst() -> None:
    """Contract §8: afwijking na uitvoering → stop + incident; een onbekende uitkomst is een eigen incident."""
    doel, rid = "app:my-house", "0d6b7c0e-6f2f-4f65-9a52-0d2f0d3f8a11"
    basis = {"request_id": rid, "action_id": "app.restart", "doel": doel, "risk_class": "R1"}

    def actie(event_type: str, entity: tuple[str, str] = ("action_target", doel), **meer: Any) -> Any:
        return classify(ev(APP_ID, event_type, {**basis, **meer}, entity, stroom="outbox"))

    afw = actie("action.run.failed", uitkomst="afwijking", reden="readback_wijkt_af", gestopt=True)
    assert afw and (afw.rol, afw.soort, afw.ernst) == ("probleem", "actie.afwijking", "kritiek")
    assert afw.vingerafdruk == f"{APP_ID}:actie_afwijking:{doel}" and afw.meldt_elke_keer is True
    assert afw.details["reden"] == "readback_wijkt_af" and afw.details["request_id"] == rid
    ok = actie("action.run.succeeded", uitkomst="uitgevoerd")
    assert ok and ok.rol == "herstel" and ok.vingerafdruk == afw.vingerafdruk  # sluit hetzelfde incident

    onb = actie("action.run.failed", uitkomst="onbekend", reden="executor_onbereikbaar")
    assert onb and (onb.rol, onb.soort, onb.ernst) == ("probleem", "actie.uitkomst_onbekend", "waarschuwing")
    assert onb.vingerafdruk == f"{APP_ID}:actie_onbekend:{rid}" and onb.vingerafdruk != afw.vingerafdruk
    klaar = actie("action.outcome.clarified", ("action_request", rid), uitkomst="mislukt")
    assert klaar and klaar.rol == "herstel" and klaar.vingerafdruk == onb.vingerafdruk

    # Een nette weigering of een mislukte aanroep (toestand onveranderd) is geen incident: dat staat in de audit.
    for uitkomst in ("mislukt", "geweigerd", ""):
        assert actie("action.run.failed", uitkomst=uitkomst) is None
    # Alleen de Hub zelf mag dit melden: hetzelfde event van een andere app raakt deze regel niet.
    vreemd = classify(
        ev("mediaguard", "action.run.failed", {**basis, "uitkomst": "afwijking"}, ("action_target", doel))
    )
    assert vreemd is None or vreemd.soort != "actie.afwijking"


def test_actie_afwijking_noemt_de_stop_alleen_als_de_executor_hem_meldt() -> None:
    """S-P2-040 (R-TECH, vervolgpunt van R-VEILIG): titel en samenvatting van ``actie.afwijking`` zeggen "executor
    gestopt" alleen als het event ``gestopt`` echt true heeft. Na ophelderen kan de executor al zijn vrijgegeven
    (``false``), of hij meldde niets; een andere waarde dan ja/nee telt als niets."""
    doel = "app:my-house"
    basis = {"request_id": "0d6b7c0e-6f2f-4f65-9a52-0d2f0d3f8a11", "action_id": "app.restart", "doel": doel}

    def afwijking(**meer: Any) -> Any:
        payload = {**basis, "uitkomst": "afwijking", "reden": "staat_verschilt", **meer}
        return classify(ev(APP_ID, "action.run.failed", payload, ("action_target", doel), stroom="outbox"))

    gestopt = afwijking(gestopt=True)
    assert gestopt and gestopt.titel == f"Afwijking na app.restart op {doel}: executor gestopt", gestopt
    assert "voert niets meer uit tot een beheerder hem" in gestopt.samenvatting
    for meer, tekst in (
        ({"gestopt": False}, "meldde dat hij niet (meer) gestopt is"),
        ({}, "Of de executor gestopt is, meldde hij niet"),
        ({"gestopt": "ja"}, "Of de executor gestopt is, meldde hij niet"),
        ({"gestopt": 1}, "Of de executor gestopt is, meldde hij niet"),
    ):
        s = afwijking(**meer)
        assert s and s.titel == f"Afwijking na app.restart op {doel}", (meer, s)
        assert "gestopt" not in s.titel and tekst in s.samenvatting, (meer, s.samenvatting)
        assert (s.soort, s.ernst, s.vingerafdruk) == ("actie.afwijking", "kritiek", gestopt.vingerafdruk), s


@pytest.mark.parametrize(
    ("status", "vorige", "reeks", "rol"),
    [
        ("unknown", 0, 1, None),
        ("down", 1, 2, None),
        ("unknown", 2, 3, "probleem"),
        ("down", 2, 3, "probleem"),
        ("down", 3, 3, None),
        ("healthy", 2, 0, None),
        ("healthy", 3, 0, "herstel"),
        ("degraded", 2, 0, None),
    ],
)
def test_adapterincident_na_drie_opeenvolgende_metingen(status: str, vorige: int, reeks: int, rol: str | None) -> None:
    from hub.incidents import rules

    assert rules.adapter_health_transition(vorige, status) == (reeks, rol)


def test_containerstop_meldt_onbekende_dienstgezondheid_van_de_juiste_app() -> None:
    entity = ("catalog_app", "proef-instantie")
    probleem = ev(APP_ID, "monitoring.container.stopped", {"app_id": "mediaguard"}, entity, "outbox")
    herstel = ev(APP_ID, "monitoring.container.running", {"app_id": "mediaguard"}, entity, "outbox")
    geopend, gesloten = classify(probleem), classify(herstel)
    assert (
        geopend and geopend.rol == "probleem" and geopend.details == {"status": "unknown", "runtime_staat": "STOPPED"}
    )
    assert gesloten and gesloten.rol == "herstel" and gesloten.vingerafdruk == geopend.vingerafdruk
    assert gesloten.details["status"] == "unknown" and geopend.onderwerp_id == entity[1]
    assert classify(ev("vreemde-dienst", probleem.event_type, {}, entity)) is None


@pytest.mark.parametrize(
    ("staat", "status", "was_gemeld", "verwacht"),
    [
        ("STOPPED", "down", False, "monitoring.container.stopped"),
        ("STOPPED", "down", True, None),
        ("STOPPED", "unknown", False, None),
        ("DEPLOYING", "degraded", True, None),
        ("RUNNING", "unknown", True, None),
        ("RUNNING", "healthy", True, "monitoring.container.running"),
        ("RUNNING", "healthy", False, None),
    ],
)
def test_alleen_een_verse_containerstand_meldt_een_overgang(staat, status, was_gemeld, verwacht):
    from unittest.mock import Mock

    from hub.models import CatalogApp
    from hub.monitoring.periodic import _meld_containerstand

    db = Mock()
    app = CatalogApp(id=uuid.uuid4(), app_id="mediaguard")
    runtime = {"soort": "truenas", "staat": staat, "status": status, "observed_at": NOW.isoformat()}
    _meld_containerstand(db, app, {"componenten": [runtime]}, {str(app.id)} if was_gemeld else set())
    if verwacht is None:
        db.add.assert_not_called()
    else:
        (event,) = db.add.call_args.args
        assert (event.event_type, event.entity_id, event.timestamp_utc) == (verwacht, str(app.id), NOW)


def test_adapterincident_signaal_herstel_en_probleem_hebben_dezelfde_vingerafdruk() -> None:
    entity = ("catalog_app", "app-instantie")
    problem = classify(ev(APP_ID, "monitoring.adapter_health.failed", {"app_id": "my_house"}, entity, "outbox"))
    recovery = classify(ev(APP_ID, "monitoring.adapter_health.recovered", {"app_id": "my_house"}, entity, "outbox"))
    assert problem is not None and problem.rol == "probleem"
    assert recovery is not None and recovery.rol == "herstel"
    assert problem.vingerafdruk == recovery.vingerafdruk
    assert classify(ev(APP_ID, "monitoring.adapter_health.failed", {}, ("service", "x"), "outbox")) is None


@pytest.mark.parametrize("status", ["healthy", "degraded", "unknown", "down"])
def test_bestaand_adapterincident_na_herkoppeling_wacht_op_gezonde_meting(status: str) -> None:
    from hub.incidents import rules

    verwacht = (0, "herstel") if status == "healthy" else (3, None)
    assert rules.adapter_health_transition(0, status, incident_active=True) == verwacht


def test_jelly_leon_eventtypes_uit_het_bouwplan() -> None:
    from hub.incidents.rules import JL_BEKEND, JL_INCIDENT

    assert len(JL_BEKEND) == 50  # 4+5+9+15+12+5 uit §10.10
    for typ in JL_INCIDENT:
        sig = classify(ev("jelly-leon", typ, entity=("app", "jelly-leon")))
        assert sig and sig.rol in ("probleem", "herstel") and sig.bron == "jelly-leon"
    assert classify(ev("jelly-leon", "media.watchgroup.degraded")).ernst == "waarschuwing"  # type: ignore[union-attr]
    assert classify(ev("jelly-leon", "media.watchgroup.degraded", {"ernst": "kritiek"})).ernst == "kritiek"  # type: ignore[union-attr]
    lees = classify(ev("jelly-leon", "media.storage.read_failed", {"files": 3}))
    assert lees and lees.ernst == "waarschuwing" and lees.ernst_bron == "hoog"
    probleem = classify(ev("jelly-leon", "media.recommender.degraded", entity=("recommender", "jelly-leon")))
    herstel = classify(ev("jelly-leon", "media.recommender.recovered", entity=("recommender", "jelly-leon")))
    assert probleem and herstel and probleem.vingerafdruk == herstel.vingerafdruk and herstel.rol == "herstel"
    # Bekend maar zonder incident, en onbekende typen (ook met een probleemwoord): nooit een incident.
    for typ in ("media.watchgroup.started", "media.watchgroup.blocked", "media.quality_finding.detected"):
        # (detected zonder hoge ernst en paused zonder mass_orphans: geen incident)
        assert typ in JL_BEKEND and classify(ev("jelly-leon", typ)) is None
    for typ in ("media.nieuw_ding.failed", "media.nieuw_ding.crashed", "media.nieuw_ding.gebeurd"):
        assert typ not in JL_BEKEND and classify(ev("jelly-leon", typ)) is None
    # app.health.changed van de eigen app blijft de algemene regel.
    assert classify(ev("jelly-leon", "app.health.changed", {"status": "down"}, ("app", "jelly-leon")))


def test_jelly_leon_voorwaardelijke_incidenten() -> None:
    gevonden = "media.quality_finding.detected"
    for payload in ({"ernst": "hoog"}, {"severity": "high"}, {"severity": "hoog"}):
        sig = classify(ev("jelly-leon", gevonden, payload))
        assert sig and sig.rol == "probleem" and sig.ernst == "waarschuwing"
    for payload in ({}, {"ernst": "middel"}, {"severity": "low"}, {"ernst": "onzin"}):
        assert classify(ev("jelly-leon", gevonden, payload)) is None
    gepauzeerd = "media.quality_scan.paused"
    assert classify(ev("jelly-leon", gepauzeerd, {"reason": "mass_orphans"}))
    for payload in ({}, {"reason": "manual"}, {"reason": "playback_active"}):
        assert classify(ev("jelly-leon", gepauzeerd, payload)) is None
