"""Lees uitsluitend bouwbewijs dat bij de ingebakken Hub-versie en commit hoort."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer, ValidationError, model_validator

from hub.timeutil import iso, utcnow

BEWIJSMAP = Path("/usr/local/share/asm/veiligheid")
Categorie = Literal["EX17", "EX18", "EX19", "EX20", "EX21", "EX27"]
Versie = Annotated[str, Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$", max_length=32)]
Commit = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]


class Toets(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categorie: Categorie
    uitkomst: Literal["in_orde", "afwijking", "onvolledig"]
    aantal: int = Field(ge=0, strict=True)


class Rapport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    versie: Versie
    commit: Commit
    observed_at: Annotated[AwareDatetime, PlainSerializer(iso, return_type=str)]
    toetsen: list[Toets]

    @model_validator(mode="after")
    def controleer_dekking(self) -> Rapport:
        vereist = get_args(Categorie)
        if len(self.toetsen) != len(vereist) or {t.categorie for t in self.toetsen} != set(vereist):
            raise ValueError("Iedere vereiste categorie moet precies eenmaal voorkomen.")
        if any(t.uitkomst == "in_orde" and t.aantal == 0 for t in self.toetsen):
            raise ValueError("Een lege proef heeft geen positieve uitkomst.")
        return self


class ReleaseStand(BaseModel):
    versie: Versie | None = None
    commit: Commit | None = None
    status: Literal["onbekend", "geblokkeerd", "getoetst"] = "onbekend"
    rapport: Rapport | None = None


def lees(mapnaam: Path) -> ReleaseStand:
    stand = ReleaseStand()
    try:
        versie = (mapnaam / "versie").read_text().strip()
        commit = (mapnaam / "commit").read_text().strip()
        if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", versie) and len(versie) <= 32:
            stand.versie = versie
        if re.fullmatch(r"[a-f0-9]{40}", commit):
            stand.commit = commit
        rapport = Rapport.model_validate_json((mapnaam / "rapport.json").read_bytes())
    except (OSError, UnicodeError, ValidationError):
        return stand
    if (rapport.versie, rapport.commit) != (stand.versie, stand.commit) or rapport.observed_at > utcnow():
        return stand
    stand.rapport = rapport
    stand.status = "getoetst" if all(t.uitkomst == "in_orde" for t in rapport.toetsen) else "geblokkeerd"
    return stand
