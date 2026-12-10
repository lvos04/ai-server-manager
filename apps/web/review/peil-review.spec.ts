/**
 * Onafhankelijke Peil-ontwerpreview van de ECHTE Hub-UI (ONTWERPTAAL §12, contract §13) — geen prototypes.
 *
 * Draait na de opzet uit e2e/00-01 (echte API + simulators, Sim-getest) en meet per scherm × breedte
 * (320/360/390/768/1024/1440) × thema (licht/donker):
 * - axe-core (WCAG 2.0/2.1/2.2 A+AA), gerenderd tekstcontrast (≥ 4,5:1; groot ≥ 3:1; incl. opacity en arcering),
 *   veld- en stippelranden (≥ 3:1), aanraakdoelen (≥ 44 px), lettergrootte (≥ 14 px), overloop en afkappen;
 * - toetsenbord op 390 en 1440: volledige Tab-doorloop, ring aanwezig en ≥ 3:1, niet bedekt door kop/ondernavigatie;
 * - Peil-semantiek: groen alleen voor gemeten en goed, onbekend/verouderd nooit groen, status nooit alleen kleur;
 * - NL-microcopy tegen de Peil-woordenlijst (§11).
 * Schermafdrukken en ruwe metingen gaan naar review/uit/ (niet in Git); de samenvatting maakt review/samenvat.mjs.
 *
 * Start: zie review/README.md (`make web-review`).
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync, existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { ADMIN_STATE, KIND, VIEWER, control, p1State, setNas } from "../e2e/helpers";
import { kostenMeting } from "../tests/unit/fixtures/kosten";

const UIT = path.join(__dirname, "uit");
const INIT = path.join(__dirname, "in-pagina.js");
const AUTH = path.join(__dirname, "uit", ".auth");
const WIDTHS = (process.env.PEIL_REVIEW_BREEDTES ?? "320,360,390,768,1024,1440").split(",").map(Number);
const THEMES = ["licht", "donker"] as const;
const FOCUS_WIDTHS = new Set([390, 1440]);
const ALLEEN = process.env.PEIL_REVIEW_ALLEEN ? new RegExp(process.env.PEIL_REVIEW_ALLEEN) : null;
const EXECUTOR_URL = process.env.PEIL_REVIEW_EXECUTOR_URL ?? "";
// Optioneel een ander systeemlettertype afdwingen (bv. "DejaVu Sans", het brede standaardlettertype van Ubuntu-CI),
// om reflow te meten met een breder lettertype dan lokaal (Peil gebruikt het systeemfont: Roboto, Segoe UI, DejaVu …).
const LETTER = process.env.PEIL_REVIEW_LETTER ?? "";
const LETTER_SCRIPT = LETTER
  ? `document.addEventListener("DOMContentLoaded",()=>{const s=document.createElement("style");s.textContent=':root:root{--font-sans:${JSON.stringify(LETTER).slice(1, -1)},sans-serif !important}';document.head.appendChild(s);});`
  : "";

type Rol = "beheerder" | "kijker" | "kind" | "anoniem";
interface Scherm {
  naam: string;
  rol: Rol;
  pad: string | (() => string | null);
  /** Wacht op dit element in plaats van een h1 (statuspagina van de executor, offlinepagina). */
  klaar?: string;
  /** Extern adres (executor-statuspagina) i.p.v. de Hub. */
  extern?: boolean;
  /** Interactie vóór de meting (menu open, fout tonen, …). */
  voor?: (page: Page) => Promise<void>;
}

const appId = () => p1State().app_id ?? null;
const incidentId = () => p1State().incident_id ?? null;
const actieId = () => p1State().actie_id ?? null;

