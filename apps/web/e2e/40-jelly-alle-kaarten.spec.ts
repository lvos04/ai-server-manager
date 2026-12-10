import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";
import { antwoord, items, jelly, KAARTEN, lijst, ondertitelAntwoord, ondertitels } from "./jelly-nep";

// S-G4-35: /media met alle Jelly Leon-kaarten samen in drie standen van de nepserver, plus het toetsenbord.
// Alleen de adapterlijst en de leesroute zijn gesimuleerd; sessie, schil en navigatie zijn de echte Hub.
async function toon(page: Page, label: string) {
  await page.goto("/media");
  await ready(page);
  await expectNoHorizontalScroll(page, label);
  await expectAccessible(page, label);
}
async function gevuld(page: Page) {
  const nu = new Date();
  await page.clock.install({ time: nu });
  const vers = new Date(nu.getTime() - 60_000).toISOString();
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: antwoord(new URL(r.request().url()).searchParams.get("type")!, vers) }));
  await page.route(ondertitels, (r) => r.fulfill({ json: ondertitelAntwoord(vers) }));
}

test("stand 1, gekoppeld en gevuld: alle zeven kaartplaatsen hebben een waarde, zonder groen en zonder actieknop", async ({ page }) => {
  await gevuld(page);
  await toon(page, "jelly alle kaarten gevuld");
  for (const id of KAARTEN) await expect(page.getByTestId("jelly-" + id)).toHaveAttribute("data-staat", "gevuld");
  await expect(page.getByTestId("media-jelly").locator('[data-status="healthy"]')).toHaveCount(0);
  await expect(page.getByTestId("media-jelly")).toContainText("NIET GEVALIDEERD (echte NAS)");
  // Volgorde van de kaarten is die van het ontwerp; Nederlandse ondertitels (S-P5-62) staat als laatste.
  const volgorde = await page.getByTestId("media-jelly").locator("article[data-testid^='jelly-']").evaluateAll((e) => e.map((x) => x.getAttribute("data-testid")));
  expect(volgorde).toEqual(KAARTEN.map((i) => "jelly-" + i));
  await expect(page.getByTestId("media-jelly").getByRole("button")).toHaveCount(1); // alleen "Bekijk problemen" (leest, schrijft niets)
});

test("stand 2, niet gekoppeld: alle kaarten grijs Niet gekoppeld, geen leesverzoek, link naar Diensten", async ({ page }) => {
  const verzoeken: string[] = [];
  await page.route(lijst, (r) => r.fulfill({ json: { items: [], next_cursor: null } }));
  await page.route(items, (r) => { verzoeken.push(r.request().url()); return r.abort(); });
  await page.route(ondertitels, (r) => { verzoeken.push(r.request().url()); return r.abort(); });
  await toon(page, "jelly alle kaarten niet gekoppeld");
  for (const id of KAARTEN) {
    const kaart = page.getByTestId("jelly-" + id);
    await expect(kaart).toHaveAttribute("data-staat", "niet_gekoppeld");
    await expect(kaart).not.toContainText(/· gemeten|Gezond/);
  }
  await expect(page.getByTestId("media-jelly").locator('[data-status="healthy"]')).toHaveCount(0);
  await expect(page.getByTestId("media-jelly").getByRole("link", { name: "Naar instellingen voor diensten" })).toBeVisible();
  expect(verzoeken).toEqual([]);
});

test("stand 3, plugin onbereikbaar (negatief a): alle kaarten fout of onbekend, geen enkele groen of met een getal", async ({ page }) => {
  await page.clock.install({ time: new Date() });
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  const onbereikbaar = { status: 502, json: { code: "source_unavailable", message: "De Hub kon de gegevens niet veilig lezen.", details: { reason: "bron_onbereikbaar" } } };
  await page.route(items, (r) => r.fulfill(onbereikbaar));
  await page.route(ondertitels, (r) => r.fulfill(onbereikbaar));
  await toon(page, "jelly alle kaarten plugin onbereikbaar");
  for (const id of KAARTEN) {
    const kaart = page.getByTestId("jelly-" + id);
    await expect(kaart).toHaveAttribute("data-staat", /^(fout|onbekend)$/);
    await expect(kaart).not.toContainText(/· gemeten|Gezond|\d\s*%/);
  }
  await expect(page.getByTestId("media-jelly").locator('[data-status="healthy"]')).toHaveCount(0);
});

test("toetsenbord (negatief d): elke link en knop van de Jelly Leon-sectie is met Tab bereikbaar met een zichtbare focus", async ({ page }) => {
  await gevuld(page);
  await toon(page, "jelly toetsenbord");
  const sectie = page.getByTestId("media-jelly");
  const aantal = await sectie.locator("a[href], button").evaluateAll((els) => {
    els.forEach((e, i) => e.setAttribute("data-tabdoel", String(i)));
    return els.length;
  });
  expect(aantal).toBeGreaterThanOrEqual(6); // 4 deeplinks (incl. Beheren in Jelly Leon), Details, Bekijk problemen, Apparaten
  const bereikt = new Map<string, boolean>();
  for (let i = 0; i < 120 && bereikt.size < aantal; i++) {
    await page.keyboard.press("Tab");
    const stand = await page.evaluate(() => {
      const e = document.activeElement as HTMLElement | null;
      const doel = e?.getAttribute("data-tabdoel");
      if (!e || doel == null) return null;
      const s = getComputedStyle(e);
      const ring = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 && s.outlineColor !== "rgba(0, 0, 0, 0)";
      return { doel, zichtbaar: ring || s.boxShadow !== "none" };
    });
    if (stand) bereikt.set(stand.doel, stand.zichtbaar);
  }
  expect([...bereikt.keys()].length).toBe(aantal);
  expect([...bereikt.values()].every(Boolean)).toBe(true);
});
