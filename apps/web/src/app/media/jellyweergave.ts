import type { HubApiError } from "@/lib/api";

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

export type JellyStaat = "niet_gekoppeld" | "laden" | "fout" | "niet_beschikbaar" | "onbekend" | "verouderd" | "gevuld";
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
