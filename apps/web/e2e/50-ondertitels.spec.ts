import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";
import { antwoord, items, jelly, lijst, ondertitelAntwoord, ondertitels } from "./jelly-nep";

// S-P5-62: kaart Nederlandse ondertitels op /media (B03-049, JLT-27 Hub-deel). Alleen de adapterlijst en de leesroutes
// zijn nagebootst; sessie, schil en navigatie zijn de echte Hub. Draait op 360, 390, 768 en 1440 px.
async function toon(page: Page, label: string) {
  await page.goto("/media");
  await ready(page);
  await expectNoHorizontalScroll(page, label);
  await expectAccessible(page, label);
}
async function gekoppeld(page: Page, ondertitel: Parameters<Page["route"]>[1]) {
  const nu = new Date();
  await page.clock.install({ time: nu });
  const vers = new Date(nu.getTime() - 60_000).toISOString();
  await page.route(lijst, (r) => r.fulfill({ json: { items: [jelly()], next_cursor: null } }));
  await page.route(items, (r) => r.fulfill({ json: antwoord(new URL(r.request().url()).searchParams.get("type")!, vers) }));
  await page.route(ondertitels, ondertitel);
  return vers;
}

test("gevuld: dekking, wachtende beoordelingen, motor uit en een veilige link naar de beheerpagina", async ({ page }) => {
  const vers = new Date(Date.now() - 60_000).toISOString();
  await gekoppeld(page, (r) => r.fulfill({ json: ondertitelAntwoord(vers) }));
  await toon(page, "ondertitels gevuld");
  const kaart = page.getByTestId("jelly-ondertitels");
  await expect(kaart).toHaveAttribute("data-staat", "gevuld");
  await expect(page.getByTestId("jelly-ondertitels-waarde")).toContainText("53 % met Nederlandse ondertitels · gemeten");
  await expect(kaart.getByTestId("ot-met")).toContainText("80 van 150 items");
  await expect(kaart.getByTestId("ot-wacht")).toContainText("3 vertalingen");
  await expect(kaart.getByTestId("ot-motor")).toContainText("Uit");
  await expect(kaart).not.toContainText(/Storing|Gezond/);
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
  const link = kaart.getByRole("link", { name: /Beheren in Jelly Leon/ });
  await expect(link).toHaveAttribute("href", "https://jelly.example/web/#/configurationpage?name=JellyLeonSubtitles");
  await expect(link).toHaveAttribute("rel", /noopener/);
  await expect(kaart.getByRole("button")).toHaveCount(0); // de Hub bewerkt geen ondertitels
});

test("motor niet bereikbaar: Beperkt in woorden; motor aan: geen groen", async ({ page }) => {
  let stand = "onbereikbaar";
  await gekoppeld(page, (r) => r.fulfill({ json: ondertitelAntwoord(new Date(Date.now() - 60_000).toISOString(), stand) }));
  await toon(page, "ondertitels motor onbereikbaar");
  const kaart = page.getByTestId("jelly-ondertitels");
  await expect(kaart.getByTestId("ot-motor")).toContainText("Niet bereikbaar");
  await expect(kaart).toContainText("Beperkt");
  stand = "beschikbaar";
  await page.reload();
  await ready(page);
  await expect(kaart.getByTestId("ot-motor")).toContainText("Aan (beschikbaar)");
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
});

test("(negatief) Jelly Leon niet gekoppeld: grijs Niet gekoppeld met reden, geen leesverzoek", async ({ page }) => {
  const verzoeken: string[] = [];
  await page.route(lijst, (r) => r.fulfill({ json: { items: [], next_cursor: null } }));
  await page.route(ondertitels, (r) => { verzoeken.push(r.request().url()); return r.abort(); });
  await toon(page, "ondertitels niet gekoppeld");
  const kaart = page.getByTestId("jelly-ondertitels");
  await expect(kaart).toHaveAttribute("data-staat", "niet_gekoppeld");
  await expect(kaart).toContainText("Jelly Leon nog niet gekoppeld");
  await expect(kaart).not.toContainText(/· gemeten|%/);
  expect(verzoeken).toEqual([]);
});

test("(negatief) niet gepind en module uit: onbekend respectievelijk niet beschikbaar, nooit groen of een getal", async ({ page }) => {
  let antwoordStatus = 409;
  await gekoppeld(page, (r) => r.fulfill(antwoordStatus === 409
    ? { status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } }
    : { status: 501, json: { code: "capability_unavailable", message: "Deze functie is niet beschikbaar in de plugin." } }));
  await toon(page, "ondertitels niet gepind");
  const kaart = page.getByTestId("jelly-ondertitels");
  await expect(kaart).toHaveAttribute("data-staat", "onbekend");
  await expect(kaart).toContainText("de Hub-sleutelset is niet gepind");
  await expect(kaart).not.toContainText(/· gemeten|%/);
  antwoordStatus = 501;
  await page.reload();
  await ready(page);
  await expect(kaart).toHaveAttribute("data-staat", "niet_beschikbaar");
  await expect(kaart).toContainText("module uit");
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
});
