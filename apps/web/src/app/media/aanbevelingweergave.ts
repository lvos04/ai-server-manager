import type { HubApiError } from "@/lib/api";
import { basis } from "./afspeelweergave";
import type { JellyItems, JellyWeergave } from "./jellyweergave";

/** Vaste woorden van de plugin (B03-035); al het andere is "onbekend", nooit ruwe servertekst. */
export const AANBEVELING_PIN_TEKST = "Jelly Leon kent de Hub nog niet: de Hub-sleutelset is niet gepind.";
export const MODULE_UIT_TEKST = "Aanbevelingen staan uit in Jelly Leon (module uit).";
export const EVAL_LABEL = "NIET GEVALIDEERD (echte NAS)";

export const CLAIM_LABEL: Record<string, string> = {
  aantoonbaar_beter: "aantoonbaar beter dan de beste stock-methode",
  beter_dan_standaardinstelling: "beter dan de standaardinstelling",
  functioneel_synthetisch: "alleen functioneel getest (synthetisch)",
  niet_aangetoond: "niet aangetoond",
};
export const STAND_LABEL: Record<string, string> = { healthy: "Gezond", degraded: "Beperkt", down: "Storing", unknown: "Onbekend" };
/** Redencodes van het aanbevelingsmodel (RecommendationsModule.Toestand), in gewone taal. */
export const REDEN_UITLEG: Record<string, string> = {
  orphan_surge: "Veel feedback verwijst naar items die uit de bibliotheek zijn; Jelly Leon bevriest het koppelen tot een mens kijkt.",
  rebuild_failed: "De laatste herberekening van het model is mislukt; het vorige model blijft in gebruik.",
  rebuild_not_allowed: "Een herberekening staat klaar maar mag nu niet: er is een kijksessie of transcode, of het budget is op.",
  provider_order_not_first: "In minstens één bibliotheek staat de Jelly Leon-aanbieder niet vooraan in de volgorde van Similar-aanbieders.",
};
export const redenUitleg = (code: string | null) => (code === null ? null : Object.hasOwn(REDEN_UITLEG, code) ? REDEN_UITLEG[code]! : "Onbekende redencode van de plugin.");

const heel = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const fractie = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1;
const iso = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const EVAL_ID = /^eval-\d{14}-[0-9a-f]{8}$/;
const MODEL_NAAM = /^[a-z0-9][a-z0-9._-]{0,63}$/;

export interface Evaluatie {
  runId: string;
  klaar: string;
  ndcg: number;
  recall: number;
  stock: number;
  /** Aantal gebruikers in de evaluatie, of `lt_3` als er te weinig zijn om te tonen. */
  gebruikers: number | "lt_3";
  claim: string;
}

/** Eén evaluatierun uit de Hub-projectie; `null` bij elke afwijking (geen halve cijfers tonen). */
export function evaluatie(r: unknown): Evaluatie | null {
  if (r === null || typeof r !== "object") return null;
  const e = r as Record<string, unknown>;
  const gebruikers = e.users === "lt_3" || heel(e.users) ? e.users : undefined;
  if (typeof e.run_id !== "string" || !EVAL_ID.test(e.run_id) || e.dataset !== "local_holdout" || !iso(e.finished_at)) return null;
  if (!fractie(e.ndcg10) || !fractie(e.recall10) || !fractie(e.baseline_best_ndcg10) || gebruikers === undefined) return null;
  if (typeof e.claim !== "string" || !Object.hasOwn(CLAIM_LABEL, e.claim)) return null;
  return { runId: e.run_id, klaar: e.finished_at, ndcg: e.ndcg10, recall: e.recall10, stock: e.baseline_best_ndcg10, gebruikers, claim: e.claim };
}

export interface AanbevelingWaarden {
  items: number;
  berekend: string | null;
  duurMs: number | null;
  zonderVolgorde: number;
  embeddings: { aan: boolean; bron: string };
  stand: string;
  reden: string | null;
  laatste: Evaluatie | null;
}

