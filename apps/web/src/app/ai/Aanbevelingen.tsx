"use client";

import Link from "next/link";
import { Freshness } from "@/components/Freshness";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { brontijd, formatDateTime, formatNumber, formatTime } from "@/lib/format";
import { LIJST_MAX_LEEFTIJD_MS, lijstIsVers } from "@/lib/lijstversheid";
import { useCatalogClock } from "@/lib/use-catalog-clock";
import { usePaginaLijst } from "@/lib/use-meting";
import { isUuid } from "@/lib/uuid";

interface Advies {
  verzoek_id: string; incident_id: string; actie: string;
  uitgevoerd_op: string; hersteld_op: string | null; seconden_tot_herstel: number | null;
}
const sleutel = (rij: Advies) => rij.verzoek_id;
const acties = { "app.restart": "Herstart van de app", "app.rollback": "Terugzetten van de app" };

export function Effect({ advies: a, oud }: { advies: Advies; oud: boolean }) {
  const start = brontijd(a.uitgevoerd_op), einde = brontijd(a.hersteld_op);
  const tijd = a.hersteld_op ?? a.uitgevoerd_op;
  const moment = brontijd(tijd);
  const nu = useCatalogClock([moment - 1, moment + LIJST_MAX_LEEFTIJD_MS]);
  if (!isUuid(a.incident_id) || !isUuid(a.verzoek_id) || !Object.hasOwn(acties, a.actie)
      || !Number.isFinite(start) || start > nu) return <p>Het bronbewijs voor dit advies is onbekend.</p>;
  const duur = a.seconden_tot_herstel;
  // De API rondt op hele seconden af en de twee bronmomenten op milliseconden.
  const gemeten = typeof duur === "number" && Number.isSafeInteger(duur) && duur >= 0 && einde >= start && einde <= nu
    && einde - start >= duur * 1000 && einde - start <= (duur + 1) * 1000;
  const verouderd = oud || !lijstIsVers(tijd, nu);
  return <article className={bronKaart(verouderd)}><h3>{acties[a.actie as keyof typeof acties]}</h3>
    {verouderd && <StatusBadge view={Number.isFinite(moment) && moment <= nu
      ? { tone: "stale", label: `Verouderd · stand van ${formatTime(tijd)}` } : { tone: "unknown", label: "Tijdstip onbekend" }} />}
    <p>{gemeten ? "Vergelijk dit hersteladvies met het bronincident bij een volgende storing." : "Controleer in het bronincident of het herstel is bevestigd."}</p>
    <dl className="kv"><dt>Uitgevoerd</dt><dd>{formatDateTime(a.uitgevoerd_op)}</dd>
      <dt>Herstel gemeten</dt><dd>{gemeten ? formatDateTime(a.hersteld_op) : "Geen bevestigde herstelmeting"}</dd>
      <dt>Tijd van uitvoering tot herstel</dt><dd>{gemeten ? `${formatNumber(duur)} seconden` : "Onbekend"}</dd></dl>
    <Link className="losse-link" href={`/problemen/${a.incident_id}`}>Bekijk het bronincident</Link>
    <Link className="losse-link" href={`/goedkeuringen/${a.verzoek_id}`}>Bekijk het beoordeelde voorstel</Link>
    <Freshness bron="Hub · actie-uitvoering en incidentgebeurtenissen" observedAt={gemeten ? a.hersteld_op : a.uitgevoerd_op} verouderd={verouderd} />
  </article>;
}

export function Aanbevelingen() {
  const bron = usePaginaLijst<Advies>("/api/v1/ai/aanbevelingen?limit=25", sleutel, "observed_at");
  return <section className={bronKaart(bron.stale)} aria-labelledby="adviezen-titel"><h2 id="adviezen-titel">Runbookadviezen en gemeten effect</h2>
    <Leesstand bron={bron} naam="Aanbevelingen" />
    {bron.data && !bron.stale && bron.data.items.length === 0 && <p>Nog geen uitgevoerde runbookadviezen.</p>}
    {bron.data?.items.map(a => <Effect key={a.verzoek_id} advies={a} oud={bron.stale} />)}
    {bron.data?.next_cursor && <Button uit={bron.loading || bron.stale} onClick={bron.meer}>Meer adviezen laden</Button>}
  </section>;
}
