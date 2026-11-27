import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { appMetProefeigenaar } from "./afdruk-apps";
import { p2Afdrukken, ready } from "./helpers";

test("Apps toont de beheerbeslissing en het monitorplan verliest een verouderde bevestiging", async ({ page }, info) => {
  const nu = new Date(), oud = new Date(nu.getTime() - 60 * 60_000);
  await page.route("**/api/v1/apps?limit=200", async route => {
    const antwoord = await route.fetch();
    const lijst = await antwoord.json();
    const app = lijst.items[0];
    expect(app).toBeDefined();
    return route.fulfill({ response: antwoord, json: { ...lijst, observed_at: nu.toISOString(),
      inventaris: { ...lijst.inventaris, status: "ok", verouderd: false, observed_at: nu.toISOString() },
      items: [{ ...appMetProefeigenaar(app), beheer: { status: "adopted", observed_at: nu.toISOString() } }] } });
  });
  await page.goto("/apps");
  await ready(page);
  await expect(page.getByTestId("app-lijst").getByText("Geïmporteerd", { exact: true })).toBeVisible();
  await p2Afdrukken(page, info, "app-geimporteerd");
  const hash = "sha256:" + "b".repeat(64);
  await page.route("**/api/v1/monitoring/monitorplan", r => r.fulfill({ json: { observed_at: nu.toISOString(), items: [{
    app: { id: randomUUID(), naam: "proef-app" }, observed_at: oud.toISOString(), bron_verouderd: false, stand: "handmatig bevestigd", bewaakt: true, bevestiging_verouderd: false,
    plan_sha256: hash, bevestiging: { plan_sha256: hash }, controle: null, reden: null,
  }] } }));
  await page.goto("/instellingen/monitoring");
  const kaart = page.locator("#monitorplan li").filter({ hasText: "proef-app" });
  await expect(kaart.getByText(/Verouderd · stand van/)).toBeVisible();
  await expect(kaart).toHaveCSS("border-top-style", "dashed");
  await expect(kaart.getByText("Handmatig bevestigd", { exact: true })).toHaveCount(0);
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
  await expect(kaart.getByRole("button", { name: "Handmatig bevestigen" })).toHaveAttribute("aria-disabled", "true");
});
