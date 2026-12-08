/** Scherm Netwerk (S-P5-56): vormen van `/api/v1/netwerk/…` (home-control-hub via de Hub) en de regels die het scherm volgt. */
import { brontijd } from "./format";
import { hasRole } from "./session";
import { healthView, type StatusView } from "./status";
import type { Role } from "./types";

export const BASIS = "/api/v1/netwerk";
/** Ouder dan dit is een meting verouderd (V-120: Beperkt en Storing blijven dan staan met de tijd van de meting). */
export const VEROUDERD_NA_MS = 15 * 60_000;

export type Lezing<T> =
  | { status: "ok"; resultaat: T }
  | { status: "onbekend"; reden: string; detail?: string }
  | { status: "niet_beschikbaar"; reden: string; capability?: string | null };

export interface Bron { source_id: string; status: string; reason_code: string | null; observed_at: string | null }
export interface Apparaat {
  id: string;
  mac: string;
  mac_masked: boolean;
  mac_randomized: boolean;
  display_name: string | null;
  vendor: string | null;
  classification: string;
  status: "online" | "offline";
  ip_address: string | null;
  first_seen: string;
  last_seen: string;
  observed_at: string;
  source_id: string;
}
export interface Pagina<T> { items: T[]; next_cursor: string | null; source?: Bron }
export interface Historie extends Pagina<{ id: string; ip_address: string; first_seen: string; last_seen: string }> {
  device: Apparaat;
  events: { kind: string; observed_at: string; details: unknown }[];
}
export interface DnsSamenvatting {
  source: Bron;
  resolver: { status: string; protection_enabled: boolean | null; version: string | null };
  coverage: string;
  observed_at: string | null;
  totals: { queries: number; blocked: number } | null;
  top_blocked_categories: Record<string, unknown> | null;
  note_nl: string | null;
}
export type MeetLabelCode = "geobserveerd" | "geschat" | "niet_beschikbaar";
export interface Gegeven { label: MeetLabelCode; reden?: string; bron?: string; observed_at?: string | null }
export interface Verkeer extends Pagina<{ onderwerp: { type: string; id?: string; naam?: string; display_name?: string | null }; bestemmingen: Gegeven; bandbreedte: Gegeven }> {
  dns: Gegeven & { dekking?: string; toelichting?: string; bestemmingen: (Gegeven & { domein: string; geblokkeerd: number })[] };
  toelichting_nl: string;
  source: Bron;
}
export interface Peer {
  id: string;
  display_name: string;
  status: string;
  online: boolean;
  last_seen: string | null;
  key_expires_at: string | null;
  tailnet_address: string | null;
  address_masked: boolean;
  observed_at: string;
}
export interface Peers { source: Bron; access_revoked: boolean; items: Peer[] }
export interface Tunnel {
  id: string;
  status: string;
  reason_code: string | null;
  cert_expires_at: string | null;
  exposes_admin: boolean;
  public_targets: { doel: string; doel_nl: string }[];
  findings: { ernst: string; doel: string; doel_nl: string; uitleg_nl: string; hostnamen?: string[] }[];
  observed_at: string;
}
export interface Tunnels { source: Bron; items: Tunnel[] }
export interface Bevinding {
  id: string;
  categorie: string;
  regel: string;
  ernst: "info" | "laag" | "middel" | "hoog";
  zekerheid: number;
  status: "open" | "bevestigd" | "onterecht" | "opgelost";
  uitleg_nl: string;
  bewijs: Record<string, unknown>[];
  device_id: string | null;
  created_at: string;
  updated_at: string;
}
export interface Voorstel { status: string; approval_required: boolean; applied: boolean; executable?: boolean; message_nl: string; policy_change_id: string }

/** Vaste zin (B10-003/B10-004): DNS is geen volledig beeld van het verkeer. */
export const DNS_NIET_AL_HET_VERKEER =
  "DNS-gegevens zijn niet al het netwerkverkeer: apparaten en apps kunnen ook verbinden zonder DNS-vraag via deze resolver. Wat hier ontbreekt of niet beschikbaar is, betekent niet dat er geen verkeer is.";

