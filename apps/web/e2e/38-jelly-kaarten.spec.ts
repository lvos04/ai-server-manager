import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// Alleen de adapterlijst en de Jelly Leon-leesroute zijn gesimuleerd; sessie, schil en navigatie zijn de echte Hub.
const lijst = "**/api/v1/adapterkoppelingen?*";
const items = "**/api/v1/adapterkoppelingen/*/jelly-leon/items?*";
const KAARTEN = ["watch-together", "aanbevelingen", "mediakwaliteit", "afspelen", "intro-aftiteling", "gpu-banen"];
const verbinding = { status: "unknown", observed_at: null, reason_code: null };

function jelly(gezondheid: { status: string; observed_at: string | null; reason_code: string | null } = verbinding) {
  return { id: randomUUID(), app_id: "jelly-leon", catalog_app_id: randomUUID(), basis_url: "https://jelly.example", laatste4: "",
    ingevoerd_op: null, version: 1, verbinding, gezondheid };
}
// Vorm van het item watch_together_stats uit de plugin (BOUWPLAN F1.5): alleen aantallen en vaste woorden.
const WT = { active_groups: 2, participants: 5, followers: 1, vpn_participants: 2, external_participants: 1, transcoding_participants: 1,
  p95_drift_ms_24h: 120, laggard_events_24h: 3, decorator_active: true, decorator_status: "healthy" };
// Vorm van het item segment_coverage uit de plugin (SegmentsModule.Connector): per bibliotheek alleen aantallen en vaste woorden.
const COVERAGE = { id: "o_" + "a".repeat(32), library_id: "o_" + "a".repeat(32), episodes: 80, with_intro: 60, with_outro: 40, with_recap: 5,
  review_open: 7, backlog: 12, backlog_estimate_days: 2.5, backlog_estimate_kind: "schatting", publication: "shadow", last_run_utc: "2026-12-06T03:00:00Z" };
function antwoord(type: string, observedAt: string | null, status = "healthy", reden: string | null = null) {
  const velden: Record<string, Record<string, unknown>> = {
    watch_together_stats: WT, recommender_status: { id: "recommendations", status: "healthy", reason_code: null, model: { trained_at: "2026-12-07T03:00:00Z", items: 120, users_warm: "lt_3", users_cold: 4, last_rebuild_ms: 800, pss_delta_mib: null }, embeddings: { mode: "off", status: "off", model_name: null }, libraries_without_order: 2, last_evaluation: { run_id: "eval-20261206120000-0a1b2c3d", dataset: "local_holdout", finished_at: "2026-12-06T12:00:00Z", ndcg10: 0.4123, recall10: 0.3, baseline_best_ndcg10: 0.35, users: "lt_3", claim: "niet_aangetoond" } }, quality_summary: { id: "totaal", observed_at: null, files_known: 10, validation: "niet_gevalideerd_nas", open: { hoog: 2, middel: 1, aanwijzing: 0, onbekend: 0 }, coverage: { level0_pct: 100, level1_pct: 50, level1_5_pct: 20, level2_pct: 10, level3_pct: 0 } },
    playback_stats: { id: "o_" + "d".repeat(32), device_class: "tv", role: "stock_native", window: "24h", sessies: 10, actief: 4, direct_play: 6, direct_stream: 1, transcodes: 3, hardware_transcodes: 1 },
    gpu_lane: { id: "a310_class", topologie: "two_gpu", live: 1, mediaguard: 0, capaciteit: 3, stand: "ok" }, segment_coverage: COVERAGE,
  };
  return { type, items: [velden[type]], next_cursor: null, meting: { status, observed_at: observedAt, reason_code: reden } };
}
async function toon(page: Page, label: string) {
  await page.goto("/media");
  await ready(page);
  await expectNoHorizontalScroll(page, label);
  await expectAccessible(page, label);
}

test("(a) zonder koppeling: vijf grijze kaarten Onbekend en een verwijzing naar Diensten", async ({ page }) => {
  await page.route(lijst, (r) => r.fulfill({ json: { items: [], next_cursor: null } }));
  await toon(page, "jelly niet gekoppeld");
  const sectie = page.getByTestId("media-jelly");
  await expect(sectie).toContainText("Jelly Leon is niet gekoppeld");
  for (const id of KAARTEN) {
    await expect(page.getByTestId("jelly-" + id)).toHaveAttribute("data-staat", "niet_gekoppeld");
    await expect(page.getByTestId("jelly-" + id)).not.toContainText(/Gezond|gemeten ·|· gemeten/);
  }
  await sectie.getByRole("link", { name: "Naar instellingen voor diensten" }).click();
  await expect(page).toHaveURL(/\/instellingen\/diensten$/);
});

