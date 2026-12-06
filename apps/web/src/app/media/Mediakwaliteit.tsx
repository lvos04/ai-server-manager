"use client";

import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { JellyKaart } from "@/components/JellyKaart";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { ErnstLabel, Validatielabel, ZekerheidLabel } from "@/components/StatusBadge";
import { buttonVariants } from "@/components/ui/button";
import { ADAPTERS, type Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import { IncidentRij } from "@/app/problemen/ProblemenScreen";
import type { HubApiError } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import type { Incident, IncidentList } from "@/lib/incidents";
import { useApi } from "@/lib/use-api";
import {
  HERSTEL_TEKST, JELLY_KAARTEN, KWALITEIT_BRON, jellyLink, kwaliteitWeergave,
  type JellyItems, type KwaliteitWaarden,
} from "./jellyweergave";

const verbindingsuitval = (e: HubApiError) => e.status === 0 || e.status >= 500;
const pad = (k: Koppeling, rest: string) => `${ADAPTERS}/${encodeURIComponent(k.id)}/jelly-leon/${rest}`;

/** Echte bevindingstypen van de plugin (Detectie.cs, Detectie.Niveau3.cs); al het andere toont "Bevinding", nooit ruwe servertekst. */
const TYPE_LABEL: Record<string, string> = {
  storage_read_error: "Opslag niet leesbaar", container_error: "Containerfout", truncated: "Bestand afgekapt",
  decode_error: "Decoderen mislukt", timestamp_irregular: "Onregelmatige tijdstempels", silent_track: "Stil geluidsspoor",
  channel_silent: "Stil kanaal", audio_shorter_than_video: "Geluid korter dan beeld", audio_dropout: "Audio-uitval",
  audio_clipping: "Audio-clipping", black_segment: "Zwart beeld", frozen_segment: "Bevroren beeld",
  not_checkable: "Niet te controleren", subtitle_language_unknown: "Ondertiteltaal onbekend",
  subtitle_language_mismatch: "Ondertiteltaal klopt niet", subtitle_wrong_version: "Ondertitel andere versie",
  subtitle_framerate_drift: "Ondertitel loopt uit de maat", subtitle_offset: "Ondertitel verschoven",
};
const CATEGORIE = new Set(["video", "audio", "opslag", "ondertitel", "taal"]);
const NIVEAU_LABEL: Record<string, string> = { "0": "inventaris", "1": "structuur", "1.5": "steekproef", "2": "volledig", "3": "sporen" };
const OPEN = ["open", "geverifieerd", "heropend", "herstel_aangevraagd"];
/** De Hub laat deze velden nooit door; de weergave weigert ze ook als ze toch in een antwoord staan. */
const PRIVACY = /^(title|titel|name|naam|path|pad|file|filename|filepath|bestandsnaam|image|beeld|thumbnails?|logs?|logexcerpt|line|url|uri|ip|address|adres)$/;

/** `true` als ergens in het antwoord een sleutel staat die een titel, bestandsnaam, pad, beeld of logfragment draagt. */
export function bevatPrivacyveld(waarde: unknown, diepte = 0): boolean {
  if (diepte > 8 || waarde === null || typeof waarde !== "object") return false;
  if (Array.isArray(waarde)) return waarde.some((w) => bevatPrivacyveld(w, diepte + 1));
  return Object.entries(waarde).some(([k, v]) => PRIVACY.test(k.toLowerCase().replace(/[_-]/g, "")) || bevatPrivacyveld(v, diepte + 1));
}

interface Bewijs {
  windows: { start_s?: number; end_s?: number }[];
  measurements: Record<string, unknown>;
  detector: { name?: string | null; version?: string | null; thresholds?: Record<string, unknown> };
  verification?: { reproduced: boolean; runs: number };
}
const num = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const detectorNaam = (v: unknown): v is string => typeof v === "string" && /^quality\.(?:0|1|1\.5|2|3|inventory|structure|full|subtitles|sample)$/.test(v);
const detectorVersie = (v: unknown): v is string => typeof v === "string" && /^[0-9]{1,4}$/.test(v);
const meet = (o: Record<string, unknown> | undefined) => Object.entries(o ?? {}).filter(([k, v]) => /^[a-z][a-z0-9_]{0,39}$/.test(k) && (num(v) || typeof v === "boolean"));

/** BewijsPaneel (C-28): alleen meetwaarden, tijdvensters en detector; nooit een titel, bestandsnaam, pad, beeld of logfragment. */
export function BewijsPaneel({ koppeling, bewijsId }: { koppeling: Koppeling; bewijsId: string }) {
  const { data, error, loading } = useApi<Bewijs>(pad(koppeling, `evidence/${encodeURIComponent(bewijsId)}`));
  if (loading && !data) return <Loading text="Bewijs ophalen…" regels={2} />;
  if (error || !data) return <Melding soort="onbekend" titel="Onbekend: bewijs ophalen mislukt.">{error?.message}{error?.traceId ? ` (trace_id: ${error.traceId})` : ""}</Melding>;
  // `detector.name` is een detectorcode (zoals in de Hub), geen naam van een bestand of persoon.
  if (bevatPrivacyveld({ ...data, detector: { version: data.detector?.version, thresholds: data.detector?.thresholds } })) return <Melding soort="fout" titel="Bewijs geweigerd.">Het antwoord bevat een veld dat de Hub niet toont (titel, bestandsnaam, pad, beeld of logfragment).</Melding>;
  const vensters = (data.windows ?? []).filter((v) => num(v.start_s) && num(v.end_s));
  const d = data.detector ?? {};
  return (
    <div className="flex flex-col gap-2 text-sm" data-testid="bewijs-paneel">
      <dl className="flex flex-col gap-1">
        <div><dt className="inline text-muted-foreground">Detector </dt><dd className="inline font-semibold">{detectorNaam(d.name) ? d.name : "onbekend"}{detectorVersie(d.version) ? ` ${d.version}` : ""}</dd></div>
        {data.verification ? <div><dt className="inline text-muted-foreground">Verificatie </dt><dd className="inline font-semibold">{data.verification.reproduced ? "gereproduceerd" : "niet gereproduceerd"} ({formatNumber(data.verification.runs)} {data.verification.runs === 1 ? "run" : "runs"})</dd></div> : null}
      </dl>
      <p className="font-semibold">Tijdvensters</p>
      {vensters.length ? <ul className="list-disc pl-5">{vensters.map((v, i) => <li key={i}>{formatNumber(v.start_s!)} s – {formatNumber(v.end_s!)} s</li>)}</ul> : <p>Geen vensters.</p>}
      <p className="font-semibold">Meetwaarden</p>
      {meet(data.measurements).length ? <ul className="list-disc pl-5" data-testid="bewijs-metingen">{meet(data.measurements).map(([k, v]) => <li key={k}><code>{k}</code>: {typeof v === "boolean" ? (v ? "ja" : "nee") : formatNumber(v as number)}</li>)}</ul> : <p>Geen meetwaarden.</p>}
      {meet(d.thresholds).length ? <p>Drempels: {meet(d.thresholds).map(([k, v]) => `${k} ${String(v)}`).join(" · ")}</p> : null}
    </div>
  );
}

interface Bevinding {
  id: string; type?: string | null; category?: string | null; severity?: string; status?: string | null; coverage_level?: string | null;
  verification?: { reproduced: boolean; runs: number }; has_evidence?: boolean; last_seen_at?: string | null;
}

function zekerheid(b: Bevinding) {
  const v = b.verification;
  return !v ? "weet_niet" : v.reproduced ? (v.runs >= 2 ? "zeker" : "waarschijnlijk") : "onzeker";
}

/** Rij van een bevinding in de stijl van IncidentRij (C-25), zonder link: ernst, type, zekerheid, validatie, bewijs. */
function BevindingRij({ b, koppeling, link }: { b: Bevinding; koppeling: Koppeling; link: string | null }) {
  const [bewijs, zetBewijs] = useState(false);
  const titel = (b.type && Object.hasOwn(TYPE_LABEL, b.type) ? TYPE_LABEL[b.type] : null) ?? "Bevinding";
  return (
    <li className="flex min-w-0 flex-col gap-2 rounded-lg border border-border bg-card p-3" data-testid="bevinding-rij">
      <span className="flex flex-wrap items-center gap-2">
        <ErnstLabel ernst="hoog" />
        <ZekerheidLabel zekerheid={zekerheid(b)} />
        <Validatielabel>NIET GEVALIDEERD (echte NAS)</Validatielabel>
      </span>
      <strong className="[overflow-wrap:anywhere]">{titel}</strong>
      <span className="text-sm text-muted-foreground">
        {b.category && CATEGORIE.has(b.category) ? b.category : "onbekend"} · dekking {b.coverage_level ? NIVEAU_LABEL[b.coverage_level] ?? b.coverage_level : "onbekend"}
      </span>
      <div className="flex flex-wrap items-center gap-2">
        {b.has_evidence ? (
          <button type="button" className={buttonVariants({ variant: "secundair", size: "klein" })} aria-expanded={bewijs} onClick={() => zetBewijs(!bewijs)} data-testid="bewijs-toon">
            {bewijs ? "Verberg bewijs" : "Toon bewijs"}
          </button>
        ) : <span className="text-sm">Geen bewijs beschikbaar.</span>}
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="mk-open-jelly">
            <ExternalLink aria-hidden="true" />Open in Jelly Leon<span className="sr-only"> (opent in een nieuw tabblad)</span>
          </a>
        ) : null}
      </div>
      {bewijs && b.has_evidence ? <BewijsPaneel koppeling={koppeling} bewijsId={b.id} /> : null}
    </li>
  );
}

