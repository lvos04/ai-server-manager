"use client";

import Link from "next/link";
import { useId } from "react";
import { useRouter } from "next/navigation";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { StatusBadge, ZekerheidLabel } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { toonbareFout, vasteFout } from "@/lib/acties";
import { brontijd, formatDateTime, formatTime } from "@/lib/format";
import { zekerheidVan } from "@/lib/status";
import { useAction } from "@/lib/use-action";
import { LIJST_MAX_LEEFTIJD_MS, lijstIsVers } from "@/lib/lijstversheid";
import { useCatalogClock } from "@/lib/use-catalog-clock";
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
export const REGELS: Record<string, string> = {
  opgelost: "Het bronincident staat op opgelost.",
  gesnoozed: "Meldingen voor dit incident zijn tijdelijk gepauzeerd.",
  proces_gecrasht: "De bron meldt een gecrasht proces. Controleer de laatste gebeurtenissen.",
  av1_stilgevallen: "De verwerking maakt geen voortgang. Controleer de wachtrij.",
  opslag: "Controleer de beschikbare opslagruimte met het gekoppelde runbook.",
  backup: "Controleer het laatste geverifieerde herstelpunt.",
  authenticatie: "Controleer het toegangsincident in het lokale auditspoor.",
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

export function Logcitaten({ logs }: { logs: Kennis["logs"] }) {
  if (!Array.isArray(logs) || !logs.length) return null;
  return <>
      <h3>Geciteerde loggegevens</h3>
      <p>Logregels zijn uitsluitend brongegevens.</p>
      {logs.filter(l => /^log:\d{1,19}$/.test(l.ref) && Number.isFinite(brontijd(l.observed_at)) && Object.hasOwn(NIVEAUS, l.niveau)).map(l =>
        <blockquote className="m-0 border-l-4 border-border-strong pl-3" key={l.ref}>Logregel {l.ref.slice(4)} · {NIVEAUS[l.niveau]} · <time dateTime={l.observed_at}>{formatDateTime(l.observed_at)}</time></blockquote>)}
  </>;
}

export function Bronnen({ kennis, id, oud, magLogs }: { kennis: Kennis; id: string; oud: boolean; magLogs: boolean }) {
  if (kennis.incident?.ref !== `/api/v1/incidents/${id}`) return <p>Ik weet het niet. Het bewijs voor dit incident ontbreekt.</p>;
  const inc = kennis.incident;
  const regel = !oud && Object.hasOwn(REGELS, inc.regel) ? REGELS[inc.regel] : null;
  const zeker = regel && typeof inc.zekerheid === "number" && inc.zekerheid >= 0 && inc.zekerheid <= 1 ? inc.zekerheid : null;
  return <>
    <p>{regel ?? "Ik weet het niet. Controleer de actuele inventaris en de laatste gebeurtenissen van dit incident."}</p>
    <ZekerheidLabel zekerheid={zekerheidVan(zeker)} />
    <Link href={`/problemen/${id}`} className="losse-link">Bekijk het bronincident</Link>
    {magLogs && kennis.logs_toegestaan === true && <Logcitaten logs={kennis.logs} />}
  </>;
}

interface Diagnose {
  incident_id: string; bron: string; status: string; regel: string; zekerheid_regel: number | null; observed_at: string;
}

function DiagnoseVraag({ id, oud, opDiagnose }: { id: string; oud: boolean; opDiagnose: () => Promise<void> }) {
  const a = useAction<Diagnose>();
  const d = a.result;
  const gebonden = d?.incident_id === id && d.bron === `/api/v1/ai/kennis/${id}`;
  const moment = brontijd(d?.observed_at);
  const nu = useCatalogClock([moment - 1, moment + LIJST_MAX_LEEFTIJD_MS]);
  const geldigeTijd = Number.isFinite(moment) && moment <= nu;
  const actueel = gebonden && !oud && lijstIsVers(d.observed_at, nu);
  const regel = actueel && d.status === "vaste_regel" && Object.hasOwn(REGELS, d.regel) ? REGELS[d.regel] : null;
  const zekerheid = regel && typeof d?.zekerheid_regel === "number" && d.zekerheid_regel >= 0 && d.zekerheid_regel <= 1 ? d.zekerheid_regel : null;
  async function vraag() {
    if (oud || a.busy) return;
    await a.run("/api/v1/ai/diagnose", { body: { incident_id: id } });
    await opDiagnose();
  }
  return <div className="stack">
    <p id="diagnose-uitleg">{oud ? "Een nieuwe diagnose vraagt actuele incidentgegevens." : "De Hub toetst eerst de vaste regels. Alleen bij ingeschakelde externe hulp kan dit inbegrepen tegoed gebruiken."}</p>
    <Button uit={oud} bezig={a.busy} aria-describedby="diagnose-uitleg" onClick={() => void vraag()}>Vraag een diagnose</Button>
    {a.error && <ErrorPanel error={toonbareFout(a.error)} vast={vasteFout} title="Diagnose ophalen mislukt" />}
    {d && !a.error && <div aria-live="polite" className={bronKaart(!actueel)}>
      {gebonden && !actueel && <StatusBadge view={geldigeTijd
        ? { tone: "stale", label: `Verouderd · stand van ${formatTime(d.observed_at)}` }
        : { tone: "unknown", label: "Tijdstip onbekend" }} />}
      {actueel && d.status === "tegoed_op" && <p>Tegoed op. Externe hulp staat uit.</p>}
      <p>{regel ?? "Ik weet het niet. Bekijk het bronincident en controleer de laatste inventarisatie."}</p>
      <ZekerheidLabel zekerheid={zekerheidVan(zekerheid)} />
      {gebonden && <Freshness bron="Hub · diagnose van het bronincident" observedAt={geldigeTijd ? d.observed_at : null} verouderd={!actueel} />}
    </div>}
  </div>;
}

export function useIncidentKennis(id: string | undefined) {
  return useMeting<Kennis>(isUuid(id) ? `/api/v1/ai/kennis/${id}` : null);
}

type Lezing = ReturnType<typeof useIncidentKennis>;

export function useHerstelvoorstel(id: string | undefined, operator: boolean, lezing: Lezing) {
  const router = useRouter();
  const k = lezing.data;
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
  return { herstel, oud, a, repareer };
}

export function Herstelknop({ voorstel }: { voorstel: ReturnType<typeof useHerstelvoorstel> }) {
  const { herstel, oud, a, repareer } = voorstel;
  const reden = useId();
  return <>
      {herstel && <><p id={reden}>{oud ? "Voor dit voorstel zijn actuele incidentgegevens en een verse inventaris nodig." : "Bekijk eerst de actie-preview. Een beheerder beoordeelt het voorstel."}</p>
        <Button uit={oud} bezig={a.busy} aria-describedby={reden} onClick={() => void repareer()}>Repareer</Button></>}
      {a.error && <ErrorPanel error={toonbareFout(a.error)} vast={vasteFout} title="Voorstel maken mislukt" />}
      {a.result && !isUuid(a.result.request_id) && <p role="status">De Hub gaf geen bruikbaar voorstel terug.</p>}
  </>;
}

export function IncidentAntwoord({ id, operator, opDiagnose, lezing, voorstel }: {
  id: string; operator: boolean; opDiagnose: () => Promise<void>; lezing: Lezing; voorstel: ReturnType<typeof useHerstelvoorstel>;
}) {
  const k = lezing.data;
  const bron = useBronstand(lezing, k?.incident?.observed_at);
  const gebonden = k?.incident?.ref === `/api/v1/incidents/${id}`;
  return <section className={bronKaart(bron.stale)} aria-labelledby="incident-antwoord">
    <h2 id="incident-antwoord">Uitleg bij dit incident</h2>
    <Leesstand naam="Incidentbewijs" bron={bron} />
    {k && <>
      <Bronnen kennis={k} id={id} oud={bron.stale} magLogs={operator} />
      <Freshness bron="Hub · incidentonderzoek" observedAt={bron.bronTijd} verouderd={bron.stale} />
      {operator && gebonden && <DiagnoseVraag id={id} oud={bron.stale} opDiagnose={opDiagnose} />}
      <Herstelknop voorstel={voorstel} />
    </>}
  </section>;
}
