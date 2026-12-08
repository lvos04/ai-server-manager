/** Zoekbronnen, toestemming, indexstatus en privacy (S-P5-58): vormen van `/api/v1/zoeken/bronnen…` en de regels die het scherm volgt. */
import { hasRole } from "./session";
import type { Role } from "./types";
import type { Lezing } from "./zoeken";

export type { Lezing };
export type Tellers = Record<string, number>;
export interface Toegang { principal_type: string; principal_id: string }
export interface ToestemmingInfo { scopes: string[]; granted_at: string; expires_at: string | null; consent_text_version: string }
export interface Bron {
  id: string;
  kind: "files" | "immich" | "jellyfin" | "logs";
  name: string;
  description?: string;
  status: "concept" | "active" | "paused" | "revoked";
  /** Alleen in de beheerweergave (eigenaar of beheerder). Ontbreekt bij andere gebruikers. */
  consent?: ToestemmingInfo | null;
  scopes?: string[];
  available_scopes?: string[];
  allowed_paths?: string[];
  access?: Toegang[];
  derived?: Tellers;
}
export interface BronnenLijst { items: Bron[]; observed_at?: string }
export interface Run {
  id: string;
  kind: "ingest" | "purge" | string;
  status: "running" | "succeeded" | "failed" | string;
  started_at: string | null;
  finished_at: string | null;
  counts: Record<string, unknown> | null;
  error_code: string | null;
  melding_nl?: string | null;
}
export interface RunsLijst { items: Run[]; laatste_indexrun: Run | null }
export interface Toestemmingstekst { version: string; text_nl: string; scopes: Record<string, string>; scopes_per_kind: Record<string, string[]> }
/** Wat de dienst na het intrekken zelf teruglas (Hub: `opschoning`). */
export interface Opschoning {
  gecontroleerd: boolean;
  run_status: string | null;
  fout: string | null;
  verwijderd: Tellers;
  resterend: Tellers;
  resterende_documenten: number | null;
}
export type Uitkomst =
  | { soort: "verwijderd"; verwijderd: Tellers }
  | { soort: "niet_gelukt"; reden: string }
  | { soort: "onbekend"; reden: string };

export const SOORT_NAAM: Record<Bron["kind"], string> = {
  files: "Bestanden op de NAS",
  immich: "Foto's (Immich)",
  jellyfin: "Media (Jellyfin)",
  logs: "Logs",
};
export const TELLER_NAAM: Record<string, string> = { documenten: "documenten", chunks: "tekstdelen", embeddings: "embeddings", transcripten: "transcripten" };

const REDEN: Record<string, string> = {
  bron_niet_gekoppeld: "De zoekdienst is niet gekoppeld aan de Hub.",
  bron_niet_bereikbaar: "De zoekdienst is niet bereikbaar.",
  bron_niet_beschikbaar: "De zoekdienst geeft nu geen bruikbaar antwoord.",
  leesrecht_geweigerd: "De zoekdienst geeft jou hier geen inzage in.",
  capability_unavailable: "Indexeren van deze bronsoort is nog niet gebouwd.",
  dependency_unavailable: "De zoekdienst mist een onderdeel dat ze nodig heeft.",
};
export function redenTekst(code: string | undefined | null): string {
  return (code && REDEN[code]) || "De zoekdienst gaf geen bruikbaar antwoord.";
}

/** Toestemming geven, intrekken en herindexeren: operator of beheerder (de dienst controleert daarna de eigenaar). */
export function magSchrijven(rol: Role | undefined): boolean {
  return hasRole(rol, "operator");
}
/** Een bron staat alleen aan met toestemming; zonder toestemming is er nooit een knop "Opnieuw indexeren" (EX43). */
export function heeftToestemming(b: Bron): boolean {
  return b.status === "active" && Boolean(b.consent);
}
export function magHerindexeren(b: Bron, rol: Role | undefined): boolean {
  return magSchrijven(rol) && heeftToestemming(b);
}

/**
 * EX44: "Verwijderd" alleen als de dienst zelf nul resterende documenten teruglas én de opschoonrun als gecontroleerd
 * meldt. Een fout, een ontbrekend aantal of resterend > 0 is "Niet gelukt" met de reden; nooit een eigen aanname.
 */
export function beoordeelOpschoning(o: Opschoning | null | undefined): Uitkomst {
  if (!o) return { soort: "niet_gelukt", reden: "De zoekdienst gaf geen teruggelezen aantallen; niets is als verwijderd bevestigd." };
  if (o.fout) return { soort: "niet_gelukt", reden: `De opschoning is niet voltooid (${o.fout}).` };
  if (o.resterende_documenten === null) return { soort: "niet_gelukt", reden: "De dienst meldde geen aantal resterende documenten; niets is als verwijderd bevestigd." };
  if (o.resterende_documenten > 0) return { soort: "niet_gelukt", reden: `Er staan nog ${o.resterende_documenten} documenten in de index. Het opschonen wordt opnieuw geprobeerd.` };
  if (!o.gecontroleerd) return { soort: "niet_gelukt", reden: "De dienst heeft de opschoning niet als gecontroleerd bevestigd." };
  return { soort: "verwijderd", verwijderd: o.verwijderd };
}

export function tellerRegel(t: Tellers | undefined): string {
  const d = Object.entries(TELLER_NAAM).map(([k, naam]) => `${t?.[k] ?? 0} ${naam}`);
  return d.join(", ");
}
