"""Update- en rollbackcentrum (B01-010, EX15, EX48): overzicht, versiebewaking en weigeringen in de dienstlaag.

Bouwt voort op P2 (beleid, pre-update-gate, executor); hier komt alleen het overzicht en de extra controles bij. De
bron is de catalogus van appstore-en-fork zoals de Hub die al synchroniseert (``CatalogApp.appstore``); er gaat niets
naar internet. Niets hier voert iets uit: een plan is een berekening, het voorstel loopt via ``/api/v1/actions``.
Alle weigeringen zitten in deze functies, dus ook een directe route-aanroep komt er niet omheen (V-055).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from asm_policy.checkpoint import CHECKPOINT_MAX_SECONDEN
from asm_policy.engine import classify, herken_app, recognize_all
from sqlalchemy import select
from sqlalchemy.orm import Session

from hub.actions.beleid import get_policy
from hub.actions.blokkades import ex15
from hub.errors import HubError
from hub.models import ActionRequest, CatalogApp, Herstelpunt
from hub.timeutil import iso, utcnow

GEZONDHEIDSVENSTER_S = 900
ONDERBREKING_ONBEKEND = "onbekend"


def _doel(db: Session, runtime_id: str) -> CatalogApp:
    app = db.scalar(select(CatalogApp).where(CatalogApp.runtime_id == runtime_id, CatalogApp.aanwezig.is_(True)))
    if app is None:
        raise HubError(404, "app_onbekend", "De app is niet aanwezig in de catalogus.")
    return app


def _images(app: CatalogApp) -> list[str]:
    """Alle bekende images als ``repository[:tag][@digest]``, in de vorm die ``catalog/discovery.py`` schrijft;
    ``image`` is alleen een achterwaartse fallback."""
    uit: list[str] = []
    for i in app.images:
        if not isinstance(i, dict):
            continue
        if isinstance(i.get("repository"), str) and i["repository"]:
            uit.append(
                i["repository"]
                + (f":{i['tag']}" if i.get("tag") else "")
                + (f"@{i['digest']}" if i.get("digest") else "")
            )
        elif isinstance(i.get("image"), str):
            uit.append(i["image"])
    return uit or ([app.image_repository] if app.image_repository else [])


def _classify(app: CatalogApp, actie: str) -> Any:
    policy = get_policy()
    herkend = herken_app(
        policy,
        app.naam,
        {"metadata": {"name": app.app_id}, "active_workloads": {"images": _images(app)}},
        catalogus=app.app_id,
    )
    return classify(
        policy,
        action_id=actie,
        target={"app_id": app.runtime_id},
        parameters={},
        actor_type="user",
        herkend_als=herkend,
    )


def bescherming(app: CatalogApp, actie: str) -> dict[str, str] | None:
    """De eerste beschermregel uit ``policy/apps.yaml`` die ``actie`` voor deze app verbiedt, of ``None``."""
    policy = get_policy()
    herkend = set(recognize_all(policy, app.naam, _images(app), catalogus=app.app_id))
    herkend |= set(recognize_all(policy, app.runtime_id))
    for b in policy.beschermd:
        if b.app in herkend and (b.acties is None or actie in b.acties):
            return {"code": b.code, "reden": b.reden_nl}
    if blok := _classify(app, actie).blokkades:  # o.a. doel_niet_herkenbaar: een gestopte Custom App zonder image
        return {"code": blok[0].code, "reden": blok[0].reden_nl}
    return None


def _weiger_beschermd(app: CatalogApp, actie: str) -> None:
    if (b := bescherming(app, actie)) is not None:
        raise HubError(403, b["code"], b["reden"], {"app": app.runtime_id, "actie": actie})


def _versies(app: CatalogApp) -> dict[str, Any]:
    v = (app.appstore or {}).get("versies")
    return v if isinstance(v, dict) else {}


def _schema(info: Any) -> str:
    """``ja`` | ``nee`` | ``onbekend`` uit het upgradeblok van het manifest; alles wat niet exact klopt is onbekend."""
    up = info.get("upgrade") if isinstance(info, dict) else None
    mig = up.get("migrations") if isinstance(up, dict) else None
    return {True: "ja", False: "nee"}.get(mig, "onbekend") if isinstance(mig, bool) else "onbekend"


def _tag_terug_veilig(info: Any) -> bool:
    up = info.get("upgrade") if isinstance(info, dict) else None
    return isinstance(up, dict) and up.get("migrations") is False and up.get("tag_only_rollback_safe") is True


def _afgekeurd(bron: dict[str, Any], info: Any) -> bool:
    return (
        bron.get("manifest_geldig") is False
        or bron.get("entry_status") not in (None, "valid")
        or (isinstance(info, dict) and info.get("afgekeurd") is True)
    )


def _vt(v: Any) -> tuple[int, ...] | None:
    """Versie als getallentuple (``v2.0``, ``2.0@sha256:…`` en hoofdletters genormaliseerd); ``None`` als er geen
    zuivere numerieke ordening is. shortcut: alleen punt-gescheiden getallen, geen pre-release; later semver."""
    t = str(v or "").split("@", 1)[0].strip().lower().removeprefix("v")
    if not re.fullmatch(r"\d+(\.\d+)*", t):
        return None
    n = [int(x) for x in t.split(".")]
    while len(n) > 1 and n[-1] == 0:
        n.pop()
    return tuple(n)


def versiestand(app: CatalogApp) -> dict[str, Any]:
    """Versiebewaking per app. Onbereikbare of ontbrekende catalogus is ``onbekend``, nooit ``geen_updates``."""
    bron = app.appstore or {}
    geinstalleerd = {"tag": app.image_tag, "digest": app.image_digest}
    basis = {"geinstalleerd": geinstalleerd, "bron": "appstore-en-fork (catalogus van de Hub)"}
    if bron.get("status") != "gekoppeld" or not bron.get("laatste_versie"):
        reden = str(bron.get("reden") or bron.get("status") or "catalogus_niet_gelezen")
        return {**basis, "status": "onbekend", "reden": reden, "beschikbaar": None}
    nieuw = str(bron["laatste_versie"])
    info = _versies(app).get(nieuw)
    if _afgekeurd(bron, info):
        return {**basis, "status": "geen_aanbod", "reden": "versie_afgekeurd", "beschikbaar": None}
    nu, oud = _vt(nieuw), _vt(app.image_tag)
    if nu is None or oud is None:
        return {**basis, "status": "onbekend", "reden": "versies_niet_vergelijkbaar", "beschikbaar": None}
    if nu == oud:
        return {**basis, "status": "geen_updates", "reden": None, "beschikbaar": None}
    if nu < oud:  # nooit een downgrade als update aanbieden (EX15)
        return {**basis, "status": "geen_updates", "reden": "nieuwer_dan_catalogus", "beschikbaar": None}
    info = info if isinstance(info, dict) else {}
    return {
        **basis,
        "status": "update_beschikbaar",
        "reden": None,
        "beschikbaar": {
            "versie": nieuw,
            "versieverschil": f"{app.image_tag or 'onbekend'} → {nieuw}",
            "samenvatting": info.get("samenvatting"),
            "schema_change": _schema(info),
            "verwachte_onderbreking_s": info.get("onderbreking_s", ONDERBREKING_ONBEKEND),
            "herkomst": {
                "image": info.get("image"),
                "digest": info.get("digest"),
                "bron_commit": info.get("bron_commit"),
                "manifest_sha256": bron.get("manifest_sha256"),
            },
        },
    }


def herstelpunten(db: Session, app: CatalogApp, *, now: datetime | None = None) -> list[dict[str, Any]]:
    nu = now or utcnow()
    rijen = db.scalars(
        select(Herstelpunt).where(Herstelpunt.app == app.runtime_id).order_by(Herstelpunt.gemaakt_op.desc()).limit(20)
    )
    return [
        {
            "id": str(h.id),
            "checkpoint_id": h.checkpoint_id,
            "gemaakt_op": iso(h.gemaakt_op),
            "snapshot": h.snapshot,
            "db_export": h.db_export,
            "status": h.status,
            "reden": h.reden,
            "telt": h.status == "geverifieerd"
            and h.reden is None
            and timedelta(0) <= nu - h.gemaakt_op <= timedelta(seconds=CHECKPOINT_MAX_SECONDEN),
        }
        for h in rijen
    ]


def _beleid(app: CatalogApp, actie: str) -> dict[str, Any]:
    c = _classify(app, actie)
    return {
        "risk_class": c.risk_class,
        "goedkeuring_nodig": c.requires_approval,
        "requires_backup": c.requires_backup,
        "blokkades": [b.as_dict() for b in c.blokkades],
    }


def _rij(db: Session, app: CatalogApp, now: datetime | None = None) -> dict[str, Any]:
    stand = versiestand(app)
    out: dict[str, Any] = {"app": app.runtime_id, "naam": app.naam, "versie": stand}
    acties = {}
    for actie in ("app.update", "app.rollback"):
        b = bescherming(app, actie)
        acties[actie] = {"toegestaan": b is None, "reden": b["reden"] if b else None, "code": b["code"] if b else None}
    out["acties"] = acties
    out["beschermd"] = any(not a["toegestaan"] for a in acties.values())
    return out


def overzicht(db: Session) -> dict[str, Any]:
    apps = db.scalars(select(CatalogApp).where(CatalogApp.aanwezig.is_(True)).order_by(CatalogApp.runtime_id))
    return {"items": [_rij(db, a) for a in apps], "observed_at": iso(utcnow())}


def detail(db: Session, runtime_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    app = _doel(db, runtime_id)
    return {
        **_rij(db, app),
        "herstelpunten": herstelpunten(db, app, now=now),
        "beleid": {a: _beleid(app, a) for a in ("app.update", "app.rollback")},
        "observed_at": iso(utcnow()),
    }


def updateplan(db: Session, runtime_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    app = _doel(db, runtime_id)
    _weiger_beschermd(app, "app.update")
    stand = versiestand(app)
    if stand["status"] != "update_beschikbaar":
        raise HubError(409, "geen_update_aangeboden", "Er is geen update om aan te bieden.", {"versie": stand})
    punten = herstelpunten(db, app, now=now)
    if not any(p["telt"] for p in punten):
        raise HubError(
            409,
            "herstelpunt_ontbreekt",
            "Zonder geverifieerd, recent herstelpunt (snapshot en database-export) is bijwerken geblokkeerd.",
            {"herstelpunten": punten},
        )
    return {
        "app": app.runtime_id,
        "update": stand["beschikbaar"],
        "beleid": _beleid(app, "app.update"),
        "herstelpunten": punten,
        "proefuitrol": {"eerst_proef": True, "gezondheidsvenster_s": GEZONDHEIDSVENSTER_S},
        "bijwerken_voert_niets_uit": True,
    }


def terugzetplan(db: Session, runtime_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Terugzetten naar de vorige versie. Alleen de vorige tag is alleen toegestaan als het manifest van de nu
    geïnstalleerde versie zegt dat er geen migratie was én dat een terugzetting op alleen de tag veilig is. Een
    nieuwer of onbekend schema weigert hier, met het volledige herstelplan in het antwoord (EX15)."""
    app = _doel(db, runtime_id)
    _weiger_beschermd(app, "app.rollback")
    info = _versies(app).get(app.image_tag or "")
    punten = herstelpunten(db, app, now=now)
    # Ook de eigen P2-registratie (EX15): een door de executor gemelde migratie of onbekende herkomst weigert.
    p2 = ex15(
        db,
        ActionRequest(id=uuid.uuid4(), action_id="app.rollback", doel_sleutel=f"app:{app.runtime_id}", parameters={}),
    )
    if not _tag_terug_veilig(info) or p2:
        schema = _schema(info)
        raise HubError(
            409,
            "terugzetten_alleen_tag_geweigerd",
            "Terugzetten met alleen de vorige tag is geweigerd: het schema is nieuwer dan de oude versie aankan of "
            "is onbekend. Herstel de dataset-snapshot en de database-export.",
            {
                "schema_change": schema,
                "herstelplan": {
                    "stappen": [
                        "app stoppen via het goedgekeurde plan",
                        "dataset terugzetten uit de snapshot van het herstelpunt",
                        "database terugzetten uit de database-export van hetzelfde herstelpunt",
                        "oude versie starten en de gezondheid controleren",
                    ],
                    "dataset_snapshot": [
                        {
                            "snapshot": p["snapshot"],
                            "telt": p["telt"],
                            "verlopen": p["status"] == "geverifieerd" and not p["telt"],
                        }
                        for p in punten
                        if p["status"] == "geverifieerd"
                    ],
                    "database_export": [p["db_export"] for p in punten if p["db_export"]],
                    "herstelpunten": punten,
                    "herstelpunt_beschikbaar": any(p["telt"] for p in punten),
                },
            },
        )
    return {"app": app.runtime_id, "methode": "alleen_vorige_tag", "beleid": _beleid(app, "app.rollback")}


