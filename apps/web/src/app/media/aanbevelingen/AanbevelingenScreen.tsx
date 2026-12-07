"use client";

import { Check, CircleHelp, ExternalLink, X } from "lucide-react";
import Link from "next/link";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness, useNow } from "@/components/Freshness";
import { LineChart, type Punt } from "@/components/LineChart";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { ResponsiveList } from "@/components/ResponsiveList";
import { StatusBadge, Validatielabel } from "@/components/StatusBadge";
import { buttonVariants } from "@/components/ui/button";
import { ADAPTERS, allePaginas, type Koppeling, type Pagina } from "@/app/instellingen/diensten/adapterweergave";
import type { HubApiError } from "@/lib/api";
import { formatBytes, formatNumber } from "@/lib/format";
import { hasRole, useRole } from "@/lib/session";
import { useApi } from "@/lib/use-api";
import { Onbeschikbaar } from "../Aanbevelingen";
import {
  aanbevelingWeergave, backupDekking, CLAIM_LABEL, EVAL_LABEL, evaluatieHistorie, REDEN_UITLEG, STAND_LABEL,
  type DekkingsWaarde, type Evaluatie,
} from "../aanbevelingweergave";
import { basis } from "../afspeelweergave";
import { jellyLink, type JellyItems } from "../jellyweergave";

