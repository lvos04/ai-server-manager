import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, expectTouchTargets, ready, setTheme } from "./helpers";

const BRON = { id: "11111111-1111-4111-8111-111111111111", naam: "Gezinsmap", soort: "files" };
const nu = () => new Date().toISOString();
const item = (n: number, titel: string, fragment = `Tekst ${n} over de «draak».`) => ({
  chunk_id: `c${n}`, document_id: `d${n}`, bron: BRON, titel, uri: null, mime_type: "text/plain", fragment, score: 0.5,
  bron_gewijzigd: "2026-11-01T09:00:00Z", laatst_geindexeerd: "2026-11-28T09:00:00Z",
  zichtbaar_omdat: { reden: "gedeeld", uitleg_nl: "Gedeeld met het gezin." },
});
const pagina = (items: unknown[], next_cursor: string | null, totaal = 3) => ({ status: "ok", resultaat: {
  items, totaal, next_cursor, snapshot_id: "s1", fragment_markering: { start: "«", eind: "»" }, doorzochte_bronnen: 1, observed_at: nu(),
} });

async function zoek(page: Page, q: string): Promise<void> {
  const main = page.getByRole("main");
  await main.getByLabel("Zoekvraag").fill(q);
  await main.getByRole("button", { name: "Zoeken", exact: true }).click();
}

test("Zoeken zonder gekoppelde zoekdienst is eerlijk onbekend, nooit een lege lijst", async ({ page }) => {
  await page.goto("/zoeken");
  await ready(page);
  const main = page.getByRole("main");
  await expect(main.getByRole("search")).toBeVisible();
  await expect(main).toContainText("Typ een zoekvraag en kies Zoeken.");
  await zoek(page, "draak");
  await expect(main.getByTestId("zoeken-onbekend")).toHaveCount(2);
  await expect(main.getByText("Zoeken is nu niet mogelijk", { exact: true })).toBeVisible();
  await expect(main.getByText("De zoekdienst is nog niet gekoppeld aan de Hub.").first()).toBeVisible();
  await expect(main).not.toContainText("Geen resultaten");
  await expectAccessible(page, "Zoeken onbekend");
});

