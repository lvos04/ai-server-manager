"""Vul de historische incidentklasse aan uit verwerkte bronberichten en scherm onvolledige tijdlijnen af."""

import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incident", sa.Column("verwerkte_bronklasse", sa.String(16), nullable=True))
    # Een bron kan gekoppeld zijn via haar tijdlijnregel, een gedeeld spoor of alleen het correlatie-ID.
    # De outbox had alleen bij de MSO-probe een correlatie-ID (engine._from_outbox in 0027/0028).
    op.execute("""
        WITH berichten AS (
            SELECT 'inbox:' || event_id AS ref, trace_id::text AS spoor, correlation_id::text AS verband, classification
            FROM event_inbox WHERE incident_verwerkt_op IS NOT NULL AND classification <> 'public'
            UNION ALL
            SELECT 'outbox:' || event_id, trace_id::text,
                   CASE WHEN event_type = 'monitoring.mso_probe.failed' THEN payload->>'correlation_id' END,
                   classification
            FROM event_outbox WHERE incident_verwerkt_op IS NOT NULL AND classification <> 'public'
        ), bronklassen AS (
            SELECT sleutel, bool_or(classification <> 'internal') AS gevoelig
            FROM berichten CROSS JOIN LATERAL (VALUES (ref), ('spoor:' || spoor), ('verband:' || verband)) s(sleutel)
            WHERE sleutel IS NOT NULL GROUP BY sleutel
        ), sleutels AS (
            SELECT incident_id, bron_ref AS sleutel FROM incident_event
            UNION ALL SELECT incident_id, 'spoor:' || trace_id FROM incident_event WHERE trace_id IS NOT NULL
            UNION ALL SELECT id, 'spoor:' || jsonb_array_elements_text(trace_ids)
                      FROM incident WHERE jsonb_typeof(trace_ids) = 'array'
            UNION ALL SELECT id, 'verband:' || jsonb_array_elements_text(correlatie_ids)
                      FROM incident WHERE jsonb_typeof(correlatie_ids) = 'array'
        ), grenzen AS (
            SELECT incident_id, bool_or(gevoelig) AS gevoelig
            FROM sleutels JOIN bronklassen USING (sleutel) GROUP BY incident_id
        )
        UPDATE incident i SET verwerkte_bronklasse = CASE WHEN g.gevoelig THEN 'sensitive' ELSE 'internal' END
        FROM grenzen g WHERE g.incident_id = i.id AND i.classificatie IN ('public', 'internal')
          AND (g.gevoelig OR i.classificatie = 'public')
    """)
    # 50 was de kleinste instelbare limiet. De vroegere limiet en het aantal overgeslagen info- of
    # correlatieberichten zijn niet bewaard. Ook een enkel geteld probleem kan dus een onvolledige tijdlijn hebben.
    op.execute("""
        UPDATE incident i SET verwerkte_bronklasse = 'sensitive'
        WHERE i.classificatie IN ('public', 'internal') AND i.verwerkte_bronklasse IS DISTINCT FROM 'sensitive'
          AND (jsonb_typeof(i.trace_ids) <> 'array' OR jsonb_typeof(i.correlatie_ids) <> 'array' OR
               (SELECT count(*) >= 50 OR count(*) FILTER (WHERE e.soort = 'probleem') < i.aantal
                FROM incident_event e WHERE e.incident_id = i.id))
    """)


def downgrade() -> None:
    op.drop_column("incident", "verwerkte_bronklasse")
