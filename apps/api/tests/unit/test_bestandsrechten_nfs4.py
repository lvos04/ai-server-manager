"""Privérechten op een TrueNAS-dataset met NFSv4-ACL (system.nfs4_acl_xdr), nagebootst per inode.

De ACL's volgen de middleware (pool.dataset.create, preset Apps: NFS4_RESTRICTED met ensure_builtins plus
gebruiker apps MODIFY, alles overerfbaar) en ZFS (zfs_acl.c: overerving, zfs_acl_chmod, acl_trivial_access_masks).
"""

from __future__ import annotations

import errno
import importlib.util
import os
import stat
import struct
from pathlib import Path

import pytest

from hub.bestandsrechten import _acl_is_prive, prive_map
from hub.firststart import ED25519_KEYS, VAULT_KEY, WEB_KEY, FirstStartError, ensure_secrets, verify_setup_code

XDR = "system.nfs4_acl_xdr"
FULL, MODIFY, META = 0x1F01FF, 0x1301FF, 0x120088
FD, IO, INH, G = 0x03, 0x08, 0x80, 0x40
OWNER, GROUP, EVERYONE = 1, 2, 3
GEHEIMEN = [*ED25519_KEYS, VAULT_KEY, WEB_KEY]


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


def ingekort(isdir: bool, ik: int) -> bytes:
    """De ACL van de gebruiker: owner@ Full Control en gebruiker apps Modify, overerfbaar."""
    erf = (FD | INH) if isdir else INH
    return acl((0, erf, 1, FULL, OWNER), (0, erf, 0, MODIFY, ik))


class NepZfs:
    """getxattr/setxattr/fchmod van een ZFS-dataset met NFSv4-ACL, per inode."""

    def __init__(self, monkeypatch, erfenis=None, *, aclmode="restricted", aanscherpen=True):
        self.acl: dict[tuple[int, int], bytes] = {}
        self.erfenis, self.aclmode, self.aanscherpen = erfenis, aclmode, aanscherpen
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
        self._fchmod(fd, mode)

    def van(self, pad: Path) -> bytes:
        fd = os.open(pad, os.O_RDONLY)
        try:
            return self.getxattr(fd, XDR)
        finally:
            os.close(fd)


def _mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_preset_apps_eerste_start_scherpt_map_en_nieuwe_geheimen_aan(tmp_path, monkeypatch, aclmode):
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, aclmode, ik), aclmode=aclmode)
    d = tmp_path / "secrets"
    res = ensure_secrets(d)
    assert sorted(res.created) == sorted(GEHEIMEN)
    assert zfs.van(d) == acl(*triviaal(True, 0o700)) and _mode(d) == 0o700
    for naam in [*GEHEIMEN, "setup-code.json"]:
        assert zfs.van(d / naam) == acl(*triviaal(False, 0o600)), naam
        assert _mode(d / naam) == 0o600
    assert verify_setup_code(d, res.setup_code or "")


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_preset_apps_bestaande_geheimen_blijven_gelijk_en_worden_afgeschermd(tmp_path, monkeypatch, aclmode):
    d = tmp_path / "secrets"
    ensure_secrets(d)  # zoals 0.1.0 ze maakte
    inhoud = {n: (d / n).read_bytes() for n in GEHEIMEN}
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, aclmode, ik), aclmode=aclmode)
    res = ensure_secrets(d)
    assert res.created == [] and sorted(res.tightened) == sorted(GEHEIMEN)
    assert {n: (d / n).read_bytes() for n in GEHEIMEN} == inhoud
    assert all(zfs.van(d / n) == acl(*triviaal(False, 0o600)) for n in GEHEIMEN)
    zfs.gezet.clear()
    assert ensure_secrets(d).tightened == []
    assert zfs.gezet == [NepZfs.sleutel_van(d / "setup-code.json")]  # alleen de nieuwe setupcode erft de preset


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_ingekorte_acl_van_de_gebruiker_wordt_zonder_wijziging_geaccepteerd(tmp_path, monkeypatch, aclmode):
    ik = os.geteuid()
    d = tmp_path / "secrets"
    ensure_secrets(d)
    inhoud = {n: (d / n).read_bytes() for n in GEHEIMEN}
    for p in (d, *(d / n for n in GEHEIMEN)):
        p.chmod(0o700)  # owner@ Full Control geeft ook uitvoerrecht
    zfs = NepZfs(monkeypatch, lambda isdir: ingekort(isdir, ik), aclmode=aclmode)
    res = ensure_secrets(d)
    prive_map(d, ik)
    assert res.tightened == [] and zfs.gezet == []
    assert {n: (d / n).read_bytes() for n in GEHEIMEN} == inhoud