export const MEETLABEL: Record<MeetLabelCode, { woord: string; uitleg: string }> = {
  geobserveerd: { woord: "geobserveerd", uitleg: "Echt gemeten door de bron." },
  geschat: { woord: "geschat", uitleg: "Afgeleid of berekend, niet rechtstreeks gemeten." },
  niet_beschikbaar: { woord: "niet beschikbaar", uitleg: "Geen bron die dit meet; dit is nooit 0 of 'geen verkeer'." },
};
export function meetLabel(code: string | null | undefined): MeetLabelCode {
  return code === "geobserveerd" || code === "geschat" ? code : "niet_beschikbaar";
}

/**
 * EX33: een apparaat krijgt alleen een vaste classificatie in woorden. Alles wat niet in de lijst staat (ook een waarde
 * als "malware" of "verdacht") heet "Onbekend": een nieuw apparaat is nooit verdacht op zichzelf.
 */
const CLASSIFICATIE: Record<string, string> = {
  onbekend: "Onbekend",
  bekend: "Bekend",
  infrastructuur: "Infrastructuur",
  iot: "Slim apparaat (IoT)",
  persoonlijk: "Persoonlijk",
  gast: "Gast",
};
export function classificatie(c: string | null | undefined): string {
  return (c && CLASSIFICATIE[c]) || "Onbekend";
}

export const CATEGORIE: Record<string, string> = {
  nieuw_apparaat: "Nieuw apparaat (onbekend)",
  onbekend_apparaat: "Onbekend apparaat",
  dns_afwijking: "Afwijkend DNS-verkeer",
  loginpogingen: "Herhaalde inlogpogingen",
  malware: "Mogelijk schadelijke software (signaal)",
  overig: "Overig signaal",
};
export const DEKKING: Record<string, string> = {
  alleen_dns_via_adguard: "Alleen DNS-vragen via AdGuard Home",
  onvolledig: "Onvolledig: de bescherming staat (deels) uit",
  onbekend: "Onbekend: geen meting",
};
export const MARKERING: Record<Bevinding["status"], string> = { open: "Open", bevestigd: "Bevestigd", onterecht: "Onterecht", opgelost: "Opgelost" };

const REDEN: Record<string, string> = {
  bron_niet_gekoppeld: "home-control-hub is niet gekoppeld aan de Hub.",
  bron_niet_bereikbaar: "home-control-hub is niet bereikbaar.",
  bron_niet_beschikbaar: "home-control-hub geeft nu geen bruikbaar antwoord.",
  leesrecht_geweigerd: "home-control-hub geeft jou hier geen inzage in.",
  ongeldig_antwoord: "home-control-hub gaf een onverwacht antwoord.",
  niet_gedeployed: "home-control-hub draait niet op de NAS.",
};
export function redenTekst(code: string | null | undefined): string {
  return (code && REDEN[code]) || "home-control-hub gaf geen bruikbaar antwoord.";
}

/** Markeren, uitzondering aanvragen en maatregel voorstellen: operator of beheerder (viewer en kind nooit). */
export function magVoorstellen(rol: Role | undefined): boolean {
  return hasRole(rol, "operator");
}
/** Volledige MAC- en tailnet-adressen: alleen operator en beheerder, en alleen als de dienst ze ongemaskeerd gaf. */
export function magMacZien(rol: Role | undefined): boolean {
  return hasRole(rol, "operator");
}

/** Bronstatus met versheid (V-120): bij een verouderde meting blijven Beperkt en Storing staan met de tijd van de meting. */
export function bronStatus(bron: Bron | null | undefined, nu: number): { view: StatusView; verouderd: boolean } {
  const t = brontijd(bron?.observed_at);
  const verouderd = Number.isFinite(t) && nu - t > VEROUDERD_NA_MS;
  return { view: healthView(bron?.status, verouderd, bron?.observed_at), verouderd };
}
