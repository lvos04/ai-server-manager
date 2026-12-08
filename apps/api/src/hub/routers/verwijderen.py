"""Verwijder- en verhuisplan lezen (S-P5-61; B08-006 schermdeel): de Hub vraagt de planner om een preview.

- Een preview voert niets uit: de planner legt alleen een plan vast. Deze routes zijn daarom GET voor viewer, operator
  en admin (kind → 403). De Hub levert zelf nog geen herstelpunt aan: zonder herstelpunt blokkeert de planner het plan.
- Beschermde apps (``policy/apps.yaml``) worden hier geweigerd (403) vóór de planner wordt gevraagd.
- Het antwoord is een schone projectie: een dataset staat alleen onder ``blijft_bewaard`` (nooit onder
  ``wordt_verwijderd``) en alleen bij zijn laatste padnaam; geen absolute poolnaam, hostpad of IP-adres.
- Planner niet gekoppeld of niet bereikbaar geeft ``status: "onbekend"`` met een vaste reden.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from asm_policy.engine import recognize_all
from fastapi import APIRouter, Depends, Path
from sqlalchemy import select

from hub.actions.beleid import get_policy
from hub.catalog import plannen
from hub.deps import DB, SettingsDep, Viewer, get_keyring
from hub.errors import HubError
from hub.keys import KeyRing
from hub.models import Service
from hub.registry import service_base_url
from hub.timeutil import iso, utcnow

APP_ID = "jelly-leon-platform"
ACTIE = "app.uninstall"
router = APIRouter(prefix="/api/v1/verwijderen", tags=["verwijderen"])
Naam = Annotated[str, Path(pattern=r"^[a-z]([-a-z0-9]{0,38}[a-z0-9])?$", description="Runtime-appnaam.")]
KeyRingDep = Annotated[KeyRing, Depends(get_keyring)]


def _onbekend(reden: str, **extra: Any) -> dict[str, Any]:
    return {"status": "onbekend", "reden": reden, "observed_at": iso(utcnow()), **extra}


def _weiger_beschermd(naam: str) -> None:
    policy = get_policy()
    herkend = set(recognize_all(policy, naam))
    for b in policy.beschermd:
        if b.app in herkend and (b.acties is None or ACTIE in b.acties):
            raise HubError(403, b.code, b.reden_nl, {"app": naam})


def _padnaam(dataset: Any) -> str:
    """Laatste padsegment: de naam van de dataset zonder pool of hostpad."""
    return str(dataset).rstrip("/").rsplit("/", 1)[-1][:128]


def _vraag(db: DB, settings: SettingsDep, keyring: KeyRing, pad: str, naam: str) -> dict[str, Any]:
    dienst = db.scalar(select(Service).where(Service.app_id == APP_ID, Service.status == "active"))
    if dienst is None:
        return _onbekend("planner_niet_gekoppeld")
    basis, reden = service_base_url(db, settings, dienst)
    if basis is None:
        return _onbekend(reden or "planner_niet_beschikbaar")
    try:
        res = plannen._vraag(
            settings, keyring, dienst, basis, "POST", pad, body={"app_name": naam}, key=str(uuid.uuid4())
        )
    except HubError:
        return _onbekend("planner_niet_bereikbaar")
    if res.status in (200, 201) and isinstance(res.body, dict):
        return {"status": "ok", "plan": res.body}
    if res.status == 403:
        raise HubError(403, res.code or "beschermd", "De planner weigert dit plan voor deze app.", {"app": naam})
    return _onbekend("planner_niet_beschikbaar", detail=res.code or f"http_{res.status}")


def _verwijderplan(res: dict[str, Any]) -> dict[str, Any] | None:
    """Projecteer `plan_view` van de planner (document onder `plan`); geen document geeft None (onbekend)."""
    p = res.get("plan")
    if not isinstance(p, dict):
        return None
    diff: dict[str, Any] = p["diff"] if isinstance(p.get("diff"), dict) else {}
    blijft: dict[str, Any] | None = diff["blijft_staan"] if isinstance(diff.get("blijft_staan"), dict) else None
    terug: dict[str, Any] | None = p["terugweg"] if isinstance(p.get("terugweg"), dict) else None
    blokkades = [
        {"code": str(b.get("code")), "melding_nl": str(b.get("melding_nl") or "")} for b in p.get("blokkades") or []
    ]
    # Een vervallen of door de planner geblokkeerd plan is nooit "klaar", ook zonder blokkades in het document.
    if res.get("vervallen") is True and not blokkades:
        blokkades = [{"code": "plan_vervallen", "melding_nl": "Het plan is verouderd; vraag het opnieuw."}]
    elif res.get("status") == "geblokkeerd" and not blokkades:
        blokkades = [{"code": "plan_geblokkeerd", "melding_nl": "De planner blokkeert dit plan."}]
    return {
        "status": "geblokkeerd"
        if blokkades or res.get("vervallen") is True or res.get("status") == "geblokkeerd"
        else "klaar",
        "blokkades": blokkades,
        # Alleen de app zelf: een dataset staat hier nooit, wat de planner ook meldt.
        "wordt_verwijderd": [
            {"soort": "app", "naam": str(x.get("naam"))}
            for x in diff.get("wordt_verwijderd") or []
            if x.get("soort") == "app"
        ],
        "blijft_bewaard": None if blijft is None else sorted({_padnaam(d) for d in blijft.get("datasets") or []}),
        "herstelpunt_geldig_tot": p.get("herstelpunt_geldig_tot"),
        "herstelkaart": None
        if terug is None
        else {
            "gemaakt_op": terug.get("gemaakt_op"),
            "rpo_uren": terug.get("rpo_uren"),
            "catalogus_app": terug.get("catalog_app"),
            "versie": terug.get("version"),
            "instructie_nl": terug.get("instructie_nl"),
        },
    }


def _verhuisplan(p: dict[str, Any]) -> dict[str, Any]:
    kaart: dict[str, Any] | None = p["herstelkaart"] if isinstance(p.get("herstelkaart"), dict) else None
    return {
        "status": p.get("status"),
        "reden": p.get("reden"),
        "melding_nl": p.get("melding_nl"),
        "datasets": [
            {"rol": d.get("rol"), "soort": d.get("soort"), "grootte_bytes": d.get("grootte_bytes")}
            for d in p.get("datasets") or []
        ],
        "geheimen": [
            {"naam": g.get("naam"), "invoeren_in": g.get("invoeren_in")} for g in p.get("geheimen") or []
        ],  # alleen namen
        "stappen": [str(s) for s in p.get("stappen") or []],
        "opnieuw_kiezen": [str(s) for s in p.get("opnieuw_kiezen") or []],
        "herstelkaart": None
        if kaart is None
        else {k: kaart.get(k) for k in ("bron", "doel", "terugweg", "geldig_tot")},
    }


@router.get("/{naam}/verwijderplan", summary="Verwijderplan: alleen de app weg, alle opslag blijft (voert niets uit)")
def verwijderplan(naam: Naam, db: DB, settings: SettingsDep, _: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    _weiger_beschermd(naam)
    r = _vraag(db, settings, keyring, "/lifecycle/v1/plans/uninstall/preview", naam)
    if r["status"] != "ok":
        return r
    plan = _verwijderplan(r["plan"])
    if plan is None:
        return _onbekend("planner_antwoord_ongeldig")
    return {"status": "ok", "plan": plan, "observed_at": iso(utcnow())}


@router.get("/{naam}/verhuisplan", summary="Verhuisplan via export: stappen voor de gebruiker (voert niets uit)")
def verhuisplan(naam: Naam, db: DB, settings: SettingsDep, _: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    _weiger_beschermd(naam)
    r = _vraag(db, settings, keyring, "/lifecycle/v1/plans/move/preview", naam)
    return r if r["status"] != "ok" else {"status": "ok", "plan": _verhuisplan(r["plan"]), "observed_at": iso(utcnow())}
