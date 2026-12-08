"use client";

import { useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { RolMelding } from "@/components/RolMelding";
import { Button } from "@/components/ui/button";
import { HubApiError } from "@/lib/api";
import {
  SOORT_NAAM,
  beoordeelOpschoning,
  heeftToestemming,
  magHerindexeren,
  magSchrijven,
  redenTekst,
  tellerRegel,
  type Bron,
  type BronnenLijst,
  type Lezing,
  type Opschoning,
  type RunsLijst,
  type Toestemmingstekst,
  type Uitkomst,
} from "@/lib/bronnen";
import { formatDateTime } from "@/lib/format";
import { useRole } from "@/lib/session";
import type { Role } from "@/lib/types";
import { useAction } from "@/lib/use-action";
import { useApi } from "@/lib/use-api";

const BASIS = "/api/v1/zoeken";
const STATUS: Record<Bron["status"], string> = { concept: "Uit (nog geen toestemming)", active: "Aan", paused: "Gepauzeerd", revoked: "Ingetrokken" };
const RUN_STATUS: Record<string, string> = { running: "Bezig met indexeren", succeeded: "Laatste run voltooid", failed: "Laatste run mislukt" };

export type Paneel = "geen" | "toestemming" | "intrekken";

function Onbekend({ reden, titel = "Onbekend" }: { reden: string; titel?: string }) {
  return (
    <Melding soort="onbekend" titel={titel} data-testid="onbekend">
      <p>{redenTekst(reden)}</p>
    </Melding>
  );
}

export function Wie({ bron }: { bron: Bron }) {
  if (!bron.access) return <>Alleen de eigenaar en beheerders zien wie hier mag zoeken.</>;
  if (bron.access.length === 0) return <>Alleen de eigenaar en beheerders.</>;
  return <>{bron.access.map((a) => `${a.principal_type === "role" ? "rol" : "gebruiker"} ${a.principal_id}`).join(", ")}</>;
}

export function Wat({ bron, titels }: { bron: Bron; titels: Record<string, string> }) {
  const scopes = bron.scopes ?? [];
  return (
    <>
      {scopes.length ? scopes.map((s) => titels[s] ?? s).join("; ") : "Niets: zonder toestemming wordt er niets gelezen."}
      {bron.allowed_paths?.length ? <span className="block text-sm">Alleen deze mappen: {bron.allowed_paths.join(", ")}</span> : null}
    </>
  );
}

export function Indexstatus({ runs }: { runs: Lezing<RunsLijst> | undefined }) {
  if (!runs) return <Loading text="Indexstatus laden…" regels={1} />;
  if (runs.status === "onbekend") return <Onbekend reden={runs.reden} />;
  const run = runs.resultaat.laatste_indexrun;
  if (!run) return <p data-testid="geen-run">Er is nog niet geïndexeerd.</p>;
  const tellers = Object.entries(run.counts ?? {}).filter((e): e is [string, number] => typeof e[1] === "number");
  return (
    <div data-testid="indexstatus" className="flex flex-col gap-1">
      <p className="font-semibold" data-testid="run-status">{RUN_STATUS[run.status] ?? run.status}</p>
      {tellers.length ? (
        <p data-testid="run-aantallen">{tellers.map(([k, v]) => `${v} ${k.replaceAll("_", " ")}`).join(", ")}</p>
      ) : null}
      {run.error_code || run.melding_nl ? (
        <p data-testid="run-fout">Fout: {run.melding_nl ?? run.error_code}</p>
      ) : null}
      <Freshness observedAt={run.finished_at ?? run.started_at} bron="Zoekdienst" label="Laatste run" onbekendeTijd="Nog niet afgerond" />
    </div>
  );
}

export function Opschoonuitkomst({ uitkomst }: { uitkomst: Uitkomst }) {
  if (uitkomst.soort === "verwijderd")
    return (
      <Melding soort="info" titel="Verwijderd" data-testid="opschoning-verwijderd" role="status">
        <p>De zoekdienst las na het verwijderen 0 resterende documenten terug. Verwijderd: {tellerRegel(uitkomst.verwijderd)}.</p>
      </Melding>
    );
  if (uitkomst.soort === "niet_gelukt")
    return (
      <Melding soort="fout" titel="Niet gelukt" data-testid="opschoning-niet-gelukt" role="alert">
        <p>{uitkomst.reden}</p>
      </Melding>
    );
  return <Onbekend reden={uitkomst.reden} />;
}

export function ToestemmingPaneel({
  bron, tekst, titels, bezig, onBevestig, onAnnuleer,
}: { bron: Bron; tekst: Lezing<Toestemmingstekst> | undefined; titels: Record<string, string>; bezig: boolean; onBevestig: (scopes: string[], versie: string) => void; onAnnuleer: () => void }) {
  const [gekozen, setGekozen] = useState<string[]>([]);
  const [gelezen, setGelezen] = useState(false);
  const id = `toestemming-${bron.id}`;
  if (!tekst) return <Loading text="Toestemmingstekst laden…" regels={1} />;
  if (tekst.status === "onbekend") return <Onbekend reden={tekst.reden} />;
  const opties = bron.available_scopes ?? tekst.resultaat.scopes_per_kind[bron.kind] ?? [];
  const klaar = gekozen.length > 0 && gelezen;
  return (
    <section aria-labelledby={`${id}-kop`} className="rounded-lg border-2 border-border-strong p-4" data-testid="toestemming-paneel">
      <h4 id={`${id}-kop`} className="font-bold">Toestemming geven voor {bron.name}</h4>
      <p className="mt-1 whitespace-pre-line">{tekst.resultaat.text_nl}</p>
      <fieldset className="mt-3">
        <legend className="font-semibold">Wat mag er gelezen worden?</legend>
        {opties.map((s) => (
          <label key={s} className="flex min-h-touch items-center gap-2">
            <input type="checkbox" checked={gekozen.includes(s)} onChange={(e) => setGekozen(e.target.checked ? [...gekozen, s] : gekozen.filter((x) => x !== s))} />
            {titels[s] ?? s}
          </label>
        ))}
      </fieldset>
      <label className="mt-2 flex min-h-touch items-center gap-2">
        <input type="checkbox" checked={gelezen} onChange={(e) => setGelezen(e.target.checked)} />
        Ik heb de tekst gelezen en geef toestemming.
      </label>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="primair" uit={!klaar} bezig={bezig} aria-describedby={`${id}-reden`} onClick={() => onBevestig(gekozen, tekst.resultaat.version)}>
          Toestemming geven
        </Button>
        <Button variant="secundair" onClick={onAnnuleer}>Annuleren</Button>
      </div>
      {!klaar ? <p id={`${id}-reden`} className="mt-1 text-sm">Kies minstens één onderdeel en bevestig dat je de tekst gelezen hebt.</p> : null}
    </section>
  );
}

export function IntrekPaneel({ bron, bezig, onBevestig, onAnnuleer }: { bron: Bron; bezig: boolean; onBevestig: () => void; onAnnuleer: () => void }) {
  return (
    <section aria-labelledby={`intrekken-${bron.id}-kop`} className="rounded-lg border-2 border-down p-4" data-testid="intrek-paneel">
      <h4 id={`intrekken-${bron.id}-kop`} className="font-bold">Toestemming intrekken voor {bron.name}?</h4>
      <p className="mt-1" data-testid="wordt-verwijderd">
        Dit verwijdert de index van deze bron: {tellerRegel(bron.derived)}. Je eigen bestanden en de bron zelf blijven ongemoeid.
        Daarna controleert de dienst zelf hoeveel er nog over is; pas als dat 0 is, staat er «Verwijderd».
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="gevaar" bezig={bezig} onClick={onBevestig}>Toestemming intrekken en index verwijderen</Button>
        <Button variant="secundair" onClick={onAnnuleer}>Annuleren</Button>
      </div>
    </section>
  );
}

export interface KaartProps {
  bron: Bron;
  rol: Role | undefined;
  titels: Record<string, string>;
  tekst?: Lezing<Toestemmingstekst>;
  runs?: Lezing<RunsLijst>;
  uitkomst?: Uitkomst;
  paneel: Paneel;
  bezig: boolean;
  fout?: string;
  onPaneel: (p: Paneel) => void;
  onToestemming: (scopes: string[], versie: string) => void;
  onIntrekken: () => void;
  onHerindexeren: () => void;
}

export function BronKaart(p: KaartProps) {
  const { bron, rol } = p;
  const schrijven = magSchrijven(rol);
  const aan = heeftToestemming(bron);
  const loopt = p.runs?.status === "ok" && p.runs.resultaat.laatste_indexrun?.status === "running";
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-border p-4" data-testid={`bron-${bron.id}`} data-status={bron.status} aria-labelledby={`h-${bron.id}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={`h-${bron.id}`} className="text-lg font-semibold">{bron.name}</h2>
        <span className="font-semibold" data-testid="bronstatus">{STATUS[bron.status]}</span>
      </div>
      <dl className="grid gap-1 sm:grid-cols-[12rem_1fr]">
        <dt>Soort</dt>
        <dd>{SOORT_NAAM[bron.kind]}</dd>
        <dt>Wie mag doorzoeken</dt>
        <dd data-testid="wie"><Wie bron={bron} /></dd>
        <dt>Wat wordt gelezen</dt>
        <dd data-testid="wat"><Wat bron={bron} titels={p.titels} /></dd>
        {aan && bron.consent ? (
          <>
            <dt>Toestemming</dt>
            <dd data-testid="toestemming">Gegeven op {formatDateTime(bron.consent.granted_at)}{bron.consent.expires_at ? `, geldig tot ${formatDateTime(bron.consent.expires_at)}` : ""}</dd>
          </>
        ) : null}
      </dl>
      {aan ? (
        <div>
          <h3 className="font-semibold">Indexstatus</h3>
          <Indexstatus runs={p.runs} />
        </div>
      ) : null}
      {p.uitkomst ? <Opschoonuitkomst uitkomst={p.uitkomst} /> : null}
      {p.fout ? (
        <Melding soort="fout" titel="Niet gelukt" data-testid="actiefout" role="alert"><p>{p.fout}</p></Melding>
      ) : null}
      {p.paneel === "toestemming" ? (
        <ToestemmingPaneel bron={bron} tekst={p.tekst} titels={p.titels} bezig={p.bezig} onBevestig={p.onToestemming} onAnnuleer={() => p.onPaneel("geen")} />
      ) : null}
      {p.paneel === "intrekken" ? <IntrekPaneel bron={bron} bezig={p.bezig} onBevestig={p.onIntrekken} onAnnuleer={() => p.onPaneel("geen")} /> : null}
      {schrijven && p.paneel === "geen" ? (
        <div className="flex flex-wrap gap-2" data-testid="acties">
          {bron.status === "concept" ? <Button variant="primair" onClick={() => p.onPaneel("toestemming")}>Toestemming geven</Button> : null}
          {magHerindexeren(bron, rol) ? (
            <Button variant="secundair" bezig={p.bezig || loopt} onClick={p.onHerindexeren}>{loopt ? "Indexeren loopt…" : "Opnieuw indexeren"}</Button>
          ) : null}
          {aan ? <Button variant="gevaar" onClick={() => p.onPaneel("intrekken")}>Toestemming intrekken</Button> : null}
          {bron.status === "revoked" ? <p className="text-sm">Ingetrokken bronnen lezen niets meer. Een nieuwe bron vraagt een beheerder aan te maken.</p> : null}
        </div>
      ) : null}
    </section>
  );
}