/** H3: herstel is geblokkeerd door het platformcontract (CapabilityUnavailable C-12, inline). Alleen tekst en een link. */
export function HerstelGeblokkeerd({ mediaguardLink }: { mediaguardLink: string | null }) {
  return (
    <Melding soort="onbekend" titel="Herstel niet beschikbaar" data-testid="mk-herstel">
      <p data-testid="mk-herstel-tekst">{HERSTEL_TEKST}</p>
      <p className="text-sm">Code: capability_unavailable</p>
      {mediaguardLink ? (
        <a href={mediaguardLink} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="mk-herstel-link">
          <ExternalLink aria-hidden="true" />Open MediaGuard<span className="sr-only"> (opent in een nieuw tabblad)</span>
        </a>
      ) : <p className="text-sm" data-testid="mk-herstel-geen">MediaGuard is niet gekoppeld of heeft geen veilig adres.</p>}
    </Melding>
  );
}

/** H2: problemen-inbox met bevindingen met ernst hoog en de Hub-incidenten media.storage.read_failed. Alleen lezen. */
export function ProblemenInbox({ koppeling, mediaguardLink }: { koppeling: Koppeling; mediaguardLink: string | null }) {
  const bev = useApi<JellyItems>(pad(koppeling, "items?type=quality_finding&limit=200"), 60_000, verbindingsuitval);
  const inc = useApi<IncidentList>(`/api/v1/incidents?status=actief&app=jelly-leon&soort=media.storage&limit=20`, 60_000, verbindingsuitval);
  const link = jellyLink(koppeling);
  const rijen = ((bev.data && (!bev.error || verbindingsuitval(bev.error)) ? bev.data.items : []) as unknown as Bevinding[])
    .filter((b) => b.severity === "hoog" && (!b.status || OPEN.includes(b.status)));
  const incidenten: Incident[] = inc.data?.items ?? [];
  return (
    <section id="mk-inbox" aria-labelledby="mk-inbox-titel" className="flex min-w-0 flex-col gap-3 rounded-lg border border-border bg-card p-4 sm:col-span-2 xl:col-span-3" data-testid="mk-inbox">
      <h3 id="mk-inbox-titel" className="text-lg leading-7 font-semibold">Problemen met mediakwaliteit</h3>
      {bev.loading && !bev.data ? <Loading text="Problemen ophalen…" regels={2} /> : null}
      {bev.error && !bev.data ? <Melding soort="onbekend" titel="Onbekend: problemen ophalen mislukt." data-testid="mk-inbox-fout">{bev.error.status === 409 ? "Hub-toegang tot Jelly Leon nog niet ingesteld (pin ontbreekt)" : bev.error.message}{bev.error.traceId ? ` (trace_id: ${bev.error.traceId})` : ""}</Melding> : null}
      {bev.data && rijen.length === 0 && incidenten.length === 0 ? <p data-testid="mk-inbox-leeg">Geen open problemen met ernst hoog.</p> : null}
      {bev.data?.next_cursor ? <p className="text-sm">De lijst is afgekapt; open Jelly Leon voor de rest.</p> : null}
      <ul className="flex flex-col gap-2">
        {incidenten.map((i) => <li key={i.id}><IncidentRij inc={i} actief={false} /></li>)}
        {rijen.map((b) => <BevindingRij key={b.id} b={b} koppeling={koppeling} link={link} />)}
      </ul>
      <HerstelGeblokkeerd mediaguardLink={mediaguardLink} />
    </section>
  );
}

