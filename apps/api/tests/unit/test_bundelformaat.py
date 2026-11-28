"""Grenzen van de draagbare versleuteling, ook bij een geauthenticeerde maar te grote inhoud."""

import secrets

import pytest
from conftest import STRONG_PASSWORD

from hub.backup import bundelformaat as formaat
from hub.errors import HubError


def test_versleuteling_met_verse_salt_en_nonce() -> None:
    gegeven = {"waarde": secrets.token_urlsafe(), "tekst": "ná herstel"}
    eerste, tweede = (formaat.versleutel(gegeven, STRONG_PASSWORD) for _ in range(2))
    assert eerste != tweede and gegeven["waarde"].encode() not in eerste
    assert formaat.ontsleutel(eerste, STRONG_PASSWORD) == gegeven
    for data in (eerste[:-1], eerste + b"x", b"?" + eerste[1:]):
        with pytest.raises(HubError, match="onleesbaar"):
            formaat.ontsleutel(data, STRONG_PASSWORD)


def test_uitpakgrens_voor_gelezen_en_nieuwe_bundel(monkeypatch: pytest.MonkeyPatch) -> None:
    gegeven = {"tekst": "a" * 8192}
    data = formaat.versleutel(gegeven, STRONG_PASSWORD)
    monkeypatch.setattr(formaat, "MAX_INHOUD", 1024)
    with pytest.raises(HubError) as geweigerd:
        formaat.versleutel(gegeven, STRONG_PASSWORD)
    assert geweigerd.value.status == 413
    with pytest.raises(HubError) as onleesbaar:
        formaat.ontsleutel(data, STRONG_PASSWORD)
    assert onleesbaar.value.code == "bundel_ongeldig"
