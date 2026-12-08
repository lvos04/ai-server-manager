import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// De zoekdienst wordt nagebootst via de browser; de breedtes komen uit de viewport-projecten van playwright.config.ts.
const ID = "11111111-1111-4111-8111-111111111111";
const NU = () => new Date().toISOString();
const TEKST = { status: "ok", resultaat: { version: "1", text_nl: "Jij beslist wat er gelezen wordt.", scopes: { "files.read": "Bestandsnamen en tekst lezen" }, scopes_per_kind: { files: ["files.read"] } } };
const bron = (extra: object = {}) => ({
  id: ID, kind: "files", name: "Documenten", status: "active", scopes: ["files.read"], available_scopes: ["files.read"], allowed_paths: ["/documenten"],
  access: [{ principal_type: "role", principal_id: "admin" }], derived: { documenten: 4, chunks: 9, embeddings: 0, transcripten: 0 },
  consent: { scopes: ["files.read"], granted_at: NU(), expires_at: null, consent_text_version: "1" }, ...extra,
});
const UIT = bron({ status: "concept", consent: null, scopes: [], derived: {} });
const RUNS = { status: "ok", resultaat: { items: [], laatste_indexrun: { id: "r1", kind: "ingest", status: "succeeded", started_at: NU(), finished_at: NU(), counts: { bestanden: 12 }, error_code: null } } };

async function stel(page: Page, items: object[], opts: { rol?: string; revoke?: object; lijst?: object } = {}): Promise<void> {
  await page.route("**/api/v1/zoeken/bronnen", (r) => r.fulfill({ json: opts.lijst ?? { status: "ok", resultaat: { items, observed_at: NU() } } }));
  await page.route("**/api/v1/zoeken/bronnen/toestemmingstekst", (r) => r.fulfill({ json: TEKST }));
  await page.route("**/api/v1/zoeken/bronnen/*/runs", (r) => r.fulfill({ json: RUNS }));
  if (opts.revoke) await page.route("**/api/v1/zoeken/bronnen/*/intrekken", (r) => r.fulfill({ json: opts.revoke }));
  if (opts.rol) {
    await page.route("**/api/v1/auth/me", async (r) => {
      const body = await (await r.fetch()).json();
      await r.fulfill({ json: { ...body, user: { ...body.user, role: opts.rol } } });
    });
  }
  await page.goto("/instellingen/bronnen");
  await ready(page);
}
const opschoning = (rest: number, extra: object = {}) => ({
  status: "ok", resultaat: {}, opschoning: { gecontroleerd: rest === 0, run_status: "succeeded", fout: null, verwijderd: { documenten: 4 }, resterend: { documenten: rest }, resterende_documenten: rest, ...extra },
});

test("Bronnen: bron zonder toestemming heeft geen knop Opnieuw indexeren", async ({ page }) => {
  await stel(page, [UIT]);
  const kaart = page.getByTestId(`bron-${ID}`);
  await expect(kaart.getByTestId("bronstatus")).toHaveText("Uit (nog geen toestemming)");
  await expect(kaart.getByRole("button", { name: "Opnieuw indexeren" })).toHaveCount(0);
  await expect(kaart.getByRole("button", { name: "Toestemming geven" })).toBeVisible();
  await expectNoHorizontalScroll(page, "Zoekbronnen");
  await expectAccessible(page, "Zoekbronnen");
});

test("Bronnen: toestemming geven vraagt eerst een bevestiging; de knop is uit tot alles gekozen is", async ({ page }) => {
  await stel(page, [UIT]);
  await page.getByRole("button", { name: "Toestemming geven" }).click();
  const paneel = page.getByTestId("toestemming-paneel");
  const knop = paneel.getByRole("button", { name: "Toestemming geven" });
  await expect(knop).toHaveAttribute("aria-disabled", "true");
  await knop.evaluate((e: HTMLButtonElement) => e.click());
  await expect(paneel).toBeVisible();
  await paneel.getByLabel("Bestandsnamen en tekst lezen").check();
  await paneel.getByLabel(/Ik heb de tekst gelezen/).check();
  await expect(knop).not.toHaveAttribute("aria-disabled", "true");
  await expectAccessible(page, "Toestemming geven");
});

test("Bronnen: met toestemming staan rechten, indexstatus en acties in beeld", async ({ page }) => {
  await stel(page, [bron()]);
  const kaart = page.getByTestId(`bron-${ID}`);
  await expect(kaart.getByTestId("wie")).toContainText("rol admin");
  await expect(kaart.getByTestId("indexstatus")).toContainText("Laatste run voltooid");
  await expect(kaart.getByRole("button", { name: "Opnieuw indexeren" })).toBeVisible();
  await expectNoHorizontalScroll(page, "Zoekbronnen met toestemming");
  await expectAccessible(page, "Zoekbronnen met toestemming");
});

test("Bronnen: Verwijderd pas als de dienst 0 resterende documenten teruglas", async ({ page }) => {
  await stel(page, [bron()], { revoke: opschoning(0) });
  await page.getByRole("button", { name: "Toestemming intrekken" }).click();
  await expect(page.getByTestId("wordt-verwijderd")).toContainText("4 documenten");
  await page.getByRole("button", { name: /intrekken en index verwijderen/ }).click();
  await expect(page.getByTestId("opschoning-verwijderd")).toContainText("0 resterende documenten");
});

test("Bronnen: resterende documenten geven Niet gelukt met reden, nooit Verwijderd", async ({ page }) => {
  await stel(page, [bron()], { revoke: opschoning(2) });
  await page.getByRole("button", { name: "Toestemming intrekken" }).click();
  await page.getByRole("button", { name: /intrekken en index verwijderen/ }).click();
  const melding = page.getByTestId("opschoning-niet-gelukt");
  await expect(melding).toContainText("nog 2 documenten");
  await expect(page.getByTestId("opschoning-verwijderd")).toHaveCount(0);
});

test("Bronnen: dienst onbereikbaar toont Onbekend met reden; viewer heeft geen knoppen", async ({ page }) => {
  await stel(page, [], { lijst: { status: "onbekend", reden: "bron_niet_bereikbaar" }, rol: "viewer" });
  await expect(page.getByTestId("onbekend")).toContainText("De zoekdienst is niet bereikbaar.");
  await expect(page.getByTestId("rolmelding")).toBeVisible();
  await expect(page.getByRole("button", { name: /Toestemming|indexeren/ })).toHaveCount(0);
});

test("Bronnen: viewer ziet de bron zonder schrijfknoppen", async ({ page }) => {
  await stel(page, [bron()], { rol: "viewer" });
  const kaart = page.getByTestId(`bron-${ID}`);
  await expect(kaart.getByTestId("indexstatus")).toBeVisible();
  await expect(kaart.getByRole("button")).toHaveCount(0);
});
