"""Vast formaat voor de draagbare Hub-bundel. Alleen geauthenticeerde ciphertext verlaat het proces."""

from __future__ import annotations

import json
import secrets
import zlib
from threading import BoundedSemaphore
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from hub.errors import HubError

MAGIC = b"HUBBUNDEL\x01"
MAX_INHOUD = 64 * 1024 * 1024
MAX_BUNDEL = MAX_INHOUD + 65536
_KDF_SLOTEN = BoundedSemaphore(2)


def ongeldig() -> HubError:
    return HubError(422, "bundel_ongeldig", "De wachtzin is onjuist of de bundel is onleesbaar.")


def _cipher(wachtzin: str, zout: bytes) -> AESGCM:
    with _KDF_SLOTEN:
        kdf = Scrypt(salt=zout, length=32, n=2**16, r=8, p=2)
        return AESGCM(kdf.derive(wachtzin.encode()))


def versleutel(inhoud: dict[str, Any], wachtzin: str) -> bytes:
    raw = json.dumps(inhoud, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > MAX_INHOUD:
        raise HubError(413, "bundel_te_groot", "De bundel overschrijdt de grens van 64 MiB uitgepakte gegevens.")
    zout, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    kop = MAGIC + zout + nonce
    return kop + _cipher(wachtzin, zout).encrypt(nonce, zlib.compress(raw), kop)


def ontsleutel(data: bytes, wachtzin: str) -> dict[str, Any]:
    begin = len(MAGIC)
    eind = begin + 28
    if not data.startswith(MAGIC) or not eind + 16 <= len(data) <= MAX_BUNDEL:
        raise ongeldig()
    try:
        compressed = _cipher(wachtzin, data[begin : begin + 16]).decrypt(
            data[begin + 16 : eind], data[eind:], data[:eind]
        )
        decoder = zlib.decompressobj()
        raw = decoder.decompress(compressed, MAX_INHOUD + 1)
        if len(raw) > MAX_INHOUD or not decoder.eof or decoder.unused_data:
            raise ongeldig()
        inhoud = json.loads(raw)
    except (InvalidTag, ValueError, zlib.error, RecursionError):
        raise ongeldig() from None
    if not isinstance(inhoud, dict):
        raise ongeldig()
    return inhoud
