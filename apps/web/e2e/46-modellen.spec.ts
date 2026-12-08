import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// De breedtes komen uit de viewport-projecten van playwright.config.ts.
const soort = (sleutel: string, kind: string, titel: string, producent: string | null, afnemers: string[], extra: object = {}) => ({
  sleutel, kind, titel, producent, status: "uit", reden: null, afnemers, terugval: `Zonder ${titel.toLowerCase()} werkt de klassieke route.`, installeerbaar: producent !== null, ...extra,
});
const DATA = {
  observed_at: new Date().toISOString(),
  gpu: { keuze_beschikbaar: false, standaard: "geen", tekst: "uit (geen GPU; meting D08 ontbreekt)" },
  soorten: [
    soort("spraakherkenning", "stt", "Spraakherkenning", "stt", ["jelly-leon"]),
    soort("uitspraak", "tts", "Uitspraak", "tts", ["zoeken-en-persoonlijke-ai"]),
    soort("taalmodel", "llm", "Taalmodel", "ollama", ["zoeken-en-persoonlijke-ai"]),
    soort("vertaling", "mt", "Vertaling", null, ["jelly-leon"], { status: "niet_beschikbaar", reden: "Nog niet beschikbaar: wacht op S-P5-103.", installeerbaar: false }),
    soort("embeddings", "embeddings", "Embeddings", null, [], { status: "niet_beschikbaar", reden: "Uit door besluit BG-06: er is geen actieve producent.", installeerbaar: false }),
  ],
};

async function open(page: Page, antwoord: { status: number; json: object } = { status: 200, json: DATA }, rol?: string): Promise<void> {
  await page.route("**/api/v1/catalog/model-apps", (r) => r.fulfill(antwoord));
  if (rol) {
    await page.route("**/api/v1/auth/me", async (r) => {
      const body = await (await r.fetch()).json();
      await r.fulfill({ json: { ...body, user: { ...body.user, role: rol } } });
    });
  }
  await page.goto("/apps/modellen");
  await ready(page);
}

test("Modellen: vijf soorten, standaard uit, GPU uit met reden, geen knop bij vertaling en embeddings", async ({ page }) => {
  await open(page);
  for (const s of DATA.soorten) await expect(page.getByTestId(`soort-${s.sleutel}`)).toBeVisible();
  await expect(page.getByTestId("soort-spraakherkenning").getByTestId("status")).toHaveText("uit");
  await expect(page.getByTestId("soort-vertaling").getByTestId("status")).toHaveText("niet beschikbaar");
  await expect(page.getByTestId("soort-spraakherkenning").getByTestId("afnemers")).toHaveText("Jelly Leon");
  await expect(page.getByTestId("soort-embeddings").getByTestId("producent")).toContainText("BG-06");
  await expect(page.getByTestId("soort-vertaling").getByTestId("installeren")).toHaveCount(0);
  await expect(page.getByTestId("soort-embeddings").getByTestId("installeren")).toHaveCount(0);
  await expect(page.getByTestId("modellen")).not.toContainText(/storing/i);
  const gpu = page.getByTestId("soort-taalmodel").getByRole("button", { name: "GPU gebruiken" });
  await expect(gpu).toHaveAttribute("aria-disabled", "true");
  await expect(page.getByTestId("soort-taalmodel").getByTestId("gpu")).toContainText("meting D08 ontbreekt");
  await gpu.evaluate((e: HTMLButtonElement) => e.click());
  await expect(page).toHaveURL(/\/apps\/modellen$/);
  await expectNoHorizontalScroll(page, "Lokale modellen");
  await expectAccessible(page, "Lokale modellen");
});

test("Modellen: operator ziet Installeren, viewer niet", async ({ page }) => {
  await open(page, undefined, "operator");
  await expect(page.getByTestId("installeren")).toHaveCount(3);
});

test("Modellen: viewer ziet geen installatieknop", async ({ page }) => {
  await open(page, undefined, "viewer");
  await expect(page.getByTestId("installeren")).toHaveCount(0);
});

test("Modellen: Hub-fout toont het foutpaneel", async ({ page }) => {
  await open(page, { status: 503, json: { code: "dienst_onbereikbaar", message: "De Hub is niet bereikbaar." } });
  await expect(page.getByText("Modellen ophalen mislukt")).toBeVisible();
});
