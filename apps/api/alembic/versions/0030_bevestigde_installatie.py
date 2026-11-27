"""Bewaar de installatie die de beheerder bij de adapterkoppeling bevestigt."""

import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("adapter_link", sa.Column("bevestigde_installatie", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("adapter_link", "bevestigde_installatie")
