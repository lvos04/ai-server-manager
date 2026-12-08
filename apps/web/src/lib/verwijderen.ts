/** Vormen en afleidingen voor Verwijderen en verhuizen (S-P5-61; `GET /api/v1/verwijderen/{naam}/…`, B08-006). */
import { HubApiError } from "@/lib/api";

/** Antwoord van de Hub: een plan, of onbekend met een vaste reden (nooit een leeg plan). */
export type PlanLezing<T> = { status: "ok"; plan: T; observed_at: string } | { status: "onbekend"; reden: string; detail?: string; observed_at: string };

export interface Verwijderplan {
  status: "klaar" | "geblokkeerd";
  blokkades: { code: string; melding_nl: string }[];
  /** Alleen de app zelf; een dataset staat hier nooit. */
  wordt_verwijderd: { soort: "app"; naam: string }[];
  /** Datasets bij hun naam; null = onbekend. */
  blijft_bewaard: string[] | null;
  herstelpunt_geldig_tot: string | null;
  herstelkaart: { gemaakt_op: string | null; rpo_uren: number | null; catalogus_app: string | null; versie: string | null; instructie_nl: string | null } | null;
}
export interface Verhuisplan {
  status: "beschikbaar" | "geblokkeerd" | "laten_staan";
  reden: string | null;
  melding_nl: string | null;
  datasets: { rol: string; soort: string; grootte_bytes: number }[];
  geheimen: { naam: string; invoeren_in: string }[];
  stappen: string[];
  opnieuw_kiezen: string[];
  herstelkaart: { bron: string | null; doel: string | null; terugweg: string | null; geldig_tot: string | null } | null;
}

/** De stap-2-knop is pas actief bij de exacte appnaam (geen trim, geen hoofdletterverschil). */
export const bevestigingKlopt = (naam: string, invoer: string): boolean => invoer === naam;

/** Een beschermde app: de Hub weigert met een eigen code (niet de algemene rolweigering). */
export const isBeschermd = (e: unknown): e is HubApiError => e instanceof HubApiError && e.status === 403 && e.code !== "forbidden";

/** Een verwijderplan mag alleen een voorstel worden als het klaar is en de app zelf het enige is dat verdwijnt. */
export const verwijderbaar = (p: Verwijderplan): boolean =>
  p.status === "klaar" && p.blokkades.length === 0 && p.wordt_verwijderd.length > 0 && p.blijft_bewaard !== null;

export const GROOTTE = (b: number): string => (b < 1024 ** 2 ? `${Math.round(b / 1024)} KiB` : b < 1024 ** 3 ? `${Math.round(b / 1024 ** 2)} MiB` : `${(b / 1024 ** 3).toFixed(1)} GiB`);