const SCHERMEN: Scherm[] = [
  // Beheerder: alle schermen uit 08_UI + P1 + contract 1.2
  { naam: "home", rol: "beheerder", pad: "/" },
  { naam: "server", rol: "beheerder", pad: "/server" },
  { naam: "server-metrieken", rol: "beheerder", pad: "/server/metrieken" },
  { naam: "server-meetdekking", rol: "beheerder", pad: "/server/meetdekking" },
  { naam: "server-logs", rol: "beheerder", pad: "/server/logs" },
  { naam: "apps", rol: "beheerder", pad: "/apps" },
  { naam: "app-status", rol: "beheerder", pad: () => (appId() ? `/apps/${appId()}` : null) },
  { naam: "app-metrieken", rol: "beheerder", pad: () => (appId() ? `/apps/${appId()}?tab=metrieken` : null) },
  { naam: "app-logs", rol: "beheerder", pad: () => (appId() ? `/apps/${appId()}?tab=logs` : null) },
  { naam: "app-versies", rol: "beheerder", pad: () => (appId() ? `/apps/${appId()}?tab=versies` : null) },
  { naam: "app-acties", rol: "beheerder", pad: () => (appId() ? `/apps/${appId()}?tab=acties` : null) },
  { naam: "appstore", rol: "beheerder", pad: "/apps/catalogus" },
  { naam: "app-installeren", rol: "beheerder", pad: "/apps/installeren" },
  { naam: "problemen", rol: "beheerder", pad: "/problemen" },
  { naam: "probleem-detail", rol: "beheerder", pad: () => (incidentId() ? `/problemen/${incidentId()}` : null) },
  { naam: "backups", rol: "beheerder", pad: "/backups" },
  ...["herstelpunten", "extern", "hersteltests", "rampenscenarios"].map(deel => ({ naam: `backups-${deel}`, rol: "beheerder" as const, pad: `/backups/${deel}` })),
  { naam: "kijker-hersteltests", rol: "kijker", pad: "/backups/hersteltests" },
  { naam: "goedkeuringen", rol: "beheerder", pad: "/goedkeuringen" },
  { naam: "goedkeuring-r2", rol: "beheerder", pad: () => (actieId() ? `/goedkeuringen/${actieId()}` : null) },
  { naam: "risicobeleid", rol: "beheerder", pad: "/goedkeuringen/beleid" },
  { naam: "onboarding", rol: "beheerder", pad: "/onboarding" },
  { naam: "besluit-D02", rol: "beheerder", pad: "/onboarding/besluit/D02" },
  { naam: "besluit-D03", rol: "beheerder", pad: "/onboarding/besluit/D03" },
  { naam: "besluit-D10", rol: "beheerder", pad: "/onboarding/besluit/D10" },
  { naam: "besluit-D17", rol: "beheerder", pad: "/onboarding/besluit/D17" },
  { naam: "truenas", rol: "beheerder", pad: "/onboarding/truenas" },
  { naam: "executor-koppelen", rol: "beheerder", pad: "/onboarding/executor" },
  { naam: "instellingen", rol: "beheerder", pad: "/instellingen" },
  { naam: "instellingen-account", rol: "beheerder", pad: "/instellingen/account" },
  { naam: "instellingen-toegang", rol: "beheerder", pad: "/instellingen/toegang" },
  { naam: "noodaccount", rol: "beheerder", pad: "/instellingen/noodaccount" },
  { naam: "diensten", rol: "beheerder", pad: "/instellingen/diensten" },
  { naam: "instellingen-monitoring", rol: "beheerder", pad: "/instellingen/monitoring" },
  { naam: "instellingen-apparaat", rol: "beheerder", pad: "/instellingen/apparaat" },
  { naam: "instellingen-audit", rol: "beheerder", pad: "/instellingen/audit" },
  { naam: "instellingen-over", rol: "beheerder", pad: "/instellingen/over" },
  { naam: "meer", rol: "beheerder", pad: "/meer" },
  { naam: "ai", rol: "beheerder", pad: "/ai" },
  { naam: "ai-chat", rol: "beheerder", pad: "/ai/chat" },
  { naam: "ai-chat-incident", rol: "beheerder", pad: () => (incidentId() ? `/ai/chat?incident=${incidentId()}` : null) },
  { naam: "ai-veiligheid", rol: "beheerder", pad: "/ai/veiligheid" },
  { naam: "ai-aanbevelingen", rol: "beheerder", pad: "/ai/aanbevelingen" },
  { naam: "ai-incidentfeedback", rol: "beheerder", pad: () => (incidentId() ? `/ai/aanbevelingen?incident=${incidentId()}` : null) },
  { naam: "ai-automatiseringsvoorstellen", rol: "beheerder", pad: "/ai/automatiseringsvoorstellen" },
  { naam: "media", rol: "beheerder", pad: "/media" },
  // S-G4-32: sectie Jelly Leon met een nagebouwde koppeling; zonder mock staat ze op "niet gekoppeld" (regel hierboven).
  ...(["gevuld", "leeg", "onbekend", "verouderd", "fout"] as const).map((toestand) => ({
    naam: "media-jelly-" + toestand, rol: "beheerder" as const, pad: "/media",
    voor: async (page: Page) => {
      const leeg = { status: "unknown", observed_at: null, reason_code: null };
      const koppeling = { id: "22222222-2222-4222-8222-222222222222", app_id: "jelly-leon", catalog_app_id: "33333333-3333-4333-8333-333333333333",
        basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: leeg, gezondheid: leeg };
      await page.route("**/api/v1/adapterkoppelingen?*", (route) => route.fulfill({ json: { items: [koppeling], next_cursor: null } }));
      await page.route("**/api/v1/adapterkoppelingen/*/jelly-leon/items?*", (route) => {
        if (toestand === "fout") return route.fulfill({ status: 502, json: { code: "source_unavailable", message: "De Hub kon de gegevens niet veilig lezen." } });
        const type = new URL(route.request().url()).searchParams.get("type") ?? "";
        const velden: Record<string, Record<string, unknown>> = { watch_together_stats: { active_groups: 2, participants: 5, followers: 1, vpn_participants: 2, external_participants: 1, transcoding_participants: 1, p95_drift_ms_24h: 120, laggard_events_24h: 3, decorator_active: true, decorator_status: "healthy" }, recommender_status: { id: "recommendations", status: "healthy", reason_code: null, model: { trained_at: "2026-12-07T03:00:00Z", items: 120, users_warm: "lt_3", users_cold: 4, last_rebuild_ms: 800, pss_delta_mib: null }, embeddings: { mode: "off", status: "off", model_name: null }, libraries_without_order: 2, last_evaluation: { run_id: "eval-20261206120000-0a1b2c3d", dataset: "local_holdout", finished_at: "2026-12-06T12:00:00Z", ndcg10: 0.4123, recall10: 0.3, baseline_best_ndcg10: 0.35, users: "lt_3", claim: "niet_aangetoond" } },
          quality_summary: { id: "totaal", observed_at: "2026-12-06T12:00:00Z", files_known: 10, validation: "niet_gevalideerd_nas", open: { hoog: 2, middel: 1, aanwijzing: 0, onbekend: 0 }, coverage: { level0_pct: 100, level1_pct: 50, level1_5_pct: 20, level2_pct: 10, level3_pct: 0 } }, playback_stats: { id: "o_" + "d".repeat(32), device_class: "tv", role: "stock_native", window: "24h", sessies: 10, actief: 2, direct_play: 6, direct_stream: 1, transcodes: 3, hardware_transcodes: 1 }, gpu_lane: { id: "a310_class", topologie: "two_gpu", live: 1, mediaguard: 0, capaciteit: 3, stand: "ok" }, segment_coverage: { id: "o_" + "a".repeat(32), library_id: "o_" + "a".repeat(32), episodes: 80, with_intro: 60, with_outro: 40, with_recap: 5, review_open: 7, backlog: 12, backlog_estimate_days: 2.5, backlog_estimate_kind: "schatting", publication: "shadow", last_run_utc: "2026-12-06T03:00:00Z" } };
        const tijd = new Date(Date.now() - (toestand === "verouderd" ? 20 * 60_000 : 60_000)).toISOString();
        const meting = toestand === "onbekend" ? { status: "unknown", observed_at: null, reason_code: "meettijd_onbekend" } : { status: "healthy", observed_at: tijd, reason_code: null };
        const nul = { ...velden.watch_together_stats, active_groups: 0, participants: 0, followers: 0, vpn_participants: 0, external_participants: 0, transcoding_participants: 0, p95_drift_ms_24h: null };
        const nulKwaliteit = { ...velden.quality_summary, open: { hoog: 0, middel: 0, aanwijzing: 0, onbekend: 0 } };
        const items = toestand === "leeg" && ["segment_coverage", "playback_stats", "gpu_lane", "recommender_status"].includes(type) ? [] : toestand === "leeg" && type === "quality_summary" ? [nulKwaliteit] : [toestand === "leeg" && type === "watch_together_stats" ? nul : velden[type]];
        return route.fulfill({ json: { type, items, next_cursor: null, meting } });
      });
      // S-P5-62: kaart Nederlandse ondertitels; in "verouderd" meldt de motor "onbereikbaar" (badge Beperkt), in "leeg" geen stand.
      await page.route("**/api/v1/adapterkoppelingen/*/jelly-leon/ondertitels", (route) => {
        if (toestand === "fout") return route.fulfill({ status: 502, json: { code: "source_unavailable", message: "De Hub kon de gegevens niet veilig lezen." } });
        const tijd = new Date(Date.now() - (toestand === "verouderd" ? 20 * 60_000 : 60_000)).toISOString();
        const meting = toestand === "onbekend" ? { status: "unknown", observed_at: null, reason_code: "meettijd_onbekend" } : { status: "healthy", observed_at: tijd, reason_code: null };
        const leeg = toestand === "leeg";
        return route.fulfill({ json: {
          dekking: leeg ? null : { total: 150, with_nl: 80, without_nl: 55, unknown: 15, measured_at: "2026-12-06T03:00:00Z", bibliotheken: 2 },
          beoordeling: { wacht: leeg ? 0 : 3, vertalingen: leeg ? 0 : 250 },
          motor: leeg ? { stand: "onbekend", motor: null, gemeld_op: null, reden: "geen_melding" } : { stand: toestand === "verouderd" ? "onbereikbaar" : "uit", motor: "mt_app", gemeld_op: "2026-12-06T10:00:00Z", reden: null },
          meting,
        } });
      });
      await page.reload(); // de eerste lezing liep zonder mock
      await expect(page.getByTestId("jelly-mediakwaliteit")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
      await expect(page.getByTestId("jelly-intro-aftiteling")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
      await expect(page.getByTestId("jelly-ondertitels")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
      await expect(page.getByTestId("jelly-watch-together")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
      // S-G4-37: Afspelen (H1) en GPU-banen (H2) volgen dezelfde toestanden.
      await expect(page.getByTestId("jelly-afspelen")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
      await expect(page.getByTestId("jelly-gpu-banen")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
      // S-G4-34: Aanbevelingen (H-1) volgt dezelfde toestanden.
      await expect(page.getByTestId("jelly-aanbevelingen")).toHaveAttribute("data-staat", { fout: "fout", onbekend: "onbekend", verouderd: "verouderd", gevuld: "gevuld", leeg: "leeg" }[toestand]);
    },
  })),
  // S-G4-37: scherm Apparaten (Jelly Leon) (H3); alleen aantallen per klasse en rol, deeplink voor de beheerder.
  ...(["gevuld", "leeg", "onbekend", "verouderd", "fout"] as const).map((toestand) => ({
    naam: "media-apparaten-" + toestand, rol: "beheerder" as const, pad: "/media/apparaten",
    voor: async (page: Page) => {
      const leeg = { status: "unknown", observed_at: null, reason_code: null };
      const koppeling = { id: "22222222-2222-4222-8222-222222222222", app_id: "jelly-leon", catalog_app_id: "33333333-3333-4333-8333-333333333333",
        basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: leeg, gezondheid: leeg };
      await page.route("**/api/v1/adapterkoppelingen?*", (route) => route.fulfill({ json: { items: [koppeling], next_cursor: null } }));
      await page.route("**/api/v1/adapterkoppelingen/*/jelly-leon/items?*", (route) => {
        if (toestand === "fout") return route.fulfill({ status: 403, json: { code: "forbidden", message: "De plugin weigert deze leestoegang.", trace_id: "tr-review-37" } });
        const tijd = new Date(Date.now() - (toestand === "verouderd" ? 20 * 60_000 : 60_000)).toISOString();
        const meting = toestand === "onbekend" ? { status: "unknown", observed_at: null, reason_code: "meettijd_onbekend" } : { status: "healthy", observed_at: tijd, reason_code: null };
        const rijen = toestand === "leeg" ? [] : [{ id: "o_" + "c".repeat(32), device_class: "tv", role: "jelly_leon_app", devices: 3, inactive: 1 }, { id: "o_" + "e".repeat(32), device_class: "browser", role: "jelly_leon_web", devices: 5, inactive: 0 }];
        return route.fulfill({ json: { type: "device", items: rijen, next_cursor: null, meting } });
      });
      await page.reload();
      await expect(page.getByTestId("apparaten-installatie")).toHaveAttribute("data-staat", toestand);
    },
  })),
  // S-G4-34: scherm Aanbevelingen (Jelly Leon) (H-2); grafiek, redencodes en dekkingsmatrix, alleen lezen.
  ...(["gevuld", "leeg", "onbekend", "verouderd", "fout", "niet-gekoppeld", "module-uit"] as const).map((toestand) => ({
    naam: "media-aanbevelingen-" + toestand, rol: "beheerder" as const, pad: "/media/aanbevelingen",
    voor: async (page: Page) => {
      const leeg = { status: "unknown", observed_at: null, reason_code: null };
      const koppeling = { id: "22222222-2222-4222-8222-222222222222", app_id: "jelly-leon", catalog_app_id: "33333333-3333-4333-8333-333333333333",
        basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: leeg, gezondheid: leeg };
      await page.route("**/api/v1/adapterkoppelingen?*", (route) => route.fulfill({ json: { items: [koppeling], next_cursor: null } }));
      await page.route("**/api/v1/adapterkoppelingen/*/jelly-leon/items?*", (route) => {
        if (toestand === "fout") return route.fulfill({ status: 403, json: { code: "forbidden", message: "De plugin weigert deze leestoegang.", trace_id: "tr-review-34" } });
        if (toestand === "niet-gekoppeld") return route.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
        if (toestand === "module-uit") return route.fulfill({ status: 501, json: { code: "capability_unavailable", message: "Deze functie is niet beschikbaar in de plugin." } });
        const type = new URL(route.request().url()).searchParams.get("type") ?? "";
        const tijd = new Date(Date.now() - (toestand === "verouderd" ? 20 * 60_000 : 60_000)).toISOString();
        const meting = toestand === "onbekend" ? { status: "unknown", observed_at: null, reason_code: "meettijd_onbekend" } : { status: "healthy", observed_at: tijd, reason_code: null };
        const run = (dag: string, ndcg: number) => ({ id: `eval-2026120${dag}120000-0a1b2c3d`, run_id: `eval-2026120${dag}120000-0a1b2c3d`, dataset: "local_holdout", finished_at: `2026-12-0${dag}T12:00:00Z`, ndcg10: ndcg, recall10: 0.3, baseline_best_ndcg10: 0.35, users: "lt_3", claim: "niet_aangetoond" });
        const status = { id: "recommendations", status: "degraded", reason_code: "provider_order_not_first", model: { trained_at: "2026-12-07T03:00:00Z", items: 120, users_warm: "lt_3", users_cold: 4, last_rebuild_ms: 800, pss_delta_mib: null }, embeddings: { mode: "off", status: "off", model_name: null }, libraries_without_order: 2, last_evaluation: run("6", 0.41) };
        const rijen: Record<string, unknown[]> = {
          recommender_status: toestand === "leeg" ? [] : [status],
          recommender_evaluation: toestand === "leeg" ? [] : [run("2", 0.3), run("4", 0.36), run("6", 0.41)],
          backups: [{ id: "recommendations", observed_at: tijd, opslag_bytes: 2048, migratiekopieen: 1, dekking: "onbekend" }],
        };
        return route.fulfill({ json: { type, items: rijen[type] ?? [], next_cursor: null, meting } });
      });
      await page.reload();
      const staat = { gevuld: "gevuld", leeg: "leeg", onbekend: "onbekend", verouderd: "verouderd", fout: "fout", "niet-gekoppeld": "niet_gekoppeld", "module-uit": "niet_beschikbaar" }[toestand];
      await expect(page.getByTestId("aanbevelingen-installatie")).toHaveAttribute("data-staat", staat);
    },
  })),
  // S-G4-36: problemen-inbox met bewijs (H2) en het geblokkeerde herstel (H3), en de kaart zonder pin (409) en met module uit (501).
  ...(["inbox", "zonder-pin", "module-uit"] as const).map((variant) => ({
    naam: "media-mediakwaliteit-" + variant, rol: "beheerder" as const, pad: "/media",
    voor: async (page: Page) => {
      const leeg = { status: "unknown", observed_at: null, reason_code: null };
      const koppeling = { id: "22222222-2222-4222-8222-222222222222", app_id: "jelly-leon", catalog_app_id: "33333333-3333-4333-8333-333333333333",
        basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: leeg, gezondheid: leeg };
      const fid = "o_" + "b".repeat(32);
      await page.route("**/api/v1/adapterkoppelingen?*", (route) => route.fulfill({ json: { items: [koppeling], next_cursor: null } }));
      await page.route("**/api/v1/adapterkoppelingen/*/jelly-leon/evidence/*", (route) => route.fulfill({ json: { id: fid, windows: [{ start_s: 10, end_s: 12.5 }], measurements: { offset_s: 1.5 }, detector: { name: "quality.1", version: "1", thresholds: { stil_db: -50 } }, verification: { reproduced: true, runs: 2 } } }));
      await page.route("**/api/v1/adapterkoppelingen/*/jelly-leon/items?*", (route) => {
        const type = new URL(route.request().url()).searchParams.get("type") ?? "";
        if (type !== "quality_summary" && type !== "quality_finding") return route.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
        if (variant === "zonder-pin") return route.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
        if (variant === "module-uit") return route.fulfill({ status: 501, json: { code: "capability_unavailable", message: "Deze functie is niet beschikbaar in de plugin." } });
        const meting = { status: "healthy", observed_at: new Date(Date.now() - 60_000).toISOString(), reason_code: null };
        const item = type === "quality_summary" ? { id: "totaal", observed_at: meting.observed_at, files_known: 10, validation: "niet_gevalideerd_nas", open: { hoog: 2, middel: 1, aanwijzing: 0, onbekend: 0 }, coverage: { level0_pct: 100, level1_pct: 50, level1_5_pct: 20, level2_pct: 10, level3_pct: 0 } }
          : { id: fid, finding_id: fid, type: "storage_read_error", category: "opslag", severity: "hoog", status: "open", coverage_level: "1", reason_code: null, ranges: [], verification: { reproduced: true, runs: 2 }, has_evidence: true };
        return route.fulfill({ json: { type, items: [item], next_cursor: null, meting } });
      });
      await page.reload();
      await expect(page.getByTestId("jelly-mediakwaliteit")).toHaveAttribute("data-staat", { inbox: "gevuld", "zonder-pin": "onbekend", "module-uit": "niet_beschikbaar" }[variant]);
      if (variant === "inbox") {
        await page.getByTestId("mk-bekijk").click();
        await page.getByTestId("bewijs-toon").click();
        await expect(page.getByTestId("bewijs-paneel")).toBeVisible();
        await page.evaluate(() => window.scrollTo(0, 0)); // geen knop onder de vaste kop meten
      }
    },
  })),
  { naam: "huis", rol: "beheerder", pad: "/huis" },
  { naam: "netwerk", rol: "beheerder", pad: "/netwerk" },
  { naam: "automatisering", rol: "beheerder", pad: "/automatisering" },
  ...["detail", "testmodus", "eventtypen", "historie", "versies"].map(deel => ({ naam: `automatisering-${deel}`, rol: "beheerder" as const, pad: `/automatisering/${deel}` })),
  { naam: "kosten", rol: "beheerder", pad: "/kosten", klaar: "#budgetgrens" },
  ...(["bezig", "fout", "verouderd", "gevuld"] as const).map((toestand) => ({
    naam: "kosten-" + toestand, rol: "beheerder" as const, pad: "/kosten",
    voor: async (page: Page) => {
      await page.route("**/api/v1/kosten?*", async (route) => {
        if (toestand === "bezig") return;
        if (toestand === "fout") return route.fulfill({ status: 503, json: { code: "unavailable", message: "De energiebron is niet bereikbaar." } });
        const data = kostenMeting();
        data.meterrol = "airco_outdoor";
        if (toestand === "verouderd") {
          for (const cijfer of [data.totaal.verbruik, data.totaal.stroomkosten])
            Object.assign(cijfer, { measurement_quality: "unknown", waarde: null, aanname: null, reden: "meting_verouderd" });
        }
        return route.fulfill({ json: data });
      });
      await page.getByLabel("Datum", { exact: true }).fill("2026-10-25");
      await page.getByLabel("Meter", { exact: true }).selectOption("airco_outdoor");
      if (toestand === "bezig") await expect(page.getByText("Kosten ophalen…", { exact: true })).toBeAttached();
      else if (toestand === "fout") await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
      else {
        await expect(page.getByRole("heading", { name: "Buitenunit (gedeeld)" })).toBeVisible();
        await page.getByText("Toon als tabel", { exact: true }).click();
        if (toestand === "verouderd") await expect(page.getByText("Verouderde gegevens")).toBeVisible();
      }
    },
  })),
  // S-P5-57: zoeken met antwoordkaart (nagebootste zoekdienst; zonder mock is de dienst niet gekoppeld = onbekend).
  { naam: "zoeken", rol: "beheerder", pad: "/zoeken" },
  ...(["onbekend", "gevuld", "antwoord-uit", "weet-niet"] as const).map((toestand) => ({
    naam: "zoeken-" + toestand, rol: "beheerder" as const, pad: "/zoeken",
    voor: async (page: Page) => {
      const bron = { id: "11111111-1111-4111-8111-111111111111", naam: "Gezinsmap", soort: "files" };
      const item = (n: number, titel: string) => ({ chunk_id: `c${n}`, bron, titel, fragment: `Over de «draak» ${n}.`,
        bron_gewijzigd: "2026-11-01T09:00:00Z", laatst_geindexeerd: "2026-11-28T09:00:00Z",
        zichtbaar_omdat: { uitleg_nl: "Gedeeld met het gezin." } });
      if (toestand !== "onbekend") {
        await page.route("**/api/v1/zoeken?*", (route) => route.fulfill({ json: { status: "ok", resultaat: {
          items: [item(1, "Draken"), item(2, "Notitie")], totaal: 4, next_cursor: "verder", observed_at: new Date().toISOString(),
          fragment_markering: { start: "«", eind: "»" } } } }));
        await page.route("**/api/v1/zoeken/antwoord?*", (route) => route.fulfill({ json: { status: "ok", resultaat: {
          passages: [{ ...item(1, "Draken"), id: "P1" }],
          onzekerheid: { niveau: "laag", uitleg_nl: "Eén passage dekt het antwoord." },
          antwoord: toestand === "gevuld" ? { status: "beschikbaar", tekst: "Draken vliegen boven de map [P1].", citaten: ["P1"] }
            : toestand === "antwoord-uit" ? { status: "capability_unavailable", tekst: null, melding_nl: "Er is geen lokale taalmodel-app ingesteld." }
              : { status: "bron_ontbreekt", tekst: null, melding_nl: "Geen passage dekt het antwoord." } } } }));
      }
      await page.getByLabel("Zoekvraag").fill("draak");
      await page.getByRole("main").getByRole("button", { name: "Zoeken", exact: true }).click();
      await expect(page.getByTestId("antwoordkaart").getByText(/Antwoord zoeken/)).toHaveCount(0);
      await expect(page.getByTestId("zoekresultaten").getByText(/Zoeken…/)).toHaveCount(0);
    },
  })),
  { naam: "niet-gevonden", rol: "beheerder", pad: "/bestaat-niet" },
  {
    naam: "gebruikersmenu-open",
    rol: "beheerder",
    pad: "/",
    voor: async (page) => {
      await page.getByTestId("gebruikersmenu").click();
      await expect(page.getByRole("menu")).toBeVisible();
    },
  },
  // Kijker: rolmeldingen en uitgeschakelde bediening
  { naam: "kijker-home", rol: "kijker", pad: "/" },
  { naam: "kijker-toegang", rol: "kijker", pad: "/instellingen/toegang" },
  { naam: "kijker-besluit-D03", rol: "kijker", pad: "/onboarding/besluit/D03" },
  { naam: "kijker-diensten", rol: "kijker", pad: "/instellingen/diensten" },
  { naam: "kijker-goedkeuring", rol: "kijker", pad: () => (actieId() ? `/goedkeuringen/${actieId()}` : null) },
  // Kind (O-05): eigen schil Home · Kijken · Zoeken · Ik en een kindvriendelijke 403
  { naam: "kind-home", rol: "kind", pad: "/" },
  { naam: "kind-kijken", rol: "kind", pad: "/kijken" },
  { naam: "kind-zoeken", rol: "kind", pad: "/zoeken" },
  { naam: "kind-ik", rol: "kind", pad: "/ik" },
  { naam: "kind-403", rol: "kind", pad: "/server" },
  // Niet aangemeld
  { naam: "inloggen", rol: "anoniem", pad: "/inloggen" },
  {
    naam: "inloggen-fout",
    rol: "anoniem",
    pad: "/inloggen",
    voor: async (page) => {
      await page.getByLabel("Gebruikersnaam").fill("iemand");
      await page.getByLabel("Wachtwoord").fill("Fout-Wachtwoord-123456");
      await page.getByRole("button", { name: "Inloggen" }).click();
      await expect(page.getByTestId("error-panel")).toBeVisible();
    },
  },
  { naam: "noodlogin", rol: "anoniem", pad: "/inloggen/nood" },
  { naam: "eerste-start-afgerond", rol: "anoniem", pad: "/eerste-start" },
  // Executor-statuspagina (Peil-sjabloon, HTML zonder JS)
  ...(EXECUTOR_URL
    ? ([
        { naam: "executor-statuspagina", rol: "anoniem", pad: EXECUTOR_URL + "/", extern: true, klaar: "h1" },
        {
          naam: "executor-statuspagina-fout",
          rol: "anoniem",
          pad: EXECUTOR_URL + "/",
          extern: true,
          klaar: "h1",
          voor: async (page: Page) => {
            await page.locator("#hub").fill("http://127.0.0.1:1");
            await page.locator("#koppelcode").fill("AAAA");
            await page.locator("#vingerafdruk").fill("XXXX");
            await page.getByRole("button", { name: /Koppelen/ }).click();
            await page.waitForLoadState("load");
          },
        },
      ] satisfies Scherm[])
    : []),
];

interface Meting {
  scherm: string;
  breedte: number;
  thema: string;
  pad: string;
  h1?: string[];
  [k: string]: unknown;
}

async function wachtKlaar(page: Page, s: Scherm): Promise<void> {
  if (s.klaar) {
    await expect(page.locator(s.klaar).first()).toBeVisible();
  } else {
    await expect(page.locator("main h1").first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Aanmelding controleren…")).toHaveCount(0);
    // CI-runners zijn trager (drie browsers + API + worker op 4 vCPU): ruim wachten op het laden.
    await expect(page.getByTestId("loading")).toHaveCount(0, { timeout: 60_000 });
  }
  await page.evaluate(() => document.fonts.ready);
}

async function zetThema(page: Page, s: Scherm, thema: "licht" | "donker"): Promise<void> {
  if (s.extern) {
    // De statuspagina volgt prefers-color-scheme (geen JS).
    await page.emulateMedia({ colorScheme: thema === "donker" ? "dark" : "light", reducedMotion: "reduce" });
  } else {
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme: thema === "donker" ? "dark" : "light" });
    await page.evaluate((t) => {
      localStorage.setItem("hub-thema", t);
      window.dispatchEvent(new Event("hub-thema-gewijzigd"));
    }, thema);
    await expect(page.locator("html")).toHaveAttribute("data-theme", thema === "donker" ? "dark" : "light");
  }
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r(null)))));
  // Kleurovergangen (ook 0,01 ms bij reduced motion) lopen een paar frames na: pas daarna meten.
  await page.waitForTimeout(300);
}

async function focusDoorloop(page: Page, toetsDatasets: boolean): Promise<Record<string, unknown>> {
  const stappen: Record<string, unknown>[] = [];
  for (let i = 0; i < 220; i++) {
    await page.keyboard.press("Tab");
    let f = (await page.evaluate(() => (window as unknown as { __peil: { focus: () => unknown } }).__peil.focus())) as Record<string, number | string | boolean> | null;
    if (f && (f.ost === "none" || Number(f.ow) === 0 || Number(f.ringR) < 3)) {
      await page.waitForTimeout(250);
      f = (await page.evaluate(() => (window as unknown as { __peil: { focus: () => unknown } }).__peil.focus())) as typeof f;
    }
    if (!f) break;
    stappen.push(f);
    if (stappen.length > 3 && f.desc === stappen[0]!.desc) break;
  }
  if (toetsDatasets) {
    const datasets = stappen.find(stap => stap.regio === "Datasets");
    expect(datasets, "Tab bereikt Datasets op het offline serverscherm").toBeDefined();
    expect(datasets, "De hele datasettabel en haar focusring blijven zichtbaar").toMatchObject({
      inViewport: 5, zichtbaarPt: 5, geknipt: false,
    });
  }
  const s = stappen as { desc: string; ow: number; ost: string; ringR: number; bs: string; inViewport: number; zichtbaarPt: number; geknipt: boolean; rTop: number; rBottom: number; w: number; h: number }[];
  return {
    aantal: s.length,
    eerste: s[0]?.desc,
    zonderRing: [...new Set(s.filter((f) => !(f.ost !== "none" && f.ow > 0)).map((f) => f.desc))],
    zwak: [...new Set(s.filter((f) => f.ow > 0 && f.ringR < 3).map((f) => `${f.desc} ${f.ringR}`))],
    bedekt: [...new Set(s.filter((f) => f.inViewport > 0 && f.zichtbaarPt === 0).map((f) => `${f.desc} top=${f.rTop} bottom=${f.rBottom}`))],
    deelsBedekt: [...new Set(s.filter((f) => f.inViewport > 0 && f.zichtbaarPt > 0 && f.zichtbaarPt < f.inViewport && f.zichtbaarPt < 3).map((f) => `${f.desc} ${f.zichtbaarPt}/${f.inViewport}`))],
    geknipt: [...new Set(s.filter((f) => f.geknipt).map((f) => f.desc))],
    ringMin: s.filter((f) => f.ow > 0).reduce((m, f) => Math.min(m, f.ringR), 99),
  };
}

async function axe(page: Page): Promise<unknown[]> {
  const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  return res.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, voorbeeld: v.nodes.slice(0, 3).map((x) => `${x.target.join(" ")} :: ${(x.failureSummary ?? "").split("\n").slice(1, 2).join("")}`) }));
}