def test_na_strip_acl_slagen_map_postgres_en_geheimen(tmp_path, monkeypatch):
    ik = os.geteuid()
    d = tmp_path / "secrets"
    ensure_secrets(d)
    pg = tmp_path / "postgres"
    pg.mkdir(mode=0o700)
    zfs = NepZfs(monkeypatch)  # triviale ACL uit de modus, zoals ZFS na Strip ACL
    assert zfs.van(d) == acl(*triviaal(True, 0o700))
    prive_map(pg, ik, postgres=True)
    prive_map(d, ik)
    res = ensure_secrets(d)
    assert res.tightened == [] and zfs.gezet == []


VREEMD = {
    "everyone@ leest": (0, 0, 1, 0x1 | META, EVERYONE),
    "andere gebruiker leest": (0, 0, 0, 0x1 | META, 4321),
    "builtin_users leest": (0, G, 0, MODIFY, 545),
}


@pytest.mark.parametrize("regel", VREEMD.values(), ids=VREEMD.keys())
def test_lezen_door_anderen_wordt_geweigerd_met_herstelstap(tmp_path, monkeypatch, regel):
    ik = os.geteuid()
    d = tmp_path / "secrets"
    ensure_secrets(d)
    inhoud = (d / VAULT_KEY).read_bytes()
    NepZfs(monkeypatch, lambda isdir: acl((0, 0, 1, FULL, OWNER), regel), aanscherpen=False)
    with pytest.raises(PermissionError) as fout:
        prive_map(d, ik)
    assert str(d) in str(fout.value) and "Herstel:" in str(fout.value) and "eigenaar" in str(fout.value)
    monkeypatch.setattr("hub.firststart.prive_map", lambda *a: None)
    with pytest.raises(FirstStartError, match="kan niet veilig worden gelezen") as fout:
        ensure_secrets(d)
    assert "Herstel:" in str(fout.value) and str(d / ED25519_KEYS[0]) in str(fout.value)
    assert (d / VAULT_KEY).read_bytes() == inhoud


@pytest.mark.parametrize("regel", VREEMD.values(), ids=VREEMD.keys())
def test_lezen_door_anderen_wordt_weggehaald_als_dat_mag(tmp_path, monkeypatch, regel):
    d = tmp_path / "secrets"
    d.mkdir(mode=0o700)
    zfs = NepZfs(monkeypatch, lambda isdir: acl((0, 0, 1, FULL, OWNER), regel))
    prive_map(d, os.geteuid())
    assert zfs.van(d) == acl(*triviaal(True, 0o700))


@pytest.mark.parametrize(
    ("regel", "prive"),
    [
        ((0, G, 0, FULL, 544), True),  # builtin_administrators
        ((0, 0, 0, FULL, 0), True),  # root
        ((0, 0, 0, META, 4321), True),  # alleen attributen
        ((0, G, 0, 0x1, 545), False),
        ((0, 0, 0, 0x1, 4321), False),
        ((0, G, 0, FULL, 0), False),  # groep 0 is niet de beheerdersgroep
        ((0, 0, 1, 0x1, EVERYONE), False),
        ((0, G, 1, 0x1, GROUP), False),
        ((0, 0, 1, 0x40000, EVERYONE), False),  # WRITE_ACL
    ],
)
def test_welke_acl_regels_worden_geaccepteerd(regel, prive):
    assert _acl_is_prive(acl((0, 0, 1, FULL, OWNER), regel), XDR, 568) is prive


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_supervisor_bereidt_dataset_met_preset_apps_voor(tmp_path, monkeypatch, aclmode):
    deploy = Path(__file__).resolve().parents[4] / "deploy"
    monkeypatch.syspath_prepend(str(deploy / "common"))
    spec = importlib.util.spec_from_file_location("hub_supervisor_preset", deploy / "allinone/supervisor.py")
    assert spec is not None and spec.loader is not None
    supervisor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(supervisor)
    data = tmp_path / "data"
    data.mkdir()

    def fout(melding, *args):
        raise AssertionError(melding)

    for naam, waarde in {
        "DATA": data,
        "PGDATA": data / "postgres",
        "SOCKET_DIR": tmp_path / "socket",
        "WEB_SERVER": tmp_path / "geen-web",
        "UID": os.getuid(),
        "GID": os.getgid(),
        "fail": fout,
    }.items():
        monkeypatch.setattr(supervisor, naam, waarde)
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, aclmode, ik), aclmode=aclmode)
    supervisor.prepare_dirs()
    for naam in ("postgres", "secrets", "backups"):
        assert zfs.van(data / naam) == acl(*triviaal(True, 0o700)) and _mode(data / naam) == 0o700
