"""Een begrensd flowconcept als tekst en uitgeschakelde Node-RED-tab (B02-010)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from hub.timeutil import UtcDateTime

Gebeurtenis = Literal["app.health.changed", "alert.instance.fired", "backup.run.failed"]


class FlowConcept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wanneer: Gebeurtenis
    dan: Literal["toon_eventtype"]


def voorstel(concept: FlowConcept, sleutel: uuid.UUID) -> dict[str, Any]:
    # Alle node-eigenschappen komen uit de Hub. De proef bevat uitsluitend het geselecteerde eventtype.
    tab = sleutel.hex
    proef, keuze, toon = (f"{tab}-{naam}" for naam in ("proef", "filter", "toon"))
    tekst = f"Wanneer {concept.wanneer} binnenkomt, toon het eventtype in het lokale debugvenster."
    return {
        "status": "concept",
        "tekst": tekst,
        "concept": [
            {"id": tab, "type": "tab", "label": concept.wanneer, "disabled": True, "info": tekst},
            {
                "id": proef,
                "z": tab,
                "type": "inject",
                "name": "Testgebeurtenis",
                "props": [{"p": "event_type", "v": concept.wanneer, "vt": "str"}],
                "once": False,
                "repeat": "",
                "wires": [[keuze]],
                "x": 140,
                "y": 100,
            },
            {
                "id": keuze,
                "z": tab,
                "type": "switch",
                "property": "event_type",
                "propertyType": "msg",
                "rules": [{"t": "eq", "v": concept.wanneer, "vt": "str"}],
                "outputs": 1,
                "wires": [[toon]],
                "x": 370,
                "y": 100,
            },
            {
                "id": toon,
                "z": tab,
                "type": "debug",
                "active": True,
                "tosidebar": True,
                "console": False,
                "tostatus": False,
                "complete": "event_type",
                "targetType": "msg",
                "wires": [],
                "x": 560,
                "y": 100,
            },
        ],
    }


class ZandbakUit(BaseModel):
    concept_id: uuid.UUID
    wanneer: Gebeurtenis
    passend: int | None
    afwijkend: int | None
    observed_at: UtcDateTime


def meet(concept: FlowConcept, nodes: list[dict[str, Any]]) -> tuple[int | None, int | None]:
    """Simuleer uitsluitend de verbindingen inject → gelijkheidsfilter → lokale debuguitgang."""
    if [n.get("type") for n in nodes] != ["tab", "inject", "switch", "debug"]:
        return None, None
    tab, inject, keuze, debug = nodes
    if not (
        tab.get("disabled") is True
        and tab.get("label") == concept.wanneer
        and all(n.get("z") == tab["id"] for n in (inject, keuze, debug))
        and inject.get("wires") == [[keuze["id"]]]
        and keuze.get("wires") == [[debug["id"]]]
        and debug.get("wires") == []
        and inject.get("once") is False
        and inject.get("repeat") == ""
        and keuze.get("propertyType") == "msg"
        and keuze.get("property") == "event_type"
        and debug.get("active") is True
        and debug.get("tosidebar") is True
        and debug.get("console") is False
        and debug.get("tostatus") is False
        and debug.get("targetType") == "msg"
        and debug.get("complete") == "event_type"
    ):
        return None, None
    props, regels = inject.get("props"), keuze.get("rules")
    if props != [{"p": "event_type", "v": concept.wanneer, "vt": "str"}] or not isinstance(regels, list):
        return None, None
    if (
        len(regels) != 1
        or not isinstance(regels[0], dict)
        or regels[0].get("t") != "eq"
        or regels[0].get("vt") != "str"
    ):
        return None, None
    filterwaarde = regels[0].get("v")
    return int(props[0]["v"] == filterwaarde), int(filterwaarde == "zandbak.controle")
