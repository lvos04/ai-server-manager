"use client";

import Link from "next/link";
import { JellyKaart } from "@/components/JellyKaart";
import { Melding } from "@/components/Melding";
import { StatusBadge, Validatielabel } from "@/components/StatusBadge";
import { buttonVariants } from "@/components/ui/button";
import { ADAPTERS, type Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import type { HubApiError } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import {
  aanbevelingWeergave, CLAIM_LABEL, EVAL_LABEL, redenUitleg, STAND_LABEL, type AanbevelingWaarden, type Evaluatie,
} from "./aanbevelingweergave";
import { JELLY_KAARTEN, type JellyItems } from "./jellyweergave";

const verbindingsuitval = (e: HubApiError) => e.status === 0 || e.status >= 500;
const twee = new Intl.NumberFormat("nl-NL", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function Aantal({ term, testid, children }: { term: string; testid: string; children: React.ReactNode }) {
  return <div className="flex flex-wrap justify-between gap-x-3" data-testid={testid}><dt className="text-muted-foreground">{term}</dt><dd className="font-semibold">{children}</dd></div>;
}

/** NDCG@10 met de beste standaardmethode erbij; de waarde staat nooit zonder Validatielabel (C-09). */
export function EvaluatieRegel({ e, testid = "aa-evaluatie" }: { e: Evaluatie; testid?: string }) {
  return (
    <div className="flex flex-col gap-1" data-testid={testid}>
      <span className="font-semibold" data-testid={`${testid}-waarde`}>NDCG@10 {twee.format(e.ndcg)} tegenover beste standaardmethode {twee.format(e.stock)}</span>
      <span>Claim: {CLAIM_LABEL[e.claim]}</span>
      <Validatielabel>{EVAL_LABEL}</Validatielabel>
    </div>
  );
}

function Aantallen({ w, verouderd }: { w: AanbevelingWaarden; verouderd: boolean }) {
  const duur = w.duurMs === null ? "" : ` · duur ${formatNumber(Math.round(w.duurMs / 100) / 10)} s`;
  return (
    <div className={verouderd ? "arcering flex flex-col gap-2 rounded-md border-2 border-dashed border-stale px-3 py-2 text-sm" : "flex flex-col gap-2 text-sm"} data-testid="aanbevelingen-aantallen">
      <dl className="flex flex-col gap-1">
        <Aantal term="Laatste herberekening" testid="aa-herberekening">{w.berekend === null ? "nog niet berekend" : `${formatDateTime(w.berekend)}${duur}`}</Aantal>
        <Aantal term="Bibliotheken zonder volgorde" testid="aa-zonder-volgorde">{formatNumber(w.zonderVolgorde)}</Aantal>
        <Aantal term="Embeddings" testid="aa-embeddings">{w.embeddings.aan ? "Aan" : "Uit"} · bron: {w.embeddings.bron}</Aantal>
        <Aantal term="Stand van het model" testid="aa-stand">{STAND_LABEL[w.stand]}</Aantal>
      </dl>
      {w.stand !== "healthy" ? <div><StatusBadge view={w.stand === "degraded" ? { tone: "degraded", label: "Beperkt" } : w.stand === "down" ? { tone: "down", label: "Storing" } : { tone: "unknown", label: "Onbekend" }} /></div> : null}
      {w.reden ? <p className="text-muted-foreground" data-testid="aa-reden">{redenUitleg(w.reden)}</p> : null}
      <div className="flex flex-col gap-1" data-testid="aa-laatste-evaluatie">
        <span className="text-muted-foreground">Laatste offline-evaluatie</span>
        {w.laatste ? <EvaluatieRegel e={w.laatste} /> : <span className="font-semibold" data-testid="aa-evaluatie-onbekend">onbekend · nog geen evaluatie gedraaid</span>}
      </div>
    </div>
  );
}

/** Uitleg bij een niet-beschikbare functie (CapabilityUnavailable C-12, inline): code, bron en reden, nooit gesimuleerd succes. */
export function Onbeschikbaar({ reden }: { reden: string }) {
  return (
    <Melding soort="onbekend" titel="Niet beschikbaar" data-testid="aa-capability">
      {reden} <code>capability_unavailable</code> · bron: Jelly Leon-plugin
    </Melding>
  );
}

/** Kaart "Aanbevelingen · Jelly Leon" (H-1): alleen aantallen en één evaluatiewaarde; nooit een gebruiker, titel of bibliotheeknaam. */
export function AanbevelingenBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const kaart = JELLY_KAARTEN[1];
  const { data, error, loading, stale } = useApi<JellyItems>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/jelly-leon/items?type=${kaart.type}&limit=200`, 60_000, verbindingsuitval,
  );
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { aa, leegTekst, traceId, capability, ...w } = aanbevelingWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const reden = w.staat === "fout" && traceId ? <>{w.reden} (trace_id: <code>{traceId}</code>)</>
    : capability !== null ? <Onbeschikbaar reden={w.reden ?? ""} />
    : w.reden;
  return (
    <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst={leegTekst} {...w} reden={reden}>
      {aa ? <Aantallen w={aa} verouderd={w.staat === "verouderd"} /> : null}
      <p><Link href="/media/aanbevelingen" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="aa-details">Details Aanbevelingen</Link></p>
    </JellyKaart>
  );
}