test("Zoekresultaten, filters, paginering en antwoordkaart; tekst uit de dienst blijft tekst", async ({ page }) => {
  let toestand: "ok" | "veranderd" | "uit" = "ok";
  const vragen: URLSearchParams[] = [];
  const mutaties: string[] = [];
  page.on("request", (r) => { if (r.method() !== "GET" && new URL(r.url()).pathname.startsWith("/api/v1/zoeken")) mutaties.push(r.url()); });
  await page.route("**/api/v1/zoeken?*", (route) => {
    const q = new URL(route.request().url()).searchParams;
    vragen.push(q);
    if (q.get("cursor")) {
      if (toestand === "veranderd") return route.fulfill({ status: 409, json: { code: "snapshot_changed", message: "Veranderd." } });
      return route.fulfill({ json: pagina([item(3, "Derde")], null) });
    }
    return route.fulfill({ json: pagina([
      item(1, "<img src=x onerror=\"window.__xss=1\">", "«<script>window.__xss=2</script>» staat hier"),
      { ...item(2, ""), bron: { ...BRON, soort: "jellyfin" }, tijdcode: { start_ms: 83_000, eind_ms: 95_000 } },
    ], "volgende") });
  });
  await page.route("**/api/v1/zoeken/antwoord?*", (route) => {
    const passages = [{ ...item(1, "Draken"), id: "P1" }, { ...item(2, "Notitie"), id: "P2", onbetrouwbaar: true }];
    const antwoord = toestand === "uit"
      ? { status: "capability_unavailable", tekst: null, citaten: [], bron_ontbreekt: false, melding_nl: "Er is geen lokale taalmodel-app ingesteld." }
      : { status: "beschikbaar", tekst: "Draken <b>vliegen</b> [P1]. Verzonnen [P9].", citaten: ["P1"], bron_ontbreekt: false };
    return route.fulfill({ json: { status: "ok", resultaat: { passages, antwoord, onzekerheid: { niveau: "laag", uitleg_nl: "Eén passage dekt het antwoord." }, observed_at: nu() } } });
  });

  await page.goto("/zoeken");
  await ready(page);
  const main = page.getByRole("main");
  await zoek(page, "draak");
  const kaart = main.getByTestId("antwoordkaart");
  await expect(kaart.getByTestId("antwoordtekst")).toHaveText("Draken <b>vliegen</b> [1]. Verzonnen .");
  await expect(kaart.getByRole("link", { name: "Bron 1: Draken" })).toHaveAttribute("href", "#passage-P1");
  const doel = await kaart.getByRole("link", { name: "Bron 1: Draken" }).boundingBox();
  expect(Math.min(doel!.width, doel!.height)).toBeGreaterThanOrEqual(43.5);
  await expect(kaart).toContainText("Waarschijnlijk");
  await expect(kaart).toContainText("Niet aan het antwoord gegeven");
  await expect(main.getByTestId("zoekresultaat")).toHaveCount(2);
  await expect(main.getByRole("heading", { name: "<img src=x onerror=\"window.__xss=1\">" })).toBeVisible();
  await expect(main.locator("mark").filter({ hasText: "<script>window.__xss=2</script>" })).toBeVisible();
  await expect(main.locator("img[src=x], main script")).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { __xss?: number }).__xss)).toBeUndefined();
  await expect(main.getByTestId("zoekresultaat").nth(1)).toContainText("Zonder titel");
  await expect(main.getByTestId("zoekresultaat").nth(1)).toContainText("1:23–1:35");
  await expect(main.getByTestId("zoekresultaat").nth(1).getByRole("link")).toHaveCount(0);
  await expect(main.getByTestId("resultaattelling")).toHaveText("3 resultaten");

  for (const thema of ["licht", "donker"] as const) {
    await setTheme(page, thema);
    await expectNoHorizontalScroll(page, "Zoeken gevuld");
    await expectTouchTargets(page, "Zoeken gevuld");
    await expectAccessible(page, "Zoeken gevuld");
  }

  const meer = main.getByRole("button", { name: "Meer resultaten laden" });
  await meer.click();
  await expect(main.getByTestId("zoekresultaat")).toHaveCount(3);
  await expect(main).toContainText("Alle resultaten zijn geladen.");
  expect(vragen.at(-1)?.get("cursor")).toBe("volgende");

  await main.getByLabel("Soort").selectOption("files");
  await main.getByLabel("Bron", { exact: true }).selectOption(BRON.id);
  await main.getByLabel("Gewijzigd vanaf").fill("2026-11-01");
  await main.getByLabel("Gewijzigd tot en met").fill("2026-11-30");
  toestand = "veranderd";
  await zoek(page, "draak");
  const eerste = vragen.at(-1)!;
  expect([eerste.get("soort"), eerste.get("bron"), eerste.get("cursor")]).toEqual(["files", BRON.id, null]);
  expect(new Date(eerste.get("gewijzigd_voor")!).getTime()).toBeGreaterThan(new Date(eerste.get("gewijzigd_na")!).getTime());
  await main.getByRole("button", { name: "Meer resultaten laden" }).click();
  await expect(main.getByTestId("snapshot-veranderd")).toContainText("De resultaten zijn intussen veranderd.");
  await expect(main.getByRole("button", { name: "Meer resultaten laden" })).toHaveCount(0);
  await expectAccessible(page, "Zoeken veranderd");
  await main.getByRole("button", { name: "Opnieuw zoeken" }).click();
  await expect(main.getByTestId("zoekresultaat")).toHaveCount(2);
  expect(vragen.at(-1)?.get("cursor")).toBeNull();

  toestand = "uit";
  await zoek(page, "waar is de draak");
  await expect(kaart.getByTestId("antwoord-uit")).toContainText("Geen antwoord: de antwoordfunctie staat uit");
  await expect(kaart.getByTestId("antwoordtekst")).toHaveCount(0);
  await expect(kaart.getByTestId("passage")).toHaveCount(2);
  await expect(kaart).toContainText("Gezinsmap");
  await expectAccessible(page, "Zoeken antwoordfunctie uit");
  expect(mutaties).toEqual([]);
});
