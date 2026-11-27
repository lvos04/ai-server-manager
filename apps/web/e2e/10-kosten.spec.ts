import { expect, test } from "@playwright/test";
import type { Meter, Periode } from "../src/lib/kosten";
import { kostenMeting } from "../tests/unit/fixtures/kosten";
import { expectAccessible, expectNoHorizontalScroll, expectTouchTargets, ready, setTheme, shot } from "./helpers";

test("Kosten zonder afzonderlijke meter en een budget instellen via de Hub", async ({ page }) => {
  await page.goto("/kosten");
  await ready(page);
  const main = page.getByRole("main");
  await main.getByLabel("Meter", { exact: true }).selectOption("nas_host");
  await expect(main).toContainText("Onbekend · Er is geen afzonderlijke meetreeks voor de NAS.");
  await expect(main).not.toContainText(/€\s*\d|\d[\d,.]*\s*€/);
  await expect(main.getByRole("img", { name: /Stroomkosten/ })).toHaveCount(0);
  await main.getByLabel("Waarschuwingsgrens").fill("12,555");
  await main.getByRole("button", { name: "Budget opslaan" }).click();
  await expect(main.locator("#budgetgrens:invalid")).toBeVisible();
  await expect(main).not.toContainText("Het budget is opgeslagen.");
  await main.getByLabel("Waarschuwingsgrens").fill("12,50");
  await main.getByLabel("Budgetperiode").selectOption("week");
  await main.getByRole("button", { name: "Budget opslaan" }).click();
  await expect(main).toContainText(/Ingestelde grens: 12,50 EUR per week/);
  await page.reload();
  await expect(main.getByLabel("Waarschuwingsgrens")).toHaveValue("12.50");
  await expect(main).toContainText("een actuele vergelijking met de grens ontbreekt");
  const tweede = await page.context().newPage();
  try {
    await tweede.goto("/kosten");
    await expect(tweede.getByLabel("Waarschuwingsgrens")).toHaveValue("12.50");
    await main.getByLabel("Waarschuwingsgrens").fill("15,75");
    await main.getByRole("button", { name: "Budget opslaan" }).click();
    await expect(main).toContainText("Ingestelde grens: 15,75 EUR per week");
    await tweede.getByLabel("Waarschuwingsgrens").fill("30");
    await tweede.getByRole("button", { name: "Budget opslaan" }).click();
    const melding = tweede.getByRole("main").getByRole("alert");
    await expect(melding).toHaveAttribute("data-code", "precondition_failed");
    await expect(melding).toContainText("intussen gewijzigd");
    await expect(tweede.getByLabel("Waarschuwingsgrens")).toHaveValue("15.75");
  } finally {
    await tweede.close();
  }
  await main.getByRole("button", { name: "Waarschuwing uitzetten" }).click();
  await expect(main).toContainText("De budgetwaarschuwing staat uit.");
});

