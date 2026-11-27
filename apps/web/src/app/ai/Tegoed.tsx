"use client";

import { Freshness } from "@/components/Freshness";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { Melding } from "@/components/Melding";
import { formatNumber } from "@/lib/format";
import { useBronlijst } from "@/lib/use-meting";

interface Saldo {
  status: string;
  maand: string;
  aanbieder?: string | null;
  modelkeuze?: string | null;
  inbegrepen: number | null;
  gereserveerd: number;
  beschikbaar: number | null;
  max_per_taak: number | null;
}

const eenheden = (n: unknown): n is number => Number.isSafeInteger(n) && Number(n) >= 0;
const keuze = (s: unknown) => typeof s === "string" && /^[\p{L}\p{N}][\p{L}\p{N} ._:/-]{0,79}$/u.test(s) ? s : null;

export function Kredietstand({ saldo, oud, nu }: { saldo: Saldo; oud: boolean; nu: Date }) {
  const { inbegrepen, gereserveerd, beschikbaar, max_per_taak } = saldo;
  const maand = /^\d{4}-(0[1-9]|1[0-2])$/.test(saldo.maand) ? saldo.maand : null;
  const bedragen = eenheden(inbegrepen) && eenheden(gereserveerd) && eenheden(beschikbaar) && beschikbaar <= inbegrepen;
  const historisch = oud || maand !== nu.toISOString().slice(0, 7);
  const actief = !historisch && saldo.status === "beschikbaar" && bedragen && eenheden(max_per_taak)
    && !!keuze(saldo.aanbieder) && !!keuze(saldo.modelkeuze) && max_per_taak > 0 && beschikbaar >= max_per_taak && beschikbaar <= inbegrepen - gereserveerd;
  const op = !historisch && bedragen && (saldo.status === "tegoed_op" || (saldo.status === "beschikbaar" && beschikbaar === 0));
  let tekst = "Tegoed onbekend. Externe hulp blijft uit.";
  if (!oud && saldo.status === "uitgeschakeld") tekst = "AI staat uit.";
  else if (!oud && saldo.status === "d09_open") tekst = "Er is nog geen geteste keuze voor externe hulp.";
  else if (op) tekst = "Tegoed op. Externe hulp staat uit.";
  else if (actief) tekst = "Externe hulp kan het inbegrepen tegoed gebruiken.";

  return <div className="stack">
    <Melding soort={op ? "gate" : actief || (!oud && saldo.status === "uitgeschakeld") ? "info" : "onbekend"} titel={tekst}>
      <p>De vaste regels blijven werken.</p>
    </Melding>
    {bedragen && <dl className="kv">
      {maand && <><dt>Kredietmaand</dt><dd>{maand}</dd></>}
      <dt>Inbegrepen</dt><dd>{formatNumber(inbegrepen)} eenheden</dd>
      <dt>Gereserveerd</dt><dd>{formatNumber(gereserveerd)} eenheden</dd>
      <dt>{historisch ? "Laatst bekend saldo" : "Resterend saldo"}</dt><dd>{formatNumber(beschikbaar)} eenheden</dd>
      {eenheden(max_per_taak) && <><dt>Maximum per taak</dt><dd>{formatNumber(max_per_taak)} eenheden</dd></>}
    </dl>}
    {actief && <meter className="w-full max-w-md" aria-label="Beschikbaar inbegrepen tegoed" min={0} max={inbegrepen} value={beschikbaar} />}
    {(keuze(saldo.aanbieder) || keuze(saldo.modelkeuze)) && <dl className="kv">
      {keuze(saldo.aanbieder) && <><dt>Gekozen aanbieder</dt><dd className="break-words">{keuze(saldo.aanbieder)}</dd></>}
      {keuze(saldo.modelkeuze) && <><dt>Gekozen model</dt><dd className="break-words">{keuze(saldo.modelkeuze)}</dd></>}
    </dl>}
  </div>;
}

export function useTegoed() {
  return useBronlijst<{ tegoed: Saldo; bron: string }>("/api/v1/ai/providers");
}

export function Tegoed({ bron }: { bron: ReturnType<typeof useTegoed> }) {
  return <section className={bronKaart(bron.stale)} aria-labelledby="tegoed-titel">
    <h2 id="tegoed-titel">Inbegrepen tegoed</h2>
    <Leesstand naam="Tegoed" bron={bron} />
    {bron.data && (bron.data.bron === "D09" && bron.data.tegoed ? <>
      <Kredietstand saldo={bron.data.tegoed} oud={bron.stale} nu={new Date()} />
      <Freshness bron="Hub · kredietbewaking (D09)" observedAt={bron.bronTijd} verouderd={bron.stale} />
    </> : <p>Tegoed onbekend. De kredietbron ontbreekt.</p>)}
  </section>;
}
