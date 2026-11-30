"""Privérechten op een TrueNAS-dataset met NFSv4-ACL (system.nfs4_acl_xdr), nagebootst per inode.

De ACL's volgen de middleware (pool.dataset.create, preset Apps: NFS4_RESTRICTED met ensure_builtins plus
gebruiker apps MODIFY, alles overerfbaar) en ZFS (zfs_acl.c: overerving, zfs_acl_chmod, acl_trivial_access_masks).
"""

from __future__ import annotations

import importlib.util
import os
import stat
from pathlib import Path

import pytest
from asm_policy.bestandsrechten import _acl_is_prive, prive_map
from nfs4_nabootsing import (
    EVERYONE,
    FD,
    FULL,
    GROUP,
    IO,
    META,
    MODIFY,
    OWNER,
    XDR,
    G,
    NepZfs,
    acl,
    ingekort,
    preset_apps,
    toegestaan,
    triviaal,
)

from hub.firststart import ED25519_KEYS, VAULT_KEY, WEB_KEY, FirstStartError, ensure_secrets, verify_setup_code

GEHEIMEN = [*ED25519_KEYS, VAULT_KEY, WEB_KEY]


def _mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


@pytest.mark.parametrize("aclmode", ["passthrough"])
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


@pytest.mark.parametrize("aclmode", ["passthrough"])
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
    zfs = NepZfs(monkeypatch, lambda isdir: acl((0, 0, 1, FULL, OWNER), regel), aclmode="passthrough")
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
        ((0, FD | IO, 1, 0x1, EVERYONE), False),  # inherit-only geldt op een bestand wel (zfs_zaccess_aces_check)
        ((0, IO, 0, FULL, 1001), False),
        ((0, G | IO, 0, 0x1, 545), False),
        ((2, 0, 1, 0x1, EVERYONE), False),  # AUDIT
        ((3, 0, 1, 0x1, EVERYONE), False),  # ALARM
    ],
)
def test_welke_acl_regels_worden_geaccepteerd(regel, prive):
    assert _acl_is_prive(acl((0, 0, 1, FULL, OWNER), regel), XDR, 568) is prive


@pytest.mark.parametrize(
    ("regels", "prive"),
    [
        (((0, FD | IO, 1, 0x21, EVERYONE),), False),  # na chmod-split: nieuwe bestanden erven everyone@ lezen
        (((0, G | FD, 0, 0x1, 545),), False),
        (((0, FD | IO, 1, FULL, OWNER), (0, G | FD | IO, 0, FULL, 544)), True),  # alleen toegestane partijen erven
        (((0, IO, 1, 0x1, EVERYONE),), True),  # inherit-only zonder overerving: geldt nergens
        (((1, IO, 1, 0x1, EVERYONE), (0, 0, 1, 0x1, EVERYONE)), False),  # inherit-only DENY geldt niet voor de map
    ],
)
def test_map_inherit_only_en_overerving_zoals_zfs(regels, prive):
    assert _acl_is_prive(acl(*triviaal(True, 0o700), *regels), XDR, 568, map_=True) is prive


def test_map_na_chmod_split_wordt_teruggezet(tmp_path, monkeypatch):
    d = tmp_path / "postgres"
    d.mkdir(mode=0o700)
    zfs = NepZfs(
        monkeypatch, lambda isdir: acl(*triviaal(True, 0o700), (0, FD | IO, 1, 0x21, EVERYONE)), aclmode="passthrough"
    )
    prive_map(d, os.geteuid(), postgres=True)
    assert zfs.van(d) == acl(*triviaal(True, 0o700))


def _supervisor(tmp_path, monkeypatch):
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
    supervisor.prepare_dirs()
    return supervisor, data


def test_supervisor_bereidt_dataset_met_preset_apps_voor_bij_passthrough(tmp_path, monkeypatch):
    supervisor, data = _supervisor(tmp_path, monkeypatch)
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, "passthrough", ik), aclmode="passthrough")
    assert supervisor.rechtencontrole() is None
    for naam in ("postgres", "secrets", "backups"):
        assert zfs.van(data / naam) == acl(*triviaal(True, 0o700)) and _mode(data / naam) == 0o700


