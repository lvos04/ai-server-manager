import type { HubApiError } from "@/lib/api";
import { veiligAdres, type Koppeling } from "@/app/instellingen/diensten/adapterweergave";

/** De kaartplaatsen van Jelly Leon op het scherm Media, in de volgorde van het ontwerp. */
export const JELLY_KAARTEN = [
  { id: "watch-together", titel: "Watch Together", type: "watch_together_stats", veld: "active_groups", eenheid: "actieve groepen" },
  { id: "aanbevelingen", titel: "Aanbevelingen · Jelly Leon", type: "recommender_status", veld: "items", eenheid: "items in het model" },
  { id: "mediakwaliteit", titel: "Mediakwaliteit", type: "quality_summary", veld: "files_known", eenheid: "open problemen" },
  { id: "afspelen", titel: "Jelly Leon · Afspelen", type: "playback_stats", veld: "sessies", eenheid: "% Direct Play (24 uur)" },
  { id: "intro-aftiteling", titel: "Intro en aftiteling (Jelly Leon)", type: "segment_coverage", veld: "episodes", eenheid: "% dekking intro" },
  { id: "gpu-banen", titel: "GPU-banen (Jelly Leon)", type: "gpu_lane", veld: "id", eenheid: "banen" },
  { id: "ondertitels", titel: "Nederlandse ondertitels", type: "subtitle_coverage", veld: "with_nl", eenheid: "% met Nederlandse ondertitels" },
] as const;
export type JellyKaartDef = (typeof JELLY_KAARTEN)[number];

/** Antwoord van `GET /api/v1/adapterkoppelingen/{id}/jelly-leon/items` (hub/adapters/jelly_leon.py). */
export interface JellyItems {
  type: string;
  items: Record<string, unknown>[];
  next_cursor: string | null;
  meting: { status: "healthy" | "unknown" | "degraded" | "down"; observed_at: string | null; reason_code: string | null };
}

export type JellyStaat = "niet_gekoppeld" | "laden" | "fout" | "niet_beschikbaar" | "onbekend" | "verouderd" | "gevuld" | "leeg";
export interface JellyWeergave {
  staat: JellyStaat;
  waarde: number | null;
  observedAt: string | null;
  reden: string | null;
}

/** Grens van de Hub (basis.MAX_AGE_S): ook tussen twee peilingen wordt een oudere meting verouderd. */
export const JELLY_MAX_AGE_MS = 900_000;

function tijd(t: string | null, nu: number): number | null {
  const ms = t === null ? NaN : Date.parse(t);
  return Number.isFinite(ms) && ms <= nu ? ms : null;
}

/** Som van één telling over de rijen; een niet-numerieke of ontbrekende waarde of een onvolledige lezing is geen getal. */
function som(a: JellyItems, veld: string): number | null {
  if (a.next_cursor !== null || a.items.length === 0) return null;
  let totaal = 0;
  for (const rij of a.items) {
    const v = rij[veld];
    if (typeof v !== "number" || !Number.isFinite(v) || v < 0) return null;
    totaal += v;
  }
  return totaal;
}

/**
 * Onbekend is nooit een getal en nooit groen. Een meting ouder dan de grens, of een lijst die niet meer ververst
 * (`oud`), blijft als verouderd staan met de laatst bekende waarde. Zonder antwoord telt de fout.
 */
export function jellyWeergave(
  kaart: JellyKaartDef,
  antwoord: JellyItems | null,
  fout: HubApiError | undefined,
  laden: boolean,
  nu: number,
  oud: boolean,
): JellyWeergave {
  if (!antwoord) {
    if (laden && !fout) return { staat: "laden", waarde: null, observedAt: null, reden: null };
    if (fout?.status === 501) return { staat: "niet_beschikbaar", waarde: null, observedAt: null, reden: "De plugin biedt deze gegevens niet aan." };
    if (fout?.status === 409) return { staat: "onbekend", waarde: null, observedAt: null, reden: "De plugin kent de Hub nog niet: de sleutelset is niet geplakt." };
    return { staat: "fout", waarde: null, observedAt: null, reden: fout?.message ?? "Geen bevestigde meting." };
  }
  const t = tijd(antwoord.meting.observed_at, nu);
  const waarde = som(antwoord, kaart.veld);
  if (t === null) return { staat: "onbekend", waarde: null, observedAt: null, reden: antwoord.meting.reason_code ?? "meettijd_onbekend" };
  const verouderd = oud || antwoord.meting.reason_code === "meting_verouderd" || nu - t > JELLY_MAX_AGE_MS;
  if (waarde === null) return { staat: "onbekend", waarde: null, observedAt: antwoord.meting.observed_at, reden: "Geen volledige telling in het antwoord." };
  if (verouderd) return { staat: "verouderd", waarde, observedAt: antwoord.meting.observed_at, reden: "De Hub kon Jelly Leon niet opnieuw lezen." };
  if (antwoord.meting.status !== "healthy") return { staat: "onbekend", waarde: null, observedAt: antwoord.meting.observed_at, reden: antwoord.meting.reason_code ?? "Onbekend" };
  return { staat: "gevuld", waarde, observedAt: antwoord.meting.observed_at, reden: null };
}

