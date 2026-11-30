"""Nabootsing van een TrueNAS-dataset met NFSv4-ACL (system.nfs4_acl_xdr), per inode; gedeeld door de tests van Hub
en executor.

De ACL's volgen de middleware (pool.dataset.create, preset Apps: NFS4_RESTRICTED met ensure_builtins plus
gebruiker apps MODIFY, alles overerfbaar) en ZFS (zfs_acl.c: overerving, zfs_acl_chmod, acl_trivial_access_masks).
"""

from __future__ import annotations

import errno
import os
import stat
import struct
from pathlib import Path

XDR = "system.nfs4_acl_xdr"
FULL, MODIFY, META = 0x1F01FF, 0x1301FF, 0x120088
FD, IO, INH, G = 0x03, 0x08, 0x80, 0x40
OWNER, GROUP, EVERYONE = 1, 2, 3


def acl(*regels: tuple[int, int, int, int, int]) -> bytes:
    """Regels als (soort, vlag, speciaal, masker, wie), zoals ZFS ze in system.nfs4_acl_xdr zet."""
    return struct.pack(">II", 0, len(regels)) + b"".join(struct.pack(">5I", *r) for r in regels)


def triviaal(isdir: bool, mode: int) -> tuple[tuple[int, int, int, int, int], ...]:
    """acl_trivial_access_masks voor modi zonder deny-regels (0700, 0600, 0750)."""
    lees, schrijf, uit = 0x1, 0x6 | (0x40 if isdir else 0), 0x20

    def bits(r: int, w: int, x: int, basis: int) -> int:
        return basis | (lees if mode & r else 0) | (schrijf if mode & w else 0) | (uit if mode & x else 0)

    return (
        (0, 0, 1, bits(0o400, 0o200, 0o100, 0x1E0198), OWNER),
        (0, G, 1, bits(0o040, 0o020, 0o010, META), GROUP),
        (0, 0, 1, bits(0o004, 0o002, 0o001, META), EVERYONE),
    )


def preset_apps(isdir: bool, aclmode: str, ik: int) -> bytes:
    """Wat een nieuwe map of nieuw bestand erft van een dataset met preset Apps (545 = builtin_users)."""
    erf = (FD | INH) if isdir else INH
    named = ((0, G | erf, 0, MODIFY, 545), (0, G | erf, 0, FULL, 544), (0, erf, 0, MODIFY, ik))
    if aclmode == "restricted":  # geen chmod bij het aanmaken: de geërfde regels gelden direct
        return acl((0, erf, 1, FULL, OWNER), (0, G | erf, 1, MODIFY, GROUP), *named)
    # passthrough: de aanmaakmodus wordt met zfs_acl_chmod toegepast; benoemde regels blijven staan
    io = ((0, FD | IO | INH, 1, FULL, OWNER), (0, G | FD | IO | INH, 1, MODIFY, GROUP)) if isdir else ()
    return acl(*io, *named, *triviaal(isdir, 0o700 if isdir else 0o600))


def toegestaan(isdir: bool, ik: int) -> bytes:
    """Preset Apps met alleen toegestane regels: owner@ Full, gebruiker apps Modify, root en 544 Full, overerfbaar."""
    erf = (FD | INH) if isdir else INH
    return acl((0, erf, 1, FULL, OWNER), (0, erf, 0, MODIFY, ik), (0, erf, 0, FULL, 0), (0, G | erf, 0, FULL, 544))


def ingekort(isdir: bool, ik: int) -> bytes:
    """De ACL van de gebruiker: owner@ Full Control en gebruiker apps Modify, overerfbaar."""
    erf = (FD | INH) if isdir else INH
    return acl((0, erf, 1, FULL, OWNER), (0, erf, 0, MODIFY, ik))


class NepZfs:
    """getxattr/setxattr/fchmod van een ZFS-dataset met NFSv4-ACL, per inode.

    aclmode restricted: chmod van een niet-triviale ACL en setacl geven EPERM (zoals gemeld op TrueNAS 25.10);
    ``aanscherpen`` overschrijft dat voor setacl.
    """

    def __init__(self, monkeypatch, erfenis=None, *, aclmode="restricted", aanscherpen=None):
        self.acl: dict[tuple[int, int], bytes] = {}
        self.erfenis, self.aclmode = erfenis, aclmode
        self.aanscherpen = aclmode != "restricted" if aanscherpen is None else aanscherpen
        self.gezet: list[tuple[int, int]] = []
        self._fchmod = os.fchmod
        monkeypatch.setattr(os, "getxattr", self.getxattr)
        monkeypatch.setattr(os, "setxattr", self.setxattr)
        monkeypatch.setattr(os, "fchmod", self.fchmod)

    @staticmethod
    def sleutel(fd: int) -> tuple[int, int]:
        st = os.fstat(fd)
        return st.st_dev, st.st_ino

    @classmethod
    def sleutel_van(cls, pad: Path) -> tuple[int, int]:
        st = pad.stat()
        return st.st_dev, st.st_ino

    def getxattr(self, fd, naam):
        assert isinstance(fd, int)
        if naam != XDR:
            raise OSError(errno.EOPNOTSUPP, "geen handler")
        st = os.fstat(fd)
        if self.sleutel(fd) not in self.acl:
            isdir = stat.S_ISDIR(st.st_mode)
            self.acl[self.sleutel(fd)] = (
                self.erfenis(isdir) if self.erfenis else acl(*triviaal(isdir, stat.S_IMODE(st.st_mode)))
            )
        return self.acl[self.sleutel(fd)]

    def setxattr(self, fd, naam, data):
        assert naam == XDR
        if not self.aanscherpen:
            raise OSError(errno.EPERM, "Operation not permitted")
        isdir = stat.S_ISDIR(os.fstat(fd).st_mode)
        assert data == acl(*triviaal(isdir, 0o700 if isdir else 0o600))  # alleen de triviale ACL wordt gezet
        self.acl[self.sleutel(fd)] = data
        self.gezet.append(self.sleutel(fd))
        self._fchmod(fd, 0o700 if isdir else 0o600)  # zfs_mode_compute van die ACL

    def fchmod(self, fd, mode):
        isdir = stat.S_ISDIR(os.fstat(fd).st_mode)
        huidig = self.getxattr(fd, XDR)
        if huidig != acl(*triviaal(isdir, stat.S_IMODE(os.fstat(fd).st_mode))):
            if self.aclmode == "restricted":
                raise PermissionError(errno.EPERM, "aclmode restricted")
            # passthrough, zfs_acl_chmod (bestand): owner@/group@/everyone@ vervallen, benoemde regels blijven
            regels = struct.iter_unpack(">5I", huidig[8:])
            self.acl[self.sleutel(fd)] = acl(*(r for r in regels if r[2] != 1), *triviaal(isdir, mode))
        else:  # triviale ACL (na Strip ACL): chmod mag ook bij restricted en geeft de triviale ACL van de nieuwe modus
            self.acl[self.sleutel(fd)] = acl(*triviaal(isdir, mode))
        self._fchmod(fd, mode)

    def van(self, pad: Path) -> bytes:
        fd = os.open(pad, os.O_RDONLY)
        try:
            return self.getxattr(fd, XDR)
        finally:
            os.close(fd)