def _melding_preset_restricted(melding: str, pad: Path) -> None:
    """Besluit punt 3: pad, eigenaar, modus, de regels die weg moeten, errno en de herstelstap Strip ACL."""
    for deel in (
        str(pad),
        "Gevonden: eigenaar",
        "modus 0700",
        "group@ allow Modify (overerfbaar)",
        "groep 545 allow Modify (overerfbaar)",
        "errno EPERM",
        "Herstel: Strip ACL (recursief) op de dataset ",
        " in TrueNAS",
    ):
        assert deel in melding, (deel, melding)
    for toegestaan_ in ("groep 544", "owner@ allow", f"gebruiker {os.geteuid()} "):
        assert f"{toegestaan_}" not in melding.split("Weg moeten:")[1].split(".")[0], melding


@pytest.mark.parametrize("strip_modus", [0o700, 0o770])
def test_hub_verse_preset_apps_restricted_wacht_en_gaat_door_na_strip_acl(tmp_path, monkeypatch, strip_modus):
    """Situatie 1 en 2: verse preset Apps (restricted: chmod en setacl EPERM) geeft een weigering met herstelstap en
    de Hub wacht (unhealthy, elke 30 s). Na Strip ACL gaat hij zelf door, zonder herstart."""
    supervisor, data = _supervisor(tmp_path, monkeypatch)
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, "restricted", ik))
    logregels: list[str] = []
    monkeypatch.setattr(supervisor, "log", logregels.append)
    pogingen: list[str | None] = []
    wachttijden: list[float] = []

    def controle():
        pogingen.append(melding := supervisor.rechtencontrole())
        return melding

    def strip_acl(seconden):
        """De gebruiker kiest Strip ACL (recursief): daarna triviale ACL uit de modus, zoals ZFS."""
        wachttijden.append(seconden)
        assert len(wachttijden) < 3, pogingen[-1]  # geen eindeloze lus als de Hub na Strip ACL blijft weigeren
        zfs.acl.clear()
        zfs.erfenis = None
        for p in data.rglob("*"):
            p.chmod(strip_modus if p.is_dir() else 0o660)
        return False

    monkeypatch.setattr(supervisor.STOP, "wait", strip_acl)
    supervisor.wacht_op_rechtenherstel(controle)
    assert pogingen[0] is not None and pogingen[1:] == [None] and wachttijden == [30]
    _melding_preset_restricted(pogingen[0], data / "postgres")
    assert any("wacht op rechtenherstel" in r and "unhealthy" in r and "30 s" in r for r in logregels)
    assert zfs.gezet == []  # geen setacl: ZFS weigert het en dat wordt niet omzeild
    for naam in ("postgres", "secrets", "backups"):
        assert zfs.van(data / naam) == acl(*triviaal(True, 0o700)) and _mode(data / naam) == 0o700
    assert ensure_secrets(data / "secrets").created  # first-start-init gaat door


def test_hub_verse_preset_apps_restricted_geheimen_weigeren_met_herstelstap(tmp_path, monkeypatch):
    """first-start-init op een verse preset: dezelfde melding, geen geheim aangemaakt."""
    ik = os.geteuid()
    NepZfs(monkeypatch, lambda isdir: preset_apps(isdir, "restricted", ik))
    d = tmp_path / "secrets"
    with pytest.raises(FirstStartError, match="nooit overschreven") as fout:
        ensure_secrets(d)
    _melding_preset_restricted(str(fout.value), d)
    assert list(d.iterdir()) == []


