"""Geheimen van de executor op een TrueNAS-dataset met NFSv4-ACL (nagebootst per inode, Sim-getest).

Dezelfde regels als de Hub: alleen de eigenaar, root en groep builtin_administrators (544) mogen meer dan
attributen lezen. Een te ruime ACL (preset Apps: builtin_users 545 MODIFY) zet de executor terug naar de triviale
ACL van 0700/0600; kan dat niet, dan weigert hij met pad, eigenaar, modus en herstelstap. De inhoud blijft gelijk.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from nfs4_nabootsing import EVERYONE, FD, FULL, IO, META, OWNER, G, NepZfs, acl, ingekort, preset_apps, triviaal

import executor.firststart as firststart
import executor.geheimbestand as geheimbestand
from executor.firststart import IDENTITY, VAULT_KEY, FirstStartError, ensure_secrets
from executor.hublink import HubLinkStore
from executor.naslink import NasLinkStore

GEHEIMEN = [IDENTITY, VAULT_KEY]
KOPPEL = ["hub-link.json", "naslink.json"]
MAP, BESTAND = acl(*triviaal(True, 0o700)), acl(*triviaal(False, 0o600))


def _koppel(d: Path) -> None:
    with HubLinkStore(d).update():
        pass
    NasLinkStore(d).set_pending("nas.invalid", 443, "AA:BB")


def _leesbaar(d: Path) -> bool:
    return not HubLinkStore(d).read().get("_onleesbaar") and not NasLinkStore(d).read().get("_onleesbaar")


def _inhoud(d: Path) -> dict[str, bytes]:
    return {n: (d / n).read_bytes() for n in (*GEHEIMEN, *KOPPEL) if (d / n).exists()}


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_preset_apps_eerste_start_en_koppelbestanden_worden_prive(tmp_path, monkeypatch, aclmode):
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, aclmode, ik), aclmode=aclmode)
    d = tmp_path / "secrets"
    assert sorted(ensure_secrets(d)) == sorted(GEHEIMEN)
    _koppel(d)
    assert zfs.van(d) == MAP and stat.S_IMODE(d.stat().st_mode) == 0o700
    for naam in (*GEHEIMEN, *KOPPEL):
        assert zfs.van(d / naam) == BESTAND, naam
    assert _leesbaar(d)
    assert sorted(p.name for p in d.iterdir()) == sorted([*GEHEIMEN, *KOPPEL, "hub-link.lock", ".naslink.lock"])


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_bestaande_installatie_0_1_1_blijft_werken_en_wordt_afgeschermd(tmp_path, monkeypatch, aclmode):
    """Executor 0.1.1 maakte zijn geheimen op een preset-Apps-dataset: ze erfden 545 MODIFY. Inhoud blijft gelijk."""
    d = tmp_path / "secrets"
    ensure_secrets(d)
    _koppel(d)
    voor = _inhoud(d)
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, aclmode, ik), aclmode=aclmode)
    assert ensure_secrets(d) == []
    assert _leesbaar(d) and _inhoud(d) == voor
    assert zfs.van(d) == MAP and all(zfs.van(d / n) == BESTAND for n in (*GEHEIMEN, *KOPPEL))
    zfs.gezet.clear()
    assert ensure_secrets(d) == [] and _leesbaar(d) and zfs.gezet == []  # tweede start verandert niets


def test_bestaande_installatie_zonder_acl_blijft_ongewijzigd(tmp_path):
    d = tmp_path / "secrets"
    ensure_secrets(d)
    _koppel(d)
    voor = {p.name: (p.read_bytes(), p.stat().st_mode) for p in d.iterdir()}
    assert ensure_secrets(d) == [] and _leesbaar(d)
    assert {p.name: (p.read_bytes(), p.stat().st_mode) for p in d.iterdir()} == voor


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_ingekorte_acl_en_strip_acl_worden_zonder_wijziging_geaccepteerd(tmp_path, monkeypatch, aclmode):
    ik = os.geteuid()
    d = tmp_path / "secrets"
    ensure_secrets(d)
    _koppel(d)
    for erfenis in (lambda isdir: ingekort(isdir, ik), None):  # None: triviaal uit de modus, zoals na Strip ACL
        zfs = NepZfs(monkeypatch, erfenis, aclmode=aclmode)
        assert ensure_secrets(d) == [] and _leesbaar(d) and zfs.gezet == []
        monkeypatch.undo()


NEGATIEF = {
    "everyone@ leest": (0, 0, 1, 0x1 | META, EVERYONE),
    "builtin_users leest": (0, G, 0, 0x1 | META, 545),
    "vreemde uid leest": (0, 0, 0, 0x1 | META, 4321),
    "inherit-only op een bestand": (0, IO | FD, 1, 0x1, EVERYONE),
    "audit-regel": (2, 0, 1, 0x1, EVERYONE),
    "onbekende vlag": (0, 0x100, 1, META, EVERYONE),
}


def _vreemd(regel):
    return lambda isdir: MAP if isdir else acl((0, 0, 1, FULL, OWNER), regel)


@pytest.mark.parametrize("regel", NEGATIEF.values(), ids=NEGATIEF.keys())
def test_te_ruime_acl_zonder_aanscherprecht_wordt_geweigerd_met_herstelstap(tmp_path, monkeypatch, regel):
    d = tmp_path / "secrets"
    ensure_secrets(d)
    _koppel(d)
    voor = _inhoud(d)
    NepZfs(monkeypatch, _vreemd(regel), aanscherpen=False)
    with pytest.raises(FirstStartError) as fout:
        ensure_secrets(d)
    melding = str(fout.value)
    for deel in (str(d / IDENTITY), "eigenaar", "modus", "Herstel:", "niet overschreven"):
        assert deel in melding, deel
    assert HubLinkStore(d).read().get("_onleesbaar") and NasLinkStore(d).read().get("_onleesbaar")
    assert _inhoud(d) == voor


@pytest.mark.parametrize("regel", NEGATIEF.values(), ids=NEGATIEF.keys())
def test_te_ruime_acl_wordt_teruggezet_naar_triviaal(tmp_path, monkeypatch, regel):
    d = tmp_path / "secrets"
    ensure_secrets(d)
    _koppel(d)
    voor = _inhoud(d)
    zfs = NepZfs(monkeypatch, _vreemd(regel))
    assert ensure_secrets(d) == [] and _leesbaar(d) and _inhoud(d) == voor
    assert all(zfs.van(d / n) == BESTAND for n in (*GEHEIMEN, *KOPPEL))


def test_misvormde_xattr_wordt_geweigerd(tmp_path, monkeypatch):
    d = tmp_path / "secrets"
    ensure_secrets(d)
    afgekapt = acl((0, 0, 1, FULL, OWNER))[:-4]
    NepZfs(monkeypatch, lambda isdir: MAP if isdir else afgekapt, aanscherpen=False)
    with pytest.raises(FirstStartError, match="Herstel:"):
        ensure_secrets(d)


@pytest.mark.parametrize(
    "regel",
    [(0, IO | FD, 1, 0x21, EVERYONE), (0, G | IO | FD, 0, 0x1, 545)],
    ids=["everyone@ inherit-only", "545 inherit-only"],
)
def test_geheimenmap_met_overerfbare_leesregel_wordt_teruggezet(tmp_path, monkeypatch, regel):
    """Na chmod 0700 bewaart ZFS overerfbare regels als INHERIT_ONLY (zfs_acl_chmod, split): de map zelf lijkt privé,
    maar elk nieuw bestand erft de leesregel. Die map telt dus niet als privé."""
    d = tmp_path / "secrets"
    d.mkdir(mode=0o700)
    zfs = NepZfs(monkeypatch, lambda isdir: acl(*triviaal(True, 0o700), regel) if isdir else BESTAND)
    ensure_secrets(d)
    assert zfs.van(d) == MAP


def test_geweigerd_nieuw_geheim_blijft_niet_achter(tmp_path, monkeypatch):
    d = tmp_path / "secrets"
    d.mkdir(mode=0o700)
    ik = os.geteuid()
    NepZfs(monkeypatch, lambda isdir: MAP if isdir else preset_apps(False, "restricted", ik), aanscherpen=False)
    with pytest.raises(FirstStartError, match="Herstel:"):
        ensure_secrets(d)
    with pytest.raises(OSError):
        _koppel(d)
    assert list(d.iterdir()) in ([], [d / "hub-link.lock"])


def test_geen_acl_wijziging_buiten_de_eigen_dataset(tmp_path, monkeypatch):
    """Is secrets een geneste dataset of mount (andere st_dev), dan zet de executor daar zelf geen ACL."""
    d = tmp_path / "secrets"
    ensure_secrets(d)
    voor = _inhoud(d)
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, "restricted", ik))
    ander = lambda secrets_dir: os.stat(secrets_dir.parent).st_dev + 1  # noqa: E731
    monkeypatch.setattr(geheimbestand, "apparaat", ander)
    monkeypatch.setattr(firststart, "apparaat", ander)
    with pytest.raises(FirstStartError, match="eigen dataset") as fout:
        ensure_secrets(d)
    assert str(d) in str(fout.value) and "Herstel:" in str(fout.value)
    assert zfs.gezet == [] and _inhoud(d) == voor


def test_symlink_als_geheim_of_als_map_wordt_geweigerd(tmp_path, monkeypatch):
    d = tmp_path / "secrets"
    ensure_secrets(d)
    elders = tmp_path / "elders"
    elders.mkdir(mode=0o700)
    (elders / VAULT_KEY).write_bytes((d / VAULT_KEY).read_bytes())
    (d / VAULT_KEY).unlink()
    (d / VAULT_KEY).symlink_to(elders / VAULT_KEY)
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, "restricted", os.geteuid()))
    with pytest.raises(FirstStartError, match="Herstel:"):
        ensure_secrets(d)
    assert NepZfs.sleutel_van(elders / VAULT_KEY) not in zfs.gezet
    link = tmp_path / "data2"
    link.mkdir()
    (link / "secrets").symlink_to(elders)
    with pytest.raises(FirstStartError):
        ensure_secrets(link / "secrets")
    assert NepZfs.sleutel_van(elders) not in zfs.gezet