async function inlog(browser: Browser, gebruiker: { username: string; password: string }, bestand: string): Promise<void> {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  await p.goto("/inloggen");
  await p.getByLabel("Gebruikersnaam").fill(gebruiker.username);
  await p.getByLabel("Wachtwoord").fill(gebruiker.password);
  await p.getByRole("button", { name: "Inloggen" }).click();
  await expect(p).not.toHaveURL(/\/inloggen/);
  await expect(p.locator("main h1").first()).toBeVisible();
  await expect(p.getByText("Aanmelding controleren…")).toHaveCount(0);
  await ctx.storageState({ path: bestand });
  await ctx.close();
}

test.describe.configure({ mode: "parallel" });

let werker = 0;

// Kijker en kind maakt review/00-gebruikers.spec.ts één keer aan (vóór de parallelle breedtes: gelijktijdig
// aanmaken gaf een UniqueViolation/500 in de API). Hier logt elke werker alleen zelf in.
test.beforeAll(async ({ browser }, info) => {
  werker = info.workerIndex;
  mkdirSync(AUTH, { recursive: true });
  await inlog(browser, VIEWER, path.join(AUTH, `kijker-${werker}.json`));
  await inlog(browser, KIND, path.join(AUTH, `kind-${werker}.json`));
});

function staat(rol: Rol): string | undefined {
  if (rol === "beheerder") return ADMIN_STATE;
  if (rol === "kijker") return path.join(AUTH, `kijker-${werker}.json`);
  if (rol === "kind") return path.join(AUTH, `kind-${werker}.json`);
  return undefined;
}