test("gevuld, onbekend en geen toegang: elke toestand staat op zijn kaart, zonder actieknop", async ({ page }) => {
  const nu = new Date();
  const vers = new Date(nu.getTime() - 60_000).toISOString();
  await page.clock.install({ time: nu });
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => {
    const type = new URL(r.request().url()).searchParams.get("type")!;
    if (type === "recommender_status") return r.fulfill({ json: antwoord(type, null, "unknown", "meettijd_onbekend") });
    if (type === "quality_summary") return r.fulfill({ status: 501, json: { code: "capability_unavailable", message: "Deze functie is niet beschikbaar in de plugin." } });
    if (type === "playback_stats") return r.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
    return r.fulfill({ json: antwoord(type, vers) });
  });
  await toon(page, "jelly gevuld");
  await expect(page.getByTestId("jelly-watch-together-waarde")).toContainText("2 actieve groepen · gemeten");
  await expect(page.getByTestId("jelly-intro-aftiteling-waarde")).toContainText("75 % dekking intro · gemeten");
  await expect(page.getByTestId("jelly-aanbevelingen")).toHaveAttribute("data-staat", "onbekend");
  await expect(page.getByTestId("jelly-aanbevelingen")).not.toContainText(/\b120\b/);
  await expect(page.getByTestId("jelly-mediakwaliteit")).toHaveAttribute("data-staat", "niet_beschikbaar");
  await expect(page.getByTestId("jelly-afspelen")).toHaveAttribute("data-staat", "onbekend");
  await expect(page.getByTestId("media-jelly")).toContainText("NIET GEVALIDEERD (echte NAS)");
  await expect(page.getByTestId("media-jelly").getByRole("button")).toHaveCount(0);
});

test("(e) een meting ouder dan vijftien minuten is verouderd met de laatst bekende waarde, nooit actueel", async ({ page }) => {
  const nu = new Date();
  const oud = new Date(nu.getTime() - 20 * 60_000).toISOString();
  await page.clock.install({ time: nu });
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: antwoord(new URL(r.request().url()).searchParams.get("type")!, oud) }));
  await toon(page, "jelly verouderd");
  const kaart = page.getByTestId("jelly-watch-together");
  await expect(kaart).toHaveAttribute("data-staat", "verouderd");
  await expect(kaart).toContainText("Laatst bekend");
  await expect(kaart).toContainText("Verouderd");
  await expect(kaart).not.toContainText("· gemeten");
});

test("Watch Together: aantallen met eenheid, link naar Jelly Leon en verwijzing naar de incidentinbox, zonder actieknop", async ({ page }) => {
  const nu = new Date();
  await page.clock.install({ time: nu });
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: antwoord("watch_together_stats", new Date(nu.getTime() - 60_000).toISOString()) }));
  await toon(page, "watch together gevuld");
  const kaart = page.getByTestId("jelly-watch-together");
  await expect(kaart).toHaveAttribute("data-staat", "gevuld");
  await expect(kaart.getByTestId("wt-deelnemers")).toContainText("5 deelnemers, waarvan 1 volger");
  await expect(kaart.getByTestId("wt-vpn")).toContainText("2 deelnemers");
  await expect(kaart.getByTestId("wt-buiten")).toContainText("1 deelnemers");
  await expect(kaart.getByTestId("wt-transcoderend")).toContainText("1 deelnemers");
  await expect(kaart.getByTestId("wt-p95")).toContainText("120 ms");
  await expect(kaart).toContainText("Jelly Leon-plugin");
  await expect(kaart.getByTestId("wt-openen")).toHaveAttribute("href", "https://jelly.example");
  await expect(kaart.getByTestId("wt-incidenten").getByRole("link")).toHaveAttribute("href", "/problemen");
  await expect(kaart.getByRole("button")).toHaveCount(0);
  await expect(kaart).not.toContainText("v1-overgang");
});

test("Watch Together: nul groepen is leeg en geen groen; een plugin zonder decorator is onbekend", async ({ page }) => {
  const nu = new Date();
  const vers = new Date(nu.getTime() - 60_000).toISOString();
  await page.clock.install({ time: nu });
  const nul = { ...WT, active_groups: 0, participants: 0, followers: 0, vpn_participants: 0, external_participants: 0, transcoding_participants: 0, p95_drift_ms_24h: null };
  let rij: Record<string, unknown> = nul;
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: { ...antwoord("watch_together_stats", vers), items: [rij] } }));
  await toon(page, "watch together leeg");
  const kaart = page.getByTestId("jelly-watch-together");
  await expect(kaart).toHaveAttribute("data-staat", "leeg");
  await expect(kaart).toContainText("Nu geen Watch Together-groepen");
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
  rij = { ...nul, decorator_active: false, decorator_status: "unknown" };
  await page.reload();
  await ready(page);
  await expect(kaart).toHaveAttribute("data-staat", "onbekend");
  await expect(kaart).not.toContainText("Nu geen Watch Together-groepen");
});

