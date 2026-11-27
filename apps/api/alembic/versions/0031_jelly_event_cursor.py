"""Bewaar de laatst verwerkte cursor per Jelly Leon-koppeling."""

import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    kolommen = {col["name"] for col in sa.inspect(op.get_bind()).get_columns("adapter_link")}
    if "jelly_event_cursor_bewaard" in kolommen:
        op.alter_column("adapter_link", "jelly_event_cursor_bewaard", new_column_name="jelly_event_cursor")
    else:
        op.add_column("adapter_link", sa.Column("jelly_event_cursor", sa.String(19), nullable=True))


def downgrade() -> None:
    op.execute("LOCK TABLE adapter_link IN ACCESS EXCLUSIVE MODE")
    gevuld = op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM adapter_link WHERE jelly_event_cursor IS NOT NULL)")
    )
    if gevuld:
        # Een oudere Hub ziet deze optionele kolom niet. De cursor blijft eigendom van dezelfde koppelrij.
        op.alter_column("adapter_link", "jelly_event_cursor", new_column_name="jelly_event_cursor_bewaard")
    else:
        op.drop_column("adapter_link", "jelly_event_cursor")
