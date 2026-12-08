import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

const LIJST = "**/api/v1/updatecentrum/apps";
const ACTIE = { toegestaan: true, reden: null, code: null };
const BELEID = { risk_class: "R2", goedkeuring_nodig: true, requires_backup: true, blokkades: [] };
const PUNT = { id: "p1", gemaakt_op: new Date().toISOString(), snapshot: "tank/apps/sonarr@pre", db_export: "sonarr.sql", status: "geverifieerd", reden: null, telt: true };
const versie = (status: string, extra: object = {}) => ({
  status, reden: null, bron: "catalogus", geinstalleerd: { tag: "1.0", digest: null }, beschikbaar: null, ...extra,
});
const BESCH = { versie: "1.1", versieverschil: "1.0 → 1.1", samenvatting: "Nieuwe zoekfunctie", schema_change: "nee", verwachte_onderbreking_s: 30,
  herkomst: { image: "registry.test/sonarr:1.1", digest: null, bron_commit: "abcdef1234567890", manifest_sha256: null } };
const rij = (app: string, naam: string, v: object, beschermd = false) => ({ app, naam, versie: v, acties: { "app.update": ACTIE, "app.rollback": ACTIE }, beschermd });
const detail = (r: ReturnType<typeof rij>, punten: object[]) => ({ ...r, herstelpunten: punten, beleid: { "app.update": BELEID, "app.rollback": BELEID } });

const SONARR = rij("sonarr", "Sonarr", versie("update_beschikbaar", { beschikbaar: BESCH }));
const RADARR = rij("radarr", "Radarr", versie("update_beschikbaar", { beschikbaar: BESCH }));
const EMBY = rij("emby", "Emby", versie("geen_updates"), true);

async function stel(page: Page, items: object[], details: Record<string, object>, plan: { status: number; json: object }): Promise<void> {
  await page.route(LIJST, (r) => r.fulfill({ json: { items, observed_at: new Date().toISOString() } }));
  const wijzen = items.map((i) => ({ runtime_id: (i as { app: string }).app, installatiewijze: "catalog_app" }));
  await page.route(/\/api\/v1\/apps\?/, (r) => r.fulfill({ json: { items: wijzen } }));
  await page.route(/\/api\/v1\/actions\?/, (r) => r.fulfill({ json: { items: [] } }));
  await page.route("**/api/v1/updatecentrum/apps/*/terugzetplan", (r) => r.fulfill(plan));
  await page.route(/\/api\/v1\/updatecentrum\/apps\/[^/]+$/, (r) => r.fulfill({ json: details[r.request().url().split("/").pop()!] }));
  await page.goto("/apps/updates");
  await ready(page);
}

test("Updates: versieverschil, risico, onderbreking; onverenigbaar schema toont het herstelplan en geen Vorige versie", async ({ page }) => {
  await stel(page, [SONARR, RADARR, EMBY], { sonarr: detail(SONARR, [PUNT]), radarr: detail(RADARR, []), emby: detail(EMBY, []) }, {
    status: 409,
    json: { code: "terugzetten_alleen_tag_geweigerd", message: "Terugzetten met alleen de vorige tag is geweigerd.", details: { schema_change: "onbekend",
      herstelplan: { stappen: ["app stoppen", "dataset terugzetten", "database terugzetten"], dataset_snapshot: [{ snapshot: "tank/apps/sonarr@pre", telt: true, verlopen: false }], database_export: ["sonarr.sql"], herstelpunt_beschikbaar: true } } },
  });
  const sonarr = page.locator('[data-app="sonarr"]');
  await expect(sonarr).toContainText("1.1");
  await expect(sonarr).toContainText("Nieuwe zoekfunctie");
  await expect(sonarr).toContainText("ongeveer 30 seconden");
  await expect(sonarr.getByTestId("herstelplan")).toContainText("database terugzetten");
  await expect(sonarr.getByRole("button", { name: "Vorige versie" })).toHaveCount(0);
  await expect(sonarr.getByTestId("bijwerken")).not.toHaveAttribute("aria-disabled", "true");
  const radarr = page.locator('[data-app="radarr"]');
  await expect(radarr.getByTestId("bijwerken")).toHaveAttribute("aria-disabled", "true");
  await expect(radarr.getByTestId("bijwerken-reden")).toContainText("geen geverifieerd, recent herstelpunt");
  const emby = page.locator('[data-app="emby"]');
  await expect(emby.getByTestId("beschermd")).toBeVisible();
  await expect(emby.getByRole("button")).toHaveCount(0);
  await expectNoHorizontalScroll(page, "Updates");
  await expectAccessible(page, "Updates");
});

test("Updates: catalogus weg geeft onbekend met reden; API-storing geeft een foutpaneel", async ({ page }) => {
  const WEG = rij("sonarr", "Sonarr", versie("onbekend", { reden: "catalogus_niet_gelezen" }));
  await stel(page, [WEG], { sonarr: detail(WEG, []) }, { status: 409, json: { code: "x", message: "x", details: {} } });
  await expect(page.getByTestId("catalogus-onbekend")).toContainText("catalogus nog niet kunnen lezen");
  await page.unroute(LIJST);
  await page.route(LIJST, (r) => r.fulfill({ status: 500, json: { code: "interne_fout", message: "Mislukt." } }));
  await page.reload();
  await expect(page.getByTestId("error-panel")).toBeVisible();
});