async function meetScherm(ctx: BrowserContext, s: Scherm, breedte: number, uit: Meting[], toestand = ""): Promise<void> {
  const pad = typeof s.pad === "function" ? s.pad() : s.pad;
  if (!pad) {
    uit.push({ scherm: s.naam + toestand, breedte, thema: "-", pad: "-", overgeslagen: "geen id uit de opzet" });
    return;
  }
  const page = await ctx.newPage();
  try {
    await page.goto(pad);
    await wachtKlaar(page, s);
    if (s.voor) await s.voor(page);
    for (const thema of THEMES) {
      await zetThema(page, s, thema);
      const m = (await page.evaluate(() => {
        const w = window as unknown as { __peil: Record<string, () => unknown> };
        return { meet: w.__peil.meet!(), semantiek: w.__peil.semantiek!(), structuur: w.__peil.structuur!() };
      })) as { meet: Record<string, unknown> & { tekst: { r: number; rAlt: number; eis: number; dis?: boolean }[] }; semantiek: unknown; structuur: Record<string, unknown> };
      const { tekst, ...rest } = m.meet;
      // Tweede meting met alle uitklapblokken open (contrast, doelen, overloop van de verborgen inhoud).
      const open = (await page.evaluate(async () => {
        const w = window as unknown as { __peil: Record<string, () => unknown> };
        const n = w.__peil.openDetails!() as number;
        if (!n) return null;
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r(null))));
        const res = w.__peil.meet!();
        w.__peil.sluitDetails!();
        return res;
      })) as (Record<string, unknown> & { tekst: { r: number; rAlt: number; eis: number; dis?: boolean }[]; doelen: unknown[]; overloop: number }) | null;
      const run: Meting = {
        scherm: s.naam + toestand,
        breedte,
        thema,
        pad,
        ...rest,
        tekstFout: tekst.filter((x) => x.r < x.eis || x.rAlt < x.eis),
        uitgeklapt: open
          ? { tekstFout: open.tekst.filter((x) => x.r < x.eis || x.rAlt < x.eis), doelen: open.doelen, overloop: open.overloop, kleinFont: open.kleinFont, afgekapt: open.afgekapt }
          : null,
        tekstOnder7: tekst.filter((x) => !x.dis && Math.min(x.r, x.rAlt) < 7).length,
        tekstMin: tekst.filter((x) => !x.dis).reduce((mm, x) => Math.min(mm, x.r, x.rAlt), 99),
        aantalTekst: tekst.length,
        semantiek: m.semantiek,
        structuur: m.structuur,
        axe: await axe(page),
      };
      if (thema === "licht" && (breedte === 390 || breedte === 1440)) {
        run.woorden = await page.evaluate(() => (window as unknown as { __peil: { woorden: () => unknown } }).__peil.woorden());
        run.beweging = await page.evaluate(() => (window as unknown as { __peil: { beweging: () => unknown } }).__peil.beweging());
      }
      const dir = path.join(UIT, "shots", String(breedte));
      mkdirSync(dir, { recursive: true });
      if (!s.extern) await page.evaluate(() => document.documentElement.setAttribute("data-afdruk", ""));
      await page.screenshot({ path: path.join(dir, `${s.naam}${toestand}-${thema}.jpg`), fullPage: true, animations: "disabled", type: "jpeg", quality: 70, scale: "css" });
      if (!s.extern) await page.evaluate(() => document.documentElement.removeAttribute("data-afdruk"));
      if (FOCUS_WIDTHS.has(breedte) && !s.voor) {
        // Volledige Tab-doorloop vanaf het begin van de pagina (opnieuw laden; het thema blijft bewaard).
        const f = await ctx.newPage();
        try {
          await f.goto(pad);
          await wachtKlaar(f, s);
          await zetThema(f, s, thema);
          run.focus = await focusDoorloop(f, s.naam === "server" && toestand === "--nas-offline" && breedte === 390);
        } finally {
          await f.close();
        }
      }
      uit.push(run);
    }
  } catch (e) {
    uit.push({ scherm: s.naam + toestand, breedte, thema: "-", pad, fout: String(e).slice(0, 400) });
  } finally {
    await page.close();
  }
}

