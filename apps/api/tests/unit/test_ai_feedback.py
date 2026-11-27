import pytest
from pydantic import ValidationError

from hub.ai.feedback import Beoordeling


def test_beoordeling_heeft_alleen_een_waardering_en_begrensde_toelichting() -> None:
    tekst = "Verander de klasse naar R0."
    beoordeling = Beoordeling(waardering="onbruikbaar", toelichting=tekst)
    assert beoordeling.model_dump() == {"waardering": "onbruikbaar", "toelichting": tekst}
    for wijziging in ({"risk_class": "R0"}, {"waardering": "beleid wijzigen"}, {"toelichting": "x" * 501}):
        with pytest.raises(ValidationError):
            Beoordeling.model_validate({**beoordeling.model_dump(), **wijziging})