/** Tellingen van het item `watch_together_stats` (BOUWPLAN F1.6.3); alleen aantallen, nooit een naam of adres. */
export interface WatchTogetherWaarden {
  groepen: number;
  deelnemers: number;
  volgers: number;
  vpn: number;
  buiten: number;
  transcoderend: number;
  /** Synchronisatie p95 over 24 uur in ms; `null` als er geen meting is. */
  p95Ms: number | null;
}

const WT_TELLINGEN = {
  groepen: "active_groups", deelnemers: "participants", volgers: "followers",
  vpn: "vpn_participants", buiten: "external_participants", transcoderend: "transcoding_participants",
} as const;

const telling = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;

/**
 * Precies één item met alle tellingen als geheel getal. Zonder actieve decorator in de plugin zijn de aantallen
 * niet te bepalen (de plugin meldt dan nul): dat is onbekend, nooit "geen groepen".
 */
function wtWaarden(a: JellyItems): WatchTogetherWaarden | "decorator" | null {
  const rij = a.items.length === 1 && a.next_cursor === null ? a.items[0]! : null;
  if (!rij) return null;
  const w: Partial<Record<keyof typeof WT_TELLINGEN, number>> = {};
  for (const [naam, veld] of Object.entries(WT_TELLINGEN) as [keyof typeof WT_TELLINGEN, string][]) {
    const v = rij[veld];
    if (!telling(v)) return null;
    w[naam] = v;
  }
  const p95 = rij.p95_drift_ms_24h;
  if (p95 !== null && !telling(p95)) return null;
  if (rij.decorator_active !== true || (rij.decorator_status !== undefined && rij.decorator_status !== "healthy")) return "decorator";
  return { ...(w as Omit<WatchTogetherWaarden, "p95Ms">), p95Ms: p95 };
}

/**
 * Weergave van de kaart Watch Together: de gedeelde toestanden van `jellyWeergave`, met de aantallen erbij. Een
 * onvolledig of tegenstrijdig antwoord (bijvoorbeeld groepen nul met deelnemers) is onbekend; nul groepen in een
 * verse meting is `leeg`.
 */
export function watchTogetherWeergave(
  antwoord: JellyItems | null,
  fout: HubApiError | undefined,
  laden: boolean,
  nu: number,
  oud: boolean,
): JellyWeergave & { wt: WatchTogetherWaarden | null } {
  const w = jellyWeergave(JELLY_KAARTEN[0], antwoord, fout, laden, nu, oud);
  if (!antwoord || (w.staat !== "gevuld" && w.staat !== "verouderd")) return { ...w, wt: null };
  const wt = wtWaarden(antwoord);
  const onbekend = (reden: string) => ({ staat: "onbekend" as const, waarde: null, observedAt: w.observedAt, reden, wt: null });
  if (wt === "decorator") return onbekend("Jelly Leon kan de groepen nu niet bepalen.");
  if (wt === null || (wt.groepen === 0 && (wt.deelnemers > 0 || wt.volgers > 0))) return onbekend("Geen volledige telling in het antwoord.");
  return { ...w, staat: w.staat === "gevuld" && wt.groepen === 0 ? "leeg" : w.staat, wt };
}

/** Bron van de kaart Intro en aftiteling; de plugin levert de cijfers via de connector. */
export const INTRO_BRON = "Jelly Leon connector";

