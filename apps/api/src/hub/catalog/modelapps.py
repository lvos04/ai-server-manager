"""Optionele model-apps (S-P5-63; ADR-0019; contract §1 "Lokale modellen" en §9 aanvulling E-003).

De Hub toont de vijf modelsoorten, met per soort de vaste producent, de status (``uit`` zolang de app niet staat), de
afnemende diensten en de klassieke terugval. Een model-app die ``uit`` staat, telt nooit mee als storing in de
gezondheid van het platform. Bij een installatievoorstel weigert de Hub een tweede producent van dezelfde soort en een
GPU-keuze zolang besluit D08 geen meting heeft.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from hub.errors import HubError
from hub.models import CatalogApp, Decision

GPU_UIT = "uit (geen GPU; meting D08 ontbreekt)"


@dataclass(frozen=True)
class Modelsoort:
    sleutel: str  # API-waarde van het scherm
    kind: str  # ``model_app.kind`` in het manifest
    titel: str
    app_id: str | None  # enige producent; None = geen
    afnemers: tuple[str, ...]
    terugval: str
    niet_beschikbaar: str | None = None  # reden als de soort niet installeerbaar is


MODELSOORTEN: tuple[Modelsoort, ...] = (
    Modelsoort(
        "spraakherkenning",
        "stt",
        "Spraakherkenning",
        "stt",
        ("jelly-leon",),
        "Typen blijft werken; taal- en dialoogcontrole zijn dan niet beschikbaar (onbekend).",
    ),
    Modelsoort(
        "uitspraak",
        "tts",
        "Uitspraak",
        "tts",
        ("zoeken-en-persoonlijke-ai",),
        "Antwoorden blijven tekst; er is geen spraakuitvoer.",
    ),
    Modelsoort(
        "taalmodel",
        "llm",
        "Taalmodel",
        "ollama",
        ("zoeken-en-persoonlijke-ai",),
        "De klassieke zoekroute blijft werken; de experimentele taalmodelroute is uit.",
    ),
    Modelsoort(
        "vertaling",
        "mt",
        "Vertaling",
        None,
        ("jelly-leon",),
        "De klassieke ondertitelroute blijft werken; vertalen geeft 501 capability_unavailable.",
        "Nog niet beschikbaar: wacht op S-P5-103 (image en manifest van de vertaalmotor, besluit BG-18).",
    ),
    Modelsoort(
        "embeddings",
        "embeddings",
        "Embeddings",
        None,
        (),
        "Aanbevelingen en zoeken werken klassiek, zonder embeddings.",
        "Uit door besluit BG-06: er is geen actieve producent.",
    ),
)
KINDS = {s.kind: s for s in MODELSOORTEN}
PRODUCENTEN = {s.app_id: s for s in MODELSOORTEN if s.app_id}


def d08_gemeten(db: Session) -> bool:
    row = db.get(Decision, "D08")
    return row is not None and row.status == "Getest"


def overzicht(db: Session) -> dict[str, Any]:
    staan = set(
        db.scalars(select(CatalogApp.app_id).where(CatalogApp.aanwezig.is_(True), CatalogApp.app_id.in_(PRODUCENTEN)))
    )
    gemeten = d08_gemeten(db)
    soorten = []
    for s in MODELSOORTEN:
        status = "niet_beschikbaar" if s.niet_beschikbaar else "actief" if s.app_id in staan else "uit"
        soorten.append(
            {
                "sleutel": s.sleutel,
                "kind": s.kind,
                "titel": s.titel,
                "producent": s.app_id,
                "status": status,
                "reden": s.niet_beschikbaar,
                "afnemers": list(s.afnemers),
                "terugval": s.terugval,
                "installeerbaar": s.app_id is not None and status == "uit",
                # Uit en niet beschikbaar zijn geen storing; de gezondheid van de app zelf volgt de gewone catalogus.
                "telt_mee_in_gezondheid": status == "actief",
            }
        )
    return {
        "soorten": soorten,
        "gpu": {
            "keuze_beschikbaar": gemeten,
            "standaard": "geen",
            "tekst": "beschikbaar na keuze" if gemeten else GPU_UIT,
        },
    }


def controleer_voorstel(db: Session, app_id: str, manifest: Mapping[str, Any], parameters: Mapping[str, Any]) -> None:
    """Weiger een tweede producent per soort en een GPU zonder D08-meting; apps zonder ``model_app`` slaan over."""
    blok = manifest.get("model_app")
    if not isinstance(blok, Mapping):
        return
    kind = str(blok.get("kind"))
    soort = KINDS.get(kind)
    if soort is None or soort.niet_beschikbaar:
        raise HubError(
            409,
            "modelsoort_niet_beschikbaar",
            (soort.niet_beschikbaar if soort else None) or "Onbekende modelsoort; er wordt niets voorgesteld.",
            {"kind": kind},
        )
    if app_id != soort.app_id:
        raise HubError(
            409,
            "tweede_producent",
            f"Voor {soort.titel.lower()} is {soort.app_id} de enige producent; {app_id} wordt geweigerd.",
            {"kind": kind},
        )
    wil_gpu = blok.get("gpu_required") is True or any(
        "gpu" in str(n).lower() and v not in (None, False, "", "none", "geen") for n, v in parameters.items()
    )
    if wil_gpu and not d08_gemeten(db):
        raise HubError(
            422,
            "gpu_zonder_meting",
            "Een GPU kan pas na een meting van besluit D08; tot dan draait een model-app zonder GPU.",
            {"besluit": "D08"},
        )
