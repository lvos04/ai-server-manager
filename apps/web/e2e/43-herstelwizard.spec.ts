import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// Nagebootst: alle Hub-routes zijn gemockt; de wachtzin en het geheim zijn synthetische testwaarden.
const WACHTZIN = "synthetische-wachtzin-001";
const NAMEN = ["configuratie", "gebruikers_en_rollen", "besluiten", "diensten", "appcatalogus", "koppelingen", "auditspoor", "hub_sleutels"];
const plan = (mist = false) => ({
  schema_version: 1, herstelbaar: !mist, keyset_fingerprint: "ab12", uitkomst: mist ? "ongeldig" : "toepasbaar", doel_leeg: true, doeladres_nodig: true,
  onderdelen: Object.fromEntries(NAMEN.map((n) => [n, { aanwezig: !(mist && n === "koppelingen"), leesbaar: true, schema_version: 1, aantal: 1, wijziging: "Overnemen." }])),
});

async function leegeHub(page: Page, p: object): Promise<void> {
  await page.route("**/api/v1/setup/status", (r) => r.fulfill({ json: { setup_vereist: true, uitleg: "x" } }));
  await page.route("**/api/v1/backups/draagbaar/proefherstel", (r) => r.fulfill({ json: p }));
  await page.route("**/api/v1/backups/draagbaar/herstel", (r) => r.fulfill({ json: { status: "hersteld", keyset_fingerprint: "ab12" } }));
}
async function naarProef(page: Page): Promise<void> {
  await page.goto("/eerste-start/herstel");
  await expect(page.locator("main h1")).toContainText("Herstellen uit een bundel");
  await page.setInputFiles("#bundel", { name: "test.hub", mimeType: "application/octet-stream", buffer: Buffer.from("BUNDEL") });
  await page.fill("#herstel-wachtzin", WACHTZIN);
  await page.fill("#herstel-setupcode", "ABCD2345");
  await page.getByRole("button", { name: "Proefherstel" }).click();
}

test("Herstelwizard: volledige route op een lege Hub tot opnieuw koppelen nodig", async ({ page }) => {
  await leegeHub(page, plan());
  await naarProef(page);
  await expect(page.getByTestId("proefherstel")).toContainText("aanwezig");
  await page.getByRole("button", { name: "Verder" }).click();
  await expect(page.locator("#nas-adres")).toHaveValue("");
  await expect(page.getByTestId("herstellen")).toHaveAttribute("aria-disabled", "true");
  await page.fill("#nas-adres", "nas.test");
  await expect(page.getByTestId("herstellen")).not.toHaveAttribute("aria-disabled", "true");
  await expect(page.locator("body")).not.toContainText(WACHTZIN);
  await page.getByTestId("herstellen").click();
  await expect(page.getByTestId("opnieuw-koppelen")).toContainText("opnieuw koppelen nodig");
  await expect(page.locator("body")).not.toContainText(WACHTZIN);
  await expectNoHorizontalScroll(page, "Herstelwizard");
  await expectAccessible(page, "Herstelwizard");
});

test("Herstelwizard: ontbrekend onderdeel zet Verder uit met reden", async ({ page }) => {
  await leegeHub(page, plan(true));
  await naarProef(page);
  await expect(page.locator('[data-onderdeel="koppelingen"]')).toContainText("ontbreekt");
  await expect(page.getByRole("button", { name: "Verder" })).toHaveAttribute("aria-disabled", "true");
  await expect(page.getByTestId("verder-reden")).toContainText("Koppelingen met bestaande apps");
});

test("Herstelwizard: een foute setupcode (401) houdt formulier en foutmelding, geen blokkade", async ({ page }) => {
  await page.route("**/api/v1/setup/status", (r) => r.fulfill({ json: { setup_vereist: true, uitleg: "x" } }));
  await page.route("**/api/v1/backups/draagbaar/proefherstel", (r) => r.fulfill({ status: 401, json: { code: "unauthorized", message: "De setupcode klopt niet." } }));
  await naarProef(page);
  await expect(page.getByTestId("herstel-fout")).toContainText("setupcode");
  await expect(page.getByTestId("herstel-blokkade")).toHaveCount(0);
  await expect(page.locator("#herstel-wachtzin")).toBeVisible();
});

test("Herstelwizard: de wachtzin komt nooit in het consolelog", async ({ page }) => {
  const logs: string[] = [];
  page.on("console", (m) => logs.push(m.text()));
  await leegeHub(page, plan());
  await naarProef(page);
  await page.getByRole("button", { name: "Verder" }).click();
  await page.fill("#nas-adres", "nas.test");
  await page.getByTestId("herstellen").click();
  await expect(page.getByTestId("opnieuw-koppelen")).toBeVisible();
  expect(logs.join("\n")).not.toContain(WACHTZIN);
});

test("Herstelwizard: op een niet-lege Hub geeft de rechtstreekse route een blokkade zonder formulier", async ({ page }) => {
  await page.goto("/eerste-start/herstel");
  await expect(page.getByTestId("herstel-blokkade")).toContainText("alleen op een lege Hub");
  await expect(page.locator("form")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Herstellen|Proefherstel/ })).toHaveCount(0);
});

test("Exporteren: beheerder maakt een bundel en downloadt die; een API-fout geeft een nette melding", async ({ page }) => {
  await page.route("**/api/v1/backups/draagbaar/export", (r) => r.fulfill({ status: 202, json: { job_id: "11111111-1111-4111-8111-111111111111" } }));
  await page.route("**/api/v1/backups/draagbaar/export/*", (r) => r.fulfill({ status: 200, body: "BUNDEL", contentType: "application/octet-stream" }));
  await page.goto("/backups/exporteren");
  await ready(page);
  await expect(page.getByTestId("wachtzin-waarschuwing")).toContainText("nergens bewaard");
  await page.fill("#export-wachtzin", WACHTZIN);
  await page.fill("#export-wachtzin2", WACHTZIN);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exporteren en downloaden" }).click();
  expect((await download).suggestedFilename()).toContain(".hub");
  await expect(page.locator("body")).not.toContainText(WACHTZIN);
  await page.reload();
  await ready(page);
  await page.unroute("**/api/v1/backups/draagbaar/export");
  await page.route("**/api/v1/backups/draagbaar/export", (r) => r.fulfill({ status: 500, json: { code: "interne_fout", message: "Boem" } }));
  await page.fill("#export-wachtzin", WACHTZIN);
  await page.fill("#export-wachtzin2", WACHTZIN);
  await page.getByRole("button", { name: "Exporteren en downloaden" }).click();
  await expect(page.getByTestId("export-fout")).toContainText("Probeer het later opnieuw");
  await expectNoHorizontalScroll(page, "Exporteren");
});
