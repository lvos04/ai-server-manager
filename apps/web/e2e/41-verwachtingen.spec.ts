import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

const PAD = "**/api/v1/monitoring/voorspellingen";
const nu = () => new Date().toISOString();
const basis = { methode: "lineaire_trend_naar_grens", periode: { van: "2026-11-10T00:00:00Z", tot: "2026-12-08T11:00:00Z" }, aantal_meetpunten: 650,
  zekerheid: "middel", reden: null, eenheid: "%", verouderd: false, berekend_op: nu() };
const GOED = { ...basis, sleutel: "pool_vulling|tank", soort: "pool_vulling", metriek: "pool.gebruik", onderwerp_id: "tank",
  status: "verwacht", verwachte_datum: "2027-01-02T00:00:00Z", verwachte_waarde: 100 };
const WEINIG = { ...basis, sleutel: "opslaggroei|klein", soort: "opslaggroei", metriek: "dataset.gebruikt", onderwerp_id: "klein", methode: "alleen_huidige_waarde",
  periode: { van: nu(), tot: nu() }, aantal_meetpunten: 3, zekerheid: "laag", status: "geen_voorspelling", reden: "te_weinig_gegevens", verwachte_datum: null, verwachte_waarde: null };

async function open(page: Page, breedte: number): Promise<void> {
  await page.setViewportSize({ width: breedte, height: 900 });
  await page.goto("/server");
  await ready(page);
}

for (const breedte of [360, 390, 768, 1440]) {
  test(`Verwachtingen op ${breedte} px: uitkomst, methode, link en knop; te weinig gegevens zonder getal of datum`, async ({ page }) => {
    const meldingen: string[] = [];
    page.on("request", (r) => { if (r.method() === "POST" && r.url().includes("/voorspellingen/onterecht")) meldingen.push(r.postData() ?? ""); });
    await page.route(PAD, (r) => r.fulfill({ json: { items: [GOED, WEINIG], berekend_op: nu() } }));
    await page.route("**/voorspellingen/onterecht", (r) => r.fulfill({ status: 201, json: { sleutel: GOED.sleutel, drempelfactor: 1.25 } }));
    await open(page, breedte);
    const sectie = page.getByTestId("sectie-verwachtingen");
    const goed = sectie.getByTestId("verwachting").first(), weinig = sectie.getByTestId("verwachting").nth(1);
    await expect(goed).toContainText("Verwacht");
    await expect(goed).toContainText("geen vaststaand feit");
    await expect(goed).toContainText("Zekerheid");
    await expect(goed.getByRole("link", { name: /model en onderliggende meetwaarden/ })).toHaveAttribute("href", "/server/metrieken#opslag-titel");
    await expect(weinig).toContainText("Er is nog geen voorspelling");
    await expect(weinig).not.toContainText(/2027|ongeveer/);
    await expect(weinig.getByRole("button")).toHaveCount(0);
    await goed.getByRole("button", { name: "Dit klopt niet" }).click();
    await expect(goed).toContainText("Bedankt");
    expect(meldingen).toHaveLength(1);
    await expectNoHorizontalScroll(page, `Verwachtingen ${breedte}`);
    await expectAccessible(page, `Verwachtingen ${breedte}`);
  });

  test(`Verwachtingen op ${breedte} px: API in storing en offline geven een Nederlands paneel`, async ({ page }) => {
    await page.route(PAD, (r) => r.fulfill({ status: 500, json: { code: "interne_fout", message: "Mislukt." } }));
    await open(page, breedte);
    const sectie = page.getByTestId("sectie-verwachtingen");
    await expect(sectie.getByTestId("error-panel")).toBeVisible();
    await expect(sectie.getByRole("button", { name: "Opnieuw proberen" })).toBeVisible();
    await expectNoHorizontalScroll(page, `Verwachtingen storing ${breedte}`);
    await page.unroute(PAD);
    await page.route(PAD, (r) => r.abort());
    await sectie.getByRole("button", { name: "Opnieuw proberen" }).click();
    await expect(sectie).toContainText("Geen verbinding met de Hub");
  });
}