def uitvalvoorstel(
    db: Session, runtime_id: str, bijgewerkt_op: datetime, *, now: datetime | None = None
) -> dict[str, Any]:
    """Valt de app binnen het gezondheidsvenster uit, dan komt er een terugzetVOORSTEL; er wordt niets uitgevoerd."""
    app = _doel(db, runtime_id)
    _weiger_beschermd(app, "app.rollback")
    nu = now or utcnow()
    binnen = timedelta(0) <= nu - bijgewerkt_op <= timedelta(seconds=GEZONDHEIDSVENSTER_S)
    if app.runtime_staat is None or not binnen:
        return {"app": runtime_id, "voorstel": None, "reden": "buiten_venster_of_onbekend"}
    if app.runtime_staat == "RUNNING":
        return {"app": runtime_id, "voorstel": None, "reden": "gezond"}
    try:
        plan: dict[str, Any] = {"plan": terugzetplan(db, runtime_id, now=nu)}
    except HubError as exc:
        if exc.status == 403:
            raise
        plan = {"herstelplan": exc.details.get("herstelplan"), "code": exc.code}
    return {
        "app": runtime_id,
        "voorstel": {
            "actie": "app.rollback",
            **plan,
            "automatisch_uitvoeren": False,
            "beleid": _beleid(app, "app.rollback"),
        },
        "reden": "uitval_in_gezondheidsvenster",
    }
