/** Zoeken en antwoordkaart (S-P5-57): vormen van de Hub-leesroute en pure hulpfuncties (zonder HTML). */

export type Soort = "files" | "immich" | "jellyfin" | "logs";
export const SOORTEN: Record<Soort, string> = { files: "Bestanden", immich: "Foto’s", jellyfin: "Media", logs: "Logboeken" };

export interface Bron { id: string; naam: string; soort: string }
export interface Tijdcode { start_ms: number; eind_ms: number | null }
export interface Resultaat {
  chunk_id: string;
  bron: Bron;
  titel: string | null;
  fragment: string;
  bron_gewijzigd?: string | null;
  laatst_geindexeerd?: string | null;
  zichtbaar_omdat?: { uitleg_nl?: string } | null;
  tijdcode?: Tijdcode;
}
export interface Zoekuitkomst {
  items: Resultaat[];
  totaal?: number;
  next_cursor: string | null;
  fragment_markering?: { start: string; eind: string };
  melding_nl?: string | null;
  observed_at?: string | null;
}
export interface Passage extends Resultaat { id: string; onbetrouwbaar?: boolean }
export interface Antwoorddeel {
  status: string;
  tekst: string | null;
  citaten?: string[];
  melding_nl?: string | null;
}
export interface Antwoorduitkomst {
  passages: Passage[];
  antwoord: Antwoorddeel;
  onzekerheid?: { niveau?: string; uitleg_nl?: string };
  fragment_markering?: { start: string; eind: string };
  observed_at?: string | null;
}
export type Lezing<T> = { status: "ok"; resultaat: T } | { status: "onbekend"; reden: string; detail?: string };

export interface Zoekfilters { soort: Soort | ""; bron: string; van: string; tot: string }
export const GEEN_FILTERS: Zoekfilters = { soort: "", bron: "", van: "", tot: "" };

/** Lokale kalenderdag → ISO-moment met tijdzone; `volgende` geeft het begin van de dag erna (tot en met). */
function dagbegin(dag: string, volgende = false): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dag);
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + (volgende ? 1 : 0)).toISOString();
}

export function zoekpad(q: string, f: Zoekfilters, cursor?: string | null): string {
  const p = new URLSearchParams({ q });
  if (f.soort) p.set("soort", f.soort);
  if (f.bron) p.set("bron", f.bron);
  const van = dagbegin(f.van);
  const tot = dagbegin(f.tot, true);
  if (van) p.set("gewijzigd_na", van);
  if (tot) p.set("gewijzigd_voor", tot);
  if (cursor) p.set("cursor", cursor);
  return `/api/v1/zoeken?${p}`;
}

export const antwoordpad = (q: string) => `/api/v1/zoeken/antwoord?${new URLSearchParams({ q })}`;

/** Fragment met de markering van de dienst («…») → stukken; `true` = gemarkeerd. Altijd tekst, nooit HTML. */
export function markeer(tekst: string, m = { start: "«", eind: "»" }): [string, boolean][] {
  const uit: [string, boolean][] = [];
  let rest = typeof tekst === "string" ? tekst : "";
  while (rest) {
    const a = m.start ? rest.indexOf(m.start) : -1;
    const b = a >= 0 && m.eind ? rest.indexOf(m.eind, a + m.start.length) : -1;
    if (a < 0 || b < 0) {
      uit.push([rest, false]);
      break;
    }
    if (a > 0) uit.push([rest.slice(0, a), false]);
    uit.push([rest.slice(a + m.start.length, b), true]);
    rest = rest.slice(b + m.eind.length);
  }
  return uit;
}

/**
 * Antwoordtekst → tekststukken en citaten. Een citaat telt alleen als de dienst het als geldig noemt én de passage in
 * dit antwoord staat; anders wordt het weggelaten (geen citaat zonder bron).
 */
export function citeer(tekst: string, passages: Passage[], geldig?: string[]): (string | { nr: number; passage: Passage })[] {
  const uit: (string | { nr: number; passage: Passage })[] = [];
  for (const [i, stuk] of tekst.split(/\[(P\d{1,3})\]/).entries()) {
    if (i % 2 === 0) {
      if (stuk) uit.push(stuk);
      continue;
    }
    const nr = passages.findIndex((p) => p.id === stuk);
    if (nr >= 0 && (!geldig || geldig.includes(stuk))) uit.push({ nr: nr + 1, passage: passages[nr]! });
  }
  return uit;
}

export const AFGEWEZEN = ["geen_antwoord", "geen_passages", "bron_ontbreekt", "antwoord_geweigerd", "dependency_unavailable", "geweigerd"];

export const ONBEKEND_REDEN: Record<string, string> = {
  bron_niet_gekoppeld: "De zoekdienst is nog niet gekoppeld aan de Hub.",
  bron_niet_bereikbaar: "De zoekdienst is niet bereikbaar.",
  bron_niet_beschikbaar: "De zoekdienst gaf geen bruikbaar antwoord.",
  leesrecht_geweigerd: "De zoekdienst weigerde deze leesvraag.",
  inventaris_niet_actueel: "De app-inventaris is niet actueel, dus het adres van de zoekdienst is onbekend.",
  nas_adres_onbekend: "Het NAS-adres is nog niet vastgelegd, dus het adres van de zoekdienst is onbekend.",
  app_niet_gevonden: "De zoekdienst staat niet in de app-inventaris.",
  opnieuw_koppelen_nodig: "Koppel de zoekdienst opnieuw aan de Hub.",
  dependency_unavailable: "De zoekopdracht duurde te lang en is afgebroken.",
  capability_unavailable: "Deze zoekfunctie is in de zoekdienst niet beschikbaar.",
};
export const onbekendeReden = (r: string) => ONBEKEND_REDEN[r] ?? "De zoekdienst is nu niet te lezen.";

/** Onzekerheid van de dienst → ZekerheidLabel; nooit "zeker" voor een gegenereerd antwoord. */
export function zekerheidUitNiveau(niveau: string | undefined): "waarschijnlijk" | "onzeker" | "weet_niet" {
  return niveau === "laag" ? "waarschijnlijk" : niveau === "middel" ? "onzeker" : "weet_niet";
}

export function tijd(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  const u = Math.floor(s / 3600);
  const mm = String(Math.floor((s % 3600) / 60));
  const ss = String(s % 60).padStart(2, "0");
  return u ? `${u}:${mm.padStart(2, "0")}:${ss}` : `${mm}:${ss}`;
}
