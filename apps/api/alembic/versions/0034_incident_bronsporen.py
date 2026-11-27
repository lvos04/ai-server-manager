"""Bewaar de bronsporen buiten de begrensde incidenttijdlijn, ook bij een terugstap."""

from collections import defaultdict

import sqlalchemy as sa
from alembic import op

from hub.incidents.rules import EventIn, classify

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def _vul_historie(conn: sa.Connection) -> None:
    # 50 is de kleinste instelbare limiet. Ook een ontbrekende getelde probleemrij bewijst een onvolledige tijdlijn.
    volle = conn.execute(
        sa.text("""
        SELECT i.id, i.vingerafdruk, i.correlatie_ids FROM incident i LEFT JOIN (
            SELECT incident_id, count(*) AS lengte, count(*) FILTER (WHERE soort = 'probleem') AS problemen
            FROM incident_event GROUP BY incident_id
        ) t ON t.incident_id = i.id
        WHERE t.lengte >= 50 OR coalesce(t.problemen, 0) < i.aantal
    """)
    ).all()
    if not volle:
        return
    per_afdruk = defaultdict(list)
    verbanden = {}
    for iid, afdruk, ids in volle:
        per_afdruk[afdruk].append(iid)
        verbanden[iid] = {v for v in ids if isinstance(v, str)} if isinstance(ids, list) else set()

    # De laatste twintig ID's op een incident kunnen oudere probleemsporen en correlaties missen.
    # De bewaarde tijdlijn bepaalt de eigenaar waar mogelijk. Voor overige signalen geldt de vingerafdruk
    # van de motor. Bij meerdere oude incidenten met die afdruk blijft de strengste leesgrens gelden.
    bronnen = sa.text("""
        SELECT b.*, e.incident_id, e.soort FROM (
            SELECT 'inbox' AS stroom, 'inbox:' || event_id AS ref, source_app, event_type, entity_type, entity_id,
                   payload, classification, timestamp_utc AS op, trace_id::text, correlation_id::text
            FROM event_inbox WHERE incident_verwerkt_op IS NOT NULL
            UNION ALL
            SELECT 'outbox', 'outbox:' || event_id, 'ai-server-manager', event_type, entity_type, entity_id,
                   payload, classification, timestamp_utc, trace_id::text,
                   CASE WHEN event_type = 'monitoring.mso_probe.failed' THEN payload->>'correlation_id' END
            FROM event_outbox WHERE incident_verwerkt_op IS NOT NULL
        ) b LEFT JOIN incident_event e ON e.bron_ref = b.ref
    """)
    # Een eigen incidentsignaal volgt uitsluitend zijn vingerafdruk. Alleen berichten zonder signaal mogen
    # via correlatie aansluiten. Bewaar de kandidaten tot ook de oudste probleemcorrelaties bekend zijn.
    conn.execute(
        sa.text("""
        CREATE TEMP TABLE migratie_bronspoor (incident_id uuid, spoor varchar(36), verband text) ON COMMIT DROP
    """)
    )
    kandidaat = sa.text("INSERT INTO migratie_bronspoor (incident_id, spoor, verband) VALUES (:iid, :spoor, :verband)")
    sporen = []
    for rij in conn.execute(bronnen.execution_options(yield_per=500)).mappings():
        velden = dict(rij)
        iid, soort = velden.pop("incident_id"), velden.pop("soort")
        bron = EventIn(**velden)
        if iid is not None:
            if iid in verbanden and soort == "probleem" and bron.correlation_id:
                verbanden[iid].add(bron.correlation_id)
            continue
        try:
            signaal = classify(bron)
        except (AttributeError, TypeError, ValueError):
            # Ook een oud bericht met een ongeldig payloadtype kon al als verwerkt gemarkeerd zijn.
            continue
        if signaal is None:
            if bron.trace_id and bron.correlation_id:
                sporen.append({"iid": None, "spoor": bron.trace_id, "verband": bron.correlation_id})
        else:
            for iid in per_afdruk.get(signaal.vingerafdruk[:255], ()):
                if bron.trace_id:
                    sporen.append({"iid": iid, "spoor": bron.trace_id, "verband": None})
                if signaal.rol == "probleem" and bron.correlation_id:
                    verbanden[iid].add(bron.correlation_id)
        if len(sporen) >= 500:
            conn.execute(kandidaat, sporen)
            sporen.clear()
    if sporen:
        conn.execute(kandidaat, sporen)

    paren = [(iid, verband) for iid, ids in verbanden.items() for verband in ids]
    conn.execute(
        sa.text("""
            WITH sleutels AS (
                SELECT * FROM unnest(CAST(:incidenten AS uuid[]), CAST(:verbanden AS text[])) v(iid, verband)
            )
            INSERT INTO incident_bronspoor (incident_id, trace_id)
            SELECT incident_id, spoor FROM migratie_bronspoor WHERE incident_id IS NOT NULL
            UNION ALL
            SELECT iid, spoor FROM sleutels JOIN migratie_bronspoor USING (verband)
            ON CONFLICT DO NOTHING
        """),
        {"incidenten": [i for i, _ in paren], "verbanden": [v for _, v in paren]},
    )


def upgrade() -> None:
    conn = op.get_bind()
    if sa.inspect(conn).has_table("incident_bronspoor_bewaard"):
        op.rename_table("incident_bronspoor_bewaard", "incident_bronspoor")
    else:
        op.create_table(
            "incident_bronspoor",
            sa.Column("incident_id", sa.Uuid(), sa.ForeignKey("incident.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("trace_id", sa.String(36), primary_key=True),
        )
    _vul_historie(conn)
    # Ook voor een historisch spoor blijven de bestaande gegevens tijdens de migratie intact.
    # Draag de leesgrens pas bij het vervallen van het incident over, vóór de cascade de koppeling opruimt.
    op.execute("""
        CREATE FUNCTION bewaar_bronsporen_bij_incidentverval() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO afgeschermd_logspoor (trace_id, gevoelige_bron)
            SELECT trace_id, true FROM incident_bronspoor WHERE incident_id = OLD.id ORDER BY trace_id
            ON CONFLICT (trace_id) DO UPDATE SET gevoelige_bron = true WHERE NOT afgeschermd_logspoor.gevoelige_bron;
            RETURN OLD;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER bewaar_bronsporen BEFORE DELETE ON incident FOR EACH ROW
        WHEN (OLD.classificatie NOT IN ('public', 'internal') OR OLD.historische_bronklasse NOT IN ('public', 'internal')
              OR OLD.verwerkte_bronklasse NOT IN ('public', 'internal'))
        EXECUTE FUNCTION bewaar_bronsporen_bij_incidentverval()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER bewaar_bronsporen ON incident")
    op.execute("DROP FUNCTION bewaar_bronsporen_bij_incidentverval()")
    op.execute("LOCK TABLE incident_bronspoor IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM incident_bronspoor)")):
        op.rename_table("incident_bronspoor", "incident_bronspoor_bewaard")
    else:
        op.drop_table("incident_bronspoor")