/** Aantallen van `segment_coverage`, samengeteld over de bibliotheken; alleen aantallen, nooit een titel of aflevering. */
export interface IntroWaarden {
  /** Afgeronde procenten (naar beneden: nooit meer dekking tonen dan er is). */
  dekkingIntro: number;
  dekkingAftiteling: number;
  reviewOpen: number;
  /** `null` als een bibliotheek geen achterstand kent: onbekend, geen nul. */
  achterstand: number | null;
  /** Schatting in dagen; `null` zolang de plugin er geen levert (dan blijft het veld weg). Nooit gemeten. */
  schattingDagen: number | null;
  laatsteAnalyse: string | null;
}

const heel = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const procent = (deel: number, totaal: number) => Math.floor((deel * 100) / totaal);

/**
 * Elke rij is één bibliotheek met alle tellingen als geheel getal; een deel groter dan het geheel, een onbekend
 * schattingssoort of een ongeldige tijd maakt het antwoord onvolledig (`null`). Nul afleveringen heeft geen dekking.
 */
function introWaarden(a: JellyItems, nu: number): IntroWaarden | null {
  if (a.next_cursor !== null || a.items.length === 0) return null;
  let afl = 0, intro = 0, outro = 0, review = 0, achterstand: number | null = 0, dagen: number | null = 0, laatste: number | null = null;
  for (const r of a.items) {
    const { episodes: e, with_intro: i, with_outro: o, review_open: ro, backlog: b, backlog_estimate_days: d } = r;
    if (!heel(e) || !heel(i) || !heel(o) || !heel(ro) || i > e || o > e) return null;
    if (b !== null && !heel(b)) return null;
    if (d !== null && d !== undefined && (typeof d !== "number" || !Number.isFinite(d) || d < 0)) return null;
    if (r.backlog_estimate_kind !== undefined && r.backlog_estimate_kind !== "schatting") return null;
    const t = r.last_run_utc === null || r.last_run_utc === undefined ? null : tijd(r.last_run_utc as string, nu);
    if (t === null && r.last_run_utc !== null && r.last_run_utc !== undefined) return null;
    afl += e; intro += i; outro += o; review += ro;
    achterstand = achterstand === null || b === null ? null : achterstand + b;
    // Een bibliotheek zonder achterstand heeft geen schatting nodig; met achterstand maar zonder schatting vervalt het totaal.
    dagen = dagen === null || (b !== 0 && (d === null || d === undefined)) ? null : dagen + (d ?? 0);
    if (t !== null && (laatste === null || t > laatste)) laatste = t;
  }
  if (afl === 0) return null;
  return {
    dekkingIntro: procent(intro, afl), dekkingAftiteling: procent(outro, afl), reviewOpen: review, achterstand,
    schattingDagen: achterstand === null || achterstand === 0 ? null : dagen === null ? null : Math.round(dagen * 10) / 10,
    laatsteAnalyse: laatste === null ? null : new Date(laatste).toISOString(),
  };
}

/**
 * Weergave van de kaart Intro en aftiteling (S-G4-38): de gedeelde toestanden van `jellyWeergave`. Een verse, lege lijst
 * betekent dat de module in geen enkele bibliotheek aan staat: `leeg`, nooit "0 % dekking". Een tegenstrijdig of
 * onvolledig antwoord is onbekend. De schatting van de achterstand blijft een schatting en komt nooit als meting door.
 */
export function introAftitelingWeergave(
  antwoord: JellyItems | null,
  fout: HubApiError | undefined,
  laden: boolean,
  nu: number,
  oud: boolean,
): JellyWeergave & { ia: IntroWaarden | null } {
  const leegLijst = antwoord !== null && antwoord.next_cursor === null && antwoord.items.length === 0;
  const w = jellyWeergave(JELLY_KAARTEN[4], leegLijst ? { ...antwoord, items: [{ episodes: 0 }] } : antwoord, fout, laden, nu, oud);
  if (!antwoord || (w.staat !== "gevuld" && w.staat !== "verouderd")) return { ...w, ia: null };
  if (leegLijst) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, ia: null };
  const ia = introWaarden(antwoord, nu);
  if (ia === null) return { staat: "onbekend", waarde: null, observedAt: w.observedAt, reden: "Geen volledige telling in het antwoord.", ia: null };
  return { ...w, waarde: ia.dekkingIntro, ia };
}

