"""Beheerbewijs verloopt bij een andere instantie of digest, ook bij gelijkblijvende appnaam."""

from datetime import timedelta

from hub.catalog.beheer import beheerstand
from hub.models import CatalogApp
from hub.timeutil import iso, utcnow


def test_installatieregistratie_hoort_bij_de_huidige_inventaris() -> None:
    nu = utcnow()
    digest = "sha256:" + "1" * 64
    row = CatalogApp(
        aanwezig=True,
        eerst_gezien=nu,
        laatst_gezien=nu,
        image_repository="voorbeeld/proef",
        image_digest=digest,
        bron={},
        appstore={},
    )
    registratie = {"bevestigd_op": iso(nu - timedelta(minutes=1)), "digests": [f"voorbeeld/proef@{digest}"]}
    assert beheerstand(row, registratie, nu) == {"status": "managed", "observed_at": iso(nu)}
    row.image_digest = "sha256:" + "2" * 64
    assert beheerstand(row, registratie, nu) is None
    row.image_digest = digest
    row.bron = {"identiteit_sinds": iso(nu)}
    assert beheerstand(row, registratie, nu) is None


def test_adoptie_vraagt_een_geldige_bevestiging_na_de_identiteitsgrens() -> None:
    nu = utcnow()
    gisteren = nu - timedelta(days=1)
    adoptie = {"status": "adopted", "observed_at": iso(nu), "adopted_at": iso(gisteren)}
    row = CatalogApp(
        aanwezig=True,
        eerst_gezien=gisteren - timedelta(days=1),
        laatst_gezien=nu,
        appstore={"adoptie": adoptie},
        bron={},
    )
    assert beheerstand(row, None, nu) == {"status": "adopted", "observed_at": iso(nu)}
    row.bron = {"identiteit_sinds": iso(nu - timedelta(hours=1))}
    assert beheerstand(row, None, nu) is None
    for op in (None, "vrij veld", iso(nu + timedelta(hours=1))):
        row.appstore = {"adoptie": {**adoptie, "adopted_at": op}}
        assert beheerstand(row, None, nu) is None
