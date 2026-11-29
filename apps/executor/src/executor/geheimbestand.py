"""Rechten van de geheimbestanden in ``/appdata/secrets`` (``hub-link.json``, ``naslink.json``, eigen sleutels).

Dezelfde regels als de Hub (:mod:`asm_policy.bestandsrechten`). Een TrueNAS-dataset met de preset *Apps* geeft elk
nieuw bestand de overerfbare ACL van de dataset, met onder meer groep builtin_users (545) MODIFY; de 0600 van
``open()`` en een latere ``chmod`` helpen daar niet. Daarom:

- met een NFSv4-ACL mogen alleen de eigenaar, root en groep builtin_administrators (544) meer dan attributen lezen;
  AUDIT/ALARM, onbekende vlaggen en een onleesbare ACL tellen als te ruim;
- een te ruime ACL vervangt de executor zelf door de triviale ACL van 0700/0600 (zoals Strip ACL), alleen op een
  inode in de eigen dataset (st_dev van ``/appdata``) en nooit via een symlink; de inhoud verandert nooit;
- lukt dat niet, dan weigert hij met pad, eigenaar, modus en een herstelstap;
- op een gewoon bestandssysteem blijft voor de koppelbestanden alleen 0600 goed, zoals voorheen.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from asm_policy.bestandsrechten import gevonden, herstelstap, prive_rechten

log = logging.getLogger("executor.geheimen")

# TrueNAS (ZFS op Linux) toont de NFSv4-ACL als ``system.nfs4_acl_xdr``; de Linux-NFS-client als ``system.nfs4_acl``.
NFS4_ACL_XATTRS = ("system.nfs4_acl_xdr", "system.nfs4_acl")


def apparaat(secrets_dir: Path) -> int:
    """st_dev van de eigen dataset (``/appdata``): alleen daarbinnen zet de executor zelf een ACL."""
    return os.stat(secrets_dir.parent).st_dev


def nfs4_acl(fd: int) -> bool:
    for naam in NFS4_ACL_XATTRS:
        try:
            os.getxattr(fd, naam)
            return True
        except OSError:
            continue
    return False


def prive(fd: int, pad: Path, *, nieuw: bool = False) -> bool:
    """Toets het geopende geheim (0600) en scherp het zo nodig aan; ``PermissionError`` met pad, eigenaar, modus en
    herstelstap. ``nieuw``: vóór er inhoud in komt (de aanroeper ruimt het lege bestand op bij een weigering)."""
    try:
        return prive_rechten(fd, 0o600, os.geteuid(), nieuw=nieuw, apparaat=apparaat(pad.parent))
    except PermissionError as exc:
        raise PermissionError(f"{pad}: {exc} {gevonden(fd)} {herstelstap(pad, os.geteuid(), 0o600)}") from exc


def eigen_geheim(fd: int, pad: Path) -> bool:
    """Of het geopende bestand een geheim van de executor mag zijn (zie de moduletekst); weigeringen komen in de log."""
    try:
        if not nfs4_acl(fd) and os.fstat(fd).st_mode & 0o077:
            raise PermissionError(
                f"{pad}: groep of anderen hebben rechten. {gevonden(fd)} {herstelstap(pad, os.geteuid(), 0o600)}"
            )
        prive(fd, pad)
    except PermissionError as exc:
        log.warning("Geheim niet gebruikt (fail-closed): %s", exc)
        return False
    return True
