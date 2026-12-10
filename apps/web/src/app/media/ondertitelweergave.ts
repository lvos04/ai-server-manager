import type { HubApiError } from "@/lib/api";
import type { StatusView } from "@/lib/status";
import { basis } from "./afspeelweergave";
import type { JellyItems, JellyWeergave } from "./jellyweergave";

/** Antwoord van `GET /api/v1/adapterkoppelingen/{id}/jelly-leon/ondertitels` (hub/adapters/jelly_leon.py). */
export interface OndertitelAntwoord {
  dekking: { total: number; with_nl: number; without_nl: number; unknown: number; measured_at: string | null; bibliotheken: number } | null;
  beoordeling: { wacht: number; vertalingen: number };
  motor: { stand: string; motor: string | null; gemeld_op: string | null; reden: string | null };
  meting: JellyItems["meting"];
}

export const ONDERTITEL_BRON = "Jelly Leon · ondertitels";
export const ONDERTITEL_PIN_TEKST = "Jelly Leon kent de Hub nog niet: de Hub-sleutelset is niet gepind.";
export const ONDERTITEL_MODULE_UIT = "Ondertitels staan uit in Jelly Leon (module uit).";
/** Beheerpagina Ondertitels van de plugin (ADR-0053 besluit 15); vraagt een beheerderssessie in Jelly Leon. */
export const BEHEERPAGINA = "/web/#/configurationpage?name=JellyLeonSubtitles";

/** Motorstand in woorden. Uit is bewust uit en geen storing; aan krijgt geen groen (de Hub meet de motor niet zelf). */
export const MOTOR: Record<string, { tekst: string; badge: StatusView | null }> = {
  uit: { tekst: "Uit", badge: null },
  beschikbaar: { tekst: "Aan (beschikbaar)", badge: null },
  onbereikbaar: { tekst: "Niet bereikbaar", badge: { tone: "degraded", label: "Beperkt" } },
  geweigerd: { tekst: "Geweigerd door Jelly Leon; zie de beheerpagina", badge: { tone: "degraded", label: "Beperkt" } },
  onbekend: { tekst: "Onbekend", badge: { tone: "unknown", label: "Onbekend" } },
};
const MOTOR_REDEN: Record<string, string> = {
  geen_melding: "Jelly Leon heeft nog geen stand van de vertaalmotor gemeld.",
  stand_onbekend: "Jelly Leon meldde een stand die de Hub niet kent.",
};

export interface MotorWeergave { stand: keyof typeof MOTOR; tekst: string; badge: StatusView | null; gemeldOp: string | null; reden: string | null }
export interface OndertitelWaarden {
  /** `null` zonder inventaris (leeg). */
  dekking: { met: number; zonder: number; onbekend: number; totaal: number; gemetenOp: string | null } | null;
  wacht: number;
  motor: MotorWeergave;
}

const heel = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const tijdOfNull = (v: unknown): v is string | null => v === null || (typeof v === "string" && Number.isFinite(Date.parse(v)));

export function motorWeergave(m: OndertitelAntwoord["motor"] | undefined): MotorWeergave {
  const stand = m && typeof m.stand === "string" && Object.hasOwn(MOTOR, m.stand) ? m.stand : "onbekend";
  const reden = stand === "onbekend" ? MOTOR_REDEN[m?.reden ?? ""] ?? MOTOR_REDEN.stand_onbekend! : null;
  const gemeldOp = m && typeof m.gemeld_op === "string" && Number.isFinite(Date.parse(m.gemeld_op)) ? m.gemeld_op : null;
  return { stand, ...MOTOR[stand]!, gemeldOp, reden };
}

/** Elk aantal een geheel getal, de delen tellen op tot het totaal en er wacht niet meer dan er is; anders `null`. */
function waarden(a: OndertitelAntwoord): OndertitelWaarden | null {
  const b = a.beoordeling;
  if (!b || !heel(b.wacht) || !heel(b.vertalingen) || b.wacht > b.vertalingen) return null;
  const d = a.dekking;
  if (d === null) return { dekking: null, wacht: b.wacht, motor: motorWeergave(a.motor) };
  if (!d || !heel(d.total) || !heel(d.with_nl) || !heel(d.without_nl) || !heel(d.unknown) || !tijdOfNull(d.measured_at)) return null;
  if (d.with_nl + d.without_nl + d.unknown !== d.total) return null;
  return {
    dekking: { met: d.with_nl, zonder: d.without_nl, onbekend: d.unknown, totaal: d.total, gemetenOp: d.measured_at },
    wacht: b.wacht,
    motor: motorWeergave(a.motor),
  };
}

/**
 * Kaart Nederlandse ondertitels (S-P5-62, B03-049): de gedeelde toestanden van de Jelly Leon-kaarten. Zonder pin (409)
 * onbekend met reden, nooit groen; module uit (501) niet beschikbaar; geen inventaris of 0 items is leeg, nooit "0 %".
 * Een tegenstrijdig antwoord is onbekend. Het percentage wordt naar beneden afgerond (nooit meer dekking tonen dan er is).
 */
export function ondertitelWeergave(
  antwoord: OndertitelAntwoord | null, fout: HubApiError | undefined, laden: boolean, nu: number, oud: boolean,
): JellyWeergave & { ot: OndertitelWaarden | null; traceId?: string } {
  const items: JellyItems | null = antwoord ? { type: "subtitle_coverage", items: [], next_cursor: null, meting: antwoord.meting } : null;
  const { w } = basis(6, items, fout, laden, nu, oud);
  if (!antwoord) {
    if (fout?.status === 409) return { staat: "onbekend", waarde: null, observedAt: null, reden: ONDERTITEL_PIN_TEKST, ot: null };
    if (fout?.status === 501) return { ...w, reden: ONDERTITEL_MODULE_UIT, ot: null };
    return { ...w, ot: null, traceId: fout?.traceId };
  }
  if (w.staat !== "gevuld" && w.staat !== "verouderd") return { ...w, ot: null };
  const ot = waarden(antwoord);
  if (ot === null) return { staat: "onbekend", waarde: null, observedAt: w.observedAt, reden: "Geen volledige telling in het antwoord.", ot: null };
  if (ot.dekking === null || ot.dekking.totaal === 0) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, ot };
  return { ...w, waarde: Math.floor((ot.dekking.met * 100) / ot.dekking.totaal), ot };
}
