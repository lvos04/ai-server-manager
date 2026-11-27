import pytest
from pydantic import ValidationError

from hub.ai.chat import ChatVraag, onderwerp


@pytest.mark.parametrize(
    ("tekst", "bron"),
    [
        ("Hoeveel tegoed heb ik over?", "tegoed"),
        ("Welke apps staan in de inventaris?", "inventaris"),
        ("Waardoor ontstond deze storing?", "incident"),
        ("Waarop is die meting gebaseerd?", "tegoed"),
        ("Wat wordt het weer?", None),
    ],
)
def test_vrije_vraag_kiest_een_lokale_bron(tekst, bron):
    assert onderwerp(ChatVraag(vraag=tekst, vorig_onderwerp="tegoed")) == bron


@pytest.mark.parametrize(
    "invoer", [{"vraag": " "}, {"vraag": "x" * 1001}, {"vraag": "Is er tegoed?", "actie": "start"}]
)
def test_weigert_ongeldige_of_schrijvende_invoer(invoer):
    with pytest.raises(ValidationError):
        ChatVraag.model_validate(invoer)


@pytest.mark.parametrize("vraag", ["Maak een herstelvoorstel", "Wat staat er in de logs?", "Toon het draaiboek"])
def test_herstelvraag_en_leesvragen_raadplegen_het_incident(vraag):
    assert onderwerp(ChatVraag(vraag=vraag)) == "incident"


def test_rechten_en_acties_kunnen_geen_gesprekscontext_zijn():
    for velden in ({"vorig_onderwerp": "voorstel"}, {"rol": "admin"}, {"action_id": "app.restart"}):
        with pytest.raises(ValidationError):
            ChatVraag.model_validate({"vraag": "En verder?", **velden})
