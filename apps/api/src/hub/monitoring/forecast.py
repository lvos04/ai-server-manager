"""Voorspellend onderhoud (B02-009): zuiver rekenwerk op de bestaande tijdreeksen, geen taalmodel.

Regels voor weinig gegevens (uurgemiddelden uit ``metric_rollup``):
- < 24 uur historie: GEEN voorspelling (geen datum, geen getal), alleen de huidige waarde en ``te_weinig_gegevens``.
- 24 uur tot 7 dagen: eenvoudige drempel op de huidige waarde (``*_drempel``), nooit een datum.
- >= 7 dagen: basislijn (lineaire trend of afwijking van de eigen basislijn); pas dan een datum.
- Gaten verlagen de zekerheid; een bron in storing (verouderde reeks) geeft geen nieuwe verwachting: de laatst
  bewaarde wordt als verouderd getoond.
Terugkoppeling "onterecht" staat als auditgebeurtenis (geen migratie) en verhoogt de drempel van die reeks binnen
vaste grenzen (``MAX_FACTOR``); het risicobeleid wordt hier nooit gelezen of gewijzigd.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hub import audit
from hub.config import Settings
from hub.errors import HubError
from hub.models import AuditEvent, HubSetting, MetricRollup, MetricSeries, Notification, NotificationChannel
from hub.timeutil import iso, utcnow

OPSLAG_SLEUTEL = "voorspellingen"
ONTERECHT_ACTIE = "monitoring.voorspelling.onterecht"
UUR = 3600
MIN_UUR, WEEK_UUR = 24, 7 * 24
VENSTER = timedelta(days=30)
HORIZON_DAGEN = 30.0  # een datum verder dan dit (of dan een jaar) is geen waarschuwing
MIN_PUNTEN_TREND = 24  # lineaire trend met datum pas bij minstens 24 uurpunten (geen datum uit twee punten)
MIN_SD_REL = 0.05  # ruisvloer: sd >= 5 % van de basislijn, nooit < 0,5
MAX_FACTOR, STAP_FACTOR = 2.0, 0.25  # elke "onterecht" +25 %, nooit meer dan het dubbele
FEEDBACK_VENSTER = timedelta(days=90)
ZEKERHEID = ("laag", "middel", "hoog")

# soort -> metrieken en rekenregel. grens: tijd tot de grens; groei: toename per dag; golf: afwijking van de basislijn.
SOORTEN: dict[str, dict[str, Any]] = {
    "pool_vulling": {"metrieken": ("pool.gebruik",), "type": "grens", "grens": 100.0, "niveau": 0.85},
    "opslaggroei": {"metrieken": ("dataset.gebruikt",), "type": "groei", "relatief": 0.2},
    "foutengolf": {"metrieken": ("fouten.aantal",), "type": "golf", "richting": 1, "vast": 5.0, "z": 3.0},
    "backup_verlopen": {"metrieken": ("backup.leeftijd",), "type": "grens", "grens": 7.0, "niveau": 0.85},
    "verbruik_afwijkend": {
        "metrieken": ("cpu.gebruik", "geheugen.beschikbaar_pct"),
        "type": "golf",
        "z": 3.0,
        "per_metriek": {"cpu.gebruik": (1, 90.0), "geheugen.beschikbaar_pct": (-1, 10.0)},
    },
}


def _kans(punten: list[tuple[datetime, float, int]]) -> tuple[float, float, float]:
    """Lineaire kleinste kwadraten in dagen: (helling per dag, intercept, r²)."""
    t0 = punten[0][0]
    xs = [(p[0] - t0).total_seconds() / 86400 for p in punten]
    ys = [p[1] for p in punten]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0:
        return 0.0, my, 0.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    a = sxy / sxx
    r2 = 0.0 if syy == 0 else (sxy * sxy) / (sxx * syy)
    return a, my - a * mx, r2


def _zekerheid(basis: str, gat_uur: float) -> str:
    rang = ZEKERHEID.index(basis)
    if gat_uur >= 24:
        rang = 0
    elif gat_uur > 6:
        rang = min(rang, 1)
    return ZEKERHEID[rang]


def bereken_reeks(
    soort: str,
    metriek: str,
    punten: list[tuple[datetime, float, int]],
    *,
    now: datetime,
    factor: float = 1.0,
    grens: float | None = None,
) -> dict[str, Any]:
    """Eén verwachting uit uurgemiddelden ``(bucket, gemiddelde, aantal)``, oplopend op tijd. Zuivere functie."""
    cfg = SOORTEN[soort]
    factor = min(max(factor, 1.0), MAX_FACTOR)
    uit: dict[str, Any] = {
        "soort": soort,
        "metriek": metriek,
        "methode": None,
        "periode": None,
        "aantal_meetpunten": sum(p[2] for p in punten),
        "zekerheid": "laag",
        "huidige_waarde": punten[-1][1] if punten else None,
        "status": "geen_voorspelling",
        "reden": "te_weinig_gegevens",
        "verwachte_datum": None,
        "verwachte_waarde": None,
        "drempelfactor": factor,
        "verouderd": False,
    }
    if not punten:
        uit["reden"] = "geen_gegevens"
        return uit
    van, tot = punten[0][0], punten[-1][0]
    uit["periode"] = {"van": iso(van), "tot": iso(tot)}
    uren = (tot - van).total_seconds() / UUR + 1
    if uren < MIN_UUR:  # geen datum en geen getal verzinnen
        uit["methode"] = "alleen_huidige_waarde"
        return uit
    gat = max((b[0] - a[0]).total_seconds() / UUR - 1 for a, b in pairwise(punten)) if len(punten) > 1 else 0
    huidig = punten[-1][1]
    uit["reden"] = None
    kort = uren < WEEK_UUR
    if cfg["type"] == "grens":
        g = grens if grens is not None else cfg["grens"]
        if kort:
            uit.update(methode="grens_drempel", zekerheid=_zekerheid("middel", gat))
            hoog = huidig >= min(cfg["niveau"] * factor, 0.99) * g
            uit["status"] = "let_op" if hoog else "binnen_norm"
            return uit
        a, _, r2 = _kans(punten)
        basis = "hoog" if r2 >= 0.9 and uren >= 14 * 24 else "middel" if r2 >= 0.5 else "laag"
        uit.update(methode="lineaire_trend_naar_grens", zekerheid=_zekerheid(basis, gat))
        if len(punten) < MIN_PUNTEN_TREND and metriek != "backup.leeftijd":  # te weinig punten: geen datum
            uit.update(status="binnen_norm", reden="te_weinig_gegevens_voor_trend")
            if huidig >= g:
                uit.update(status="let_op", verwachte_datum=iso(now), verwachte_waarde=g)
            return uit
        if metriek == "backup.leeftijd":  # leeftijd groeit één dag per dag: de trend is de klok zelf
            a = 1.0
            uit["methode"] = "backup_leeftijd_klok"
        dagen = (g - huidig) / a if a > 1e-9 else math.inf
        uit["status"] = "binnen_norm"
        if huidig >= g:
            uit.update(status="let_op", verwachte_datum=iso(now), verwachte_waarde=g)
        elif dagen <= 365:
            uit.update(verwachte_datum=iso(now + timedelta(days=dagen)), verwachte_waarde=g)
            if dagen <= HORIZON_DAGEN / factor:
                uit["status"] = "verwacht"
        return uit
    if cfg["type"] == "groei":
        if kort:
            uit.update(methode="groei_alleen_huidig", reden="te_weinig_gegevens_voor_trend", status="geen_voorspelling")
            return uit
        a, _, r2 = _kans(punten)
        basis = "hoog" if r2 >= 0.9 and uren >= 14 * 24 else "middel" if r2 >= 0.5 else "laag"
        prognose = huidig + a * HORIZON_DAGEN
        uit.update(
            methode="lineaire_groei_per_dag",
            zekerheid=_zekerheid(basis, gat),
            groei_per_dag=a,
            verwachte_waarde=prognose,
            verwachte_datum=iso(now + timedelta(days=HORIZON_DAGEN)),
            status="binnen_norm",
        )
        if huidig > 0 and a * HORIZON_DAGEN / huidig >= cfg["relatief"] * factor:
            uit["status"] = "let_op"
        return uit
    richting, vast = cfg.get("per_metriek", {}).get(metriek, (cfg.get("richting", 1), cfg.get("vast", 0.0)))
    recent = [p[1] for p in punten if p[0] > tot - timedelta(hours=3)]
    nu = sum(recent) / len(recent)
    uit["huidige_waarde"] = nu
    if kort:
        uit.update(methode="afwijking_drempel", zekerheid=_zekerheid("middel", gat))
        boven = nu * richting >= vast * richting * (factor if richting > 0 else 1 / factor)
        uit["status"] = "let_op" if boven else "binnen_norm"
        return uit
    basis_w = [p[1] for p in punten if p[0] <= tot - timedelta(hours=3)]
    gem = sum(basis_w) / len(basis_w)
    sd = math.sqrt(sum((w - gem) ** 2 for w in basis_w) / len(basis_w))
    sd = max(sd, MIN_SD_REL * abs(gem), 0.5)
    z = (nu - gem) * richting / sd
    boven_vast = nu * richting >= vast * richting * (factor if richting > 0 else 1 / factor)
    uit.update(
        methode="afwijking_van_weekbasislijn",
        zekerheid=_zekerheid("hoog" if uren >= 14 * 24 else "middel", gat),
        basislijn=gem,
        afwijking_z=z,
        status="let_op" if z >= cfg["z"] * factor and boven_vast else "binnen_norm",
    )
    return uit


def drempelfactor(db: Session, sleutel: str, now: datetime) -> float:
    n = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.action == ONTERECHT_ACTIE,
            AuditEvent.target_id == sleutel[:128],
            AuditEvent.at >= now - FEEDBACK_VENSTER,
        )
    )
    return min(1.0 + STAP_FACTOR * (n or 0), MAX_FACTOR)


def _punten(db: Session, s: MetricSeries, now: datetime) -> list[tuple[datetime, float, int]]:
    rows = db.scalars(
        select(MetricRollup)
        .where(MetricRollup.series_id == s.id, MetricRollup.resolutie == UUR, MetricRollup.bucket >= now - VENSTER)
        .order_by(MetricRollup.bucket)
    )
    return [(r.bucket, r.som / r.n, r.n) for r in rows if r.n]


def lees(db: Session) -> dict[str, Any]:
    row = db.get(HubSetting, OPSLAG_SLEUTEL)
    return dict(row.waarde or {}) if row is not None else {}


def _bewaar(db: Session, waarde: dict[str, Any], now: datetime) -> None:
    row = db.get(HubSetting, OPSLAG_SLEUTEL, with_for_update=True)
    if row is None:
        db.add(HubSetting(sleutel=OPSLAG_SLEUTEL, waarde=waarde, gewijzigd_op=now, gewijzigd_door="system:hub"))
    else:
        row.waarde, row.gewijzigd_op, row.gewijzigd_door = waarde, now, "system:hub"
    db.flush()


def _melden(db: Session, uit: dict[str, Any], now: datetime) -> int:
    """Proactieve melding via het bestaande meldingenpad (kanalen en wachtrij van de alerts); één per reeks per week."""
    if uit["status"] not in ("verwacht", "let_op") or uit["verouderd"]:
        return 0
    iso_week = now.isocalendar()
    key = f"voorspelling:{uit['sleutel']}:{iso_week.year}-{iso_week.week}"[:255]
    titel = f"Voorspelling: {uit['soort'].replace('_', ' ')} ({uit['onderwerp_id']})"[:160]
    tekst = (
        f"{uit['metriek']} nu {uit['huidige_waarde']:.1f} {uit['eenheid']}; methode {uit['methode']}, "
        f"zekerheid {uit['zekerheid']}, {uit['aantal_meetpunten']} meetpunten"
        + (f", verwacht rond {uit['verwachte_datum']}" if uit.get("verwachte_datum") else "")
        + ". Onterecht? Markeer de verwachting in de Hub."
    )[:2000]
    made = 0
    for ch in db.scalars(select(NotificationChannel).where(NotificationChannel.ingeschakeld.is_(True))):
        if ch.min_ernst not in ("info", "waarschuwing"):
            continue
        if db.scalar(
            select(Notification.id).where(Notification.kanaal_id == ch.id, Notification.dedupe_sleutel == key)
        ):
            continue
        db.add(
            Notification(
                kanaal_id=ch.id,
                dedupe_sleutel=key,
                bron="voorspelling",
                soort="bericht",
                ernst="waarschuwing",
                titel=titel,
                bericht=tekst,
                status="wachtrij",
                volgende_poging_op=now,
                aangemaakt_op=now,
            )
        )
        made += 1
    db.flush()
    return made


def ververs(db: Session, settings: Settings, *, now: datetime | None = None) -> dict[str, Any]:
    """Alle verwachtingen opnieuw berekenen en bewaren; reeksen in storing houden hun oude verwachting (verouderd)."""
    now = now or utcnow()
    oud = lees(db).get("uitkomsten", {})
    nieuw: dict[str, Any] = {}
    meldingen = 0
    metrieken = {m: s for s, c in SOORTEN.items() for m in c["metrieken"]}
    for s in db.scalars(
        select(MetricSeries).where(MetricSeries.metriek.in_(list(metrieken))).order_by(MetricSeries.id)
    ):
        soort = metrieken[s.metriek]
        sleutel = f"{soort}|{s.sleutel}"[:255]
        storing = s.laatste_op is None or (now - s.laatste_op).total_seconds() > settings.alert_stale_seconds
        if storing:
            vorig = oud.get(sleutel)
            if vorig is not None:
                nieuw[sleutel] = {**vorig, "verouderd": True, "reden": "bron_in_storing"}
            else:
                nieuw[sleutel] = {**bereken_reeks(soort, s.metriek, [], now=now), "reden": "bron_in_storing"}
        else:
            max_dagen = (s.labels or {}).get("max_dagen")
            grens = float(max_dagen) if isinstance(max_dagen, int | float) and max_dagen > 0 else None
            nieuw[sleutel] = bereken_reeks(
                soort, s.metriek, _punten(db, s, now), now=now, factor=drempelfactor(db, sleutel, now), grens=grens
            )
        nieuw[sleutel].update(
            sleutel=sleutel,
            onderwerp_type=s.onderwerp_type,
            onderwerp_id=s.onderwerp_id,
            eenheid=s.eenheid,
            reeksen=[{"id": s.id, "sleutel": s.sleutel, "bron": s.bron}],
        )
        nieuw[sleutel].setdefault("berekend_op", iso(now))
        if not storing:
            nieuw[sleutel]["berekend_op"] = iso(now)
        if not storing:
            meldingen += _melden(db, nieuw[sleutel], now)
    _bewaar(db, {"uitkomsten": nieuw, "berekend_op": iso(now)}, now)
    return {"verwachtingen": len(nieuw), "meldingen": meldingen}


def lijst(db: Session) -> dict[str, Any]:
    data = lees(db)
    items = sorted(data.get("uitkomsten", {}).values(), key=lambda u: u["sleutel"])
    return {"items": items, "berekend_op": data.get("berekend_op")}


def markeer_onterecht(
    db: Session, sleutel: str, actor: str, reden: str | None, now: datetime | None = None
) -> dict[str, Any]:
    now = now or utcnow()
    if sleutel not in lees(db).get("uitkomsten", {}):
        raise HubError(404, "niet_gevonden", "Onbekende verwachting.")
    audit.record(
        db,
        actor_type="user",
        actor_id=actor,
        action=ONTERECHT_ACTIE,
        target_type="voorspelling",
        target_id=sleutel,
        details={"reden": (reden or "")[:300]},
    )
    db.flush()
    return {"sleutel": sleutel, "drempelfactor": drempelfactor(db, sleutel, now)}
