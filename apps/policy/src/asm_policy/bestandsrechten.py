"""Privébestanden op POSIX en TrueNAS-datasets met een overgeërfde NFSv4-ACL (gedeeld door Hub en executor)."""

from __future__ import annotations

import errno
import os
import stat
import struct
from collections.abc import Iterator
from pathlib import Path

_ZFS_ACL = "system.nfs4_acl_xdr"
_NFS_ACL = "system.nfs4_acl"
_SPECIAAL = {1: b"OWNER@", 2: b"GROUP@", 3: b"EVERYONE@"}
_GROEP = 0x40
_OVERERVEN = 0x03  # FILE_INHERIT | DIRECTORY_INHERIT
_ALLEEN_OVERERVEN = 0x08
# READ_ATTRIBUTES, READ_NAMED_ATTRS, READ_ACL, SYNCHRONIZE: ZFS geeft dit group@ en everyone@ in elke triviale ACL
# (acl_trivial_access_masks), ook bij 0600/0700 en na Strip ACL. Het geeft geen toegang tot de inhoud.
_METADATA = 0x00120088
_BEKENDE_RECHTEN = 0x001F01FF
# Naast de eigenaar: root en de TrueNAS-beheerdersgroep builtin_administrators (544).
_TOEGESTAAN = {(False, b"OWNER@"), (False, b"0"), (True, b"544")}
# Eigenaarsrechten van de triviale ZFS-ACL voor 0600 (bestand) en 0700 (map), zonder overerving.
_EIGENAAR_BESTAND = 0x001E019F
_EIGENAAR_MAP = 0x001E01FF


def _acl_regels(data: bytes, naam: str, eigenaar: int) -> Iterator[tuple[int, int, int, bytes]]:
    """ZFS bewaart vijf gehele getallen per ACE. De NFS-client gebruikt een naam van variabele lengte."""
    if naam == _ZFS_ACL:
        aclvlaggen, aantal = struct.unpack_from(">II", data)
        if not aantal or aclvlaggen & ~0x30007 or len(data) != 8 + aantal * 20:
            raise ValueError("Onbekende ACL-kop of lengte.")
        for soort, vlag, speciaal, masker, nummer in struct.iter_unpack(">5I", data[8:]):
            if speciaal == 1 and nummer in _SPECIAAL:
                wie = _SPECIAAL[nummer]
            elif speciaal == 0:
                wie = b"OWNER@" if nummer == eigenaar and not vlag & _GROEP else str(nummer).encode("ascii")
            else:
                raise ValueError("Onbekende ACL-partij.")
            yield soort, vlag, masker, wie
        return

    (aantal,) = struct.unpack_from(">I", data)
    positie = 4
    for _ in range(aantal):
        soort, vlag, masker, lengte = struct.unpack_from(">4I", data, positie)
        positie += 16
        wie = data[positie : positie + lengte]
        einde = positie + ((lengte + 3) & ~3)
        if not lengte or einde > len(data) or any(data[positie + lengte : einde]) or b"\0" in wie:
            raise ValueError("Ongeldige partijnaam of XDR-opvulling.")
        wie.decode("utf-8")
        positie = einde
        yield soort, vlag, masker, wie
    if not aantal or positie != len(data):
        raise ValueError("Onvolledige of extra ACL-gegevens.")


def _acl_is_prive(data: bytes, naam: str, eigenaar: int, *, map_: bool = False) -> bool:
    """Alleen de eigenaar, root en groep 544 mogen meer dan metadata lezen. Eerdere DENY-regels gelden per recht.

    Zoals zfs_zaccess_aces_check geldt INHERIT_ONLY alleen bij een map niet voor het object zelf. Wat een map laat
    overerven krijgt elk nieuw bestand erin (zfs_acl_inherit), zonder de DENY-regels van de map: dat telt dus mee.
    """
    geweigerd: dict[tuple[bool, bytes], int] = {}
    try:
        for soort, vlag, masker, wie in _acl_regels(data, naam, eigenaar):
            if soort not in (0, 1) or vlag & ~0xCF or masker & ~_BEKENDE_RECHTEN:
                return False
            groep = bool(vlag & _GROEP)
            if groep and wie in (b"OWNER@", b"EVERYONE@"):
                return False
            partij = (groep, wie)
            if partij in _TOEGESTAAN:
                continue
            if soort == 0 and map_ and vlag & _OVERERVEN and masker & ~_METADATA:
                return False
            if map_ and vlag & _ALLEEN_OVERERVEN:
                continue
            if soort == 1:
                geweigerd[partij] = geweigerd.get(partij, 0) | masker
            elif masker & ~(_METADATA | geweigerd.get(partij, 0) | geweigerd.get((False, b"EVERYONE@"), 0)):
                return False
    except (struct.error, ValueError):
        return False
    return True


def _nfs4_acl(fd: int) -> list[tuple[str, bytes]]:
    gevonden = []
    for naam in (_ZFS_ACL, _NFS_ACL):
        try:
            gevonden.append((naam, os.getxattr(fd, naam)))
        except OSError as exc:
            if exc.errno in (errno.ENODATA, errno.ENOTSUP):
                continue
            raise PermissionError("De NFSv4-ACL is niet leesbaar.") from exc
    return gevonden


