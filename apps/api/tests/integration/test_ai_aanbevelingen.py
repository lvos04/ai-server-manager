"""Alleen gebonden, goedgekeurde runbooks met een afzonderlijk herstelmoment leveren een effectmeting."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from conftest import login_as, make_user

from hub.models import ActionRequest, Approval, IncidentEvent
from hub.timeutil import utcnow

from .test_ai import incident

pytestmark = pytest.mark.integration


def test_gemeten_effect_vereist_gebonden_uitvoering_en_herstelsignaal(admin: Any, app: Any) -> None:
    pad = "/api/v1/ai/aanbevelingen"
    assert admin.get(pad).json()["items"] == []
    iid, ander = (uuid.UUID(incident(app)) for _ in range(2))
    start = utcnow() - timedelta(hours=1)
    with app.state.sessionmaker() as db:

        def uitvoering(doel: uuid.UUID, *, goedgekeurd: bool = True) -> uuid.UUID:
            verzoek = ActionRequest(
                id=uuid.uuid4(),
                actor_type="ai",
                actor_id="hub-ai",
                action_id="app.restart",
                status="uitgevoerd",
                evidence_ids=[f"incident:{doel}", "runbook:service_offline", "a" * 64],
                risk_class="R1",
                policy_hash="proef",
                geldig_tot=start,
                uitgevoerd_op=start,
            )
            db.add(verzoek)
            db.flush()
            if goedgekeurd:
                db.add(
                    Approval(
                        request_id=verzoek.id,
                        preview_hash="",
                        resource_etag="",
                        policy_hash="proef",
                        risk_class="R1",
                        approved_by="beheerder",
                        approved_at=start - timedelta(minutes=1),
                        expires_at=start + timedelta(minutes=1),
                        one_time_nonce=uuid.uuid4(),
                        used_at=start,
                    )
                )
            return verzoek.id

        verwacht = uitvoering(iid)
        onbekend = uitvoering(ander)
        uitvoering(iid, goedgekeurd=False)
        for soort, verschil in [("herstel", -5), ("status", 11), ("herstel", 37), ("herstel", 53), ("herstel", 7200)]:
            db.add(
                IncidentEvent(
                    incident_id=iid,
                    bron_ref=uuid.uuid4().hex,
                    soort=soort,
                    op=start + timedelta(seconds=verschil),
                    samenvatting="vrije_proefinhoud",
                )
            )
        db.commit()
    r = admin.get(pad)
    assert r.status_code == 200 and "vrije_proefinhoud" not in r.text
    items = {rij["verzoek_id"]: rij for rij in r.json()["items"]}
    assert set(items) == {str(verwacht), str(onbekend)}
    assert items[str(verwacht)]["incident_id"] == str(iid) and items[str(verwacht)]["seconden_tot_herstel"] == 37
    assert items[str(onbekend)]["seconden_tot_herstel"] is None
    eerste = admin.get(pad, params={"limit": 1}).json()
    tweede = admin.get(pad, params={"limit": 1, "cursor": eerste["next_cursor"]}).json()
    assert eerste["items"] + tweede["items"] == r.json()["items"] and tweede["next_cursor"] is None
    make_user(admin, "advieslezer", "operator")
    with login_as(app, "advieslezer") as ander_account:
        assert ander_account.get(pad).status_code == 403
