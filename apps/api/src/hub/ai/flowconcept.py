"""Een begrensd flowconcept als tekst en uitgeschakelde Node-RED-tab (B02-010)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class FlowConcept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wanneer: Literal["app.health.changed", "alert.instance.fired", "backup.run.failed"]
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
