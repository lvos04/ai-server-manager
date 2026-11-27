import pytest
from policyhelpers import DIGEST

from hub.actions.updateproef import controleer_kandidaat
from hub.errors import HubError


def test_updateproef_volgt_het_getypte_schema_voor_de_hele_kandidaat() -> None:
    doel = {"host_id": "nas-primary", "app_id": "testapp"}
    image = {"repository": "voorbeeld/testapp", "tag": f"1.2@{DIGEST}"}
    controleer_kandidaat(doel, {"image": image})
    controleer_kandidaat(doel, {"catalog_version": "1.2.0"})
    for parameters in ({"image": {**image, "tag": "1.2"}}, {"image": image, "tests_groen": True}, {}):
        with pytest.raises(HubError, match="gepinde update"):
            controleer_kandidaat(doel, parameters)
