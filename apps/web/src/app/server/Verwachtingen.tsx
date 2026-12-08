"use client";

import Link from "next/link";
import { useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { Button } from "@/components/ui/button";
import { apiRequest, HubApiError } from "@/lib/api";
import { formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { hasRole, useRole } from "@/lib/session";
import { useApi } from "@/lib/use-api";

/** Vorm van `GET /api/v1/monitoring/voorspellingen` (hub.monitoring.forecast, S-P5-50). */
export interface Verwachting {
  sleutel: string;
  soort: string;
  metriek: string;
  methode: string | null;
  periode: { van: string; tot: string } | null;
  aantal_meetpunten: number;
  zekerheid: "laag" | "middel" | "hoog";
  status: "geen_voorspelling" | "binnen_norm" | "let_op" | "verwacht";
  reden: string | null;
  verwachte_datum: string | null;
  verwachte_waarde: number | null;
  eenheid?: string | null;
  onderwerp_id?: string;
  verouderd: boolean;
  berekend_op?: string;
}
interface Lijst {
  items: Verwachting[];
  berekend_op: string | null;
}

const VERVERS_MS = 300_000; // vaste, lage frequentie: nooit eindeloos opnieuw ophalen (V-060)
const UUR_MS = 3_600_000;
const SOORT: Record<string, string> = {
  pool_vulling: "Pool raakt vol",
  opslaggroei: "Opslag groeit snel",
  foutengolf: "Golf van fouten",
  backup_verlopen: "Back-up wordt te oud",
  verbruik_afwijkend: "Afwijkend verbruik",
};
const METHODE: Record<string, string> = {
  alleen_huidige_waarde: "alleen de huidige waarde",
  grens_drempel: "een vaste drempel op de huidige waarde",
  lineaire_trend_naar_grens: "een rechte lijn door de meetpunten",
  backup_leeftijd_klok: "de klok (een back-up wordt elke dag een dag ouder)",
  groei_alleen_huidig: "alleen de huidige waarde",
  lineaire_groei_per_dag: "een rechte lijn door de groei per dag",
  afwijking_drempel: "een vaste drempel op de recente waarde",
  afwijking_van_weekbasislijn: "de afwijking van het gewone verloop van de afgelopen weken",
};
const STATUS: Record<string, string> = { verwacht: "Verwacht", let_op: "Let op", binnen_norm: "Binnen de norm" };
const ANKER: Record<string, string> = { "cpu.gebruik": "cpu-titel", "pool.gebruik": "opslag-titel", "dataset.gebruikt": "opslag-titel" };

/** Geen voorspelling mogelijk: de kaart toont dan nooit een getal of datum van een voorspelling. Let op en Binnen de norm blijven altijd zichtbaar. */
export const teWeinig = (v: Verwachting) => v.status === "geen_voorspelling";

function Uitleg({ v, berekend }: { v: Verwachting; berekend: string | null }) {
  if (v.reden === "bron_in_storing") return <p data-testid="te-weinig-gegevens">Er is nog geen voorspelling. De bron levert momenteel geen metingen.</p>;
  const nodig = v.reden === "te_weinig_gegevens_voor_trend" || v.methode === "groei_alleen_huidig" ? { uren: 168, tekst: "7 dagen" } : { uren: 24, tekst: "24 uur" };
  const moment = v.periode ? Date.parse(v.periode.van) + nodig.uren * UUR_MS : NaN;
  const ijkpunt = Date.parse(v.berekend_op ?? berekend ?? "");
  // een moment dat al voorbij is, tonen we nooit als toekomst
  const vroegst = moment > ijkpunt ? formatDateTime(new Date(moment).toISOString()) : null;
  return (
    <p data-testid="te-weinig-gegevens">
      Er is nog geen voorspelling: er zijn te weinig meetgegevens ({v.aantal_meetpunten} meetpunten). We hebben minstens {nodig.tekst} aan
      meetpunten nodig{vroegst ? `; als de metingen doorlopen kan dat vanaf ${vroegst}` : "; zodra de metingen binnenkomen start dat"}.
    </p>
  );
}

function Kaartje({ v, beheerder, berekend }: { v: Verwachting; beheerder: boolean; berekend: string | null }) {
  const [stand, setStand] = useState<{ ok?: string; fout?: unknown }>({});
  const [bezig, setBezig] = useState(false);
  const naam = SOORT[v.soort] ?? v.soort;
  const zwak = teWeinig(v);
  const onterecht = async () => {
    setBezig(true);
    try {
      await apiRequest("/api/v1/monitoring/voorspellingen/onterecht", { method: "POST", body: { sleutel: v.sleutel } });
      setStand({ ok: "Bedankt. Deze verwachting is als onterecht genoteerd; de drempel van deze reeks wordt iets ruimer." });
    } catch (e) {
      setStand({ fout: e instanceof HubApiError ? e : new HubApiError(0, "onbekend", String(e)) });
    } finally {
      setBezig(false);
    }
  };
  const anker = ANKER[v.metriek];
  return (
    <article className={v.verouderd ? "stack border-2 border-dashed border-stale rounded-lg p-4" : "stack border rounded-lg p-4"} aria-labelledby={`vw-${v.sleutel}`} data-testid="verwachting">
      <h3 id={`vw-${v.sleutel}`}>{naam}{v.onderwerp_id ? <span className="meta"> · {v.onderwerp_id}</span> : null}</h3>
      {zwak ? (
        <Uitleg v={v} berekend={berekend} />
      ) : (
        <>
          <p data-testid="uitkomst">
            <strong>{STATUS[v.status] ?? v.status}</strong>
            {v.verwachte_datum ? <> · rond {formatDate(v.verwachte_datum)}</> : null}
            {v.verwachte_waarde !== null ? <> · ongeveer {formatNumber(v.verwachte_waarde)}{v.eenheid ? ` ${v.eenheid}` : ""}</> : null}
          </p>
          <dl className="kv">
            <dt>Methode</dt>
            <dd>Een schatting op basis van {v.methode ? (METHODE[v.methode] ?? v.methode) : "onbekend"}; geen vaststaand feit.</dd>
            <dt>Zekerheid</dt>
            <dd>{v.zekerheid}</dd>
            <dt>Periode</dt>
            <dd>
              {v.periode ? `Meetpunten van ${formatDate(v.periode.van)} tot ${formatDate(v.periode.tot)} (${v.aantal_meetpunten})` : "onbekend"}
              {v.verwachte_datum ? "; kijkt maximaal 30 dagen vooruit" : ""}
            </dd>
          </dl>
          {v.reden === "te_weinig_gegevens_voor_trend" ? (
            <p className="meta" data-testid="te-weinig-trend">Er zijn nog te weinig uurpunten voor een trendvoorspelling; dit is de stand op dit moment.</p>
          ) : null}
        </>
      )}
      {v.verouderd ? <p className="meta">Verouderd: de bron meldt niets meer; dit is de laatst bewaarde verwachting.</p> : null}
      <Freshness observedAt={v.berekend_op ?? berekend} bron="Berekening van de Hub" verouderd={v.verouderd} label="Laatst bijgewerkt" extra={[["Meetkwaliteit", "geschat"]]} />
      <p>
        <Link href={`/server/metrieken${anker ? `#${anker}` : ""}`} className="losse-link">
          model en onderliggende meetwaarden<span className="sr-only"> van {naam}</span>
        </Link>
      </p>
      {beheerder && !zwak ? (
        <div className="stack" style={{ gap: 8 }}>
          <div className="row">
            <Button onClick={() => void onterecht()} bezig={bezig}>
              Dit klopt niet
            </Button>
          </div>
          <p role="status" aria-live="polite" className="meta">{stand.ok ?? ""}</p>
          {stand.fout ? <ErrorPanel error={stand.fout} alert={false} /> : null}
        </div>
      ) : null}
    </article>
  );
}

export function Verwachtingen() {
  const rol = useRole();
  const api = useApi<Lijst>("/api/v1/monitoring/voorspellingen", VERVERS_MS);
  const lijst = api.data;
  return (
    <section className="card stack" id="verwachtingen" aria-labelledby="verwachtingen-titel" data-testid="sectie-verwachtingen">
      <h2 id="verwachtingen-titel">Verwachtingen</h2>
      <p className="meta">Schattingen uit de meetreeksen, geen zekerheden. Zonder genoeg meetpunten doet de Hub geen voorspelling.</p>
      {api.error ? <ErrorPanel error={api.error} alert={false} onRetry={() => void api.reload()} title={lijst ? "Verwachtingen konden niet worden ververst" : undefined} /> : null}
      {!lijst && api.loading ? <Loading text="Verwachtingen laden…" /> : null}
      {lijst && api.stale ? <Melding soort="onbekend">Dit is de laatst bekende stand; de Hub gaf geen nieuw antwoord.</Melding> : null}
      {lijst && lijst.items.length === 0 ? <p>Er zijn nog geen verwachtingen: er zijn nog geen meetreeksen die de Hub kan beoordelen.</p> : null}
      {lijst?.items.map((v) => (
        <Kaartje key={v.sleutel} v={{ ...v, verouderd: v.verouderd || api.stale }} beheerder={hasRole(rol, "admin")} berekend={lijst.berekend_op} />
      ))}
    </section>
  );
}
