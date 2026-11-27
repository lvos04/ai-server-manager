import uuid
from datetime import timedelta
from unittest.mock import Mock

from sqlalchemy.orm import Session

from hub.ai.aanbevelingen import lees
from hub.timeutil import utcnow


def test_herstelduur_nul_en_ontbrekend_bewijs_blijven_onderscheidbaar():
    db = Mock(spec=Session)
    nu = utcnow()
    db.execute.return_value.all.return_value = [
        (uuid.uuid4(), uuid.uuid4(), "app.restart", nu, einde) for einde in (nu, None, nu + timedelta(seconds=31))
    ]
    pagina = lees(db, 3, 0)
    assert [r.seconden_tot_herstel for r in pagina.items] == [0, None, 31]
    assert pagina.observed_at >= nu and pagina.next_cursor is None
    db.commit.assert_not_called()
