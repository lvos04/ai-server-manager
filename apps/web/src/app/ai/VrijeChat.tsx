"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { bronKaart } from "@/components/Leesstand";
import { StatusBadge, ZekerheidLabel } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { toonbareFout, vasteFout } from "@/lib/acties";
import { brontijd, formatNumber, formatTime } from "@/lib/format";
import { LIJST_MAX_LEEFTIJD_MS, lijstIsVers } from "@/lib/lijstversheid";
import { useOnline } from "@/lib/pwa";
import { zekerheidVan } from "@/lib/status";
import { useAction } from "@/lib/use-action";
import { useCatalogClock } from "@/lib/use-catalog-clock";
import { isUuid } from "@/lib/uuid";
import { SpraakBediening } from "./Spraak";
import { Herstelknop, Logcitaten, REGELS, type useHerstelvoorstel, type useIncidentKennis } from "./IncidentAntwoord";

type Onderwerp = "incident" | "inventaris" | "tegoed";
interface Antwoord {
  onderwerp: Onderwerp | null; uitkomst: string; bron: string | null; observed_at: string | null;
  waarde?: number | null; regel?: string | null; zekerheid?: number | null;
  logverwijzingen?: { ref: string; observed_at: string }[]; runbook_ref?: string | null;
  planverzoek?: { pad: string; incident_id: string } | null;
}

const bronnen = {
  tegoed: { naam: "Hub · kredietbewaking", pad: "/api/v1/ai/providers", link: "/ai" },
  inventaris: { naam: "Hub · appinventaris", pad: "/api/v1/inventory/apps", link: "/apps" },
};

interface IncidentContext {
  incident?: string; kennis?: ReturnType<typeof useIncidentKennis>["data"]; magLogs?: boolean;
  voorstel?: ReturnType<typeof useHerstelvoorstel>;
}

export function ChatBericht({ antwoord: a, incident, offline, kennis, magLogs, voorstel, onTekst }: IncidentContext & {
  antwoord: Antwoord; offline: boolean; onTekst?: (tekst: string) => void;
}) {
  const tijd = brontijd(a.observed_at);
  const nu = useCatalogClock([tijd - 1, tijd + LIJST_MAX_LEEFTIJD_MS]);
  const bron = a.onderwerp === "incident" && isUuid(incident)
    ? { naam: "Hub · incidentonderzoek", pad: `/api/v1/ai/kennis/${incident}`, link: `/problemen/${incident}` }
    : a.onderwerp && Object.hasOwn(bronnen, a.onderwerp) ? bronnen[a.onderwerp as keyof typeof bronnen] : null;
  const gebonden = bron && a.bron === bron.pad;
  const bekend = Number.isFinite(tijd) && tijd <= nu;
  const oud = !!gebonden && (offline || !lijstIsVers(a.observed_at, nu));
  const aantal = typeof a.waarde === "number" && Number.isSafeInteger(a.waarde) && a.waarde >= 0;
  let tekst = "Ik weet het niet. Vraag naar je tegoed, de appinventaris of een gekozen incident.";
  let zekerheid: number | null = null;
  if (a.uitkomst === "kies_incident") tekst = "Ik weet het niet. Kies een incident om het bronbewijs te raadplegen.";
  if (gebonden) {
    tekst = a.onderwerp === "inventaris" ? "Ik weet het niet. Er is een actuele appinventaris nodig."
      : a.onderwerp === "incident" ? "Ik weet het niet. Controleer de actuele gebeurtenissen van het incident."
        : "Ik weet het niet. Lees de actuele kredietstand.";
    if (!oud && a.onderwerp === "tegoed") {
      if (a.uitkomst === "tegoed_op") tekst = "Tegoed op. Externe hulp staat uit. De vaste regels blijven werken.";
      if (a.uitkomst === "beschikbaar" && aantal) tekst = `Er zijn ${formatNumber(a.waarde!)} inbegrepen eenheden beschikbaar.`;
      if (a.uitkomst === "uitgeschakeld") tekst = "AI staat uit. Je kunt de lokale bronnen raadplegen.";
      if (a.uitkomst === "d09_open") tekst = "Er is nog geen geteste keuze voor externe hulp.";
    }
    if (!oud && a.onderwerp === "inventaris" && a.uitkomst === "app_aantal" && aantal)
      tekst = `De inventaris bevat ${formatNumber(a.waarde!)} ${a.waarde === 1 ? "app" : "apps"}.`;
    if (!oud && a.onderwerp === "incident" && a.uitkomst === "incidentregel" && a.regel && Object.hasOwn(REGELS, a.regel)) {
      tekst = REGELS[a.regel] ?? tekst;
      zekerheid = typeof a.zekerheid === "number" && a.zekerheid >= 0 && a.zekerheid <= 1 ? a.zekerheid : null;
    }
  }
  useEffect(() => { onTekst?.(tekst); }, [tekst, onTekst]);
  const inc = gebonden && a.onderwerp === "incident" && kennis?.incident?.ref === `/api/v1/incidents/${incident}`;
  const citaten = inc && magLogs && kennis?.logs_toegestaan && Array.isArray(kennis.logs) && Array.isArray(a.logverwijzingen)
    ? kennis.logs.filter(l => a.logverwijzingen!.some(r => r?.ref === l.ref && r.observed_at === l.observed_at)) : [];
  const runbook = inc && !!a.runbook_ref && /^\/api\/v1\/runbooks\/[a-z0-9_]{1,64}$/.test(a.runbook_ref) && a.runbook_ref === kennis?.runbook?.ref;
  const plan = runbook && !oud && a.observed_at === kennis?.incident.observed_at && a.planverzoek?.pad === "/api/v1/ai/plan"
    && a.planverzoek.incident_id === incident && voorstel?.herstel;
  return <div className={bronKaart(oud)}>
    {oud && <StatusBadge view={bekend ? { tone: "stale", label: `Verouderd · stand van ${formatTime(a.observed_at)}` } : { tone: "unknown", label: "Tijdstip onbekend" }} />}
    <p>{tekst}</p>
    {a.onderwerp === "incident" || tekst.startsWith("Ik weet het niet") ? <ZekerheidLabel zekerheid={zekerheidVan(zekerheid)} />
      : <p>Zekerheid · rechtstreeks uit de bron</p>}
    {gebonden && <><Freshness bron={bron.naam} observedAt={bekend ? a.observed_at : null} verouderd={oud} />
      <Link className="losse-link" href={bron.link}>Bekijk de bron</Link></>}
    <Logcitaten logs={citaten} />
    {runbook && <Link className="losse-link" href={`/problemen/${incident}`}>Lees het gekoppelde runbook bij dit incident</Link>}
    {plan && voorstel && <Herstelknop voorstel={voorstel} />}
    {a.uitkomst === "kies_incident" && <Link className="losse-link" href="/problemen">Kies een bronincident</Link>}
  </div>;
}

