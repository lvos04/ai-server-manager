"use client";

import { useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { KopieerVeld } from "@/components/KopieerVeld";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { RolMelding } from "@/components/RolMelding";
import { SERVER_SUBNAV, Subnav } from "@/components/Subnav";
import { Button } from "@/components/ui/button";
import { aantal } from "@/lib/format";
import { controle, leeftijd, samenvoegRedenen, SIGNAAL, upstreamStand, type Fork, type Lezing, type Voorstel } from "@/lib/forks";
import { hasRole, ROLE_LABEL, useRole } from "@/lib/session";
import { useApi } from "@/lib/use-api";

const ONBEKEND_REDEN: Record<string, string> = {
  bron_niet_gekoppeld: "appstore-en-fork is niet gekoppeld aan de Hub.",
  bron_niet_bereikbaar: "appstore-en-fork is nu niet bereikbaar.",
  bron_niet_beschikbaar: "appstore-en-fork geeft nu geen bruikbaar antwoord.",
  leesrecht_geweigerd: "appstore-en-fork weigert het lezen voor jouw rol.",
  nog_niet_gemeten: "Deze fork is nog niet gemeten; er is nog geen voorstel.",
};
const CONTROLE_TEKST = { groen: "Controles groen", rood: "Controles rood", onbekend: "Controles onbekend" } as const;
const RISICO = { laag: "Laag risico", middel: "Middel risico", hoog: "Hoog risico" } as const;

function Onbekend({ titel, reden, detail }: { titel: string; reden: string; detail?: string }) {
  return (
    <Melding soort="onbekend" titel={titel} data-testid="forks-onbekend">
      <p>{ONBEKEND_REDEN[reden] ?? "De gegevens zijn nu niet te lezen."} Dit is geen &quot;bij&quot;: de stand is onbekend.</p>
      <p className="text-sm">Code <code>{reden}</code>{detail ? <> · <code>{detail}</code></> : null}</p>
    </Melding>
  );
}

/** Controle-status in woorden; bij rood of onbekend altijd "niet naar productie" (EX48). */
export function Poortstatus({ f }: { f: Fork }) {
  const c = controle(f.poort);
  return (
    <div data-testid="poortstatus" data-controle={c}>
      <p className="font-semibold">{CONTROLE_TEKST[c]}</p>
      {f.poort.aanbiedbaar ? <p>Aan te bieden voor productie.</p>
        : <p className="font-semibold" data-testid="niet-naar-productie">niet naar productie</p>}
    </div>
  );
}

export function ForkKaart({ f, gekozen, onKies }: { f: Fork; gekozen: boolean; onKies: () => void }) {
  const stand = upstreamStand(f);
  const m = f.laatste_bekende_stand;
  const sig = f.licentie.signalen;
  return (
    <div className="card stack" data-fork={f.key} data-testid="fork-kaart">
      <h2 className="text-lg font-bold">{f.naam}</h2>
      <p data-testid="upstreamstand" data-stand={stand} className="font-semibold">
        {stand === "bij" ? "Bij met upstream"
          : stand === "achter" ? `Achter op upstream: ${m?.commits_achter != null ? `${aantal(m.commits_achter, "commit", "commits")} achter` : "aantal onbekend"}`
            : stand === "herschreven" ? f.status_nl
              : `Upstream onbekend: laatste meting ${leeftijd(f.leeftijd_gelukte_meting_s)}`}
      </p>
      <dl className="meta">
        <div><dt>Commits voor</dt><dd data-testid="commits-voor">{m?.commits_voor ?? "onbekend"}</dd></div>
        <div><dt>Commits achter</dt><dd data-testid="commits-achter">{m?.commits_achter ?? "onbekend"}</dd></div>
        <div><dt>Licentiepunten</dt><dd data-testid="licentiepunten">{sig.length ? aantal(sig.length, "punt", "punten") : "geen"}</dd></div>
      </dl>
      {f.eigen_commit ? <KopieerVeld label="Eigen commit" waarde={f.eigen_commit} testId="eigen-sha" /> : <p>Eigen commit: onbekend</p>}
      {m?.upstream_commit ? <KopieerVeld label="Upstream-commit" waarde={m.upstream_commit} testId="upstream-sha" /> : <p>Upstream-commit: onbekend</p>}
      <Poortstatus f={f} />
      <Freshness bron="appstore-en-fork" observedAt={f.laatste_gelukte_meting} label="Laatste meting" onbekendeTijd="Nog nooit gemeten" />
      <Button className="self-start" aria-pressed={gekozen} onClick={onKies}>{gekozen ? "Details verbergen" : "Details en voorstel"}<span className="sr-only">: {f.naam}</span></Button>
    </div>
  );
}

export function Samenvoegen({ f, v, rol }: { f: Fork; v: Voorstel | null; rol: ReturnType<typeof useRole> }) {
  const [gedaan, zetGedaan] = useState(false);
  if (!hasRole(rol, "operator")) return null; // viewer en kind: geen actieknop
  const redenen = samenvoegRedenen(f, v);
  const uit = redenen.length > 0;
  return (
    <div className="stack" data-testid="samenvoegen">
      {uit && <p className="font-semibold" data-testid="niet-naar-productie-detail">niet naar productie</p>}
      <Button
        className="self-start"
        uit={uit}
        aria-describedby={uit ? `samenvoegen-reden-${f.key}` : `samenvoegen-uitleg-${f.key}`}
        onClick={() => zetGedaan(true)}
      >Samenvoegen</Button>
      {uit
        ? <ul id={`samenvoegen-reden-${f.key}`} className="list-disc pl-6" data-testid="samenvoegen-reden">{redenen.map((r) => <li key={r}>{r}</li>)}</ul>
        : <p id={`samenvoegen-uitleg-${f.key}`}>Dit is een voorstel dat goedgekeurd moet worden. Dit scherm schrijft nooit rechtstreeks naar een repository.</p>}
      {gedaan && <Melding soort="info" data-testid="samenvoegen-voorstel">Het voorstel moet eerst worden goedgekeurd. Er is niets samengevoegd of gewijzigd.</Melding>}
    </div>
  );
}

export function ForkDetail({ f, rol }: { f: Fork; rol: ReturnType<typeof useRole> }) {
  const p = useApi<Lezing<Voorstel>>(`/api/v1/forks/${encodeURIComponent(f.key)}/voorstel`);
  const v = p.data?.status === "ok" ? p.data.resultaat : null;
  return (
    <section className="card stack" aria-labelledby={`detail-${f.key}`} data-testid="fork-detail">
      <h2 id={`detail-${f.key}`}>Samenvoegvoorstel: {f.naam}</h2>
      {p.error ? <ErrorPanel title="Voorstel ophalen mislukt" error={p.error} onRetry={p.reload} />
        : !p.data ? <Loading text="Voorstel laden…" regels={2} />
          : p.data.status === "onbekend" ? <Onbekend titel="Voorstel onbekend" reden={p.data.reden} detail={p.data.detail} />
            : <>
              <p data-testid="risico" className="font-semibold">{RISICO[p.data.resultaat.risico]}: {p.data.resultaat.risico_reden}</p>
              <p>Van <code>{p.data.resultaat.van_upstream_commit.slice(0, 12)}</code> naar <code>{p.data.resultaat.naar_upstream_commit.slice(0, 12)}</code>
                {p.data.resultaat.aantal_commits != null ? ` (${aantal(p.data.resultaat.aantal_commits, "commit", "commits")})` : ""}.</p>
              <h3>Wijzigingen bij upstream</h3>
              {p.data.resultaat.samenvatting.length
                ? <ul className="list-disc pl-6" data-testid="samenvatting">{p.data.resultaat.samenvatting.map((s, i) => <li key={i} className="[overflow-wrap:anywhere]">{s}</li>)}
                  {p.data.resultaat.samenvatting_ingekort && <li>… en meer</li>}</ul>
                : <p>Geen nieuwe upstream-wijzigingen.</p>}
              <h3>Afwijkingen van de fork (PATCHES.md)</h3>
              {p.data.resultaat.verwachte_conflicten === null ? <p>Conflicten zijn onbekend: het patchregister is niet te lezen.</p>
                : p.data.resultaat.verwachte_conflicten.length
                  ? <ul className="list-disc pl-6" data-testid="conflicten">{p.data.resultaat.verwachte_conflicten.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
                  : <p>Geen overlap met eigen patches.</p>}
            </>}
      {f.licentie.signalen.length > 0 && <ul className="list-disc pl-6" data-testid="licentie-signalen">{f.licentie.signalen.map((s) => <li key={s}>{SIGNAAL[s] ?? s}</li>)}</ul>}
      <Poortstatus f={f} />
      {!f.poort.aanbiedbaar && f.poort.reden_nl && <p>{f.poort.reden_nl}</p>}
      <Samenvoegen f={f} v={v} rol={rol} />
    </section>
  );
}

export function ForksScreen() {
  const rol = useRole();
  const lijst = useApi<Lezing<{ items: Fork[] }>>("/api/v1/forks", 300_000);
  const [open, zetOpen] = useState<string | null>(null);
  return (
    <>
      <PageHeader title="Forks" intro="Onze forks ten opzichte van hun upstream. Alleen lezen; samenvoegen is altijd een voorstel met goedkeuring." />
      <Subnav items={SERVER_SUBNAV} label="Server" />
      {rol && !hasRole(rol, "operator") && <RolMelding>Je kijkt als {ROLE_LABEL[rol]}: samenvoegen kan pas vanaf de rol operator.</RolMelding>}
      {lijst.error ? <ErrorPanel title="Forks laden mislukt" error={lijst.error} onRetry={lijst.reload} />
        : !lijst.data ? <Loading text="Forks laden…" />
          : lijst.data.status === "onbekend" ? <Onbekend titel="Forks onbekend" reden={lijst.data.reden} detail={lijst.data.detail} />
            : !lijst.data.resultaat.items.length ? <p data-testid="forks-leeg">Er staan nog geen forks in het register.</p>
              : <ul className="plain-list stack" aria-label="Forks">
                {lijst.data.resultaat.items.map((f) => <li key={f.key} className="stack">
                  <ForkKaart f={f} gekozen={open === f.key} onKies={() => zetOpen(open === f.key ? null : f.key)} />
                  {open === f.key && <ForkDetail f={f} rol={rol} />}
                </li>)}
              </ul>}
    </>
  );
}
