"""Runbooks koppelen aan incidenten, veilige modus en de knoppen 'Onderzoek' en 'Herstel voorstellen' (B09-006).

- **Koppeling** incidentsoort/bron → runbook met vaste regels (geen AI). Geen passend runbook → ``None``: de Hub zegt
  dat eerlijk in plaats van een willekeurig runbook te tonen.
- **Veilige modus:** heropent een incident ``max_herhalingen`` keer binnen ``venster_s`` (de app faalt telkens
  opnieuw, ook na herstarts door TrueNAS of een mens), dan gaat het incident in de veilige modus: één melding met de
  oorzaak-vraag, en 'Herstel voorstellen' geeft **geen** herstart meer (geen eindeloze herstartlus).
- **Herstel voorstellen** maakt een gebonden voorstel in het appbeheer. De beheerder beoordeelt de actuele preview.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from hub.config import Settings
from hub.incidents import engine as incidents
from hub.models import Incident
from hub.runbooks import herstel
from hub.runbooks.catalogus import BY_ID, Runbook, VeiligeModus
from hub.timeutil import iso
from hub.vault import Vault


def runbook_for(inc: Incident) -> Runbook | None:
    s, bron = inc.soort.lower(), inc.bron.lower()
    oorzaak = (inc.hypothese or {}).get("sleutel")
    if oorzaak == "pool:ongezond":
        return BY_ID["schijf_vol"]
    if oorzaak == "nas:onbereikbaar" or "wan" in s.replace("-", ".").replace("_", ".").split("."):
        return BY_ID["toegang_kwijt"]
    if any(k in s for k in ("migration", "migratie")):
        return BY_ID["db_migratie_mislukt"]
    if any(k in s for k in ("pool-vol", "pool-bijna-vol", "pool-ongezond", "quota", "disk", "schijf", "storage")):
        return BY_ID["schijf_vol"]
    if any(k in s for k in ("deploy", "update", "upgrade", "install", "digest", "release")):
        return BY_ID["slechte_deployment"]
    if any(k in s for k in ("tailscale", "cloudflare", "tunnel", "vpn", "toegang")) or s == "auth.noodlogin":
        return BY_ID["toegang_kwijt"]
    if bron.startswith("jelly-leon") and "client" in s:
        return BY_ID["jellyfin_client"]
    if "gree" in s or (bron == "my_house" and any(k in s for k in ("climate", "device", "airco"))):
        return BY_ID["gree_onbekend"]
    if bron == "media-source-optimizer" and any(k in s for k in ("provider", "indexer", "usenet")):
        return BY_ID["mso_provider_uitval"]
    if s.startswith(("alert.app-down", "app.", "monitoring.bron_storing")):
        return BY_ID["service_offline"]
    return None


def _safe_cfg(settings: Settings, rb: Runbook | None) -> VeiligeModus:
    if rb is not None:
        return rb.veilige_modus
    return VeiligeModus(settings.incident_safe_mode_max_restarts, settings.incident_safe_mode_window_seconds)


def _parse(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def check_safe_mode(db: Session, settings: Settings, inc: Incident, now: datetime) -> bool:
    """Aangeroepen bij elke heropening. ``True`` = het incident ging zojuist de veilige modus in (→ één melding)."""
    if inc.veilige_modus:
        return False
    cfg = _safe_cfg(settings, runbook_for(inc))
    stamps = [t for t in (_parse(str(s)) for s in inc.heropeningen or []) if t is not None]
    if not stamps:
        return False
    latest = max(stamps)
    recent = [t for t in stamps if latest - t <= timedelta(seconds=cfg.venster_s)]
    if len(recent) < cfg.max_herhalingen:
        return False
    inc.veilige_modus, inc.veilige_modus_sinds = True, now
    incidents.add_event(
        db,
        inc,
        ref=f"status:{uuid.uuid4()}",
        soort="status",
        op=now,
        settings=settings,
        force=True,
        samenvatting=f"Veilige modus: {len(recent)}× opnieuw gefaald binnen {cfg.venster_s // 60} min; "
        "de Hub stelt geen herstart meer voor.",
    )
    return True


def onderzoek(db: Session, settings: Settings, inc: Incident, now: datetime) -> dict[str, Any]:
    rb = runbook_for(inc)
    from hub.incidents import readback
    from hub.runbooks.catalogus import to_dict

    app_id = inc.onderwerp_id if inc.onderwerp_type == "app" else ""
    rb_dict = to_dict(rb) if rb is not None else None
    if rb_dict is not None:
        for stappen in rb_dict["fasen"].values():
            for st in stappen:
                if st.get("bron"):
                    st["bron"] = st["bron"].replace("{incident_id}", str(inc.id)).replace("{app_id}", app_id)
    app = herstel.doelapp(db, inc) if rb and rb.herstart_voorstel else None
    reeks = herstel.pogingen(db, inc, f"app:{app.runtime_id}") if app else []
    return {
        "incident_id": str(inc.id),
        "herstelreeks": {"pogingen": len(reeks), "maximum": 2, "laatste_uitkomst": reeks[0] if reeks else None}
        if app
        else None,
        "runbook": rb_dict,
        "runbook_toelichting": None
        if rb is not None
        else "Geen runbook voor deze soort incident; volg de hypothese en het bewijs, of leg de oorzaak vast als "
        "notitie.",
        "hypothese": inc.hypothese,
        "readback": readback.state(db, settings, inc, now),
        "veilige_modus": {"actief": inc.veilige_modus, "sinds": iso(inc.veilige_modus_sinds)},
        "heropend": inc.heropend,
        "gemaakt_op": iso(now),
    }


def herstel_voorstellen(
    db: Session, settings: Settings, vault: Vault, inc: Incident, request_id: uuid.UUID, trace_id: str, now: datetime
) -> dict[str, Any]:
    rb = runbook_for(inc)
    base: dict[str, Any] = {
        "incident_id": str(inc.id),
        "runbook_id": rb.id if rb is not None else None,
        "uitvoerbaar": False,
        "veilige_modus": inc.veilige_modus,
        "gemaakt_op": iso(now),
    }
    if inc.status == "opgelost":
        return {**base, "voorstel": None, "reden": "al_opgelost", "advies": "Het incident is al opgelost."}
    if inc.status == "gesnoozed":
        return {**base, "voorstel": None, "reden": "uitgesteld", "advies": "Dit incident is uitgesteld."}
    if inc.veilige_modus:
        return {
            **base,
            "voorstel": None,
            "reden": "veilige_modus",
            "advies": "Veilige modus: de app faalt herhaaldelijk. De Hub stelt geen herstart meer voor; onderzoek "
            "de oorzaak met het runbook (logs, laatste wijziging, opslag) en hef de veilige modus pas op na een "
            "gerichte oplossing.",
        }
    if rb is None or rb.herstart_voorstel is None:
        return {
            **base,
            "voorstel": None,
            "reden": "geen_voorstel",
            "advies": "Voor dit incident is geen automatisch voorstel; volg het runbook of de hypothese.",
        }
    from hub.ai import plan
    from hub.runbooks.catalogus import ALLOWLIST

    app = herstel.doelapp(db, inc)
    if not app or not app.aanwezig:
        return {
            **base,
            "voorstel": None,
            "reden": "doel_onbekend",
            "advies": "Er is geen bevestigde app bij dit incident.",
        }
    parameters: dict[str, Any] = {}
    if rb.herstart_voorstel == "app.rollback":
        recept = herstel.terugzetrecept(db, app)
        if recept is None:
            return {
                **base,
                "voorstel": None,
                "reden": "terugzetrecept_ontbreekt",
                "advies": "De Hub heeft voor deze app geen uitgevoerde bijwerking met een terugzetrecept.",
            }
        parameters = recept
    elif app.runtime_staat != "CRASHED":
        return {
            **base,
            "voorstel": None,
            "reden": "crash_niet_bevestigd",
            "advies": "De inventaris bevestigt geen gecrashte app. Controleer de actuele appstatus.",
        }
    actie = plan.voorstel(
        db,
        settings,
        vault,
        inc,
        request_id=request_id,
        action_id=rb.herstart_voorstel,
        target=None,
        parameters=parameters,
        expected_version=None,
        trace_id=trace_id,
    )
    return {
        **base,
        "request_id": actie["request_id"],
        "runbook_hash": actie["runbook_hash"],
        "voorstel": {
            "idempotency_key": actie["request_id"],
            "action_id": actie["action_id"],
            "target": actie["target"],
            "parameters": parameters,
            "reason": actie["reason"],
            "actor": actie["actor"],
            "expected_version": actie["resource_etag"],
            "risk_claim": ALLOWLIST[rb.herstart_voorstel],
            "evidence_ids": actie["evidence_ids"],
            "expires_in_seconds": 300,
        },
        "reden": "goedkeuring_nodig",
        "advies": "Een beheerder keurt de actuele preview goed voordat de executor de actie kan uitvoeren.",
    }
