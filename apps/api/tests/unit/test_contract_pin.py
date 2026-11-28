"""C1.4-ALG-01 in de bronrepo: de vastgestelde versie van ``PLATFORM_CONTRACTEN.md`` en
``CONTRACT_1.4_CONFORMITEIT.md`` is gepind op een vaste bron-commit.

De andere repos kopiëren deze twee bestanden byte-gelijk en pinnen dezelfde sha256 in hun drifttest. Wijzigt iemand
hier het contract, dan faalt deze test: een nieuwe contracttekst is een bewuste stap (nieuwe pin + melding aan de
orkestratie voor nieuwe kopieën), nooit een stille wijziging waarmee de kopieën ongemerkt afwijken.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

PV2 = Path(__file__).resolve().parents[4] / "docs" / "platform-v2"
BRON_COMMIT = "ffe1f83034504cef1752c949c271b96926581a70"
PINS = {
    "PLATFORM_CONTRACTEN.md": "821157ac221dec48564d1f21f7ba6e58aae86018c345b3e310fab6ef79c3e879",
    "CONTRACT_1.4_CONFORMITEIT.md": "416fc2f6312eaa34c5e5d06d9ea2a0ff22ac92cb47759d4d5a35c3f20377bd22",
    "CONTRACT_1.3_CONFORMITEIT.md": "b5ebba073a8fe8beb715d58e6760feae38e33ad445956d107e64840133dd7924",
}


@pytest.mark.parametrize(("naam", "sha"), sorted(PINS.items()))
def test_contract_is_de_gepinde_versie(naam: str, sha: str) -> None:
    data = (PV2 / naam).read_bytes()
    assert hashlib.sha256(data).hexdigest() == sha, (
        f"{naam} wijkt af van de vastgestelde versie (bron-commit {BRON_COMMIT}). Een nieuwe contracttekst vraagt een "
        "nieuwe pin hier én nieuwe byte-gelijke kopieën in alle repos (orkestratie)."
    )


def test_kop_en_conformiteitslijst_horen_bij_elkaar() -> None:
    contract = (PV2 / "PLATFORM_CONTRACTEN.md").read_text(encoding="utf-8")
    assert "Versie: `contracts 1.4`" in contract
    assert "CONTRACT_1.4_CONFORMITEIT.md" in contract
    lijst = (PV2 / "CONTRACT_1.4_CONFORMITEIT.md").read_text(encoding="utf-8")
    assert lijst.startswith("# Conformiteit met contract 1.4")
    for punt in ("C1.4-ALG-01", "C1.4-ASM-01", "C1.4-ASM-02", "C1.4-HCH-01", "C1.4-MGU-01"):
        assert lijst.count(punt) == 1
    for onderdeel in ("poolstatus.lezen", "GET /api/v1/inventory/pools", "werklast.lezen"):
        assert onderdeel in contract and onderdeel in lijst


@pytest.fixture
def poolbeheer() -> dict[str, Any]:
    api = json.loads((PV2.parent / "openapi/hub-api.openapi.json").read_bytes())
    return api["paths"]["/api/v1/adapterkoppelingen/{link_id}/poolleesrecht"]["put"]


def test_poolbeheer_openapi_vereist_de_beheersessie(poolbeheer: dict[str, Any]) -> None:
    assert poolbeheer.get("security") == [{"HubSessie": []}]


def test_poolbeheer_openapi_vereist_de_csrf_header(poolbeheer: dict[str, Any]) -> None:
    headers = {p["name"]: p for p in poolbeheer["parameters"] if p["in"] == "header"}
    assert headers["X-CSRF-Token"]["required"] is True
    assert headers["Idempotency-Key"]["required"] is True


def test_poolbeheer_openapi_beschrijft_de_foutantwoorden(poolbeheer: dict[str, Any]) -> None:
    for code in ("400", "401", "403", "404", "409", "412", "422", "503"):
        fout = poolbeheer["responses"][code]["content"]["application/json"]["schema"]
        assert fout == {"$ref": "#/components/schemas/ErrorResponse"}


def test_werklast_openapi_en_contract_noemen_dezelfde_vier_dienstlezingen() -> None:
    api = json.loads((PV2.parent / "openapi/hub-api.openapi.json").read_bytes())
    contract = (PV2 / "PLATFORM_CONTRACTEN.md").read_text()
    conformiteit = (PV2 / "CONTRACT_1.4_CONFORMITEIT.md").read_text()
    verwacht = {
        "/api/v1/observability/nas": "NasBelasting",
        "/api/v1/metrics/series": "Belastingsreeksen",
        "/api/v1/metrics/query": "Belastingspunten",
        "/api/v1/adapterkoppelingen/{link_id}/mediaguard": "Encodeerstatus",
    }
    for pad, schema in verwacht.items():
        assert f"GET {pad}" in contract and f"GET {pad}" in conformiteit
        get = api["paths"][pad]["get"]
        assert {"Diensttoken": []} in get["security"] and {"HubSessie": []} in get["security"]
        antwoorden = get["responses"]
        assert {"401", "403"} <= antwoorden.keys()
        vormen = antwoorden["200"]["content"]["application/json"]["schema"]["anyOf"]
        assert {"$ref": f"#/components/schemas/{schema}"} in vormen
    velden = api["components"]["schemas"]
    assert set(velden["Belastingsreeks"]["properties"]["metriek"]["enum"]) == {
        "cpu.gebruik",
        "geheugen.beschikbaar_pct",
        "gpu.gebruik",
    }
    assert set(velden["Encodeerbaan"]["properties"]) == {"lane", "running", "paused"}
    assert all(velden[naam]["additionalProperties"] is False for naam in (*verwacht.values(), "Encodeerbaan"))