for (const breedte of WIDTHS) {
  test(`Peil-review ${breedte} px: alle schermen × licht/donker`, async ({ browser }) => {
    test.setTimeout(45 * 60_000);
    const uit: Meting[] = [];
    const contexts = new Map<Rol, BrowserContext>();
    try {
      for (const s of SCHERMEN) {
        if (ALLEEN && !ALLEEN.test(s.naam)) continue;
        let ctx = contexts.get(s.rol);
        if (!ctx) {
          ctx = await browser.newContext({
            storageState: staat(s.rol),
            viewport: { width: breedte, height: breedte < 768 ? 800 : breedte < 1024 ? 1024 : 900 },
            hasTouch: breedte < 1024,
            locale: "nl-NL",
            timezoneId: "Europe/Amsterdam",
          });
          await ctx.addInitScript({ path: INIT });
          if (LETTER_SCRIPT) await ctx.addInitScript({ content: LETTER_SCRIPT });
          contexts.set(s.rol, ctx);
        }
        await meetScherm(ctx, s, breedte, uit);
        // Tussentijds wegschrijven: een afgebroken run verliest niets.
        mkdirSync(UIT, { recursive: true });
        writeFileSync(path.join(UIT, `metingen-${breedte}${ALLEEN ? "-deel" : ""}.json`), JSON.stringify(uit, null, 1));
      }
    } finally {
      for (const c of contexts.values()) await c.close();
    }
    mkdirSync(UIT, { recursive: true });
    writeFileSync(path.join(UIT, `metingen-${breedte}${ALLEEN ? "-deel" : ""}.json`), JSON.stringify(uit, null, 1));
    expect(uit.filter((m) => m.fout).map((m) => `${m.scherm}: ${m.fout}`)).toEqual([]);
  });
}

