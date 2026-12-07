"use client";

import { JellyKaart } from "@/components/JellyKaart";
import { ADAPTERS, type Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import type { HubApiError } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { afspelenWeergave, gpuWeergave, NIET_AANGELEVERD, TOPOLOGIE_LABEL, type AfspeelWaarden, type GpuWaarden } from "./afspeelweergave";
import { JELLY_KAARTEN, type JellyItems } from "./jellyweergave";

const verbindingsuitval = (e: HubApiError) => e.status === 0 || e.status >= 500;
// Nooit `group_by`: de plugin verbiedt een uitsplitsing per apparaat (403); items zijn al per klasse en rol.
const leesPad = (k: Koppeling, type: string) => `${ADAPTERS}/${encodeURIComponent(k.id)}/jelly-leon/items?type=${type}&limit=200`;

function Aantal({ term, testid, children }: { term: string; testid: string; children: React.ReactNode }) {
  return <div className="flex flex-wrap justify-between gap-x-3" data-testid={testid}><dt className="text-muted-foreground">{term}</dt><dd className="font-semibold">{children}</dd></div>;
}

const pct = (v: number | null, leeg: string) => (v === null ? leeg : `${formatNumber(v)} %`);

function AfspeelAantallen({ w, verouderd }: { w: AfspeelWaarden; verouderd: boolean }) {
  return (
    <dl className={verouderd ? "arcering flex flex-col gap-1 rounded-md border-2 border-dashed border-stale px-3 py-2 text-sm" : "flex flex-col gap-1 text-sm"} data-testid="afspelen-aantallen">
      <Aantal term="Direct Play (24 uur)" testid="af-dp">{pct(w.directPlayPct, "onbekend")}</Aantal>
      <Aantal term="Sessies (24 uur)" testid="af-sessies">{formatNumber(w.sessies)}, waarvan {formatNumber(w.actief)} actief</Aantal>
      <Aantal term="Transcodes (24 uur)" testid="af-transcodes">{formatNumber(w.transcodes)}</Aantal>
      <Aantal term="Aandeel hardware" testid="af-hardware">{pct(w.hardwarePct, "geen transcodes")}</Aantal>
      <Aantal term="Mislukte starts (7 dagen)" testid="af-mislukt">{NIET_AANGELEVERD}</Aantal>
      <Aantal term={"Momenten \"GPU's vol\" (7 dagen)"} testid="af-vol">{NIET_AANGELEVERD}</Aantal>
    </dl>
  );
}

/** Kaart "Jelly Leon · Afspelen" (H1): alleen aantallen over 24 uur; wat de plugin niet levert is "niet aangeleverd". */
export function AfspelenBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const kaart = JELLY_KAARTEN[3];
  const { data, error, loading, stale } = useApi<JellyItems>(leesPad(koppeling, kaart.type), 60_000, verbindingsuitval);
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { af, leegTekst, traceId, ...w } = afspelenWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const reden = w.staat === "fout" && traceId ? <>{w.reden} (trace_id: <code>{traceId}</code>)</> : w.reden;
  return (
    <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst={leegTekst} {...w} reden={reden}>
      {af ? <AfspeelAantallen w={af} verouderd={w.staat === "verouderd"} /> : null}
    </JellyKaart>
  );
}

function GpuLijst({ gpu, verouderd }: { gpu: GpuWaarden; verouderd: boolean }) {
  return (
    <div className={verouderd ? "arcering rounded-md border-2 border-dashed border-stale px-3 py-2" : undefined} data-testid="gpu-banen">
      <p className="text-sm text-muted-foreground">Indeling: {TOPOLOGIE_LABEL[gpu.topologie] ?? "onbekend"}</p>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {gpu.banen.map((b) => (
          <li key={b.id} className="flex flex-col gap-1 text-sm" data-testid={`gpu-baan-${b.id}`} data-gemeten={b.gemeten ? "ja" : "nee"}>
            <span className="font-semibold">{b.naam} · {b.gemeten ? "gemeten" : "ongemeten"}</span>
            {b.gemeten ? (
              <span data-testid={`gpu-bezetting-${b.id}`}>
                Bezet {formatNumber((b.live ?? 0) + (b.mediaguard ?? 0))} van {formatNumber(b.capaciteit ?? 0)}{b.stand === "full" ? " · vol" : ""}
              </span>
            ) : <span data-testid={`gpu-bezetting-${b.id}`}>Bezetting onbekend</span>}
            <span data-testid={`gpu-mg-${b.id}`}>{b.mediaguard === null ? "MediaGuard: onbekend" : `MediaGuard: ${formatNumber(b.mediaguard)}`}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Kaart "GPU-banen (Jelly Leon)" (H2): per nodeklasse gemeten of ongemeten; MediaGuard als gelezen waarde of onbekend. */
export function GpuBanenBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const kaart = JELLY_KAARTEN[5];
  const { data, error, loading, stale } = useApi<JellyItems>(leesPad(koppeling, kaart.type), 60_000, verbindingsuitval);
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { gpu, leegTekst, traceId, ...w } = gpuWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const reden = w.staat === "fout" && traceId ? <>{w.reden} (trace_id: <code>{traceId}</code>)</> : w.reden;
  return (
    <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst={leegTekst} {...w} reden={reden}>
      {gpu ? <GpuLijst gpu={gpu} verouderd={w.staat === "verouderd"} /> : null}
      <p className="text-sm text-muted-foreground">GPU-waarden met echte hardware: NIET GEVALIDEERD (hardware)</p>
    </JellyKaart>
  );
}
