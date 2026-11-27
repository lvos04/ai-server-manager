"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { Leesstand } from "@/components/Leesstand";
import { ZekerheidLabel } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { toonbareFout, vasteFout } from "@/lib/acties";
import { brontijd, formatDateTime } from "@/lib/format";
import { zekerheidVan } from "@/lib/status";
import { useAction } from "@/lib/use-action";
import { useBronstand, useMeting } from "@/lib/use-meting";
import { isUuid } from "@/lib/uuid";

interface Kennis {
  incident: { ref: string; regel: string; status: string; zekerheid: number | null; observed_at: string };
  inventaris: { status: string; verouderd: boolean; observed_at: string | null };
  logs_toegestaan: boolean;
  logs: { ref: string; niveau: string; observed_at: string }[];
  runbook: { ref: string; runbook_hash: string } | null;
}

// Alleen de betekenis van de lokale regel komt in het antwoord. Vrije hypotheses, logtekst en links blijven bij de bron.
const REGELS: Record<string, string> = {
  meerdere_apps_en_inventaris: "Meerdere apps vielen kort na elkaar uit. Controleer of de inventaris bereikbaar is.",
  meerdere_apps_en_pool: "Meerdere apps vielen uit terwijl een opslagpool een storing meldde.",
  meerdere_apps: "Meerdere apps vielen kort na elkaar uit. Een gedeelde oorzaak is mogelijk.",
  reden_bron: "De vaste regel wijst op een probleem bij het uitlezen van de monitoringbron.",
  reden_kanaal: "De vaste regel wijst op een probleem met het meldkanaal.",
  reden_inventaris: "De inventaris kon niet worden gelezen. Controleer de laatste inventarisatie.",
  audit: "De auditcontrole meldt een onderbreking. Controleer het auditspoor.",
  truenas_staat: "De vaste regel verwijst naar de laatst gemeten toestand van de app. Controleer de inventaris.",
};
const NIVEAUS: Record<string, string> = { info: "Informatie", warning: "Waarschuwing", warn: "Waarschuwing", error: "Fout", critical: "Kritiek" };

export function Bronnen({ kennis, id, oud }: { kennis: Kennis; id: string; oud: boolean }) {
  if (kennis.incident?.ref !== `/api/v1/incidents/${id}`) return <p>Ik weet het niet. Het bewijs voor dit incident ontbreekt.</p>;
  const inc = kennis.incident;
  const regel = !oud && Object.hasOwn(REGELS, inc.regel) ? REGELS[inc.regel] : null;
  const zeker = regel && typeof inc.zekerheid === "number" && inc.zekerheid >= 0 && inc.zekerheid <= 1 ? inc.zekerheid : null;
  return <>
    <p>{regel ?? "Ik weet het niet. Controleer de actuele inventaris en de laatste gebeurtenissen van dit incident."}</p>
    <ZekerheidLabel zekerheid={zekerheidVan(zeker)} />
    <Link href={`/problemen/${id}`} className="losse-link">Bekijk het bronincident</Link>
    {kennis.logs_toegestaan && Array.isArray(kennis.logs) && kennis.logs.length > 0 && <>
      <h3>Geciteerde loggegevens</h3>
      <p>Logregels zijn uitsluitend brongegevens.</p>
      {kennis.logs.filter(l => /^log:\d{1,19}$/.test(l.ref) && Number.isFinite(brontijd(l.observed_at)) && Object.hasOwn(NIVEAUS, l.niveau)).map(l =>
        <blockquote className="m-0 border-l-4 border-border-strong pl-3" key={l.ref}>{NIVEAUS[l.niveau]} · <time dateTime={l.observed_at}>{formatDateTime(l.observed_at)}</time></blockquote>)}
    </>}
  </>;
}

export function IncidentAntwoord({ id, operator }: { id: string; operator: boolean }) {
  const router = useRouter();
  const lezing = useMeting<Kennis>(`/api/v1/ai/kennis/${id}`);
  const k = lezing.data;
  const bron = useBronstand(lezing, k?.incident?.observed_at);
  const bewijs = useBronstand(lezing, k?.incident?.observed_at, k?.inventaris?.observed_at);
  const runbook = k?.runbook;
  const pad = operator && runbook && /^\/api\/v1\/runbooks\/[a-z0-9_]{1,64}$/.test(runbook.ref) ? runbook.ref : null;
  const boek = useMeting<{ id: string; runbook_hash: string; herstel_voorstel: string | null }>(pad);
  const a = useAction<{ request_id: string }>();
  const gebonden = k?.incident?.ref === `/api/v1/incidents/${id}`;
  const herstel = operator && gebonden && !!pad && !!boek.data && pad === `/api/v1/runbooks/${boek.data.id}`
    && !!runbook?.runbook_hash && runbook.runbook_hash === boek.data.runbook_hash && !!boek.data.herstel_voorstel
    && ["open", "erkend"].includes(k.incident.status);
  const oud = bewijs.stale || boek.stale || k?.inventaris?.status !== "ok" || k.inventaris.verouderd;
  async function repareer() {
    if (!herstel || oud || a.busy) return;
    const plan = await a.run("/api/v1/ai/plan", { body: { incident_id: id } });
    if (isUuid(plan?.request_id)) router.push(`/goedkeuringen/${plan.request_id}`);
  }
  return <section className={bron.stale ? "card stack arcering border-dashed border-stale" : "card stack"} aria-labelledby="incident-antwoord">
    <h2 id="incident-antwoord">Uitleg bij dit incident</h2>
    <Leesstand naam="Incidentbewijs" bron={bron} />
    {k && <>
      <Bronnen kennis={k} id={id} oud={bron.stale} />
      <Freshness bron="Hub · incidentonderzoek" observedAt={bron.bronTijd} verouderd={bron.stale} />
      {herstel && <><p id="planreden">{oud ? "Voor dit voorstel zijn actuele incidentgegevens en een verse inventaris nodig." : "Bekijk eerst de actie-preview. Een beheerder beoordeelt het voorstel."}</p>
        <Button uit={oud} bezig={a.busy} aria-describedby="planreden" onClick={() => void repareer()}>Repareer</Button></>}
      {a.error && <ErrorPanel error={toonbareFout(a.error)} vast={vasteFout} title="Voorstel maken mislukt" />}
      {a.result && !isUuid(a.result.request_id) && <p role="status">De Hub gaf geen bruikbaar voorstel terug.</p>}
    </>}
  </section>;
}