/** Bron van de kaart Mediakwaliteit (S-G4-36). */
export const KWALITEIT_BRON = "Jelly Leon · kwaliteitscontrole";
export const KWALITEIT_PIN_TEKST = "Hub-toegang tot Jelly Leon nog niet ingesteld (pin ontbreekt)";
export const HERSTEL_TEKST = "Herstel via de Hub is nog niet toegestaan door het platformcontract. Doe het in MediaGuard.";

/** `quality_summary` van de plugin: alleen aantallen en vaste woorden. `open` is per ernst, `dekking` per controleniveau. */
export interface KwaliteitWaarden {
  hoog: number;
  open: number;
  bestanden: number;
  /** Procenten van de bestanden per niveau; `null` als het antwoord ze niet geeft. */
  dekking: { structuur: number; steekproef: number; volledig: number } | null;
}

const ERNSTEN = ["hoog", "middel", "aanwijzing", "onbekend"] as const;
const pct = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 100;

/** Precies één item `totaal`; elke ernsttelling en `files_known` een geheel getal, anders is het antwoord onvolledig. */
function kwaliteitWaarden(a: JellyItems): KwaliteitWaarden | null {
  const rij = a.items.length === 1 && a.next_cursor === null ? a.items[0]! : null;
  const open = rij?.open as Record<string, unknown> | undefined;
  if (!rij || !open || typeof open !== "object" || !telling(rij.files_known)) return null;
  let totaal = 0;
  for (const e of ERNSTEN) {
    if (!telling(open[e])) return null;
    totaal += open[e] as number;
  }
  const d = rij.coverage as Record<string, unknown> | undefined;
  const dekking = d && pct(d.level1_pct) && pct(d.level1_5_pct) && pct(d.level2_pct)
    ? { structuur: d.level1_pct, steekproef: d.level1_5_pct, volledig: d.level2_pct } : null;
  return { hoog: open.hoog as number, open: totaal, bestanden: rij.files_known, dekking };
}

/**
 * Weergave van de kaart Mediakwaliteit (S-G4-36): de gedeelde toestanden van `jellyWeergave`, met eigen redenen.
 * Zonder pin (409) is het "Onbekend" met de pintekst, nooit groen en nooit "0 problemen". 501 (module uit) is
 * `niet_beschikbaar`; een verse lijst zonder item is `leeg`; nul open problemen in een verse meting is `leeg`.
 */
export function kwaliteitWeergave(
  antwoord: JellyItems | null,
  fout: HubApiError | undefined,
  laden: boolean,
  nu: number,
  oud: boolean,
): JellyWeergave & { mk: KwaliteitWaarden | null; leegTekst: string; traceId?: string } {
  const leegLijst = antwoord !== null && antwoord.next_cursor === null && antwoord.items.length === 0;
  const w = jellyWeergave(JELLY_KAARTEN[2], leegLijst ? { ...antwoord, items: [{ files_known: 0 }] } : antwoord, fout, laden, nu, oud);
  const basis = { leegTekst: "Geen open problemen", mk: null };
  if (!antwoord) {
    if (fout?.status === 409) return { ...w, reden: KWALITEIT_PIN_TEKST, ...basis };
    if (fout?.status === 501) return { ...w, reden: "Kwaliteitscontrole staat uit in Jelly Leon (module uit).", ...basis };
    return { ...w, ...basis, traceId: fout?.traceId };
  }
  if (w.staat !== "gevuld" && w.staat !== "verouderd") return { ...w, ...basis };
  if (leegLijst) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, ...basis, leegTekst: "Nog geen kwaliteitscontrole gedraaid" };
  const mk = kwaliteitWaarden(antwoord);
  if (mk === null) return { staat: "onbekend", waarde: null, observedAt: w.observedAt, reden: "Geen volledige telling in het antwoord.", ...basis };
  return { ...w, staat: w.staat === "gevuld" && mk.open === 0 ? "leeg" : w.staat, waarde: mk.open, mk, leegTekst: "Geen open problemen" };
}

/** Deeplink naar Jelly Leon: alleen bij een veilig https-adres van de koppeling; anders `null`. */
export function jellyLink(koppeling: Koppeling): string | null {
  return veiligAdres(koppeling.basis_url) ? koppeling.basis_url.replace(/\/+$/, "") : null;
}