function fout(e: HubApiError | null): string | undefined {
  return e ? e.message : undefined;
}

function BronMetActies({ bron, rol, titels, tekst, herlaad }: { bron: Bron; rol: Role | undefined; titels: Record<string, string>; tekst?: Lezing<Toestemmingstekst>; herlaad: () => void }) {
  const [paneel, setPaneel] = useState<Paneel>("geen");
  const [uitkomst, setUitkomst] = useState<Uitkomst | undefined>();
  const actie = useAction<{ status: string; reden?: string; opschoning?: Opschoning }>();
  const aan = heeftToestemming(bron);
  const runs = useApi<Lezing<RunsLijst>>(aan ? `${BASIS}/bronnen/${bron.id}/runs` : null, 10_000);
  const klaar = (r: { status: string; reden?: string } | null, bij: () => void) => {
    if (!r) return;
    if (r.status !== "ok") setUitkomst({ soort: "onbekend", reden: r.reden ?? "" });
    else bij();
  };
  return (
    <BronKaart
      bron={bron} rol={rol} titels={titels} tekst={tekst} runs={runs.data} uitkomst={uitkomst} paneel={paneel} bezig={actie.busy} fout={fout(actie.error)}
      onPaneel={(p) => { setPaneel(p); setUitkomst(undefined); actie.reset(); }}
      onToestemming={async (scopes, versie) => {
        const r = await actie.run(`${BASIS}/bronnen/${bron.id}/toestemming`, { body: { scopes, consent_text_version: versie, bevestiging: true }, variant: `t-${scopes.join()}` });
        klaar(r, () => { setPaneel("geen"); herlaad(); });
      }}
      onIntrekken={async () => {
        const r = await actie.run(`${BASIS}/bronnen/${bron.id}/intrekken`, { body: {}, variant: "intrekken" });
        klaar(r, () => { setPaneel("geen"); setUitkomst(beoordeelOpschoning(r?.opschoning)); herlaad(); });
      }}
      onHerindexeren={async () => {
        const r = await actie.run(`${BASIS}/bronnen/${bron.id}/herindexeren`, { variant: "herindexeren" });
        klaar(r, () => void runs.reload());
      }}
    />
  );
}