def test_hub_bestaande_geheimen_op_preset_apps_restricted_blijven_staan(tmp_path, monkeypatch):
    """Bestaande geheimen met de preset-ACL: weigering met herstelstap; niets opnieuw gezet of weggegooid."""
    d = tmp_path / "secrets"
    ensure_secrets(d)
    voor = {p.name: p.read_bytes() for p in d.iterdir()}
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: MAP_TRIVIAAL if isdir else preset_apps(False, "restricted", ik))
    with pytest.raises(FirstStartError, match="kan niet veilig worden gelezen") as fout:
        ensure_secrets(d)
    for deel in (str(d / ED25519_KEYS[0]), "groep 545 allow Modify", "errno EPERM", "Strip ACL (recursief)"):
        assert deel in str(fout.value), deel
    assert {p.name: p.read_bytes() for p in d.iterdir()} == voor and zfs.gezet == []


MAP_TRIVIAAL = acl(*triviaal(True, 0o700))


@pytest.mark.parametrize("aclmode", ["restricted", "passthrough"])
def test_hub_preset_met_alleen_toegestane_regels_start_zonder_wijziging(tmp_path, monkeypatch, aclmode):
    """Situatie 3: owner@ Full, gebruiker 568 Modify, root en 544 Full (overerfbaar) wordt geaccepteerd."""
    supervisor, data = _supervisor(tmp_path, monkeypatch)
    ik = os.geteuid()
    zfs = NepZfs(monkeypatch, lambda isdir: toegestaan(isdir, ik), aclmode=aclmode)
    assert supervisor.rechtencontrole() is None
    res = ensure_secrets(data / "secrets")
    assert sorted(res.created) == sorted(GEHEIMEN) and res.tightened == [] and zfs.gezet == []
    assert verify_setup_code(data / "secrets", res.setup_code or "")


@pytest.mark.parametrize("erfenis", ["toegestaan", "ingekort", "strip"])
def test_hub_0_1_2_bestaande_hub_identity_wordt_gelezen_na_verwijderen_van_regels(tmp_path, monkeypatch, erfenis):
    """Melding 0.1.2: na het verwijderen van group@ en builtin_users gaf hub-identity.ed25519 "kan niet veilig worden
    gelezen". Met een toegestane ACL (restricted: chmod en setacl EPERM) wordt hij nu gelezen, ongewijzigd."""
    ik = os.geteuid()
    d = tmp_path / "secrets"
    ensure_secrets(d)
    voor = {n: (d / n).read_bytes() for n in GEHEIMEN}
    keuze = {"toegestaan": lambda isdir: toegestaan(isdir, ik), "ingekort": lambda isdir: ingekort(isdir, ik)}
    if erfenis != "strip":
        for p in (d, *(d / n for n in GEHEIMEN)):
            p.chmod(0o700)  # owner@ Full Control geeft ook uitvoerrecht
    zfs = NepZfs(monkeypatch, keuze.get(erfenis))
    res = ensure_secrets(d)
    assert res.created == [] and res.tightened == [] and zfs.gezet == []
    assert ED25519_KEYS[0] in res.kept
    assert {n: (d / n).read_bytes() for n in GEHEIMEN} == voor


def test_dataset_naam_uit_mountinfo(tmp_path, monkeypatch):
    from asm_policy import bestandsrechten

    info = tmp_path / "mountinfo"
    info.write_text(
        "41 1 259:2 / / rw - ext4 /dev/sda1 rw\n"
        "90 41 0:55 /hub /appdata rw,relatime - zfs pool/apps/hub rw,xattr,nfs4acl\n"
        "91 41 0:56 / /app\\040data rw - zfs pool/met\\040spatie rw\n"
    )
    echt = open
    monkeypatch.setattr("builtins.open", lambda pad, *a, **k: echt(info if pad.startswith("/proc/") else pad, *a, **k))
    assert bestandsrechten.dataset(Path("/appdata/secrets")) == "pool/apps/hub"
    assert bestandsrechten.dataset(Path("/appdata")) == "pool/apps/hub"
    assert bestandsrechten.dataset(Path("/app data/x")) == "pool/met spatie"
    assert bestandsrechten.dataset(Path("/appdatax")) == "die aan / gekoppeld is"
    assert "Strip ACL (recursief) op de dataset pool/apps/hub in TrueNAS" in bestandsrechten.herstelstap(
        Path("/appdata/secrets"), 568, 0o700
    )
