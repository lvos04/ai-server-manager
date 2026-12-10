// Gedeelde nepantwoorden van de Jelly Leon-leesroute voor de e2e-tests (alleen testwaarden).
import { randomUUID } from "node:crypto";

// Alleen de adapterlijst en de Jelly Leon-leesroute zijn gesimuleerd; sessie, schil en navigatie zijn de echte Hub.
export const lijst = "**/api/v1/adapterkoppelingen?*";
export const items = "**/api/v1/adapterkoppelingen/*/jelly-leon/items?*";
export const ondertitels = "**/api/v1/adapterkoppelingen/*/jelly-leon/ondertitels";
export const KAARTEN = ["watch-together", "aanbevelingen", "mediakwaliteit", "afspelen", "intro-aftiteling", "gpu-banen", "ondertitels"];
export const verbinding = { status: "unknown", observed_at: null, reason_code: null };

export function jelly(gezondheid: { status: string; observed_at: string | null; reason_code: string | null } = verbinding) {
  return { id: randomUUID(), app_id: "jelly-leon", catalog_app_id: randomUUID(), basis_url: "https://jelly.example", laatste4: "",
    ingevoerd_op: null, version: 1, verbinding, gezondheid };
}
// Vorm van het item watch_together_stats uit de plugin (BOUWPLAN F1.5): alleen aantallen en vaste woorden.
export const WT = { active_groups: 2, participants: 5, followers: 1, vpn_participants: 2, external_participants: 1, transcoding_participants: 1,
  p95_drift_ms_24h: 120, laggard_events_24h: 3, decorator_active: true, decorator_status: "healthy" };
// Vorm van het item segment_coverage uit de plugin (SegmentsModule.Connector): per bibliotheek alleen aantallen en vaste woorden.
export const COVERAGE = { id: "o_" + "a".repeat(32), library_id: "o_" + "a".repeat(32), episodes: 80, with_intro: 60, with_outro: 40, with_recap: 5,
  review_open: 7, backlog: 12, backlog_estimate_days: 2.5, backlog_estimate_kind: "schatting", publication: "shadow", last_run_utc: "2026-12-06T03:00:00Z" };
export function antwoord(type: string, observedAt: string | null, status = "healthy", reden: string | null = null) {
  const velden: Record<string, Record<string, unknown>> = {
    watch_together_stats: WT, recommender_status: { id: "recommendations", status: "healthy", reason_code: null, model: { trained_at: "2026-12-07T03:00:00Z", items: 120, users_warm: "lt_3", users_cold: 4, last_rebuild_ms: 800, pss_delta_mib: null }, embeddings: { mode: "off", status: "off", model_name: null }, libraries_without_order: 2, last_evaluation: { run_id: "eval-20261206120000-0a1b2c3d", dataset: "local_holdout", finished_at: "2026-12-06T12:00:00Z", ndcg10: 0.4123, recall10: 0.3, baseline_best_ndcg10: 0.35, users: "lt_3", claim: "niet_aangetoond" } }, quality_summary: { id: "totaal", observed_at: null, files_known: 10, validation: "niet_gevalideerd_nas", open: { hoog: 2, middel: 1, aanwijzing: 0, onbekend: 0 }, coverage: { level0_pct: 100, level1_pct: 50, level1_5_pct: 20, level2_pct: 10, level3_pct: 0 } },
    playback_stats: { id: "o_" + "d".repeat(32), device_class: "tv", role: "stock_native", window: "24h", sessies: 10, actief: 4, direct_play: 6, direct_stream: 1, transcodes: 3, hardware_transcodes: 1 },
    gpu_lane: { id: "a310_class", topologie: "two_gpu", live: 1, mediaguard: 0, capaciteit: 3, stand: "ok" }, segment_coverage: COVERAGE,
  };
  return { type, items: [velden[type]], next_cursor: null, meting: { status, observed_at: observedAt, reason_code: reden } };
}
// Vorm van GET …/jelly-leon/ondertitels (hub/adapters/jelly_leon.py, S-P5-62): alleen aantallen en de gemelde motorstand.
export function ondertitelAntwoord(observedAt: string | null, stand = "uit", extra: Record<string, unknown> = {}) {
  return {
    dekking: { total: 150, with_nl: 80, without_nl: 55, unknown: 15, measured_at: "2026-12-10T03:00:00Z", bibliotheken: 2 },
    beoordeling: { wacht: 3, vertalingen: 250 },
    motor: { stand, motor: stand === "uit" ? "none" : "mt_app", gemeld_op: "2026-12-10T10:00:00Z", reden: null },
    meting: { status: "healthy", observed_at: observedAt, reason_code: null },
    ...extra,
  };
}