test("Kosten per tijdvak, meter en meetkwaliteit zijn ook met het toetsenbord te lezen", async ({ page }, info) => {
  let toestand: "gevuld" | "oud" | "uitval" | "geweigerd" = "gevuld";
  const aanvragen: URLSearchParams[] = [];
  const wijzigingen: string[] = [];
  page.on("request", (request) => {
    const pad = new URL(request.url()).pathname;
    if (pad.startsWith("/api/v1/") && request.method() !== "GET") wijzigingen.push(pad);
  });
  await page.route("**/api/v1/kosten/budget", (route) => route.fulfill({
    json: { grens: "5", periode: "dag", valuta: "EUR" }, headers: { ETag: '"proefbudget"' },
  }));
  await page.route("**/api/v1/kosten?*", async (route) => {
    expect(route.request().method()).toBe("GET");
    const query = new URL(route.request().url()).searchParams;
    aanvragen.push(query);
    if (toestand === "geweigerd") return route.fulfill({ status: 403, json: { code: "forbidden", message: "Het leesrecht ontbreekt." } });
    if (toestand === "uitval") return route.abort();
    const data = kostenMeting(query.get("periode") as Periode);
    data.meterrol = query.get("meterrol") as Meter;
    data.budgetstatus = "overschreden";
    if (toestand === "oud") {
      for (const cijfer of [data.totaal.stroomkosten, data.totaal.verbruik])
        Object.assign(cijfer, { measurement_quality: "unknown", waarde: null, aanname: null, reden: "meting_verouderd" });
    }
    return route.fulfill({ json: data });
  });
  await page.goto("/kosten");
  await ready(page);
  const main = page.getByRole("main");
  await main.getByLabel("Datum", { exact: true }).fill("2026-10-25");
  await main.getByLabel("Richting").selectOption("export");
  await main.getByLabel("Meter").selectOption("airco_outdoor");
  await expect(main.getByRole("heading", { name: "Buitenunit (gedeeld)" })).toBeVisible();
  await expect(main).not.toContainText(/binnenunit/i);
  await expect(main.getByLabel("Richting")).toHaveCount(0);
  await expect(main.getByText("≈ € 6,25 · geschat", { exact: true })).toBeVisible();
  await expect(main).toContainText("Budget overschreden voor de netafname");
  const grafiek = main.getByRole("figure");
  const plot = grafiek.getByRole("img", { name: /Stroomkosten per uur/ });
  await plot.focus();
  await plot.press("Home");
  await plot.press("ArrowRight");
  await plot.press("ArrowRight");
  await expect(grafiek.locator("[aria-live=polite]")).toContainText("≈ € 0,25 · geschat");
  await expect(grafiek.locator("[aria-live=polite]")).toContainText("0 van 1 uur gemeten");
  await plot.press("Escape");
  const tabelknop = main.getByText("Toon als tabel", { exact: true });
  await tabelknop.focus();
  await page.keyboard.press("Enter");
  const tabel = main.getByRole("table", { name: "Stroomkosten per uur" });
  await expect(tabel.getByRole("row")).toHaveCount(26);
  await expect(tabel.getByRole("row").filter({ hasText: /02:00 GMT\+2/ })).toContainText("geschat");
  await expect(tabel.getByRole("row").filter({ hasText: /02:00 GMT\+1/ })).toContainText("gemeten");
  for (const thema of ["licht", "donker"] as const) {
    await setTheme(page, thema);
    await expectNoHorizontalScroll(page, "Kosten met geopende tabel");
    await expectTouchTargets(page, "Kosten");
    await expectAccessible(page, "Kosten");
    await tabelknop.click();
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await shot(page, info, "kosten-gevuld-" + thema);
    await tabelknop.click();
  }
  for (const [periode, dagen] of [["week", 7], ["maand", 31]] as const) {
    await main.getByLabel("Periode", { exact: true }).selectOption(periode);
    await main.getByText("Toon als tabel", { exact: true }).click();
    await expect(main.getByRole("table", { name: "Stroomkosten per dag" }).getByRole("row")).toHaveCount(dagen + 1);
    expect(aanvragen.at(-1)?.get("richting")).toBe("import");
    expect(aanvragen.at(-1)?.get("datum")).toBe("2026-10-25");
  }
  toestand = "oud";
  await main.getByRole("button", { name: "Kosten vernieuwen" }).click();
  await expect(main.getByText("Verouderde gegevens", { exact: true })).toBeVisible();
  await expect(main.getByText(/Onbekend · Verouderd/).first()).toBeVisible();
  toestand = "uitval";
  await main.getByRole("button", { name: "Kosten vernieuwen" }).click();
  await expect(main).toContainText("Je ziet de laatst opgehaalde gegevens.");
  toestand = "geweigerd";
  await main.getByRole("button", { name: "Opnieuw proberen" }).click();
  const weigering = main.getByRole("alert");
  await expect(weigering).toHaveAttribute("data-code", "forbidden");
  await expect(weigering).toContainText("HTTP 403");
  await expect(main.getByRole("figure")).toHaveCount(0);
  await expect(main.getByRole("heading", { name: "Budgetwaarschuwing" })).toHaveCount(0);
  expect(wijzigingen).toEqual([]);
});
