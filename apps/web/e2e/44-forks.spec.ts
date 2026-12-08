import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// Antwoorden van appstore-en-fork worden nagebootst via de browser; de breedtes komen uit de viewport-projecten.
const EIGEN = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678";
const UP = "0f1e2d3c4b5a69788796a5b4c3d2e1f001122334";
const POORT = (ok: boolean) => ({ aangeboden_commit: EIGEN, controlestatus: ok ? "geslaagd" : "mislukt", aanbiedbaar: ok, reden_nl: ok ? null : "De controles op deze commit zijn mislukt." });
const fork = (key: string, extra: object = {}) => ({
  key, naam: key, eigen_commit: EIGEN, vastgepinde_upstream_commit: UP, status: "achter", status_nl: "Achter op upstream",
  laatste_gelukte_meting: new Date(Date.now() - 300_000).toISOString(), leeftijd_gelukte_meting_s: 300,
  laatste_bekende_stand: { upstream_commit: UP, fork_commit: EIGEN, commits_voor: 3, commits_achter: 7 },
  licentie: { upstream_licentie: "MIT", signalen: [] }, poort: POORT(true), observed_at: new Date().toISOString(), ...extra,
});
const VOORSTEL = {
  van_upstream_commit: UP, naar_upstream_commit: "9".repeat(40), aantal_commits: 7, samenvatting: ["Herstel afspeellijst"], samenvatting_ingekort: false,
  verwachte_conflicten: ["src/speler.ts"], risico: "hoog", risico_reden: "1 bestand(en) met eigen patches wijzigen ook upstream.", uitkomst: "achter",
};

async function stel(page: Page, items: object[], rol?: string): Promise<void> {
  await page.route("**/api/v1/forks", (r) => r.fulfill({ json: { status: "ok", resultaat: { items }, observed_at: new Date().toISOString() } }));
  await page.route("**/api/v1/forks/*/voorstel", (r) => r.fulfill({ json: { status: "ok", resultaat: VOORSTEL, observed_at: new Date().toISOString() } }));
  if (rol) {
    await page.route("**/api/v1/auth/me", async (r) => {
      const echt = await r.fetch();
      const body = await echt.json();
      await r.fulfill({ json: { ...body, user: { ...body.user, role: rol } } });
    });
  }
  await page.goto("/apps/forks");
  await ready(page);
}

test("Forks: groene fork met volledige SHA's; rode controle geeft niet naar productie en een uitgeschakelde knop Samenvoegen", async ({ page }) => {
  await stel(page, [fork("groen"), fork("rood", { poort: POORT(false) })]);
  const groen = page.locator('[data-fork="groen"]');
  await expect(groen.getByTestId("eigen-sha").locator("code")).toHaveAttribute("data-waarde", EIGEN);
  await expect(groen.getByTestId("upstream-sha").locator("code")).toHaveAttribute("data-waarde", UP);
  await expect(groen.getByTestId("commits-voor")).toHaveText("3");
  await expect(groen.getByTestId("commits-achter")).toHaveText("7");
  await groen.getByRole("button", { name: /Details en voorstel/ }).click();
  const detail = page.getByTestId("fork-detail");
  await expect(detail).toContainText("Hoog risico");
  await expect(detail.getByRole("button", { name: "Samenvoegen" })).not.toHaveAttribute("aria-disabled", "true");
  await groen.getByRole("button", { name: /Details verbergen/ }).click();

  const rood = page.locator('[data-fork="rood"]');
  await expect(rood.getByTestId("niet-naar-productie")).toBeVisible();
  await rood.getByRole("button", { name: /Details en voorstel/ }).click();
  const knop = page.getByTestId("fork-detail").getByRole("button", { name: "Samenvoegen" });
  await expect(knop).toHaveAttribute("aria-disabled", "true");
  await expect(page.getByTestId("samenvoegen-reden")).toContainText("De controles op deze commit zijn mislukt.");
  await knop.evaluate((e: HTMLButtonElement) => e.click());
  await expect(page.getByTestId("samenvoegen-voorstel")).toHaveCount(0);
  await expectNoHorizontalScroll(page, "Forks");
  await expectAccessible(page, "Forks");
});

test("Forks: upstream onbekend toont onbekend met leeftijd en nooit bij; viewer heeft geen actieknop", async ({ page }) => {
  await stel(page, [fork("stil", { status: "onbekend", leeftijd_gelukte_meting_s: 7200 })], "viewer");
  await expect(page.getByTestId("upstreamstand")).toContainText("Upstream onbekend: laatste meting 2 uur geleden");
  await expect(page.getByText("Bij met upstream")).toHaveCount(0);
  await page.getByRole("button", { name: /Details en voorstel/ }).click();
  await expect(page.getByTestId("fork-detail")).toBeVisible();
  await expect(page.getByRole("button", { name: "Samenvoegen" })).toHaveCount(0);
});

test("Forks: dienst niet bereikbaar geeft onbekend met reden; API-storing geeft een foutpaneel", async ({ page }) => {
  await page.route("**/api/v1/forks", (r) => r.fulfill({ json: { status: "onbekend", reden: "bron_niet_bereikbaar", observed_at: new Date().toISOString() } }));
  await page.goto("/apps/forks");
  await ready(page);
  await expect(page.getByTestId("forks-onbekend")).toContainText("appstore-en-fork is nu niet bereikbaar.");
  await page.unroute("**/api/v1/forks");
  await page.route("**/api/v1/forks", (r) => r.fulfill({ status: 500, json: { code: "interne_fout", message: "Mislukt." } }));
  await page.reload();
  await expect(page.getByTestId("error-panel")).toBeVisible();
});
