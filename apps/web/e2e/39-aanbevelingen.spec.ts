import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// S-G4-34 (B03-039): alleen de adapterlijst en de Jelly Leon-leesroute zijn gesimuleerd; sessie en schil zijn de echte Hub.
const lijst = "**/api/v1/adapterkoppelingen?*";
const items = "**/api/v1/adapterkoppelingen/*/jelly-leon/items?*";
const verbinding = { status: "unknown", observed_at: null, reason_code: null };
const koppeling = () => ({ id: randomUUID(), app_id: "jelly-leon", catalog_app_id: randomUUID(), basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding, gezondheid: verbinding });
const run = (dag: string, ndcg: number) => ({ id: `eval-2026120${dag}120000-0a1b2c3d`, run_id: `eval-2026120${dag}120000-0a1b2c3d`, dataset: "local_holdout", finished_at: `2026-12-0${dag}T12:00:00Z`, ndcg10: ndcg, recall10: 0.3, baseline_best_ndcg10: 0.35, users: "lt_3", claim: "niet_aangetoond" });
const STATUS = (extra: object = {}) => ({ id: "recommendations", status: "healthy", reason_code: null, model: { trained_at: "2026-12-07T03:00:00Z", items: 120, users_warm: "lt_3", users_cold: 4, last_rebuild_ms: 800, pss_delta_mib: null }, embeddings: { mode: "off", status: "off", model_name: null }, libraries_without_order: 2, last_evaluation: run("6", 0.4123), ...extra });
const BACKUP = { id: "recommendations", opslag_bytes: 2048, migratiekopieen: 1, dekking: "onbekend" };

type Antwoord = { status?: number; json: unknown };
async function simuleer(page: Page, leesroute: (type: string, meting: object) => Antwoord, verzoeken: string[] = []) {
  const nu = new Date();
  await page.clock.install({ time: nu });
  const meting = { status: "healthy", observed_at: new Date(nu.getTime() - 60_000).toISOString(), reason_code: null };
  await page.route(lijst, (r) => r.fulfill({ json: { items: [koppeling()], next_cursor: null } }));
  await page.route(items, (r) => {
    verzoeken.push(r.request().url());
    return r.fulfill(leesroute(new URL(r.request().url()).searchParams.get("type")!, meting));
  });
}
const vol = (type: string, meting: object): Antwoord => ({
  json: { type, items: type === "recommender_status" ? [STATUS()] : type === "recommender_evaluation" ? [run("2", 0.3), run("4", 0.36), run("6", 0.4123)] : [BACKUP], next_cursor: null, meting },
});
async function toon(page: Page, pad: string, label: string) {
  await page.goto(pad);
  await ready(page);
  await expectNoHorizontalScroll(page, label);
  await expectAccessible(page, label);
}

test("H-1: kaart gevuld met items, herberekening, bibliotheken zonder volgorde, embeddings Uit en evaluatie met Validatielabel", async ({ page }) => {
  await simuleer(page, vol);
  await toon(page, "/media", "aanbevelingen kaart");
  const k = page.getByTestId("jelly-aanbevelingen");
  await expect(k).toHaveAttribute("data-staat", "gevuld");
  await expect(k.getByTestId("jelly-aanbevelingen-waarde")).toContainText("120 items in het model · gemeten");
  await expect(k.getByTestId("aa-zonder-volgorde")).toContainText("2");
  await expect(k.getByTestId("aa-embeddings")).toContainText("Uit · bron: geen model");
  await expect(k.getByTestId("aa-evaluatie")).toContainText("NDCG@10 0,41 tegenover beste standaardmethode 0,35");
  await expect(k.getByTestId("aa-evaluatie")).toContainText("NIET GEVALIDEERD (echte NAS)");
  await expect(k.getByRole("button")).toHaveCount(0);
  await k.getByTestId("aa-details").click();
  await expect(page).toHaveURL(/\/media\/aanbevelingen$/);
});

test("H-1: geen evaluatie is onbekend; 401 not_linked is Niet gekoppeld; module uit is CapabilityUnavailable", async ({ page }) => {
  await simuleer(page, (type, meting) => ({ json: { type, items: [STATUS({ last_evaluation: null })], next_cursor: null, meting } }));
  await toon(page, "/media", "aanbevelingen zonder evaluatie");
  const k = page.getByTestId("jelly-aanbevelingen");
  await expect(k.getByTestId("aa-evaluatie-onbekend")).toContainText("onbekend");
  await expect(k).not.toContainText(/NDCG@10 \d/);
  await page.unroute(items);
  await page.route(items, (r) => r.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } }));
  await page.reload();
  await ready(page);
  await expect(k).toHaveAttribute("data-staat", "niet_gekoppeld");
  await expect(k).toContainText("Niet gekoppeld");
  await expect(k.getByTestId("aa-capability")).toContainText("capability_unavailable");
  await page.unroute(items);
  await page.route(items, (r) => r.fulfill({ status: 501, json: { code: "capability_unavailable", message: "Deze functie is niet beschikbaar in de plugin." } }));
  await page.reload();
  await ready(page);
  await expect(k).toHaveAttribute("data-staat", "niet_beschikbaar");
});

test("H-2: grafiek, redencodes en dekkingsmatrix; alleen lezen; deeplink voor de beheerder; geen namen", async ({ page }) => {
  const verzoeken: string[] = [];
  await simuleer(page, (type, meting) => type === "recommender_status" ? { json: { type, items: [STATUS({ status: "degraded", reason_code: "rebuild_failed" })], next_cursor: null, meting } } : vol(type, meting), verzoeken);
  await toon(page, "/media/aanbevelingen", "aanbevelingen detail");
  await expect(page.getByTestId("aa-grafiek")).toBeVisible();
  await expect(page.getByTestId("aa-code-rebuild_failed")).toHaveAttribute("data-actief", "true");
  await expect(page.getByTestId("aa-dekkingsmatrix")).toContainText("Back-up via de Hub (B12)");
  const link = page.getByTestId("aa-deeplink");
  await expect(link).toHaveAttribute("href", "https://jelly.example");
  await expect(link).toHaveAttribute("rel", /noopener noreferrer/);
  await expect(page.getByRole("main").getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("main")).not.toContainText(/gebruiker [A-Z]|bibliotheek [A-Z]/);
  expect(verzoeken.filter((u) => u.includes("group_by"))).toEqual([]);
});

test("H-2: 403 van de plugin toont fout met trace_id; zonder evaluaties 'onbekend, geen waarde'", async ({ page }) => {
  await simuleer(page, () => ({ status: 403, json: { code: "forbidden", message: "De plugin weigert deze leestoegang.", trace_id: "tr-e2e-34" } }));
  await toon(page, "/media/aanbevelingen", "aanbevelingen 403");
  await expect(page.getByTestId("aanbevelingen-installatie")).toHaveAttribute("data-staat", "fout");
  await expect(page.getByTestId("aa-fout")).toContainText("tr-e2e-34");
  await page.unroute(items);
  await page.route(items, (r) => {
    const type = new URL(r.request().url()).searchParams.get("type")!;
    const meting = { status: "healthy", observed_at: new Date(Date.now() - 60_000).toISOString(), reason_code: null };
    return r.fulfill({ json: { type, items: type === "recommender_evaluation" ? [] : type === "recommender_status" ? [STATUS({ last_evaluation: null })] : [BACKUP], next_cursor: null, meting } });
  });
  await page.reload();
  await ready(page);
  await expect(page.getByTestId("aa-historie-leeg")).toContainText("onbekend");
  await expect(page.getByTestId("aa-grafiek")).toHaveCount(0);
});
