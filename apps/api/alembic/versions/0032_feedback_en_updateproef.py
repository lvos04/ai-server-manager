"""Voeg beheerfeedback en updateproeven toe. Een terugstap bewaart gevulde tabellen."""

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bewaard = set(sa.inspect(op.get_bind()).get_table_names())
    if "updateproef_bewaard" in bewaard:
        op.rename_table("updateproef_bewaard", "updateproef")
    else:
        op.create_table(
            "updateproef",
            sa.Column("app_id", sa.Uuid(), sa.ForeignKey("catalog_app.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("parameters_hash", sa.String(71), primary_key=True),
            sa.Column("testrun", sa.BigInteger(), nullable=False),
            sa.Column("resultaat", sa.String(16), nullable=False),
        )
    if "incident_feedback_bewaard" in bewaard:
        op.rename_table("incident_feedback_bewaard", "incident_feedback")
        return
    op.create_table(
        "incident_feedback",
        sa.Column("incident_id", sa.Uuid(), sa.ForeignKey("incident.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("beheerder_id", sa.Uuid(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("runbook_hash", sa.String(64)),
        sa.Column("runbook_id", sa.String(48)),
        sa.Column("waardering", sa.String(16), nullable=False),
        sa.Column("toelichting", sa.String(500), nullable=False),
    )


def downgrade() -> None:
    for tabel in ("incident_feedback", "updateproef"):
        op.execute(f"LOCK TABLE {tabel} IN ACCESS EXCLUSIVE MODE")
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {tabel})")):  # noqa: S608 - vaste tabelnamen
            op.rename_table(tabel, tabel + "_bewaard")
        else:
            op.drop_table(tabel)
