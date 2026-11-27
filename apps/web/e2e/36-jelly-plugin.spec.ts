import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { expectAccessible, expectNoHorizontalScroll, ready, setTheme } from "./helpers";

test("beheerder kopieert de publieke set en dienst-ID van de bevestigde plugin", async ({ page, context }) => {
  const id = randomUUID();
  // De sessie en publieke sleutels komen uit de test-Hub. Alleen de installatie is gesimuleerd.
  await page.route("**/api/v1/adapterkoppelingen/jelly-leon/registraties", (r) => r.fulfill({
    json: { geldig_tot: new Date(Date.now() + 600_000).toISOString(), items: [{ installatie: "Proefinstallatie", service_id: id }] },
  }));
  await page.goto("/instellingen/diensten");
  await ready(page);
  const blok = page.locator("details").filter({ has: page.locator("summary", { hasText: "Jelly Leon-plugin" }) });
  await blok.locator("summary").click();
  await expect(blok.getByRole("heading", { name: "Proefinstallatie" })).toBeVisible();
  const publiek = await (await page.request.get("/api/v1/auth/keyset")).json();
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const set = blok.getByRole("button", { name: /^Kopiëren\s*:\s*Hub-sleutelset voor de plugin$/ });
  await set.focus();
  await page.keyboard.press("Enter");
  await expect(blok.getByText("Gekopieerd.", { exact: true })).toBeVisible();
  expect(JSON.parse(await page.evaluate(() => navigator.clipboard.readText()))).toEqual({
    jwks: publiek.jwks, policy_public_key: publiek.policy_public_key, keyset_fingerprint: publiek.keyset_fingerprint, service_id: id,
  });
  await page.keyboard.press("Tab");
  const dienst = blok.getByRole("button", { name: /^Kopiëren\s*:\s*Dienst-ID voor de plugin$/ });
  await expect(dienst).toBeFocused();
  await page.keyboard.press("Enter");
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(id);
  await page.keyboard.press("Tab");
  await expect(blok.getByRole("button", { name: /^Kopiëren\s*:\s*Te vergelijken vingerafdruk$/ })).toBeFocused();
  for (const thema of ["licht", "donker"] as const) {
    await setTheme(page, thema);
    await expectNoHorizontalScroll(page, "Jelly Leon-plugin");
    await expectAccessible(page, "Jelly Leon-plugin");
    for (const knop of await blok.getByRole("button").all()) {
      const vak = await knop.boundingBox();
      expect(vak?.width).toBeGreaterThanOrEqual(44);
      expect(vak?.height).toBeGreaterThanOrEqual(44);
    }
  }
});
