"""Unit: optionele model-apps in de catalogus (S-P5-63): standaard uit, één producent per soort, GPU alleen na D08."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from hub.catalog import modelapps
from hub.errors import HubError


class FakeDb:
    def __init__(self, staan: list[str] | None = None, d08: str | None = None) -> None:
        self.staan, self.d08 = staan or [], d08

    def scalars(self, _q: Any) -> list[str]:
        return self.staan

    def get(self, _model: Any, sleutel: str) -> Any:
        return SimpleNamespace(status=self.d08) if sleutel == "D08" and self.d08 else None


def _blok(kind: str, **extra: Any) -> dict[str, Any]:
    return {"model_app": {"kind": kind, "default_enabled": False, "allow_egress": False, **extra}}


def _soorten(db: FakeDb) -> dict[str, dict[str, Any]]:
    return {s["sleutel"]: s for s in modelapps.overzicht(db)["soorten"]}  # type: ignore[arg-type]


def test_stt_tts_ollama_staan_uit_met_vaste_producent_en_terugval() -> None:
    soorten = _soorten(FakeDb())
    for sleutel, producent in (("spraakherkenning", "stt"), ("uitspraak", "tts"), ("taalmodel", "ollama")):
        s = soorten[sleutel]
        assert (s["status"], s["producent"], s["installeerbaar"]) == ("uit", producent, True)
        assert s["terugval"] and s["afnemers"]


def test_model_app_uit_telt_niet_mee_in_de_gezondheid() -> None:
    soorten = _soorten(FakeDb())
    assert not any(s["telt_mee_in_gezondheid"] for s in soorten.values())
    assert {s["status"] for s in soorten.values()} <= {"uit", "niet_beschikbaar"}  # nooit "storing"
    assert _soorten(FakeDb(["stt"]))["spraakherkenning"]["status"] == "actief"


def test_mt_en_embeddings_zijn_niet_installeerbaar() -> None:
    soorten = _soorten(FakeDb())
    for sleutel in ("vertaling", "embeddings"):
        assert soorten[sleutel]["status"] == "niet_beschikbaar"
        assert soorten[sleutel]["producent"] is None and not soorten[sleutel]["installeerbaar"]
    assert "S-P5-103" in soorten["vertaling"]["reden"] and "BG-06" in soorten["embeddings"]["reden"]
    with pytest.raises(HubError) as e:
        modelapps.controleer_voorstel(FakeDb(), "mt", _blok("mt"), {})
    assert e.value.code == "modelsoort_niet_beschikbaar"


def test_tweede_producent_van_dezelfde_soort_wordt_geweigerd() -> None:
    with pytest.raises(HubError) as e:
        modelapps.controleer_voorstel(FakeDb(["stt"]), "whisper-extra", _blok("stt"), {})
    assert e.value.code == "tweede_producent" and "stt" in e.value.message
    modelapps.controleer_voorstel(FakeDb(), "stt", _blok("stt"), {})  # de vaste producent mag


def test_gpu_zonder_d08_meting_wordt_geweigerd() -> None:
    for blok, params in ((_blok("stt", gpu_required=True), {}), (_blok("stt"), {"gpu": "intel_render"})):
        with pytest.raises(HubError) as e:
            modelapps.controleer_voorstel(FakeDb(), "stt", blok, params)
        assert e.value.code == "gpu_zonder_meting" and "D08" in e.value.message
    modelapps.controleer_voorstel(FakeDb(d08="Getest"), "stt", _blok("stt", gpu_required=True), {})
    modelapps.controleer_voorstel(FakeDb(), "stt", _blok("stt"), {"gpu": "none"})  # standaard geen GPU
    assert modelapps.overzicht(FakeDb())["gpu"]["keuze_beschikbaar"] is False


def test_gewone_app_zonder_model_app_blok_wordt_niet_geraakt() -> None:
    modelapps.controleer_voorstel(FakeDb(), "zoeken-en-persoonlijke-ai", {}, {"gpu": "x"})
