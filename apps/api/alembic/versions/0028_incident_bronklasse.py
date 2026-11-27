"""Bewaar de strengste historische bronklasse naast de oorspronkelijke incidentgegevens."""

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incident", sa.Column("historische_bronklasse", sa.String(16), nullable=True))
    # Bij een oude volle tijdlijn kan een probleem wel zijn meegeteld zonder een bewaard bronlabel.
    # Dan is afscherming de enige bewijsbare keuze. Ook opgeloste incidenten kunnen heropenen.
    op.execute("""
        WITH bronnen AS (
            SELECT i.id,
                   count(e.id) FILTER (WHERE e.soort = 'probleem') AS problemen,
                   bool_or(e.classificatie NOT IN ('public', 'internal')) AS gevoelig,
                   bool_or(e.classificatie = 'internal') AS intern
            FROM incident i LEFT JOIN incident_event e ON e.incident_id = i.id
            GROUP BY i.id
        )
        UPDATE incident AS i SET historische_bronklasse =
            CASE WHEN b.gevoelig OR (i.aantal > 1 AND i.aantal > b.problemen) THEN 'sensitive'
                 WHEN b.intern THEN 'internal' END
        FROM bronnen b WHERE b.id = i.id AND i.classificatie IN ('public', 'internal')
            AND (b.gevoelig OR (b.intern AND i.classificatie = 'public') OR (i.aantal > 1 AND i.aantal > b.problemen))
    """)


def downgrade() -> None:
    op.drop_column("incident", "historische_bronklasse")
