import uuid
from unittest.mock import Mock

import pytest
from asm_policy.execreq import parameters_sha256
from policyhelpers import DIGEST
from sqlalchemy.orm import Session

from hub.actions.updateproef import controleer_kandidaat, hercontroleer, referenties
from hub.errors import HubError
from hub.models import ActionRequest, Updateproef


def test_updateproef_volgt_het_getypte_schema_voor_de_hele_kandidaat() -> None:
    doel = {"host_id": "nas-primary", "app_id": "testapp"}
    image = {"repository": "voorbeeld/testapp", "tag": f"1.2@{DIGEST}"}
    controleer_kandidaat(doel, {"image": image})
    controleer_kandidaat(doel, {"catalog_version": "1.2.0"})
    for parameters in ({"image": {**image, "tag": "1.2"}}, {"image": image, "tests_groen": True}, {}):
        with pytest.raises(HubError, match="gepinde update"):
            controleer_kandidaat(doel, parameters)


def test_uitvoering_is_gebonden_aan_precies_de_groene_testrun() -> None:
    app_id = uuid.uuid4()
    parameters = {"catalog_version": "1.2.0"}
    proef = Updateproef(app_id=app_id, parameters_hash=parameters_sha256(parameters), testrun=2, resultaat="groen")
    verzoek = ActionRequest(
        actor_type="ai",
        action_id="app.update",
        target={"app_id": "proefapp"},
        parameters=parameters,
        evidence_ids=referenties(proef),
    )
    db = Mock(spec=Session)
    db.scalar.return_value = app_id
    db.get.return_value = proef
    hercontroleer(db, verzoek)
    db.get.assert_called_once_with(Updateproef, (app_id, parameters_sha256(parameters)), with_for_update={"read": True})
    proef.resultaat = "rood"
    with pytest.raises(HubError) as fout:
        hercontroleer(db, verzoek)
    assert fout.value.code == "updateproef_niet_groen"
    proef.resultaat, proef.testrun = "groen", 3
    with pytest.raises(HubError) as fout:
        hercontroleer(db, verzoek)
    assert fout.value.code == "updateproef_gewijzigd"