const verbindingsuitval = (e: HubApiError) => e.status === 0 || e.status >= 500;
const leesPad = (k: Koppeling, type: string) => `${ADAPTERS}/${encodeURIComponent(k.id)}/jelly-leon/items?type=${type}&limit=200`;
const twee = new Intl.NumberFormat("nl-NL", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const gebruikers = (e: Evaluatie) => (e.gebruikers === "lt_3" ? "minder dan 3 gebruikers" : `${formatNumber(e.gebruikers)} gebruikers`);

function Historie({ runs, bijgewerkt }: { runs: Evaluatie[]; bijgewerkt: string | null }) {
  const punten: Punt[] = runs.map((e) => ({ t: Date.parse(e.klaar), ndcg: e.ndcg, stock: e.stock }));
  const tekst = (p: Punt) => {
    const e = runs.find((r) => Date.parse(r.klaar) === p.t);
    return e ? `NDCG@10 ${twee.format(e.ndcg)}, beste standaardmethode ${twee.format(e.stock)}, ${CLAIM_LABEL[e.claim]}, ${gebruikers(e)}` : "Geen meting";
  };
  return (
    <div className="flex flex-col gap-2">
      <LineChart
        titel="Offline-evaluatie NDCG@10 per run"
        reeksen={[{ key: "ndcg", label: "Jelly Leon", kleur: "var(--chart-1)" }, { key: "stock", label: "Beste standaardmethode", kleur: "var(--chart-2)" }]}
        punten={punten}
        eenheid="NDCG@10"
        domein={[0, 1]}
        bron="Jelly Leon-plugin (laatste 20 runs)"
        bijgewerkt={bijgewerkt}
        punttekst={tekst}
        testId="aa-grafiek"
      />
      <Validatielabel>{EVAL_LABEL}</Validatielabel>
    </div>
  );
}

const DEKKING: Record<DekkingsWaarde, { I: typeof Check; w: string }> = { ja: { I: Check, w: "Ja" }, nee: { I: X, w: "Nee" }, onbekend: { I: CircleHelp, w: "Onbekend" } };
/** Cel van de DekkingsMatrix (C-33): symbool + woord, geen kleurvlakken. */
function Cel({ v }: { v: DekkingsWaarde }) {
  const { I, w } = DEKKING[v];
  return <span className="flex items-center gap-1.5 font-semibold" data-dekking={v}><I aria-hidden="true" className="size-4" />{w}</span>;
}

function Installatie({ koppeling, admin, nu }: { koppeling: Koppeling; admin: boolean; nu: number }) {
  const st = useApi<JellyItems>(leesPad(koppeling, "recommender_status"), 60_000, verbindingsuitval);
  const ev = useApi<JellyItems>(leesPad(koppeling, "recommender_evaluation"), 60_000, verbindingsuitval);
  const bk = useApi<JellyItems>(leesPad(koppeling, "backups"), 60_000, verbindingsuitval);
  const stAntwoord = st.data && (!st.error || verbindingsuitval(st.error)) ? st.data : null;
  const evAntwoord = ev.data && (!ev.error || verbindingsuitval(ev.error)) ? ev.data : null;
  const bkAntwoord = bk.data && (!bk.error || verbindingsuitval(bk.error)) ? bk.data : null;
  const { aa, traceId, capability, leegTekst, ...w } = aanbevelingWeergave(stAntwoord, st.error, st.loading, nu, st.stale);
  const h = basis(1, evAntwoord, ev.error, ev.loading, nu, ev.stale);
  const toonbaar = h.w.staat === "gevuld" || h.w.staat === "verouderd";
  const runs = evAntwoord && toonbaar ? evaluatieHistorie(evAntwoord) : null;
  const dekking = backupDekking(bkAntwoord);
  const link = admin ? jellyLink(koppeling) : null;
  const verouderd = w.staat === "verouderd";
  return (
    <section className="flex min-w-0 flex-col gap-6" aria-label="Aanbevelingen van één installatie" data-testid="aanbevelingen-installatie" data-staat={w.staat}>
      <div className="flex flex-col gap-2" data-testid="aa-status">
        {w.staat === "laden" ? <Loading text="Aanbevelingen ophalen…" regels={2} /> : null}
        {w.staat === "niet_gekoppeld" ? <StatusBadge view={{ tone: "unlinked", label: "Niet gekoppeld" }} /> : null}
        {capability !== null ? <Onbeschikbaar reden={w.reden ?? ""} /> : null}
        {w.staat === "fout" ? <Melding soort="onbekend" titel="Onbekend: ophalen mislukt." data-testid="aa-fout">{st.error?.message}{traceId ? <> (trace_id: <code>{traceId}</code>)</> : null}</Melding> : null}
        {w.staat === "onbekend" ? <Melding soort="onbekend" titel="Onbekend" data-testid="aa-onbekend">{w.reden}</Melding> : null}
        {w.staat === "leeg" ? <p data-testid="aa-leeg">{leegTekst}</p> : null}
        {verouderd ? <p className="text-sm font-semibold text-stale-ink">Verouderd: laatst bekende gegevens</p> : null}
        {aa ? <p data-testid="aa-samenvatting">Model: {formatNumber(aa.items)} items · stand {STAND_LABEL[aa.stand]?.toLowerCase()} · {aa.zonderVolgorde} {aa.zonderVolgorde === 1 ? "bibliotheek" : "bibliotheken"} zonder volgorde</p> : null}
      </div>

      <section aria-labelledby="aa-historie-kop" className="flex flex-col gap-2" data-testid="aa-historie">
        <h2 id="aa-historie-kop" className="text-xl font-semibold">Evaluatiehistorie</h2>
        {h.w.staat === "laden" ? <Loading text="Evaluaties ophalen…" regels={2} /> : null}
        {h.w.staat === "fout" || h.w.staat === "niet_beschikbaar" || h.w.staat === "niet_gekoppeld" || h.w.staat === "onbekend" || (toonbaar && runs === null)
          ? <Melding soort="onbekend" titel="Onbekend: evaluatiehistorie niet beschikbaar." data-testid="aa-historie-onbekend">{h.w.reden ?? "Geen volledige lijst in het antwoord."}{ev.error?.traceId ? <> (trace_id: <code>{ev.error.traceId}</code>)</> : null}</Melding>
          : null}
        {runs !== null && runs.length === 0 ? <p data-testid="aa-historie-leeg">Nog geen evaluatie gedraaid: onbekend, geen waarde.</p> : null}
        {runs !== null && runs.length > 0 ? <Historie runs={runs} bijgewerkt={evAntwoord?.meting.observed_at ?? null} /> : null}
      </section>

      <section aria-labelledby="aa-redenen-kop" className="flex flex-col gap-2" data-testid="aa-redenen">
        <h2 id="aa-redenen-kop" className="text-xl font-semibold">Redencodes</h2>
        <p>{aa?.reden ? "Het model meldt nu een afwijking." : aa ? "Het model meldt nu geen afwijking." : "De stand van het model is onbekend."}</p>
        <dl className="flex flex-col gap-2">
          {Object.entries(REDEN_UITLEG).map(([code, uitleg]) => (
            <div key={code} data-testid={`aa-code-${code}`} data-actief={String(aa?.reden === code)}>
              <dt className="font-semibold"><code>{code}</code>{aa?.reden === code ? " · nu actief" : ""}</dt>
              <dd>{uitleg}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="aa-backup-kop" className="flex flex-col gap-2" data-testid="aa-backup">
        <h2 id="aa-backup-kop" className="text-xl font-semibold">Back-updekking</h2>
        <ResponsiveList<{ id: string; naam: string; waarde: DekkingsWaarde; detail: string }>
          items={[
            { id: "kopie", naam: "Migratiekopie van de aanbevelingsgegevens", waarde: dekking.migratiekopie, detail: dekking.migratiekopieen === null ? "niet gemeten" : `${formatNumber(dekking.migratiekopieen)} kopie(ën)${dekking.opslagBytes === null ? "" : ` · ${formatBytes(dekking.opslagBytes)}`}` },
            { id: "hub", naam: "Back-up via de Hub (B12)", waarde: dekking.hub, detail: "de Hub kent deze dekking nog niet" },
          ]}
          sleutel={(r) => r.id}
          label="Back-updekking van de aanbevelingsgegevens"
          testId="aa-dekkingsmatrix"
          rijTestId={(r) => `aa-dekking-${r.id}`}
          kolommen={[
            { kop: "Onderdeel", cel: (r) => r.naam },
            { kop: "Gedekt", cel: (r) => <Cel v={r.waarde} /> },
            { kop: "Toelichting", cel: (r) => r.detail },
          ]}
        />
      </section>

      <Freshness bron="Jelly Leon-plugin" label="Bijgewerkt" observedAt={stAntwoord?.meting.observed_at ?? null} verouderd={verouderd} />
      {link ? (
        <div>
          <a href={link} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="aa-deeplink">
            <ExternalLink aria-hidden="true" />Open in Jelly Leon<span className="sr-only"> (opent in een nieuw tabblad)</span>
          </a>
        </div>
      ) : null}
    </section>
  );
}

/** H-2: alleen lezen. Geen gebruikers, titels of bibliotheeknamen; geen enkele actie. Deeplink alleen voor beheerders. */
export function AanbevelingenScreen() {
  const { data, error, loading, reload } = useApi<Pagina<Koppeling>>(ADAPTERS + "?limit=200", 60_000, verbindingsuitval, allePaginas);
  const nu = useNow(1000).getTime();
  const admin = hasRole(useRole(), "admin");
  const jelly = (data?.items ?? []).filter((k) => k.app_id === "jelly-leon");
  return (
    <>
      <PageHeader title="Aanbevelingen (Jelly Leon)" intro="Evaluatiehistorie, redencodes en back-updekking van het aanbevelingsmodel. Alleen lezen; acties doe je in Jelly Leon zelf." />
      <p><Link href="/media" className={buttonVariants({ variant: "link" })} data-testid="aanbevelingen-terug">Terug naar Media</Link></p>
      {error ? <ErrorPanel error={error} title="Koppelingen ontbreken" onRetry={reload} /> : null}
      {loading && !data ? <Loading text="Koppelingen ophalen…" /> : null}
      {data && jelly.length === 0 ? <p data-testid="aanbevelingen-niet-gekoppeld">Jelly Leon nog niet gekoppeld</p> : null}
      {jelly.map((k) => <Installatie key={k.id} koppeling={k} admin={admin} nu={nu} />)}
    </>
  );
}
