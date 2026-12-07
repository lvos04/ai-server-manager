"use client";

import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness, useNow } from "@/components/Freshness";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { ResponsiveList } from "@/components/ResponsiveList";
import { buttonVariants } from "@/components/ui/button";
import { ADAPTERS, allePaginas, type Koppeling, type Pagina } from "@/app/instellingen/diensten/adapterweergave";
import type { HubApiError } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { hasRole, useRole } from "@/lib/session";
import { useApi } from "@/lib/use-api";
import { apparaatRijen, AFSPELEN_PIN_TEKST, klasseLabel, rolLabel, type ApparaatRij } from "../afspeelweergave";
import { JELLY_MAX_AGE_MS, jellyLink, type JellyItems } from "../jellyweergave";

const verbindingsuitval = (e: HubApiError) => e.status === 0 || e.status >= 500;

function Installatie({ koppeling, admin, nu }: { koppeling: Koppeling; admin: boolean; nu: number }) {
  // Nooit `group_by`: een uitsplitsing per apparaat bestaat niet; de plugin levert alleen klasse × rol.
  const { data, error, loading, stale } = useApi<JellyItems>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/jelly-leon/items?type=device&limit=200`, 60_000, verbindingsuitval,
  );
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const rijen = antwoord ? apparaatRijen(antwoord) : null;
  const t = antwoord?.meting.observed_at ? Date.parse(antwoord.meting.observed_at) : NaN;
  const geldigeTijd = Number.isFinite(t) && t <= nu;
  const verouderd = stale || (geldigeTijd && nu - t > JELLY_MAX_AGE_MS) || antwoord?.meting.reason_code === "meting_verouderd";
  const link = admin ? jellyLink(koppeling) : null;
  let staat: "laden" | "fout" | "niet_beschikbaar" | "onbekend" | "verouderd" | "leeg" | "gevuld";
  let reden: string | null = null;
  if (!antwoord) {
    staat = loading && !error ? "laden" : error?.status === 501 ? "niet_beschikbaar" : error?.status === 409 ? "onbekend" : "fout";
    if (error?.status === 409) reden = AFSPELEN_PIN_TEKST;
    else if (error?.status === 501) reden = "De plugin biedt de apparatenmodule niet aan.";
  } else if (!geldigeTijd || rijen === null || antwoord.meting.status !== "healthy") {
    staat = "onbekend"; reden = "Geen volledige telling in het antwoord.";
  } else staat = verouderd ? "verouderd" : rijen.length === 0 ? "leeg" : "gevuld";
  return (
    <section className="flex min-w-0 flex-col gap-3" aria-label="Apparaten van één installatie" data-testid="apparaten-installatie" data-staat={staat}>
      {staat === "laden" ? <Loading text="Apparaten ophalen…" regels={2} /> : null}
      {staat === "fout" ? (
        <Melding soort="onbekend" titel="Onbekend: ophalen mislukt." data-testid="apparaten-fout">
          {error?.message}{error?.traceId ? <> (trace_id: <code>{error.traceId}</code>)</> : null}
        </Melding>
      ) : null}
      {staat === "niet_beschikbaar" || staat === "onbekend" ? (
        <Melding soort="onbekend" titel={staat === "onbekend" ? "Onbekend" : "Niet beschikbaar"} data-testid="apparaten-onbekend">{reden}</Melding>
      ) : null}
      {staat === "leeg" ? <p data-testid="apparaten-leeg">Nog geen apparaten gemeld</p> : null}
      {staat === "verouderd" ? <p className="text-sm font-semibold text-stale-ink">Verouderd: laatst bekende aantallen</p> : null}
      {rijen && rijen.length > 0 && (staat === "gevuld" || staat === "verouderd") ? (
        <ResponsiveList<ApparaatRij>
          items={rijen}
          sleutel={(r) => r.id}
          label="Apparaten per klasse en rol"
          testId="apparaten-lijst"
          rijTestId={(r) => `apparaat-${r.id}`}
          kolommen={[
            { kop: "Apparaatklasse", cel: (r) => klasseLabel(r.klasse) },
            { kop: "Rol", cel: (r) => rolLabel(r.rol) },
            { kop: "Apparaten", cel: (r) => formatNumber(r.devices) },
            { kop: "Inactief", cel: (r) => formatNumber(r.inactive) },
            { kop: "Id", cel: (r) => <code>{r.id}</code> },
          ]}
        />
      ) : null}
      <Freshness bron="Jelly Leon-plugin" label="Bijgewerkt" observedAt={antwoord?.meting.observed_at ?? null} verouderd={staat === "verouderd"} />
      {link ? (
        <div>
          <a href={link} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="apparaten-deeplink">
            <ExternalLink aria-hidden="true" />Open in Jelly Leon<span className="sr-only"> (opent in een nieuw tabblad)</span>
          </a>
        </div>
      ) : null}
    </section>
  );
}

/** H3: alleen lezen, per apparaatklasse en rol; nooit een apparaatnaam, gebruikersnaam of titel. Deeplink alleen voor beheerders. */
export function ApparatenScreen() {
  const { data, error, loading, reload } = useApi<Pagina<Koppeling>>(ADAPTERS + "?limit=200", 60_000, verbindingsuitval, allePaginas);
  const nu = useNow(1000).getTime();
  const admin = hasRole(useRole(), "admin");
  const jelly = (data?.items ?? []).filter((k) => k.app_id === "jelly-leon");
  return (
    <>
      <PageHeader title="Apparaten (Jelly Leon)" intro="Aantallen per apparaatklasse en rol. Alleen lezen; een lijst per apparaat bestaat hier niet." />
      <p><Link href="/media" className={buttonVariants({ variant: "link" })} data-testid="apparaten-terug">Terug naar Media</Link></p>
      {error ? <ErrorPanel error={error} title="Koppelingen ontbreken" onRetry={reload} /> : null}
      {loading && !data ? <Loading text="Koppelingen ophalen…" /> : null}
      {data && jelly.length === 0 ? <p data-testid="apparaten-niet-gekoppeld">Jelly Leon nog niet gekoppeld</p> : null}
      {jelly.map((k) => <Installatie key={k.id} koppeling={k} admin={admin} nu={nu} />)}
    </>
  );
}