def _triviale_acl(map_: bool) -> bytes:
    """Wat ZFS na Strip ACL voor 0700/0600 zet: daardoor werkt chmod ook weer onder aclmode restricted."""
    regels = ((_EIGENAAR_MAP if map_ else _EIGENAAR_BESTAND, 0, 1), (_METADATA, _GROEP, 2), (_METADATA, 0, 3))
    return struct.pack(">II", 0, len(regels)) + b"".join(
        struct.pack(">5I", 0, vlag, 1, masker, wie) for masker, vlag, wie in regels
    )


def _modus(fd: int, mode: int, eigenaar: int) -> int:
    st = os.fstat(fd)
    juist_type = stat.S_ISDIR(st.st_mode) if mode == 0o700 else stat.S_ISREG(st.st_mode)
    if not juist_type or st.st_uid != eigenaar or st.st_mode & stat.S_IWOTH:
        raise PermissionError(
            f"Onveilig bestandstype, eigenaar of schrijfrecht voor anderen (eigenaar {st.st_uid}, "
            f"modus {stat.S_IMODE(st.st_mode):04o}; verwacht een {'map' if mode == 0o700 else 'gewoon bestand'} "
            f"van gebruiker {eigenaar})."
        )
    return stat.S_IMODE(st.st_mode)


def prive_rechten(fd: int, mode: int, eigenaar: int, *, nieuw: bool = False, apparaat: int | None = None) -> bool:
    """Controleer de geopende inode en meld of de rechten naar de gevraagde modus zijn aangescherpt.

    Met een NFSv4-ACL beslist de ACL; een te ruime ZFS-ACL wordt vervangen door de triviale ACL van ``mode``.
    chmod helpt daar niet: aclmode restricted weigert het en passthrough laat benoemde regels staan. Met ``apparaat``
    (st_dev van de eigen dataset) wordt een ACL buiten die dataset (geneste dataset of mount) nooit vervangen.
    """
    voor = _modus(fd, mode, eigenaar)
    map_ = mode == 0o700
    acls = _nfs4_acl(fd)
    if acls:
        if all(_acl_is_prive(data, naam, eigenaar, map_=map_) for naam, data in acls):
            return False
        if [naam for naam, _ in acls] != [_ZFS_ACL]:
            raise PermissionError("De NFSv4-ACL geeft anderen toegang en is niet automatisch aan te scherpen.")
        if apparaat is not None and os.fstat(fd).st_dev != apparaat:
            raise PermissionError(
                "De NFSv4-ACL geeft anderen toegang; dit pad ligt buiten de eigen dataset en wordt niet automatisch "
                "aangescherpt."
            )
        try:
            os.setxattr(fd, _ZFS_ACL, _triviale_acl(map_))
        except OSError as exc:
            raise PermissionError(
                f"De NFSv4-ACL geeft anderen toegang en aanscherpen mislukte ({exc.strerror})."
            ) from exc
        _modus(fd, mode, eigenaar)
        if not all(_acl_is_prive(data, naam, eigenaar, map_=map_) for naam, data in _nfs4_acl(fd)):
            raise PermissionError("De NFSv4-ACL bewijst na aanscherpen geen afgeschermde toegang.")
        return True
    if not nieuw and voor == mode:
        return False
    os.fchmod(fd, mode)
    na = _modus(fd, mode, eigenaar)
    if na != mode:
        raise PermissionError("De gevraagde privérechten zijn na chmod niet bevestigd.")
    return voor != na


def herstelstap(path: Path, eigenaar: int, mode: int) -> str:
    return (
        f"Herstel: geef {path} eigenaar {eigenaar} (apps) en modus {mode:04o}. Bij een NFSv4-ACL (preset Apps): "
        f"alleen owner@, gebruiker {eigenaar}, root en groep builtin_administrators (544) mogen meer dan "
        "attributen lezen; verwijder everyone@, group@ en andere gebruikers of groepen met leesrecht, "
        "of kies Strip ACL."
    )


def gevonden(fd: int) -> str:
    st = os.fstat(fd)
    return f"Gevonden: eigenaar {st.st_uid}, modus {stat.S_IMODE(st.st_mode):04o}."


def prive_map(path: Path, eigenaar: int, *, postgres: bool = False, apparaat: int | None = None) -> None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    except PermissionError as exc:
        raise PermissionError(f"{path}: {exc} {herstelstap(path, eigenaar, 0o700)}") from exc
    try:
        prive_rechten(fd, 0o700, eigenaar, apparaat=apparaat)
        if postgres and stat.S_IMODE(os.fstat(fd).st_mode) not in (0o700, 0o750):
            raise PermissionError("PostgreSQL vereist maprechten 0700 of 0750.")
    except PermissionError as exc:
        raise PermissionError(f"{path}: {exc} {gevonden(fd)} {herstelstap(path, eigenaar, 0o700)}") from exc
    finally:
        os.close(fd)
