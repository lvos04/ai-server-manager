"""Bewaar de leesgrens van een logspoor onafhankelijk van de levensduur van zijn bron."""

import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("afgeschermd_logspoor_bewaard"):
        op.rename_table("afgeschermd_logspoor_bewaard", "afgeschermd_logspoor")
    else:
        op.create_table(
            "afgeschermd_logspoor",
            sa.Column("trace_id", sa.String(36), primary_key=True),
            sa.Column("gevoelige_bron", sa.Boolean(), nullable=False),
        )
    # Een bron en haar spoor worden samen vastgelegd, ook als de tijdlijn vol is of de log pas later komt.
    op.execute("""
        CREATE FUNCTION bewaar_gevoelig_eventspoor() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO afgeschermd_logspoor (trace_id, gevoelige_bron) VALUES (NEW.trace_id::text, true)
            ON CONFLICT (trace_id) DO UPDATE SET gevoelige_bron = true WHERE NOT afgeschermd_logspoor.gevoelige_bron;
            RETURN NEW;
        END $$
    """)
    for tabel in ("event_inbox", "event_outbox"):
        op.execute(f"""
            CREATE TRIGGER bewaar_spoor AFTER INSERT OR UPDATE OF classification, trace_id ON {tabel}
            FOR EACH ROW WHEN (NEW.classification NOT IN ('public', 'internal'))
            EXECUTE FUNCTION bewaar_gevoelig_eventspoor()
        """)
    op.execute("""
        WITH gevoelige_incidenten AS (
            SELECT id, trace_ids FROM incident WHERE classificatie NOT IN ('public', 'internal')
                OR historische_bronklasse NOT IN ('public', 'internal') OR verwerkte_bronklasse NOT IN ('public', 'internal')
        ), bronnen AS (
            SELECT trace_id::text AS spoor FROM event_inbox WHERE classification NOT IN ('public', 'internal')
            UNION SELECT trace_id::text FROM event_outbox WHERE classification NOT IN ('public', 'internal')
            UNION SELECT trace_id FROM incident_event WHERE classificatie NOT IN ('public', 'internal')
                OR incident_id IN (SELECT id FROM gevoelige_incidenten)
            UNION SELECT jsonb_array_elements_text(trace_ids) FROM gevoelige_incidenten WHERE jsonb_typeof(trace_ids) = 'array'
        )
        INSERT INTO afgeschermd_logspoor (trace_id, gevoelige_bron) SELECT spoor, true FROM bronnen WHERE length(spoor) <= 36
        ON CONFLICT (trace_id) DO UPDATE SET gevoelige_bron = true WHERE NOT afgeschermd_logspoor.gevoelige_bron
    """)
    # De oude logregel bewaart geen event-ID of bronklasse. Ook een openbaar bericht op hetzelfde
    # spoor sluit een verdwenen gevoelige bron niet uit. Deze onzekerheid geldt alleen voor de logs.
    op.execute("LOCK TABLE log_entry IN SHARE MODE")
    op.execute("""
        INSERT INTO afgeschermd_logspoor (trace_id, gevoelige_bron)
        SELECT DISTINCT trace_id, false FROM log_entry WHERE trace_id IS NOT NULL
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    for tabel in ("event_inbox", "event_outbox"):
        op.execute(f"DROP TRIGGER bewaar_spoor ON {tabel}")
    op.execute("DROP FUNCTION bewaar_gevoelig_eventspoor()")
    op.execute("LOCK TABLE afgeschermd_logspoor IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM afgeschermd_logspoor)")):
        op.rename_table("afgeschermd_logspoor", "afgeschermd_logspoor_bewaard")
    else:
        op.drop_table("afgeschermd_logspoor")
