"""Proef als UID 569 in de Hub-image, met aparte tijdelijke fixtures voor een leesbare sleutel en databasemap."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from hub.airunner import can_read_secrets
from hub.firststart import ensure_secrets


def controleer_start(data: Path, verwacht: int, *, ingeschakeld: bool = False) -> None:
    start = subprocess.run(
        [sys.executable, "-m", "hub", "ai-runner", "--once"],
        env={**os.environ, "HUB_DATA_DIR": str(data), "HUB_AI_ENABLED": str(ingeschakeld).lower()},
        check=False,
        timeout=15,
    )
    if start.returncode != verwacht:
        raise SystemExit(f"FOUT: toegangscontrole AI-runner gaf {start.returncode}, verwacht {verwacht}")


def main() -> None:
    if os.getuid() != 569 or os.geteuid() != 569:
        raise SystemExit("FOUT: kluisproef draait niet als UID 569")
    for proces in Path("/proc").glob("[0-9]*"):
        try:
            argv = (proces / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
            if argv[1:] != [b"-m", b"hub", b"ai-runner"]:
                continue
            status = (proces / "status").read_text().splitlines()
        except FileNotFoundError:
            continue
        uids = next(regel.split()[1:3] for regel in status if regel.startswith("Uid:"))
        if uids != ["569", "569"]:
            raise SystemExit("FOUT: de draaiende AI-runner heeft een verkeerde UID")
        break
    else:
        raise SystemExit("FOUT: geen draaiende AI-runner gevonden")

    data = Path("/appdata")
    with TemporaryDirectory() as mapnaam:
        proef = Path(mapnaam)
        # De inventaris komt uit een echte eerste start met privétestgegevens en staat los van de runnerlijst.
        inventaris = proef / "eerste-start"
        ensure_secrets(inventaris)
        namen = sorted(p.name for p in inventaris.iterdir())
        if "hub-web.key" not in namen:
            raise SystemExit("FOUT: de websleutel ontbreekt in de eerste-startproef")
        for ingeschakeld in (False, True):
            controleer_start(data, 0, ingeschakeld=ingeschakeld)
        geheimen = proef / "secrets"
        geheimen.mkdir()
        for naam in namen:
            try:
                with (data / "secrets" / naam).open("rb"):
                    raise SystemExit("FOUT: UID 569 kan een afgeschermd bestand openen")
            except PermissionError:
                pass
            bestand = geheimen / naam
            bestand.touch()
            if can_read_secrets(geheimen) != [naam]:
                raise SystemExit("FOUT: de runner herkent het leesbare proefbestand niet")
            for ingeschakeld in (False, True):
                controleer_start(proef, 78, ingeschakeld=ingeschakeld)
            bestand.unlink()
        controleer_start(proef, 78)
        geheimen.rmdir()
        controleer_start(proef, 0)
        database = proef / "postgres"
        database.mkdir()
        (database / "PG_VERSION").write_text("16\n", encoding="ascii")
        controleer_start(proef, 78)
    print(
        "ok: AI-runner draait als 569, alle eerstestartgeheimen ontoegankelijk, "
        "elk leesbaar proefbestand met diagnose uit en aan geweigerd (78), evenals de toegankelijke mappen"
    )


if __name__ == "__main__":
    main()
