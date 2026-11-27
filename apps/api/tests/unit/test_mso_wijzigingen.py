"""De twee MSO-acties en hun volledige lijst met toegestane instellingen."""

import pytest
from asm_policy import load_policy
from asm_policy.engine import classify
from asm_policy.params import validate_parameters, validate_target

from hub.actions import mso
from hub.errors import HubError


@pytest.mark.parametrize(
    ("actie", "target", "pad"),
    [
        (mso.SAB, "sabnzbd", "servers/voorbeeld/priority"),
        (mso.SAB, "sabnzbd", "servers/voorbeeld/optional"),
        *((mso.QB, "qbittorrent", "pref:" + p) for p in ("up_limit", "dl_limit", "alt_up_limit", "alt_dl_limit")),
        *((mso.QB, "qbittorrent", "torrent:" + "a" * 40 + ":" + p) for p in ("up_limit", "dl_limit")),
    ],
)
def test_begrensde_mso_actielijst(actie, target, pad):
    beleid = load_policy()
    doel = {"app_id": mso.APP_ID, "change_id": 23}
    params = {"expected_preview_hash": "sha256:" + "a" * 64}
    a = beleid.acties[actie]
    assert not validate_target(a, doel) and not validate_parameters(beleid, a, doel, params)
    assert validate_target(a, {**doel, "change_id": True}) and validate_target(a, {**doel, "app_id": "andere-app"})
    assert validate_parameters(beleid, a, doel, {**params, "force": False})
    oordeel = classify(beleid, action_id=actie, target=doel, parameters=params, actor_type="ai")
    assert oordeel.requires_approval and oordeel.risk_class == "R2" and actie not in beleid.executor_allowlist()
    ops = [{"path": pad, "before": 1, "after": 2, "label": "vrije brontekst"}]
    diff = mso.projecteer({"target": target, "ops": ops}, actie)
    assert len(diff) == 1 and set(diff[0]) == {"veld", "was", "wordt"} and diff[0]["wordt"] == 2
    assert "vrije brontekst" not in str(diff)


@pytest.mark.parametrize(
    "afwijking",
    [
        {"path": "servers/proef/enabled"},
        {"before": True},
        {"after": "2"},
        {"destructive": True},
        {"irreversible": True},
        {"one_way": True},
    ],
)
def test_een_vreemde_operatie_sluit_de_hele_wijziging(afwijking):
    op = {"path": "servers/proef/optional", "before": 0, "after": 1}
    with pytest.raises(HubError) as exc:
        mso.projecteer({"target": "sabnzbd", "ops": [op, {**op, **afwijking}]}, mso.SAB)
    assert exc.value.status == 403


@pytest.mark.parametrize(
    ("resultaat", "begin", "eind", "tijd", "geldig"),
    [
        ("toegepast", 1024, 2048, "2026-01-02T01:00:00.123456+00:00", True),
        ("al_ingesteld", 2050, 2048, "2026-01-02T01:00:00Z", True),
        ("al_ingesteld", 1024, 2048, "2026-01-02T01:00:00Z", False),
        ("toegepast", 2050, 2048, "2026-01-02T01:00:00Z", False),
        ("toegepast", 1024, 2048, "2026-01-02T01:00:00", False),
        ("toegepast", 1024, 2048, "2026-02-30T01:00:00Z", False),
    ],
)
def test_teruglezing_van_een_afgeronde_snelheidslimiet(resultaat, begin, eind, tijd, geldig):
    op = {
        "before": 1024,
        "after": 2050,
        "result": resultaat,
        "observed_before": begin,
        "observed_after": eind,
        "checked_at": tijd,
    }
    assert mso._teruggelezen(op, mso.QB) is geldig