export function VrijeChat(context: IncidentContext) {
  const { incident } = context;
  const [vraag, wijzig] = useState("");
  const [berichten, toon] = useState<{ nr: number; antwoord: Antwoord }[]>([]);
  const [laatste, zetLaatste] = useState<string | null>(null);
  const teller = useRef(0);
  const bezig = useRef(false);
  const a = useAction<Antwoord>();
  const online = useOnline();
  const geweigerd = a.error && [401, 403, 404].includes(a.error.status);
  const magVragen = online && !!vraag.trim() && !a.busy;
  async function verstuur() {
    if (!magVragen || bezig.current) return;
    bezig.current = true;
    try {
      const vorig = berichten.at(-1)?.antwoord.onderwerp;
      const antwoord = await a.run("/api/v1/ai/chat", { body: { vraag: vraag.trim(), incident_id: incident, vorig_onderwerp: vorig } });
      if (!antwoord) {
        // Een volgende vraag mag na een geweigerde bron geen oude private antwoorden terugbrengen.
        toon([]);
        return;
      }
      const bericht = { nr: ++teller.current, antwoord };
      toon(b => [...b.slice(-19), bericht]);
      wijzig("");
    } finally {
      bezig.current = false;
    }
  }
  return <section className="card stack" aria-labelledby="vrije-chat"><h2 id="vrije-chat">Vraag aan de Hub</h2>
    {!geweigerd && (berichten.length ? <ol className="stack" aria-label="Antwoorden in dit gesprek" aria-live="polite" aria-relevant="additions">
      {berichten.map(b => <li key={b.nr}><ChatBericht antwoord={b.antwoord} {...context} offline={!online} onTekst={zetLaatste} /></li>)}
    </ol> : <p>Nog geen berichten.</p>)}
    {a.error && <ErrorPanel error={toonbareFout(a.error)} vast={vasteFout} title="Antwoord ophalen mislukt" />}
    <form className="stack" onSubmit={e => { e.preventDefault(); void verstuur(); }}>
      <label htmlFor="chat-vraag">Je vraag</label>
      <textarea id="chat-vraag" aria-describedby="vraag-uitleg" maxLength={1000} rows={2} value={vraag}
        readOnly={a.busy} onChange={e => wijzig(e.target.value)} />
      <p id="vraag-uitleg">{online ? "Stel een vraag over je tegoed, de appinventaris of een gekozen incident." : "Maak opnieuw verbinding om een vraag te stellen."}</p>
      <Button type="submit" variant="primair" uit={!magVragen} bezig={a.busy} aria-describedby="vraag-uitleg">Verstuur vraag</Button>
    </form>
    <SpraakBediening onTekst={wijzig} antwoord={laatste} />
  </section>;
}
