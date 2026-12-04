import type { HubApiError } from "@/lib/api";
import { veiligAdres, type Koppeling } from "@/app/instellingen/diensten/adapterweergave";

/** De vijf kaartplaatsen van Jelly Leon op het scherm Media. De volgende stappen vullen elke kaart met meer. */
export const JELLY_KAARTEN = [
  { id: "watch-together", titel: "Watch Together", type: "watch_together_stats", veld: "active_groups", eenheid: "actieve groepen" },
  { id: "aanbevelingen", titel: "Aanbevelingen", type: "recommender_status", veld: "items", eenheid: "items in het model" },
  { id: "mediakwaliteit", titel: "Mediakwaliteit", type: "quality_summary", veld: "bevindingen", eenheid: "bevindingen" },
  { id: "afspelen", titel: "Afspelen en GPU-banen", type: "playback_stats", veld: "actief", eenheid: "actieve sessies" },
  { id: "intro-aftiteling", titel: "Intro en aftiteling", type: "segment_coverage", veld: "episodes", eenheid: "afleveringen" },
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

/** Deeplink naar Jelly Leon: alleen bij een veilig https-adres van de koppeling; anders `null`. */
export function jellyLink(koppeling: Koppeling): string | null {
  return veiligAdres(koppeling.basis_url) ? koppeling.basis_url.replace(/\/+$/, "") : null;
}