function Aantal({ term, testid, children }: { term: string; testid: string; children: React.ReactNode }) {
  return <div className="flex flex-wrap justify-between gap-x-3" data-testid={testid}><dt className="text-muted-foreground">{term}</dt><dd className="font-semibold">{children}</dd></div>;
}

function Aantallen({ w, verouderd }: { w: KwaliteitWaarden; verouderd: boolean }) {
  return (
    <dl className={verouderd ? "arcering flex flex-col gap-1 rounded-md border-2 border-dashed border-stale px-3 py-2 text-sm" : "flex flex-col gap-1 text-sm"} data-testid="jelly-mediakwaliteit-aantallen">
      <Aantal term="Open problemen" testid="mk-open">{formatNumber(w.open)}, waarvan {formatNumber(w.hoog)} hoog</Aantal>
      <Aantal term="Bekende bestanden" testid="mk-bestanden">{formatNumber(w.bestanden)}</Aantal>
      <Aantal term="Dekking" testid="mk-dekking">
        {w.dekking ? `structuur ${formatNumber(w.dekking.structuur)} % · steekproef ${formatNumber(w.dekking.steekproef)} % · volledig ${formatNumber(w.dekking.volledig)} %` : "onbekend"}
      </Aantal>
      <Aantal term="Validatie" testid="mk-validatie">niet gevalideerd (echte NAS)</Aantal>
    </dl>
  );
}

