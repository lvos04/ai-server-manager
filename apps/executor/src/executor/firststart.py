"""Eigen geheimen van de executor: Ed25519-identiteit en ``vault.key`` (0600, map 0700, nooit overschrijven)."""

from __future__ import annotations

import base64
import os
import secrets
import tempfile
from collections.abc import Callable
from pathlib import Path

from asm_policy.bestandsrechten import herstelstap, prive_map
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from executor.geheimbestand import apparaat, prive

IDENTITY = "executor-identity.ed25519"
VAULT_KEY = "vault.key"


class FirstStartError(RuntimeError):
    pass


def _write_exclusive(path: Path, data: bytes) -> None:
    """Rechten eerst, dan inhoud; pas daarna publiceren (``link`` overschrijft nooit). Een geweigerd geheim blijft niet
    achter: het tijdelijke bestand is dan nog leeg en wordt altijd opgeruimd."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        try:
            prive(fd, path, nieuw=True)
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.link(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _read_existing(path: Path) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise FirstStartError(
            f"Bestaand geheim {path} kan niet veilig worden geopend ({exc.strerror}; een symlink is niet toegestaan). "
            f"{herstelstap(path, os.geteuid(), 0o600)} Het geheim wordt niet overschreven."
        ) from exc
    with os.fdopen(fd, "rb") as stream:
        try:
            prive(fd, path)
        except PermissionError as exc:
            raise FirstStartError(
                f"Bestaand geheim {path.name} kan niet veilig worden gelezen: {exc} Het geheim wordt niet overschreven."
            ) from exc
        return stream.read()


def _validate(path: Path, raw: bytes) -> None:
    if not raw.strip():
        raise FirstStartError(f"{path.name} bestaat maar is leeg; bewust niet overschreven.")
    if path.name == VAULT_KEY:
        try:
            ok = len(base64.b64decode(raw.strip(), validate=True)) == 32
        except ValueError:
            ok = False
        if not ok:
            raise FirstStartError(f"{path.name} is geen geldige 32-byte-sleutel; niet overschreven.")
    else:
        try:
            key = serialization.load_pem_private_key(raw, password=None)
        except ValueError as exc:
            raise FirstStartError(f"{path.name} is geen geldige PEM-sleutel; niet overschreven.") from exc
        if not isinstance(key, Ed25519PrivateKey):
            raise FirstStartError(f"{path.name} is geen Ed25519-sleutel; niet overschreven.")


def _identity_pem() -> bytes:
    return Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def _vault_key() -> bytes:
    return base64.b64encode(secrets.token_bytes(32)) + b"\n"


def ensure_secrets(secrets_dir: Path) -> list[str]:
    secrets_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        prive_map(secrets_dir, os.geteuid(), apparaat=apparaat(secrets_dir))
    except OSError as exc:  # ook een symlink als map (ELOOP/ENOTDIR)
        melding = (
            str(exc)
            if isinstance(exc, PermissionError)
            else (
                f"{secrets_dir}: {exc.strerror} (een symlink is niet toegestaan). "
                f"{herstelstap(secrets_dir, os.geteuid(), 0o700)}"
            )
        )
        raise FirstStartError(f"{melding} Bestaande geheimen worden nooit overschreven.") from exc
    created: list[str] = []
    gens: dict[str, Callable[[], bytes]] = {IDENTITY: _identity_pem, VAULT_KEY: _vault_key}
    for name, gen in gens.items():
        path = secrets_dir / name
        if os.path.lexists(path):
            _validate(path, _read_existing(path))
            continue
        try:
            _write_exclusive(path, gen())
        except PermissionError as exc:
            raise FirstStartError(f"Nieuw geheim {name} niet aangemaakt: {exc}") from exc
        created.append(name)
    return created


def public_jwk(secrets_dir: Path) -> dict[str, str] | None:
    path = secrets_dir / IDENTITY
    if not path.exists():
        return None
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        return None
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"kty": "OKP", "crv": "Ed25519", "x": base64.urlsafe_b64encode(raw).rstrip(b"=").decode(), "use": "sig"}
