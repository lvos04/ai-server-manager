import type { HubApiError } from "./api";
import { brontijd } from "./format";

export const PERIODEN = { dag: "Dag", week: "Week", maand: "Maand" };
export const METERS = {
  p1_net: "Netaansluiting",
  airco_outdoor: "Buitenunit (gedeeld)",
  boiler_socket: "Boilermeter",
  nas_host: "Afzonderlijke NAS-meter",
};
export type Periode = keyof typeof PERIODEN;
export type Meter = keyof typeof METERS;
export type Richting = "import" | "export";

export interface Tijdvak {
  eerste_dag: string;
  na_laatste_dag: string;
  van_utc: string | null;
  tot_utc: string | null;
  tijdzone: string | null;
}
export interface Kostencijfer {
  bron: "home-control-hub" | "media-source-optimizer" | "hub.D09";
  tijdvak: Tijdvak;
  eenheid: string | null;
  waarde: string | null;
  measurement_quality: "measured" | "estimated" | "unknown";
  reden: string | null;
  aanname: string | null;
  observed_at: string | null;
}
export interface Meetdekking {
  measurement_quality: "measured" | "unknown";
  bron: "home-control-hub";
  verwachte_intervallen: number | null;
  gemeten_intervallen: number | null;
  geschatte_intervallen: number | null;
}
export interface Stroom {
  verbruik: Kostencijfer;
  stroomkosten: Kostencijfer;
  meetdekking: Meetdekking;
}
export type Budgetstatus = "uit" | "onbekend" | "binnen_grens" | "overschreden";
export interface Kostenoverzicht {
  gevraagd: Tijdvak;
  periode: Periode;
  meterrol: Meter;
  richting: Richting;
  totaal: Stroom;
  reeks: Stroom[];
  externe_diensten: Kostencijfer;
  cloudbudget: Kostencijfer;
  budgetstatus: Budgetstatus;
}
export interface Stroombudget {
  grens: string | null;
  valuta: string;
  periode: Periode;
}

const REDEN: Record<string, string> = {
  geen_meterwaarde: "De meter heeft geen bruikbare waarde geleverd.",
  meterrol_afwezig: "Voor deze post is geen meter aanwezig.",
  geen_afzonderlijke_nas_meterreeks: "Er is geen afzonderlijke meetreeks voor de NAS.",
  bron_niet_gekoppeld: "De energiebron is nog niet gekoppeld.",
  bron_niet_beschikbaar: "De bron is niet bereikbaar.",
  nas_adres_onbekend: "Het adres van de energiebron is nog niet bekend.",
  inventaris_niet_actueel: "De inventaris van energiebronnen is verouderd.",
  app_niet_gevonden: "De energiebron ontbreekt in de inventaris.",
  image_komt_niet_overeen: "De gevonden app komt niet overeen met de gekoppelde energiebron.",
  geen_tcp_hostpoort: "De energiebron heeft geen bereikbaar aansluitpunt.",
  leesrecht_geweigerd: "Het leesrecht op de bron ontbreekt.",
  leesroute_niet_vrijgegeven: "De bron geeft geen leesrecht op deze kosten.",
  meterrol_niet_bevestigd: "De toewijzing van de meter is nog niet bevestigd.",
  bronwaarde_onbekend: "De bron levert geen bruikbare waarde of geen tarief.",
  onvolledige_dekking: "Een of meer uren hebben geen bruikbare waarde.",
  meting_verouderd: "Verouderd. Er ontbreekt een recente meting.",
  maandbudget_onbekend: "Voor deze maand is geen bevestigd cloudbudget beschikbaar.",
  ander_tijdvak_of_meter: "De bron antwoordde voor een ander tijdvak of een andere meter.",
  ongeldige_uurreeks: "De uren van de bron sluiten niet aan op het tijdvak.",
  antwoord_ongeldig: "Het antwoord van de bron is onbruikbaar.",
};

export function verbindingsuitval(error: HubApiError) {
  return error.status === 0 || [502, 503, 504].includes(error.status);
}

export function getalwaarde(cijfer: Kostencijfer) {
  if (!["measured", "estimated"].includes(cijfer.measurement_quality) || !cijfer.eenheid ||
      cijfer.reden || !cijfer.waarde?.trim() || !Number.isFinite(brontijd(cijfer.observed_at))) return null;
  const waarde = Number(cijfer.waarde);
  return Number.isFinite(waarde) ? waarde : null;
}

const gewoon = new Intl.NumberFormat("nl-NL", { maximumFractionDigits: 2 });
const klein = new Intl.NumberFormat("nl-NL", { maximumSignificantDigits: 2 });

export function waardeTekst(cijfer: Kostencijfer) {
  const waarde = getalwaarde(cijfer);
  if (waarde === null) return "Onbekend · " + (REDEN[cijfer.reden ?? ""] ?? "De bron levert geen bruikbare meting.");
  const getal = (waarde !== 0 && Math.abs(waarde) < 1 ? klein : gewoon).format(waarde);
  const eenheid = cijfer.eenheid === "EUR" && cijfer.bron === "home-control-hub" ? "€ " + getal : getal + " " + cijfer.eenheid;
  return cijfer.measurement_quality === "estimated" ? "≈ " + eenheid + " · geschat" : eenheid + " · gemeten";
}

export function dekkingTekst(d: Meetdekking) {
  const { verwachte_intervallen: verwacht, gemeten_intervallen: gemeten, geschatte_intervallen: geschat } = d;
  if (d.measurement_quality !== "measured" || verwacht === null || gemeten === null || geschat === null)
    return "Meetdekking onbekend";
  if (verwacht === 0) return "Meetdekking onbekend · er zijn nog geen afgesloten uren";
  return `Meetdekking: ${gemeten} van ${verwacht} uur gemeten · ${geschat} uur geschat`;
}

const kalenderdag = new Intl.DateTimeFormat("nl-NL", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

export function periodeTekst(vak: Tijdvak) {
  const start = Date.parse(vak.eerste_dag + "T00:00:00Z");
  const einde = Date.parse(vak.na_laatste_dag + "T00:00:00Z") - 86_400_000;
  return start === einde ? kalenderdag.format(start) : kalenderdag.format(start) + " t/m " + kalenderdag.format(einde);
}
