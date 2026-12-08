/** Vormen en afleidingen voor het forkscherm (S-P5-60; `GET /api/v1/forks`, B08-005 en EX48). */
import type { Lezing } from "@/lib/zoeken";

export type { Lezing };
export type Controle = "groen" | "rood" | "onbekend";

export interface Meting {
  upstream_commit: string | null;
  fork_commit: string | null;
  commits_voor: number | null;
  commits_achter: number | null;
  leeftijd_s?: number | null;
}
export interface Poort {
  aangeboden_commit: string | null;
  controlestatus: "geslaagd" | "mislukt" | "loopt" | "onbekend";
  aanbiedbaar: boolean;
  reden_nl: string | null;
}
export interface Fork {
  key: string;
  naam: string;
  eigen_commit: string | null;
  vastgepinde_upstream_commit: string | null;
  status: "nooit" | "bij" | "achter" | "afwijkend" | "geschiedenis_herschreven" | "onbekend";
  status_nl: string;
  laatste_gelukte_meting: string | null;
  leeftijd_gelukte_meting_s: number | null;
  laatste_bekende_stand: Meting | null;
  licentie: { upstream_licentie: string | null; signalen: string[] };
  poort: Poort;
  observed_at: string;
}
export interface Voorstel {
  van_upstream_commit: string;
  naar_upstream_commit: string;
  aantal_commits: number | null;
  samenvatting: string[];
  samenvatting_ingekort: boolean;
  verwachte_conflicten: string[] | null;
  risico: "laag" | "middel" | "hoog";
  risico_reden: string;
  uitkomst: string;
}

/** groen alleen bij een geslaagde controle op de aangeboden commit; al het andere is rood of onbekend (nooit groen bij twijfel). */
export const controle = (p: Poort): Controle => (p.controlestatus === "geslaagd" ? "groen" : p.controlestatus === "mislukt" ? "rood" : "onbekend");

/** Alleen een gelukte meting (de leeftijd staat erbij) mag "bij" heten; een storing of ontbrekende meting is "onbekend" met leeftijd. */
export const upstreamStand = (f: Fork): "bij" | "achter" | "herschreven" | "onbekend" =>
  f.status === "bij" ? "bij" : f.status === "achter" || f.status === "afwijkend" ? "achter" : f.status === "geschiedenis_herschreven" ? "herschreven" : "onbekend";

export function leeftijd(s: number | null | undefined): string {
  if (s == null) return "nog nooit gemeten";
  if (s < 90) return `${s} seconden geleden`;
  if (s < 5400) return `${Math.round(s / 60)} minuten geleden`;
  if (s < 129_600) return `${Math.round(s / 3600)} uur geleden`;
  return `${Math.round(s / 86_400)} dagen geleden`;
}

export const SIGNAAL: Record<string, string> = {
  bestand_ontbreekt: "Een verplicht licentiebestand ontbreekt in de fork.",
  bestanden_onbekend: "Of de licentiebestanden er zijn, is nog niet vastgesteld.",
  upstream_licentie_ontbreekt: "Upstream heeft geen licentie meer.",
  upstream_licentie_onbekend: "De licentie van upstream is onbekend.",
  licentie_gewijzigd: "De licentie van upstream is gewijzigd.",
};

/** Waarom "Samenvoegen" uit staat; leeg = bruikbaar. De dienst en de goedkeuring toetsen daarna nogmaals. */
export function samenvoegRedenen(f: Fork, v: Voorstel | null): string[] {
  const r: string[] = [];
  if (!f.poort.aanbiedbaar) r.push(f.poort.reden_nl || "De controles op deze commit zijn niet geslaagd of onbekend.");
  if (!v) r.push("Het samenvoegvoorstel is niet beschikbaar.");
  else if (v.uitkomst === "bij") r.push("De fork is bij; er is niets samen te voegen.");
  return r;
}