function waarden(a: JellyItems): AanbevelingWaarden | null {
  const r = a.items.length === 1 && a.next_cursor === null ? a.items[0]! : null;
  const m = r?.model as Record<string, unknown> | undefined;
  const em = r?.embeddings as Record<string, unknown> | undefined;
  if (!r || r.id !== "recommendations" || !m || typeof m !== "object" || !em || typeof em !== "object") return null;
  if (!heel(m.items) || !heel(r.libraries_without_order)) return null;
  if (m.trained_at !== null && !iso(m.trained_at)) return null;
  if (m.last_rebuild_ms !== null && m.last_rebuild_ms !== undefined && !heel(m.last_rebuild_ms)) return null;
  if ((em.mode !== "off" && em.mode !== "on") || typeof r.status !== "string" || !Object.hasOwn(STAND_LABEL, r.status)) return null;
  if (r.reason_code !== null && r.reason_code !== undefined && typeof r.reason_code !== "string") return null;
  const naam = em.model_name;
  if (naam !== null && naam !== undefined && (typeof naam !== "string" || !MODEL_NAAM.test(naam))) return null;
  const laatste = r.last_evaluation === null || r.last_evaluation === undefined ? null : evaluatie(r.last_evaluation);
  if (laatste === null && r.last_evaluation !== null && r.last_evaluation !== undefined) return null;
  return {
    items: m.items, berekend: (m.trained_at as string | null) ?? null, duurMs: (m.last_rebuild_ms as number | null | undefined) ?? null,
    zonderVolgorde: r.libraries_without_order, embeddings: { aan: em.mode === "on", bron: typeof naam === "string" ? naam : "geen model" },
    stand: r.status, reden: (r.reason_code as string | null | undefined) ?? null, laatste,
  };
}

type Meer = { traceId?: string; capability: "niet_gepind" | "module_uit" | null; leegTekst: string };

/**
 * Kaart "Aanbevelingen · Jelly Leon" (H-1, B03-039). Zonder koppeling (409, de plugin gaf 401 `not_linked`) is het
 * "Niet gekoppeld" met uitleg dat de sleutelset niet is gepind, nooit groen. Module uit (501): CapabilityUnavailable.
 * Geen evaluatie is `laatste: null`: de kaart toont "onbekend", nooit 0.
 */
export function aanbevelingWeergave(
  antwoord: JellyItems | null, fout: HubApiError | undefined, laden: boolean, nu: number, oud: boolean,
): JellyWeergave & { aa: AanbevelingWaarden | null } & Meer {
  const { w, leegLijst } = basis(1, antwoord, fout, laden, nu, oud);
  const leegTekst = "Nog geen aanbevelingsmodel";
  if (!antwoord) {
    if (fout?.status === 409) return { staat: "niet_gekoppeld", waarde: null, observedAt: null, reden: AANBEVELING_PIN_TEKST, aa: null, leegTekst, capability: "niet_gepind" };
    if (fout?.status === 501) return { ...w, reden: MODULE_UIT_TEKST, aa: null, leegTekst, capability: "module_uit" };
    return { ...w, aa: null, leegTekst, capability: null, traceId: fout?.traceId };
  }
  const geen = { aa: null, leegTekst, capability: null } as const;
  if (w.staat !== "gevuld" && w.staat !== "verouderd") return { ...w, ...geen };
  if (leegLijst) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, ...geen };
  const aa = waarden(antwoord);
  if (aa === null) return { staat: "onbekend", waarde: null, observedAt: w.observedAt, reden: "Geen volledige telling in het antwoord.", ...geen };
  if (aa.items === 0 && aa.berekend === null) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, aa, leegTekst, capability: null };
  return { ...w, waarde: aa.items, aa, leegTekst, capability: null };
}

/** Evaluatiehistorie (H-2): alleen geldige runs, oudste eerst; één ongeldige run maakt de lijst onvolledig (`null`). */
export function evaluatieHistorie(a: JellyItems): Evaluatie[] | null {
  if (a.next_cursor !== null) return null;
  const uit: Evaluatie[] = [];
  for (const r of a.items) {
    const e = evaluatie(r);
    if (e === null || (r as Record<string, unknown>).id !== e.runId) return null;
    uit.push(e);
  }
  return uit.sort((x, y) => Date.parse(x.klaar) - Date.parse(y.klaar));
}

export type DekkingsWaarde = "ja" | "nee" | "onbekend";
export interface BackupDekking { migratiekopie: DekkingsWaarde; hub: DekkingsWaarde; opslagBytes: number | null; migratiekopieen: number | null }

/** Back-updekking van de aanbevelingsgegevens uit het item `backups` met id `recommendations`; wat niet gemeten is blijft onbekend. */
export function backupDekking(a: JellyItems | null): BackupDekking {
  const r = a?.items.find((i) => i.id === "recommendations");
  const kopieen = r && heel(r.migratiekopieen) ? r.migratiekopieen : null;
  return {
    migratiekopie: kopieen === null ? "onbekend" : kopieen > 0 ? "ja" : "nee",
    // De Hub kent de dekking van een eigen back-up (B12) nog niet: de plugin levert hier alleen "onbekend".
    hub: "onbekend", opslagBytes: r && heel(r.opslag_bytes) ? r.opslag_bytes : null, migratiekopieen: kopieen,
  };
}