/** Kaart Mediakwaliteit (S-G4-36): open problemen met het aantal hoog, dekking en validatie; "Bekijk problemen" opent de inbox. */
export function MediakwaliteitBron({ koppeling, oudeLijst, nu, mediaguardLink }: { koppeling: Koppeling; oudeLijst: boolean; nu: number; mediaguardLink: string | null }) {
  const kaart = JELLY_KAARTEN[2];
  const [open, zetOpen] = useState(false);
  const { data, error, loading, stale } = useApi<JellyItems>(pad(koppeling, `items?type=${kaart.type}&limit=200`), 60_000, verbindingsuitval);
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { mk, leegTekst, traceId, ...w } = kwaliteitWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const reden = w.staat === "fout" && traceId ? <>{w.reden} (trace_id: <code>{traceId}</code>)</> : w.reden;
  const kijk = w.staat === "gevuld" || w.staat === "verouderd" || w.staat === "leeg";
  return (
    <>
      <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst={leegTekst} bron={KWALITEIT_BRON} {...w} reden={reden}>
        {mk ? <Aantallen w={mk} verouderd={w.staat === "verouderd"} /> : null}
        {kijk && mk ? (
          <div>
            <button type="button" className={buttonVariants({ variant: "secundair", size: "klein" })} aria-expanded={open} aria-controls={open ? "mk-inbox" : undefined} onClick={() => zetOpen(!open)} data-testid="mk-bekijk">
              Bekijk problemen
            </button>
          </div>
        ) : null}
      </JellyKaart>
      {open && kijk ? <ProblemenInbox koppeling={koppeling} mediaguardLink={mediaguardLink} /> : null}
    </>
  );
}
