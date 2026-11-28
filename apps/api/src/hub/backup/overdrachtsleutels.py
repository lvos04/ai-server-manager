"""Beheer de overgedragen Hub-identiteit en kluissleutel in dezelfde transactie als het herstel.

De eerste-start-kluissleutel van deze host omsluit deze ene sleutelset. Iedere lezer kiest de
gecommitteerde set. Zo kan een rollback of processtop geen halve sleutelwissel publiceren.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Self

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy.orm import Session

from hub.keys import KeyRing
from hub.models import HubSetting
from hub.vault import Vault, VaultError

ONTVANGST = "backup.draagbaar.herstel"
SLEUTELREF = "vault://hub/draagbare-sleutels"


class Sleutels(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    identiteit: str
    jwt: str
    beleid: str
    kluis: str

    @model_validator(mode="after")
    def geldig(self) -> Self:
        if any(len(base64.b64decode(w, validate=True)) != 32 for w in self.model_dump().values()):
            raise ValueError("Ongeldige lengte van een Hub-sleutel.")
        return self

    def ring(self) -> KeyRing:
        def privaat(w: str) -> Ed25519PrivateKey:
            return Ed25519PrivateKey.from_private_bytes(base64.b64decode(w))

        return KeyRing(privaat(self.jwt), privaat(self.beleid), privaat(self.identiteit))

    def vault(self) -> Vault:
        return Vault(base64.b64decode(self.kluis))

    def verzegel(self, map_: Path, bundelhash: str) -> dict[str, str]:
        host = Vault.from_file(map_ / "vault.key")
        nonce, inhoud = host.encrypt(SLEUTELREF, self.model_dump_json())
        return {"bundel_sha256": bundelhash, "nonce": nonce.hex(), "inhoud": inhoud.hex()}


def overgedragen(db: Session, map_: Path) -> Sleutels | None:
    rij = db.get(HubSetting, ONTVANGST)
    if rij is None:
        return None
    try:
        host = Vault.from_file(map_ / "vault.key")
        tekst = host.decrypt(SLEUTELREF, bytes.fromhex(rij.waarde["nonce"]), bytes.fromhex(rij.waarde["inhoud"]))
        return Sleutels.model_validate_json(tekst)
    except (KeyError, TypeError, ValueError, InvalidTag) as exc:
        raise VaultError("De overgedragen Hub-sleutelset is onleesbaar.") from exc


def exporteer(db: Session, map_: Path) -> Sleutels:
    if bestaand := overgedragen(db, map_):
        return bestaand
    ring = KeyRing.load(map_)
    return Sleutels(
        identiteit=base64.b64encode(ring.identity.private_bytes_raw()).decode(),
        jwt=base64.b64encode(ring.jwt_signing.private_bytes_raw()).decode(),
        beleid=base64.b64encode(ring.policy_signing.private_bytes_raw()).decode(),
        kluis=(map_ / "vault.key").read_text("ascii").strip(),
    )


def actieve_ring(db: Session, map_: Path) -> KeyRing:
    set_ = overgedragen(db, map_)
    return set_.ring() if set_ else KeyRing.load(map_)


def actieve_kluis(db: Session, map_: Path) -> Vault:
    set_ = overgedragen(db, map_)
    return set_.vault() if set_ else Vault.from_file(map_ / "vault.key")