export function BronnenScreen() {
  const rol = useRole();
  const lijst = useApi<Lezing<BronnenLijst>>(`${BASIS}/bronnen`, 60_000);
  const tekst = useApi<Lezing<Toestemmingstekst>>(`${BASIS}/bronnen/toestemmingstekst`, 300_000);
  const err = lijst.error instanceof HubApiError ? lijst.error : null;
  const titels = tekst.data?.status === "ok" ? tekst.data.resultaat.scopes : {};
  const data = lijst.data;
  return (
    <>
      <PageHeader
        title="Zoekbronnen en privacy"
        kruimel={[{ label: "Instellingen", href: "/instellingen" }, { label: "Zoekbronnen" }]}
        intro="Elke bron staat standaard uit. Pas na jouw toestemming leest de zoekdienst de gekozen onderdelen. Intrekken verwijdert de index van die bron; het scherm bevestigt dat pas als de dienst zelf nul resterende documenten meldt."
        meta={data?.status === "ok" && data.resultaat.observed_at ? `Bijgewerkt ${formatDateTime(data.resultaat.observed_at)}` : undefined}
      />
      <div className="flex flex-col gap-4" data-testid="bronnen">
        {!magSchrijven(rol) ? <RolMelding>Je kunt bronnen en hun status bekijken. Toestemming geven, intrekken en opnieuw indexeren is voor operators en beheerders.</RolMelding> : null}
        {err && !data ? (
          <ErrorPanel error={err} title="Bronnen ophalen mislukt" onRetry={() => void lijst.reload()} />
        ) : !data ? (
          <Loading text="Bronnen laden…" />
        ) : data.status === "onbekend" ? (
          <Onbekend reden={data.reden} />
        ) : data.resultaat.items.length === 0 ? (
          <Melding soort="info" titel="Nog geen bronnen" data-testid="geen-bronnen"><p>Er is geen bron geselecteerd. Er wordt niets gelezen.</p></Melding>
        ) : (
          data.resultaat.items.map((b) => <BronMetActies key={b.id} bron={b} rol={rol} titels={titels} tekst={tekst.data} herlaad={() => void lijst.reload()} />)
        )}
      </div>
    </>
  );
}
