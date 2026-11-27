"""Bewaar de laatst verwerkte cursor per Jelly Leon-koppeling."""

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("adapter_link", sa.Column("jelly_event_cursor", sa.String(19), nullable=True))


def downgrade() -> None:
    op.drop_column("adapter_link", "jelly_event_cursor")
