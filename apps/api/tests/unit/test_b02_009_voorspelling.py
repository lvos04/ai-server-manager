"""B02-009: verwachtingen zijn zuiver rekenwerk; weinig gegevens geven geen verzonnen datum of getal."""

from datetime import UTC, datetime, timedelta

from hub.monitoring.forecast import MAX_FACTOR, bereken_reeks

NU = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def reeks(uren: int, begin: float, per_dag: float, *, gat: tuple[int, int] | None = None, ruis: float = 0.0):
    out = []
    for h in range(uren):
        if gat and gat[0] <= h < gat[1]:
            continue
        ts = NU - timedelta(hours=uren - 1 - h)
        out.append((ts, begin + per_dag * h / 24 + (ruis if h % 2 else -ruis), 12))
    return out


def test_drie_uur_geen_datum_geen_getal_wel_reden() -> None:
    u = bereken_reeks("pool_vulling", "pool.gebruik", reeks(3, 60, 1), now=NU)
    assert u["reden"] == "te_weinig_gegevens" and u["status"] == "geen_voorspelling"
    assert u["verwachte_datum"] is None and u["verwachte_waarde"] is None
    assert u["huidige_waarde"] == 60 + 2 / 24 and u["periode"] is not None


def test_geen_punten_geen_voorspelling() -> None:
    u = bereken_reeks("opslaggroei", "dataset.gebruikt", [], now=NU)
    assert u["reden"] == "geen_gegevens" and u["huidige_waarde"] is None and u["verwachte_datum"] is None


def test_tussen_24_uur_en_week_alleen_drempel_zonder_datum() -> None:
    u = bereken_reeks("pool_vulling", "pool.gebruik", reeks(72, 80, 5), now=NU)
    assert u["methode"] == "grens_drempel" and u["verwachte_datum"] is None and u["reden"] is None
    assert u["status"] == "let_op"  # 87,5 % >= 85 %
    laag = bereken_reeks("pool_vulling", "pool.gebruik", reeks(72, 40, 1), now=NU)
    assert laag["status"] == "binnen_norm"


def test_lineair_30_dagen_verwachte_datum_binnen_eigen_marge() -> None:
    uren, begin, per_dag = 30 * 24, 40.0, 0.5
    u = bereken_reeks("pool_vulling", "pool.gebruik", reeks(uren, begin, per_dag), now=NU)
    huidig = begin + per_dag * (uren - 1) / 24
    verwacht = NU + timedelta(days=(100 - huidig) / per_dag)
    datum = datetime.fromisoformat(u["verwachte_datum"].replace("Z", "+00:00"))
    assert abs(datum - verwacht) <= timedelta(hours=6)
    assert u["methode"] == "lineaire_trend_naar_grens" and u["zekerheid"] == "hoog"
    assert u["periode"]["van"].endswith("Z") and u["periode"]["tot"].endswith("Z")  # UTC met tijdzone (V-056)
    assert u["aantal_meetpunten"] == uren * 12 and u["status"] == "binnen_norm"  # 100 % pas na ~ 80 dagen


def test_gat_van_een_dag_verlaagt_zekerheid() -> None:
    volledig = bereken_reeks("pool_vulling", "pool.gebruik", reeks(30 * 24, 40, 0.5), now=NU)
    met_gat = bereken_reeks("pool_vulling", "pool.gebruik", reeks(30 * 24, 40, 0.5, gat=(300, 325)), now=NU)
    assert volledig["zekerheid"] == "hoog" and met_gat["zekerheid"] == "laag"


def test_naderende_grens_geeft_verwachting_en_onterecht_verhoogt_drempel() -> None:
    invoer = reeks(14 * 24, 60, 2.0)  # 60 -> ~88 %: grens over ~6 dagen
    assert bereken_reeks("pool_vulling", "pool.gebruik", invoer, now=NU)["status"] == "verwacht"
    ver = bereken_reeks("pool_vulling", "pool.gebruik", reeks(14 * 24, 20, 0.3), now=NU)
    assert ver["status"] == "binnen_norm" and ver["verwachte_datum"] is not None
    strak = reeks(14 * 24, 60, 1.0)  # grens over ~ 26 dagen: binnen 30, buiten 30/1,25
    assert bereken_reeks("pool_vulling", "pool.gebruik", strak, now=NU)["status"] == "verwacht"
    assert bereken_reeks("pool_vulling", "pool.gebruik", strak, now=NU, factor=MAX_FACTOR)["status"] == "binnen_norm"
    assert bereken_reeks("pool_vulling", "pool.gebruik", strak, now=NU, factor=99)["drempelfactor"] == MAX_FACTOR


