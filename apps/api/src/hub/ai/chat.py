"""Vrije vragen ontsluiten alleen lokale leesbronnen. Gesprekstekst blijft buiten opslag en audit."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from hub.ai import kennis, tegoed, triage
from hub.config import Settings
from hub.deps import Principal
from hub.registry import measured_apps
from hub.timeutil import UtcDateTime, parse_brondatum, utcnow

Onderwerp = Literal["tegoed", "inventaris", "incident"]
Uitkomst = Literal[
    "kies_bron",
    "kies_incident",
    "meting_nodig",
    "app_aantal",
    "incidentregel",
    "uitgeschakeld",
    "d09_open",
    "tegoed_onbekend",
    "tegoed_op",
    "beschikbaar",
]


class ChatVraag(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    vraag: str = Field(min_length=1, max_length=1000)
    incident_id: uuid.UUID | None = None
    vorig_onderwerp: Onderwerp | None = None


class ChatAntwoord(BaseModel):
    uitkomst: Uitkomst
    onderwerp: Onderwerp | None = None
    bron: str | None = None
    observed_at: UtcDateTime | None = None
    waarde: int | None = Field(default=None, ge=0)
    regel: str | None = None
    zekerheid: float | None = Field(default=None, ge=0, le=1)


def onderwerp(vraag: ChatVraag) -> Onderwerp | None:
    woorden = set(re.findall(r"[^\W_]+", vraag.vraag.casefold()))
    if woorden & {"tegoed", "krediet", "saldo", "budget", "eenheden", "credits", "kosten"}:
        return "tegoed"
    if woorden & {"incident", "storing", "oorzaak", "runbook", "diagnose", "logregels", "herstel", "repareer"}:
        return "incident"
    if woorden & {"apps", "applicaties", "inventaris", "appinventaris"}:
        return "inventaris"
    if woorden & {"bron", "meting", "stand", "zeker", "wanneer", "waarom", "daarvan"}:
        return vraag.vorig_onderwerp or ("incident" if vraag.incident_id else None)
    return None


def antwoord(db: Session, settings: Settings, principal: Principal, vraag: ChatVraag) -> ChatAntwoord:
    soort = onderwerp(vraag)
    nu = utcnow()
    if soort == "tegoed":
        saldo = tegoed.stand(db, settings, nu)
        code = (
            saldo.status
            if saldo.status in ("uitgeschakeld", "d09_open", "tegoed_op", "beschikbaar")
            else "tegoed_onbekend"
        )
        return ChatAntwoord(
            uitkomst=code,
            onderwerp=soort,
            bron="/api/v1/ai/providers",
            observed_at=nu,
            waarde=saldo.beschikbaar if code in ("beschikbaar", "tegoed_op") else None,
        )
    if soort == "inventaris":
        inv = measured_apps(db, settings)
        tijd = parse_brondatum(inv["observed_at"])
        bekend = (
            tijd is not None
            and tijd <= nu
            and inv["status"] == "ok"
            and not inv["verouderd"]
            and isinstance(inv["data"], list)
        )
        return ChatAntwoord(
            uitkomst="app_aantal" if bekend else "meting_nodig",
            onderwerp=soort,
            bron="/api/v1/inventory/apps",
            observed_at=tijd,
            waarde=len(inv["data"]) if bekend else None,
        )
    if soort != "incident":
        return ChatAntwoord(uitkomst="kies_bron")
    if vraag.incident_id is None:
        return ChatAntwoord(uitkomst="kies_incident", onderwerp=soort)
    inc = kennis.incident(db, vraag.incident_id, principal)
    bron = kennis.lees(db, settings, inc, principal)
    regel, _ = triage.beoordeel(db, inc, bron)
    tijdstip: datetime = bron.incident.observed_at
    actueel = 0 <= (nu - tijdstip).total_seconds() <= 900
    # Alleen vaste regelcodes kunnen als conclusie verschijnen. Ruwe hypothesen, logs en opdrachten hebben geen uitvoerpad.
    bekend = actueel and regel in {
        "proces_gecrasht",
        "av1_stilgevallen",
        "opslag",
        "backup",
        "authenticatie",
        "meerdere_apps_en_inventaris",
        "meerdere_apps_en_pool",
        "meerdere_apps",
        "reden_bron",
        "reden_kanaal",
        "reden_inventaris",
        "audit",
        "truenas_staat",
        "opgelost",
        "gesnoozed",
    }
    return ChatAntwoord(
        uitkomst="incidentregel" if bekend else "meting_nodig",
        onderwerp=soort,
        bron=f"/api/v1/ai/kennis/{inc.id}",
        observed_at=tijdstip,
        regel=regel if bekend else None,
        zekerheid=bron.incident.zekerheid if bekend and regel == bron.incident.regel else None,
    )
