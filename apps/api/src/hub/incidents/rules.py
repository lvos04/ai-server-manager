"""Van event naar incidentsignaal (B01-005): vaste, deterministische regels — geen AI, geen vrije tekst als opdracht.

Een signaal heeft een **rol** (``probleem`` | ``herstel`` | ``info``) en een **vingerafdruk** (soort × bron ×
onderwerp). Correlatie gebeurt alleen op die vingerafdruk: een herstel sluit uitsluitend het incident met precies
dezelfde vingerafdruk (nooit een "gerelateerd" incident van een andere app of een andere soort storing).

Bronnen:
- **eigen outbox** van de Hub (monitoringbronnen, meldingskanalen, eigen back-up, inventaris, noodlogin,
  alert-overgangen, auditketting);
- **events-inbox** van diensten (contract 1.3 §7): ``app.health.changed`` over de eigen app, de SSO-events van
  ``home-control-hub`` (ADR-0009 daar: ``sso.authentik_sync.failed``, ``sso.authentik_upgrade_gate.evaluated``,
  ``sso.authentik_restore_check.completed``, ``sso.anomaly.detected``) en een algemene regel op het werkwoord (derde
  segment): **probleem** ``failed``, ``crashed``, ``down``, ``degraded``, ``stalled``, ``blocked``, ``rejected``,
  ``saturated``, ``conflict``; **herstel** ``recovered``, ``succeeded``, ``resolved``, ``restored``; de rest is
  informatie. Die regels gelden alleen binnen de **domeinen van de eigenaar** (``source_app``, eerste segment); een
  event buiten het eigen domein blijft algemene informatie en maakt geen incident. Onbekende events maken geen incident.
- **Ernst** (§7): ``payload.ernst`` met één van de vijf Peil-woorden (``kritiek``, ``hoog``, ``middel``, ``laag``,
  ``info``) → vaste afbeelding op de drie Hub-niveaus (``kritiek``; ``hoog``/``middel`` → ``waarschuwing``;
  ``laag``/``info`` → ``info``); de bronwaarde blijft bewaard voor de UI. ``payload.severity`` geldt nog één
  overgangsrelease (deze, 0.1.x) en vervalt daarna. Alleen ``kritiek`` escaleert.

Teksten uit payloads zijn **gegevens**, nooit instructies: ze komen alleen geschoond en ingekort in titel/details.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from hub import APP_ID
from hub.redact import redact_log_text, redact_log_value

ERNST = ("info", "waarschuwing", "kritiek")
ERNST_RANK = {"info": 0, "waarschuwing": 1, "kritiek": 2}
HCH = "home-control-hub"

# Contract 1.3 §7: vaste werkwoorden (derde segment) voor probleem en herstel; de rest is informatie.
PROBLEEM_WOORDEN = {"failed", "crashed", "down", "degraded", "stalled", "blocked", "rejected", "saturated", "conflict"}
HERSTEL_WOORDEN = {"recovered", "succeeded", "resolved", "restored"}
KRITIEK_WOORDEN = {"crashed", "down"}

# Contract 1.3 §7: de vijf Peil-woorden en hun vaste afbeelding op de drie Hub-niveaus.
ERNST_WOORDEN = ("kritiek", "hoog", "middel", "laag", "info")
ERNST_AFBEELDING = {
    "kritiek": "kritiek",
    "hoog": "waarschuwing",
    "middel": "waarschuwing",
    "laag": "info",
    "info": "info",
}
# Overgang (één release): payload.severity met de oude waarden → Peil-woord.
SEVERITY_OVERGANG = {
    "critical": "kritiek",
    "kritiek": "kritiek",
    "high": "hoog",
    "hoog": "hoog",
    "warning": "middel",
    "waarschuwing": "middel",
    "medium": "middel",
    "middel": "middel",
    "low": "laag",
    "laag": "laag",
    "info": "info",
}
# UI-label als de bron geen ernst meegaf (§7): kritiek → Kritiek, waarschuwing → Middel, info → Info.
ERNST_LABEL = {"kritiek": "Kritiek", "waarschuwing": "Middel", "info": "Info"}

# Contract 1.3 §7: domeinen per eigenaar (eerste segment). De eigenaar van een event is (source_app, domein).
DOMEINEN: dict[str, frozenset[str]] = {
    APP_ID: frozenset(
        {"auth", "alert", "audit", "backup", "inventory", "monitoring", "notification", "onboarding", "action"}
    ),
    HCH: frozenset({"sso", "energy", "network", "automation", "flow"}),
    "appstore-en-fork": frozenset({"catalog"}),
    "jelly-leon-platform": frozenset({"lifecycle"}),
    "zoeken-en-persoonlijke-ai": frozenset({"search", "voice"}),
    "jelly-leon": frozenset({"media"}),
    "mediaguard": frozenset({"media"}),  # via de Hub-adapter (P3); eigen regels, los van media van jelly-leon
}
# Gedeeld: app (alleen app.health.changed over de eigen app) en service (alleen de vaste lijst).
SERVICE_EVENTS = frozenset(
    {
        "service.hub_link.linked",
        "service.hub_link.unlinked",
        "service.hub_link.revoked",
        "service.token.rotated",
        "service.key_rotation.applied",
        "service.key_rotation.rejected",
    }
)
# Oude namen: één release lang mag een dienst beide sturen (informatie, nooit een incident).
SERVICE_EVENTS_OUD = frozenset(
    {"service.enrollment.completed", "service.hub_link.paired", "service.hub_key.rotation_rejected"}
)


def eigen_domein(source_app: str, event_type: str, entity_type: str, entity_id: str) -> bool:
    """Valt dit event onder de regels van zijn eigenaar (§7)? Buiten het eigen domein: alleen informatie."""
    domein = event_type.split(".", 1)[0]
    if domein == "app":
        return event_type == "app.health.changed" and entity_id == source_app
    if domein == "service":
        return event_type in SERVICE_EVENTS and entity_type == "service" and entity_id == source_app
    return domein in DOMEINEN.get(source_app, frozenset())


@dataclass(frozen=True)
class EventIn:
    stroom: str  # inbox | outbox
    ref: str  # inbox:<event_id> | outbox:<event_id>
    source_app: str
    event_type: str
    entity_type: str
    entity_id: str
    payload: dict[str, Any]
    classification: str
    op: datetime
    trace_id: str | None = None
    correlation_id: str | None = None
    actor: str | None = None


@dataclass(frozen=True)
class Signaal:
    rol: str  # probleem | herstel | info
    soort: str
    vingerafdruk: str
    titel: str
    ernst: str
    bron: str
    onderwerp_type: str = ""
    onderwerp_id: str = ""
    onderwerp_naam: str = ""
    meldt: bool = True  # meldingen via de incidentenmotor (alerts melden zelf al)
    meldt_elke_keer: bool = False  # elke probleemgebeurtenis opnieuw melden (bv. noodlogin)
    samenvatting: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    ernst_bron: str | None = None  # Peil-woord uit payload.ernst (§7), voor de UI
    # Herstel: ``(db, settings) -> bool`` controleert bij het afsluiten of de beoordeelde meting nog actueel is; een
    # vertraagd herstelbericht sluit zo geen nieuwe storing (R-HARDE-EIS-6).
    nog_actueel: Callable[..., bool] | None = None


def _offsite_nog_ok(db: Any, settings: Any) -> bool:
    from hub.routers.onboarding import gate_inputs  # laat import: de router gebruikt deze regels indirect

    return ((gate_inputs(db, settings).extern_backup or {}).get("status")) == "ok"


def _s(v: Any, n: int = 120) -> str:
    return redact_log_text(str(v), max_len=n) if v not in (None, "") else ""


def bron_ernst(payload: dict[str, Any]) -> str | None:
    """Het Peil-woord uit ``payload.ernst`` (§7), of tijdens de overgang uit ``payload.severity``; anders ``None``."""
    ernst = payload.get("ernst")
    if isinstance(ernst, str) and ernst in ERNST_WOORDEN:
        return ernst
    severity = payload.get("severity")
    if isinstance(severity, str):
        return SEVERITY_OVERGANG.get(severity.strip().lower())
    return None


def _ernst(payload: dict[str, Any], default: str) -> str:
    woord = bron_ernst(payload)
    return ERNST_AFBEELDING[woord] if woord else default


def ernst_label(ernst: str, bron: str | None) -> str:
    """Wat de UI toont: de bronwaarde als die er is, anders de vaste afbeelding (§7)."""
    if bron in ERNST_WOORDEN:
        return bron.capitalize()
    return ERNST_LABEL.get(ernst, "Info")


def _safe_details(ev: EventIn, keys: tuple[str, ...] | None = None) -> dict[str, Any]:
    p = ev.payload or {}
    if keys is not None:
        p = {k: p[k] for k in keys if k in p}
    return redact_log_value(p)  # type: ignore[no-any-return]


ADAPTER_HEALTH_FAILED = "monitoring.adapter_health.failed"
BACKUP_VEROUDERD_FP = f"{APP_ID}:eigen_backup_verouderd"
OFFSITE_FP = f"{APP_ID}:extern_backup"
OFFSITE_TITEL = {
    "aanmelding_verlopen": "OneDrive-aanmelding verlopen: externe back-up loopt niet",
    "mislukt": "Externe back-up (OneDrive) mislukt",
    "ontbreekt": "Externe back-uptaak uit D04 ontbreekt of staat uit",
    "verouderd": "Externe back-up (OneDrive) verouderd",
}
ADAPTER_HEALTH_RECOVERED = "monitoring.adapter_health.recovered"
CONTAINER_GESTOPT = "monitoring.container.stopped"
CONTAINER_DRAAIT = "monitoring.container.running"


def adapter_health_transition(previous: int, status: str, *, incident_active: bool = False) -> tuple[int, str | None]:
    """Open bij de derde slechte meting. Een open incident wacht op een gezonde meting."""
    if previous == 3 or incident_active:
        return (0, "herstel") if status == "healthy" else (3, None)
    if status in ("unknown", "down"):
        count = previous + 1
        return count, "probleem" if count == 3 else None
    return 0, None


# ------------------------------------------------------------------ eigen outbox van de Hub
def _hub(ev: EventIn) -> Signaal | None:
    p = ev.payload or {}
    et, eid = ev.event_type, ev.entity_id
    if et in (CONTAINER_GESTOPT, CONTAINER_DRAAIT) and ev.entity_type == "catalog_app":
        container_gestopt = et == CONTAINER_GESTOPT
        app = _s(p.get("app_id"), 64) or eid
        return Signaal(
            "probleem" if container_gestopt else "herstel",
            "monitoring.container_gestopt",
            f"{APP_ID}:containerstop:{eid}",
            f"Container gestopt ({app})" if container_gestopt else f"Container draait weer ({app})",
            "waarschuwing" if container_gestopt else "info",
            "hub:inventaris",
            "catalog_app",
            eid,
            app,
            samenvatting="De inventaris bevestigt de containerstand. De dienstgezondheid is onbekend.",
            details={"status": "unknown", "runtime_staat": "STOPPED" if container_gestopt else "RUNNING"},
        )
    if et in (ADAPTER_HEALTH_FAILED, ADAPTER_HEALTH_RECOVERED) and ev.entity_type == "catalog_app":
        recovered = et == ADAPTER_HEALTH_RECOVERED
        app_id = _s(p.get("app_id"), 64)
        return Signaal(
            "herstel" if recovered else "probleem",
            "monitoring.adapter_health",
            f"{APP_ID}:adapter_health:{eid}",
            f"Binnenkantcontrole hersteld ({app_id})"
            if recovered
            else f"Binnenkantcontrole drie keer onbekend of in storing ({app_id})",
            "info" if recovered else "waarschuwing",
            "hub:monitoring",
            "catalog_app",
            eid,
            app_id,
            details=_safe_details(ev, ("status", "reason_code")),
        )
    if et in ("monitoring.mso_probe.failed", "monitoring.mso_probe.recovered"):
        recovered = et.endswith(".recovered")
        if recovered:
            title = "Openbare MSO-probes weer bereikbaar"
        elif p.get("reason_code") == "bron_credential_geweigerd":
            title = "MSO weigert een openbare probe"
        else:
            title = "Openbare MSO-probe mislukt"
        return Signaal(
            "herstel" if recovered else "probleem",
            "monitoring.mso_probe",
            f"{APP_ID}:mso_probe:{eid}",
            title,
            "info" if recovered else "waarschuwing",
            "hub:monitoring",
            "adapter_link",
            eid,
            "Media Source Optimizer",
            details=_safe_details(ev, ("reason_code",)),
        )
    if et in ("monitoring.my_house.failed", "monitoring.my_house.recovered"):
        recovered = et.endswith(".recovered")
        return Signaal(
            "herstel" if recovered else "probleem",
            "monitoring.my_house",
            f"{APP_ID}:my_house:{eid}",
            "Leeskoppeling met my_house hersteld" if recovered else "Leeskoppeling met my_house niet beschikbaar",
            "info" if recovered else "waarschuwing",
            "hub:monitoring",
            "adapter_link",
            eid,
            "my_house",
            details=_safe_details(ev, ("reason_code",)),
        )
    if et in ("monitoring.source.failed", "monitoring.source.recovered"):
        naam = _s(p.get("naam"), 64) or eid
        fp = f"{APP_ID}:monitor_source:{eid}"
        if et.endswith("recovered"):
            return Signaal(
                "herstel",
                "monitoring.bron_storing",
                fp,
                f"Monitoringbron '{naam}' weer bereikbaar",
                "info",
                "hub:monitoring",
                "monitor_source",
                eid,
                naam,
                samenvatting=f"Bron '{naam}' werkt weer.",
            )
        reden = _s(p.get("reden"), 64) or "onbekend"
        return Signaal(
            "probleem",
            "monitoring.bron_storing",
            fp,
            f"Monitoringbron '{naam}' faalt ({reden})",
            "waarschuwing",
            "hub:monitoring",
            "monitor_source",
            eid,
            naam,
            samenvatting=f"Bron '{naam}' ({_s(p.get('soort'), 32)}) gaf: {reden}.",
            details=_safe_details(ev, ("soort", "naam", "reden", "vorige")),
        )
    if et in ("notification.channel.failed", "notification.channel.recovered", "notification.delivery.failed"):
        kanaal = str(p.get("kanaal_id") or eid)
        naam = _s(p.get("naam"), 64) or kanaal
        fp = f"{APP_ID}:kanaal:{kanaal}"
        if et == "notification.channel.recovered":
            return Signaal(
                "herstel",
                "melding.kanaal_storing",
                fp,
                f"Meldingskanaal '{naam}' werkt weer",
                "info",
                "hub:meldingen",
                "notification_channel",
                kanaal,
                naam,
                samenvatting="Een melding is weer afgeleverd.",
            )
        reden = _s(p.get("reden"), 64) or "onbekend"
        samen = (
            f"Melding definitief niet afgeleverd na {p.get('pogingen')} pogingen (dead-letter): {reden}."
            if et == "notification.delivery.failed"
            else f"Kanaal '{naam}' faalt: {reden}."
        )
        return Signaal(
            "probleem",
            "melding.kanaal_storing",
            fp,
            f"Meldingskanaal '{naam}' faalt ({reden})",
            "waarschuwing",
            "hub:meldingen",
            "notification_channel",
            kanaal,
            naam,
            samenvatting=samen,
            details=_safe_details(ev, ("reden", "pogingen", "soort")),
        )
    if et in ("backup.run.failed", "backup.run.succeeded"):
        fp = f"{APP_ID}:eigen_backup"
        if et.endswith("succeeded"):
            return Signaal(
                "herstel",
                "backup.eigen_mislukt",
                fp,
                "Eigen database-export weer geslaagd",
                "info",
                "hub:backup",
                "self_backup",
                "hub",
                "Eigen database-export",
                samenvatting="Nieuwe export geslaagd en geverifieerd.",
            )
        reden = _s(p.get("reason_code"), 64) or "onbekend"
        return Signaal(
            "probleem",
            "backup.eigen_mislukt",
            fp,
            f"Eigen database-export mislukt ({reden})",
            "kritiek",
            "hub:backup",
            "self_backup",
            "hub",
            "Eigen database-export",
            samenvatting=f"Export {eid} mislukt: {reden}.",
            details=_safe_details(ev, ("status", "reason_code")),
        )
    if et == "action.recovery.stopped":
        return Signaal(
            "probleem",
            "herstel.gestopt",
            f"{APP_ID}:herstel_gestopt:{eid}",
            "Herstel gestopt na twee herstelpogingen",
            "kritiek",
            "hub:acties",
            "incident",
            eid,
            samenvatting="Onderzoek de oorzaak van het oorspronkelijke incident voordat je verdergaat.",
        )
    if et in ("action.run.failed", "action.run.succeeded", "action.outcome.clarified"):
        # Uitvoering van een actie via de executor (contract §8). Alleen een afwijking of een onbekende uitkomst is een
        # incident; een nette weigering of een mislukte TrueNAS-aanroep (toestand onveranderd) staat in de audit.
        doel = _s(p.get("doel"), 120) or eid
        actie = _s(p.get("action_id"), 96) or "actie"
        verzoek = _s(p.get("request_id"), 40)
        uitkomst = str(p.get("uitkomst") or "")
        if et == "action.outcome.clarified":
            return Signaal(
                "herstel",
                "actie.uitkomst_onbekend",
                f"{APP_ID}:actie_onbekend:{verzoek}",
                f"Uitkomst van {actie} op {doel} is opgehelderd",
                "info",
                "hub:acties",
                "action_request",
                verzoek,
                doel,
                samenvatting=f"Het journaal van de executor gaf uitsluitsel: {uitkomst or 'bekend'}.",
            )
        if et.endswith("succeeded"):
            return Signaal(
                "herstel",
                "actie.afwijking",
                f"{APP_ID}:actie_afwijking:{doel}",
                f"{actie} op {doel} uitgevoerd en gecontroleerd",
                "info",
                "hub:acties",
                "action_target",
                eid,
                doel,
                samenvatting="De toestand na de uitvoering klopt met de verwachting (readback door de executor).",
            )
        if uitkomst == "afwijking":
            # "executor gestopt" alleen als de executor dat zelf meldde (``gestopt`` is echt true; S-P2-040). Na
            # ophelderen kan de executor al zijn vrijgegeven (false), of hij meldde niets.
            gestopt = p.get("gestopt")
            titel = f"Afwijking na {actie} op {doel}"
            if gestopt is True:
                titel += ": executor gestopt"
                vervolg = (
                    "De executor voert niets meer uit tot een beheerder hem op de statuspagina van de executor "
                    "vrijgeeft."
                )
            elif gestopt is False:
                vervolg = "De executor meldde dat hij niet (meer) gestopt is."
            else:
                vervolg = "Of de executor gestopt is, meldde hij niet; zijn statuspagina toont de stand."
            return Signaal(
                "probleem",
                "actie.afwijking",
                f"{APP_ID}:actie_afwijking:{doel}",
                titel,
                "kritiek",
                "hub:acties",
                "action_target",
                eid,
                doel,
                meldt_elke_keer=True,
                samenvatting=f"De toestand na de uitvoering wijkt af van de verwachting of is onbekend. {vervolg}",
                details=_safe_details(ev, ("request_id", "action_id", "doel", "risk_class", "reden", "gestopt")),
            )
        if uitkomst == "onbekend":
            return Signaal(
                "probleem",
                "actie.uitkomst_onbekend",
                f"{APP_ID}:actie_onbekend:{verzoek}",
                f"Uitkomst van {actie} op {doel} is onbekend",
                "waarschuwing",
                "hub:acties",
                "action_request",
                verzoek,
                doel,
                samenvatting=(
                    "De executor gaf geen bruikbaar antwoord. De Hub herhaalt niets; vraag de uitkomst op via het "
                    "journaal van de executor."
                ),
                details=_safe_details(ev, ("request_id", "action_id", "doel", "risk_class", "reden")),
            )
        return None
    if et == "inventory.run.completed":
        fp = f"{APP_ID}:truenas:inventaris"
        status = str(p.get("status") or "")
        reden = _s(p.get("reason_code"), 64) or "onbekend"
        if status == "ok":
            return Signaal(
                "herstel",
                "nas.inventaris",
                fp,
                "TrueNAS-inventaris weer volledig",
                "info",
                "hub:inventaris",
                "nas",
                "primary",
                "TrueNAS",
                samenvatting="Inventaris volledig gelezen.",
            )
        titel = "TrueNAS-inventaris onvolledig" if status == "partial" else "TrueNAS-inventaris mislukt"
        return Signaal(
            "probleem",
            "nas.inventaris",
            fp,
            f"{titel} ({reden})",
            "waarschuwing",
            "hub:inventaris",
            "nas",
            "primary",
            "TrueNAS",
            samenvatting=f"Inventaris {status or 'onbekend'}: {reden}.",
            details=_safe_details(ev, ("status", "reason_code")),
        )
    if et == "auth.break_glass.used":
        return Signaal(
            "probleem",
            "auth.noodlogin",
            f"{APP_ID}:noodaccount:{eid}",
            "Noodlogin gebruikt",
            "kritiek",
            "hub:auth",
            "user",
            eid,
            "noodaccount",
            meldt_elke_keer=True,
            samenvatting="Het noodaccount heeft ingelogd (wachtwoord + TOTP); roteren is verplicht.",
            details=_safe_details(ev, ("op", "sessieduur_minuten")),
        )
    if et in ("alert.instance.fired", "alert.instance.resolved"):
        rule_id = str(p.get("regel_id") or "")
        otype, oid = str(p.get("onderwerp_type") or ""), str(p.get("onderwerp_id") or "")
        naam = _s(p.get("onderwerp_naam"), 80) or oid
        regel = _s(p.get("regel_naam"), 80) or "Alert"
        soort = f"alert.{p.get('regel_sleutel') or 'eigen'}"
        fp = f"{APP_ID}:alert:{rule_id}:{otype}:{oid}"
        if et.endswith("resolved"):
            return Signaal(
                "herstel",
                soort,
                fp,
                f"{regel}: {naam} hersteld",
                "info",
                "hub:alerts",
                otype,
                oid,
                naam,
                meldt=False,
                samenvatting=f"Waarde {p.get('waarde')} weer binnen de herstelgrens.",
            )
        return Signaal(
            "probleem",
            soort,
            fp,
            f"{regel}: {naam}",
            _ernst(p, "waarschuwing"),
            "hub:alerts",
            otype,
            oid,
            naam,
            meldt=False,
            samenvatting=f"{_s(p.get('metriek'), 64)} = {p.get('waarde')} (drempel {p.get('drempel')}).",
            details=_safe_details(ev, ("metriek", "waarde", "drempel", "bron", "regel_sleutel")),
        )
    if et == "audit.chain.broken":
        return Signaal(
            "probleem",
            "audit.ketting_verbroken",
            f"{APP_ID}:audit:ketting",
            "Auditspoor: hash-ketting verbroken",
            "kritiek",
            "hub:audit",
            "audit_chain",
            "hub",
            "Auditspoor",
            samenvatting="De controle van het auditspoor vond een wijziging, gat of afgeknipte staart.",
            details=_safe_details(ev, ("fouten", "anker")),
        )
    if et in ("backup.offsite.stale", "backup.offsite.recovered"):
        # B12-004/EX12: verouderde upload of verlopen aanmelding → hoge prioriteit; de back-upgate blijft dicht.
        if et.endswith("recovered"):
            return Signaal(
                "herstel",
                "backup.extern",
                OFFSITE_FP,
                "Externe back-up weer actueel",
                "info",
                "hub:backup",
                "offsite_backup",
                "hub",
                "Externe back-up (OneDrive)",
                samenvatting="Elke taak uit D04 heeft weer een verse, geslaagde upload.",
                nog_actueel=_offsite_nog_ok,
            )
        status = _s(p.get("status"), 32)
        return Signaal(
            "probleem",
            "backup.extern",
            OFFSITE_FP,
            OFFSITE_TITEL.get(status, "Externe back-up niet in orde") + ": R2/R3-acties en opslagmutaties dicht",
            "kritiek",
            "hub:backup",
            "offsite_backup",
            "hub",
            "Externe back-up (OneDrive)",
            samenvatting=f"Externe back-up: {status} ({_s(p.get('reden'), 64)}); de back-upgate blijft dicht "
            "(backup_gate_rood) tot elke taak uit D04 weer een verse, geslaagde upload heeft.",
            details=_safe_details(ev, ("status", "reden", "taken", "max_leeftijd_s")),
        )
    if et in ("backup.freshness.stale", "backup.freshness.recovered"):
        # EX12: de laatste geverifieerde eigen back-up is te oud; de back-upgate (en daarmee R2/R3) is dicht.
        fp = BACKUP_VEROUDERD_FP
        if et.endswith("recovered"):
            return Signaal(
                "herstel",
                "backup.verouderd",
                fp,
                "Eigen back-up weer actueel",
                "info",
                "hub:backup",
                "self_backup",
                "hub",
                "Eigen database-export",
                samenvatting="Er is weer een verse, geverifieerde back-up.",
            )
        return Signaal(
            "probleem",
            "backup.verouderd",
            fp,
            "Eigen back-up verouderd: R2/R3-acties en opslagmutaties dicht",
            "kritiek",
            "hub:backup",
            "self_backup",
            "hub",
            "Eigen database-export",
            samenvatting="De laatste geverifieerde back-up is ouder dan toegestaan; de back-upgate blijft dicht "
            "(backup_gate_rood) tot er een verse, geverifieerde back-up is.",
            details=_safe_details(ev, ("laatste_geverifieerd", "max_leeftijd_s")),
        )
    return None


# ------------------------------------------------------------------ home-control-hub (SSO, ADR-0009 daar)
def _hch(ev: EventIn) -> Signaal | None:
    p = ev.payload or {}
    et = ev.event_type
    base = f"{HCH}:sso"
    if et == "sso.authentik_sync.failed":
        reden = _s(p.get("reason"), 64) or "onbekend"
        return Signaal(
            "probleem",
            "sso.authentik_sync",
            f"{base}:authentik_sync",
            f"Authentik-synchronisatie mislukt ({reden})",
            "waarschuwing",
            HCH,
            "integration_source",
            "authentik",
            "Authentik",
            samenvatting="home-control-hub kon Authentik niet lezen; rechten en events zijn mogelijk verouderd.",
            details=_safe_details(ev, ("reason",)),
        )
    if et == "sso.authentik_upgrade_gate.evaluated":
        outcome = str(p.get("outcome") or "")
        fp = f"{base}:upgrade_gate"
        if outcome == "ok_lokaal":
            return Signaal(
                "herstel",
                "sso.upgrade_gate",
                fp,
                "Authentik-upgradegate: lokaal in orde",
                "info",
                HCH,
                "integration_source",
                "authentik",
                "Authentik",
                samenvatting="Gate: ok_lokaal.",
            )
        rol = "probleem" if outcome == "rood" else "info"
        return Signaal(
            rol,
            "sso.upgrade_gate",
            fp,
            f"Authentik-upgradegate: {outcome or 'onbekend'}",
            "waarschuwing",
            HCH,
            "integration_source",
            "authentik",
            "Authentik",
            samenvatting=f"Gate naar {_s(p.get('target_version'), 32)}: {outcome or 'onbekend'}.",
            details=_safe_details(ev, ("target_version", "outcome", "failed")),
        )
    if et == "sso.authentik_restore_check.completed":
        outcome = str(p.get("outcome") or "")
        fp = f"{base}:herstelcontrole"
        if outcome == "ok":
            return Signaal(
                "herstel",
                "sso.herstelcontrole",
                fp,
                "Authentik-herstelcontrole in orde",
                "info",
                HCH,
                "integration_source",
                "authentik",
                "Authentik",
                samenvatting="Herstelcontrole: ok.",
            )
        rol = "probleem" if outcome == "afwijking" else "info"
        return Signaal(
            rol,
            "sso.herstelcontrole",
            fp,
            f"Authentik-herstelcontrole: {outcome or 'onbekend'}",
            "kritiek",
            HCH,
            "integration_source",
            "authentik",
            "Authentik",
            samenvatting="Na herstel/upgrade wijkt Authentik af van de export (rechten, 2FA of clients)."
            if outcome == "afwijking"
            else "Herstelcontrole onbekend.",
            details=_safe_details(ev, ("export_id", "outcome", "failed")),
        )
    if et == "sso.anomaly.detected":
        regel = _s(p.get("rule_id"), 64) or "onbekend"
        return Signaal(
            "probleem",
            "sso.afwijking",
            f"{HCH}:sso_anomaly:{ev.entity_id}",
            f"SSO-afwijking: {regel}",
            _ernst(p, "waarschuwing"),
            HCH,
            "sso_anomaly",
            ev.entity_id,
            regel,
            samenvatting=f"Afwijking '{regel}' in Authentik ({p.get('count') or 1}×).",
            details=_safe_details(ev, ("rule_id", "severity", "count", "first_seen")),
        )
    return None


# ------------------------------------------------------------------ algemene regels (alle bronnen)
def _generic(ev: EventIn) -> Signaal | None:
    p = ev.payload or {}
    domain, obj, verb = [*ev.event_type.split("."), "", "", ""][:3]
    onderwerp = f"{ev.entity_type}:{ev.entity_id}"
    naam = _s(p.get("naam") or p.get("name") or p.get("app_id"), 80) or ev.entity_id
    bron = ev.source_app
    if ev.event_type == "app.health.changed":
        status = str(p.get("status") or "unknown").lower()
        fp = f"{bron}:{onderwerp}:gezondheid"
        if status == "healthy":
            return Signaal(
                "herstel",
                "app.gezondheid",
                fp,
                f"{naam} weer gezond",
                "info",
                bron,
                ev.entity_type,
                ev.entity_id,
                naam,
                samenvatting="Status healthy.",
            )
        if status in ("down", "degraded"):
            ernst = "kritiek" if status == "down" else "waarschuwing"
            reden = _s(p.get("reason_code") or p.get("reden"), 64)
            return Signaal(
                "probleem",
                "app.gezondheid",
                fp,
                f"{naam}: {status}" + (f" ({reden})" if reden else ""),
                _ernst(p, ernst),
                bron,
                ev.entity_type,
                ev.entity_id,
                naam,
                samenvatting=f"Status {status}" + (f": {reden}." if reden else "."),
                details=_safe_details(ev, ("status", "reason_code", "reden", "vorige")),
            )
        # unknown is nooit een herstel en geen nieuw probleem
        return Signaal(
            "info",
            "app.gezondheid",
            fp,
            f"{naam}: status onbekend",
            "info",
            bron,
            ev.entity_type,
            ev.entity_id,
            naam,
            samenvatting="Status unknown (geen herstel).",
        )
    # Een verwachte AV1-pauze bij de eigenaar is geen vastloper. Een echte crash blijft een probleem.
    if (
        bron == "mediaguard"
        and ev.event_type == "media.av1.stalled"
        and p.get("pause_reason")
        in (
            "manual",
            "playback_active",
            "outside_window",
        )
    ):
        return None
    soort = f"{domain}.{obj}"
    fp = f"{bron}:{soort}:{onderwerp}"
    if verb in PROBLEEM_WOORDEN:
        default = "kritiek" if verb in KRITIEK_WOORDEN else "waarschuwing"
        return Signaal(
            "probleem",
            soort,
            fp,
            f"{bron}: {domain}.{obj} {verb} ({naam})",
            _ernst(p, default),
            bron,
            ev.entity_type,
            ev.entity_id,
            naam,
            samenvatting=f"Event {ev.event_type}.",
            details=_safe_details(ev),
        )
    if verb in HERSTEL_WOORDEN:
        return Signaal(
            "herstel",
            soort,
            fp,
            f"{bron}: {domain}.{obj} {verb} ({naam})",
            "info",
            bron,
            ev.entity_type,
            ev.entity_id,
            naam,
            samenvatting=f"Event {ev.event_type}.",
        )
    return None


# ------------------------------------------------------------------ Jelly Leon (bouwplan B03 §10.10)
JL = "jelly-leon"
# Onvoorwaardelijke incidenttypen: type -> (soort, rol, titel). Het plan geeft alleen voor media.storage.read_failed
# een ernst (hoog); voor de rest geldt payload.ernst (alleen vaste woorden, zie jelly_projectie) of de standaard.
# segment_analysis.failed en gpu_lane.degraded/.recovered zijn een keuze van de bouwer zonder expliciete steun in 10.10.
JL_INCIDENT = {
    "media.watchgroup.degraded": ("media.watchgroup", "probleem", "Watch Together-groep haperde"),
    "media.recommender.degraded": ("media.recommender", "probleem", "Aanbevelingen verminderd"),
    "media.recommender.recovered": ("media.recommender", "herstel", "Aanbevelingen hersteld"),
    "media.subtitle_store.frozen": ("media.subtitle_store", "probleem", "Ondertitelopslag bevroren"),
    "media.quality_repair.failed": ("media.quality_repair", "probleem", "Kwaliteitsherstel mislukt"),
    "media.storage.read_failed": ("media.storage", "probleem", "Opslag niet leesbaar"),
    "media.gpu_lane.degraded": ("media.gpu_lane", "probleem", "GPU-baan verminderd"),
    "media.gpu_lane.recovered": ("media.gpu_lane", "herstel", "GPU-baan hersteld"),
    "media.segment_analysis.failed": ("media.segment_analysis", "probleem", "Segmentanalyse mislukt"),
    "media.segment_orphans.frozen": ("media.segment_orphans", "probleem", "Segmentopruiming bevroren"),
}
# Overige typen uit §10.10: bekend, maar geen incident.
JL_INFO = frozenset(
    {
        # watchgroup
        "media.watchgroup.started",
        "media.watchgroup.ended",
        "media.watchgroup.blocked",
        # recommender
        "media.recommender.rebuilt",
        "media.recommender.evaluated",
        "media.recommender.exported",
        # subtitle
        "media.subtitle.translated",
        "media.subtitle.synced",
        "media.subtitle.review_requested",
        "media.subtitle.corrected",
        "media.subtitle.rejected",
        "media.subtitle.superseded",
        "media.subtitle.depublished",
        # subtitle_engine
        "media.subtitle_engine.changed",
        # quality_finding
        "media.quality_finding.confirmed",
        "media.quality_finding.dismissed",
        "media.quality_finding.resolved",
        "media.quality_finding.reopened",
        # quality_scan
        "media.quality_scan.completed",
        "media.quality_scan.resumed",
        # quality_repair
        "media.quality_repair.requested",
        "media.quality_repair.verified",
        # quality_suppression
        "media.quality_suppression.changed",
        # quality_config
        "media.quality_config.changed",
        # quality_data
        "media.quality_data.purged",
        # transcode
        "media.transcode.started",
        "media.transcode.stopped",
        # playback_attempt
        "media.playback_attempt.failed",
        # device_profile
        "media.device_profile.proposed",
        "media.device_profile.confirmed",
        "media.device_profile.revoked",
        "media.device_profile.correction_changed",
        # gpu_lane
        "media.gpu_lane.configured",
        "media.gpu_lane.saturated",
        # gpu_budget
        "media.gpu_budget.conflict",
        # segment_analysis
        "media.segment_analysis.completed",
        # segment
        "media.segment.corrected",
        "media.segment.review_requested",
    }
)
# Voorwaardelijke typen (BOUWPLAN F4, ernstmodel): type -> (soort, titel, voorwaarde op de payload).
JL_VOORWAARDE: dict[str, tuple[str, str, Callable[[dict[str, Any]], bool]]] = {
    "media.quality_finding.detected": (
        "media.quality_finding",
        "Kwaliteitsbevinding met hoge ernst",
        lambda p: bron_ernst(p) == "hoog",
    ),
    "media.quality_scan.paused": (
        "media.quality_scan",
        "Kwaliteitsscan gepauzeerd: massale wezen",
        lambda p: p.get("reason") == "mass_orphans",
    ),
}
JL_BEKEND = frozenset(JL_INCIDENT) | JL_INFO | frozenset(JL_VOORWAARDE)


def _jl(ev: EventIn) -> Signaal | None:
    """Alleen de typen uit §10.10; een onbekend type blijft in de inbox en maakt nooit een incident."""
    regel = JL_INCIDENT.get(ev.event_type)
    if regel is None:
        voorwaarde = JL_VOORWAARDE.get(ev.event_type)
        if voorwaarde is None or not voorwaarde[2](ev.payload or {}):
            return None
        regel = (voorwaarde[0], "probleem", voorwaarde[1])
    soort, rol, titel = regel
    onderwerp = f"{ev.entity_type}:{ev.entity_id}"
    # Alleen read_failed heeft een ernst in het bouwplan (hoog); de bronwaarde in de payload gaat voor.
    plan_hoog = ev.event_type == "media.storage.read_failed" and bron_ernst(ev.payload or {}) is None
    ernst = (
        "info"
        if rol == "herstel"
        else ERNST_AFBEELDING["hoog"]
        if plan_hoog
        else _ernst(ev.payload or {}, "waarschuwing")
    )
    return Signaal(
        rol,
        soort,
        f"{JL}:{soort}:{onderwerp}",
        titel,
        ernst,
        JL,
        ev.entity_type,
        ev.entity_id,
        ev.entity_id,
        samenvatting=f"Event {ev.event_type}.",
        details=_safe_details(ev),
        ernst_bron="hoog" if plan_hoog else None,
    )


def classify(ev: EventIn) -> Signaal | None:
    """Het signaal voor dit event, of ``None`` (geen incident; het event blijft wel in de inbox/outbox)."""
    if ev.source_app == APP_ID and ev.stroom == "outbox":
        sig = _hub(ev)
    elif not eigen_domein(ev.source_app, ev.event_type, ev.entity_type, ev.entity_id):
        return None  # buiten het eigen domein: algemene informatie, nooit de regels van de eigenaar (§7)
    elif ev.source_app == HCH and ev.event_type.startswith("sso."):
        sig = _hch(ev)
        if sig is None and ev.event_type not in ("sso.access.revoked", "sso.access.changed"):
            sig = _generic(ev)
    elif ev.source_app == JL and ev.event_type.startswith("media."):
        sig = _jl(ev)
    else:
        sig = _generic(ev)
    if sig is not None and sig.ernst_bron is None:
        woord = bron_ernst(ev.payload or {})
        if woord is not None:
            sig = replace(sig, ernst_bron=woord)
    return sig