test("Watch Together: een antwoord dat de Hub weigert (naam of adres in een veld) is een fout zonder getal; Beperkt noemt de v1-overgang", async ({ page }) => {
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ status: 502, json: { code: "source_unavailable", message: "De Hub kon de gegevens niet veilig lezen.", details: { reason: "bron_privacyveld" } } }));
  await toon(page, "watch together fout");
  const kaart = page.getByTestId("jelly-watch-together");
  await expect(kaart).toHaveAttribute("data-staat", "fout");
  await expect(kaart).toContainText("De Hub kon de gegevens niet veilig lezen.");
  await expect(kaart).not.toContainText(/deelnemers|· gemeten/);
  await page.unroute(lijst);
  await page.unroute(items);
  const vers = new Date(Date.now() - 60_000).toISOString();
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly({ status: "degraded", observed_at: vers, reason_code: null })], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: antwoord("watch_together_stats", vers) }));
  await toon(page, "watch together beperkt");
  await expect(kaart).toContainText("Jelly Leon meldt Beperkt");
  await expect(kaart).toContainText("v1-overgang");
});

test("Intro en aftiteling: dekking, reviewitems, achterstand met 'geschat', bron en een deeplink zonder actieknop", async ({ page }) => {
  const nu = new Date();
  await page.clock.install({ time: nu });
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: antwoord(new URL(r.request().url()).searchParams.get("type")!, new Date(nu.getTime() - 60_000).toISOString()) }));
  await toon(page, "intro en aftiteling gevuld");
  const kaart = page.getByTestId("jelly-intro-aftiteling");
  await expect(kaart).toHaveAttribute("data-staat", "gevuld");
  await expect(kaart).toContainText("Intro en aftiteling (Jelly Leon)");
  await expect(kaart.getByTestId("ia-aftiteling")).toContainText("50 %");
  await expect(kaart.getByTestId("ia-review")).toContainText("7 items");
  await expect(kaart.getByTestId("ia-achterstand")).toContainText("12 bestanden");
  await expect(kaart.getByTestId("ia-schatting")).toContainText("≈ 2,5 dagen · geschat");
  await expect(kaart.getByTestId("ia-laatste")).toContainText("2026");
  await expect(kaart.getByTestId("ia-status")).toContainText("Gemeten");
  await expect(kaart).toContainText("Jelly Leon connector");
  await expect(kaart.getByTestId("ia-beoordelen")).toHaveAttribute("href", "https://jelly.example");
  await expect(kaart.getByTestId("ia-beoordelen")).toContainText("Beoordelen in Jelly Leon");
  await expect(kaart.getByRole("button")).toHaveCount(0);
  await expect(kaart).not.toContainText(/Aflevering \d|Seizoen/);
});

test("Intro en aftiteling: module uit is 'leeg (module uit)', geen '0 % dekking'; zonder pin onbekend en nooit groen", async ({ page }) => {
  const nu = new Date();
  const vers = new Date(nu.getTime() - 60_000).toISOString();
  await page.clock.install({ time: nu });
  let leeg = true;
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => {
    const type = new URL(r.request().url()).searchParams.get("type")!;
    if (type !== "segment_coverage") return r.fulfill({ json: antwoord(type, vers) });
    if (!leeg) return r.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
    return r.fulfill({ json: { type, items: [], next_cursor: null, meting: { status: "healthy", observed_at: vers, reason_code: null } } });
  });
  await toon(page, "intro en aftiteling module uit");
  const kaart = page.getByTestId("jelly-intro-aftiteling");
  await expect(kaart).toHaveAttribute("data-staat", "leeg");
  await expect(kaart).toContainText("leeg (module uit)");
  await expect(kaart).not.toContainText(/\d\s*%|dekking/);
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
  await expect(kaart.getByTestId("ia-beoordelen")).toHaveCount(0);
  leeg = false;
  await page.reload();
  await ready(page);
  await expect(kaart).toHaveAttribute("data-staat", "onbekend");
  await expect(kaart).not.toContainText(/\d\s*%|· gemeten/);
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
});

test("Intro en aftiteling: een antwoord dat de Hub weigert is een fout zonder getal; een oude meting is verouderd, nooit actueel", async ({ page }) => {
  const nu = new Date();
  await page.clock.install({ time: nu });
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ status: 502, json: { code: "source_unavailable", message: "De Hub kon de gegevens niet veilig lezen.", details: { reason: "bron_privacyveld" } } }));
  await toon(page, "intro en aftiteling fout");
  const kaart = page.getByTestId("jelly-intro-aftiteling");
  await expect(kaart).toHaveAttribute("data-staat", "fout");
  await expect(kaart).not.toContainText(/\d\s*%|· gemeten/);
  await page.unroute(items);
  await page.route(items, (r) => r.fulfill({ json: antwoord("segment_coverage", new Date(nu.getTime() - 20 * 60_000).toISOString()) }));
  await toon(page, "intro en aftiteling verouderd");
  await expect(kaart).toHaveAttribute("data-staat", "verouderd");
  await expect(kaart).toContainText("Laatst bekend");
  await expect(kaart.getByTestId("ia-status")).toContainText("Verouderd");
  await expect(kaart).not.toContainText("· gemeten");
});