def test_dalende_reeks_geeft_geen_datum() -> None:
    u = bereken_reeks("pool_vulling", "pool.gebruik", reeks(10 * 24, 70, -1), now=NU)
    assert u["verwachte_datum"] is None and u["status"] == "binnen_norm"


def test_opslaggroei_per_dataset() -> None:
    u = bereken_reeks("opslaggroei", "dataset.gebruikt", reeks(14 * 24, 1000, 50), now=NU)
    assert u["methode"] == "lineaire_groei_per_dag" and abs(u["groei_per_dag"] - 50) < 0.5
    assert u["status"] == "let_op"  # +1500 op ~1650 = ruim 20 %
    kort = bereken_reeks("opslaggroei", "dataset.gebruikt", reeks(72, 1000, 50), now=NU)
    assert kort["verwachte_datum"] is None and kort["verwachte_waarde"] is None


def test_backup_verloopt_met_de_klok() -> None:
    u = bereken_reeks("backup_verlopen", "backup.leeftijd", reeks(8 * 24, 0, 1.0), now=NU, grens=14.0)
    assert u["methode"] == "backup_leeftijd_klok" and u["status"] == "verwacht"
    datum = datetime.fromisoformat(u["verwachte_datum"].replace("Z", "+00:00"))
    assert abs(datum - (NU + timedelta(days=14 - u["huidige_waarde"]))) < timedelta(minutes=1)
    assert bereken_reeks("backup_verlopen", "backup.leeftijd", reeks(72, 6, 0), now=NU)["status"] == "let_op"


def test_foutengolf_en_afwijkend_verbruik() -> None:
    rustig = [(t, 1.0 + (0.1 if i % 2 else -0.1), 12) for i, (t, _, _) in enumerate(reeks(10 * 24, 0, 0))]
    golf = [*rustig[:-3], *[(t, 40.0, 12) for t, _, _ in rustig[-3:]]]
    assert bereken_reeks("foutengolf", "fouten.aantal", golf, now=NU)["status"] == "let_op"
    assert bereken_reeks("foutengolf", "fouten.aantal", rustig, now=NU)["status"] == "binnen_norm"
    hoog = [*rustig[:-3], *[(t, 95.0, 12) for t, _, _ in rustig[-3:]]]  # ook boven de absolute drempel (90 %)
    cpu = bereken_reeks("verbruik_afwijkend", "cpu.gebruik", hoog, now=NU)
    assert cpu["methode"] == "afwijking_van_weekbasislijn" and cpu["status"] == "let_op"
    geheugen_laag = [(t, 50.0 if i < len(rustig) - 3 else 2.0, 12) for i, (t, _, _) in enumerate(rustig)]
    assert bereken_reeks("verbruik_afwijkend", "geheugen.beschikbaar_pct", geheugen_laag, now=NU)["status"] == "let_op"


def test_vlakke_reeks_met_minuscule_variatie_geeft_geen_let_op() -> None:
    vlak = [(t, 20.0, 12) for t, _, _ in reeks(10 * 24, 0, 0)]
    cpu = [*vlak[:-3], *[(t, 20.5, 12) for t, _, _ in vlak[-3:]]]
    assert bereken_reeks("verbruik_afwijkend", "cpu.gebruik", cpu, now=NU)["status"] == "binnen_norm"
    nul = [(t, 0.0, 12) for t, _, _ in vlak]
    een_fout = [*nul[:-3], *[(t, 0.34, 12) for t, _, _ in nul[-3:]]]
    assert bereken_reeks("foutengolf", "fouten.aantal", een_fout, now=NU)["status"] == "binnen_norm"


def test_twee_punten_op_acht_dagen_geven_geen_datum() -> None:
    twee = [(NU - timedelta(days=8), 50.0, 12), (NU, 60.0, 12)]
    uit = bereken_reeks("pool_vulling", "pool.gebruik", twee, now=NU, grens=100.0)
    assert uit["verwachte_datum"] is None and uit["status"] == "binnen_norm"
