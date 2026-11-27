"""Houd de lengte- en herhaalgrens van de eigenaarsimulator zelfstandig toetsbaar."""

import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fakes.fake_eigenaar import FakeEigenaar
from fakes.fake_http import Seen

from hub.actions.beleid import get_policy


@pytest.mark.parametrize(("lengte", "toegestaan"), [(0, False), (1, True), (128, True), (129, False)])
def test_eenmaligheids_id_heeft_een_ondergrens_en_bovengrens(monkeypatch, lengte, toegestaan):
    publiek = Ed25519PrivateKey.generate().public_key()
    dienst = str(uuid.uuid4())
    eigenaar = FakeEigenaar(publiek, publiek, get_policy(), dienst)
    claims = {"token_use": "hub_service", "sub": "hub", "roles": ["service"], "service_id": dienst, "jti": "x" * lengte}
    monkeypatch.setattr("fakes.fake_eigenaar.jwt.decode", lambda *a, **kw: claims)
    verzoek = Seen("GET", "/", {}, {"authorization": f"Bearer {uuid.uuid4()}"}, b"")
    assert eigenaar._jwt(verzoek) is toegestaan
    assert eigenaar._jwt(verzoek) is False
    assert len(eigenaar.gebruikte_jtis) == int(toegestaan)