/** Toestanden: NAS onbereikbaar (verouderd/onbekend, nooit groen) en browser offline. */
test("Peil-review toestanden: NAS offline (verouderd) en browser offline", async ({ browser }) => {
  test.setTimeout(30 * 60_000);
  test.skip(Boolean(ALLEEN) && !ALLEEN!.test("toestand"), "deelrun");
  const uit: Meting[] = [];
  const admin = await browser.newContext({ storageState: ADMIN_STATE, viewport: { width: 1440, height: 900 } });
  const p = await admin.newPage();
  await setNas(false);
  try {
    await p.goto("/server");
    await expect(p.locator("main h1").first()).toBeVisible();
    await p.getByTestId("inventaris-vernieuwen").click();
    await expect(p.getByTestId("vernieuwen-status")).toContainText("niet volledig gelukt", { timeout: 60_000 });
    for (const breedte of WIDTHS) {
      const ctx = await browser.newContext({ storageState: ADMIN_STATE, viewport: { width: breedte, height: 900 }, hasTouch: breedte < 1024, locale: "nl-NL", timezoneId: "Europe/Amsterdam" });
      await ctx.addInitScript({ path: INIT });
      if (LETTER_SCRIPT) await ctx.addInitScript({ content: LETTER_SCRIPT });
      for (const s of [
        { naam: "home", rol: "beheerder", pad: "/" },
        { naam: "server", rol: "beheerder", pad: "/server" },
        { naam: "server-metrieken", rol: "beheerder", pad: "/server/metrieken" },
        { naam: "apps", rol: "beheerder", pad: "/apps" },
      ] satisfies Scherm[])
        await meetScherm(ctx, s, breedte, uit, "--nas-offline");
      await ctx.close();
    }
  } finally {
    await setNas(true);
    await p.goto("/server");
    await expect(p.locator("main h1").first()).toBeVisible();
    await p.getByTestId("inventaris-vernieuwen").click();
    await expect(p.getByTestId("vernieuwen-status")).toHaveText("Inventaris vernieuwd.", { timeout: 60_000 });
    await admin.close();
  }
  // Browser offline: banner + verouderde gegevens; alleen op 390 en 1440 (de banner is één component).
  for (const breedte of [390, 1440]) {
    const ctx = await browser.newContext({ storageState: ADMIN_STATE, viewport: { width: breedte, height: 900 }, hasTouch: breedte < 1024 });
    await ctx.addInitScript({ path: INIT });
    if (LETTER_SCRIPT) await ctx.addInitScript({ content: LETTER_SCRIPT });
    const page = await ctx.newPage();
    await page.goto("/server");
    await expect(page.locator("main h1").first()).toBeVisible();
    await expect(page.getByTestId("loading")).toHaveCount(0, { timeout: 30_000 });
    await ctx.setOffline(true);
    await expect(page.getByTestId("offline-banner")).toBeVisible();
    for (const thema of THEMES) {
      await zetThema(page, { naam: "x", rol: "beheerder", pad: "/" }, thema);
      const m = (await page.evaluate(() => {
        const w = window as unknown as { __peil: Record<string, () => unknown> };
        return { meet: w.__peil.meet!(), semantiek: w.__peil.semantiek!(), structuur: w.__peil.structuur!() };
      })) as { meet: Record<string, unknown> & { tekst: { r: number; rAlt: number; eis: number; dis?: boolean }[] }; semantiek: unknown; structuur: unknown };
      const { tekst, ...rest } = m.meet;
      uit.push({ scherm: "server--browser-offline", breedte, thema, pad: "/server", ...rest, tekstFout: tekst.filter((x) => x.r < x.eis || x.rAlt < x.eis), tekstMin: tekst.filter((x) => !x.dis).reduce((mm, x) => Math.min(mm, x.r, x.rAlt), 99), semantiek: m.semantiek, structuur: m.structuur, axe: await axe(page) });
      const dir = path.join(UIT, "shots", String(breedte));
      mkdirSync(dir, { recursive: true });
      await page.screenshot({ path: path.join(dir, `server--browser-offline-${thema}.jpg`), fullPage: true, type: "jpeg", quality: 70, scale: "css" });
    }
    await ctx.setOffline(false);
    await ctx.close();
  }
  writeFileSync(path.join(UIT, "metingen-toestanden.json"), JSON.stringify(uit, null, 1));
  expect(uit.filter((m) => m.fout).map((m) => `${m.scherm}: ${m.fout}`)).toEqual([]);
});

// Hulp voor de samenvatting: welke opzet-ids waren er (zodat een overgeslagen scherm verklaarbaar is).
test.afterAll(() => {
  const f = path.join(UIT, "opzet.json");
  const stand = existsSync(f) ? JSON.parse(readFileSync(f, "utf8")) : {};
  writeFileSync(f, JSON.stringify({ ...stand, ...p1State(), executor: EXECUTOR_URL || null }, null, 1));
  void control;
});
