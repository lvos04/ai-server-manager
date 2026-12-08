import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// "geen_apparaat": de nagebootste microfoon geeft NotFoundError (er is geen opname; spraak zelf wordt in de unit-tests bewezen).
// Microfoon en spraakdienst worden nagebootst in de browser; de breedtes komen uit de viewport-projecten van playwright.config.ts.
const SES = "11111111-1111-4111-8111-111111111111";
const status = (tts: boolean) => ({ status: "ok", resultaat: { capabilities: { typed_chat: "available", stt: "capability_unavailable", tts: tts ? "available" : "capability_unavailable" }, consent_text_version: "b15-2026-12" } });
const GEEN_SPRAAK = { status: "onbekend", reden: "capability_unavailable", melding_nl: "Spraakherkenning is niet beschikbaar.", observed_at: "2026-12-08T10:00:00Z" };

async function stel(page: Page, opts: { mic: "geweigerd" | "geen_apparaat"; tts?: boolean; status?: object }): Promise<{ spraakCalls: string[]; fouten: string[] }> {
  const spraakCalls: string[] = [];
  const fouten: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") fouten.push(m.text()); });
  await page.addInitScript((mic) => {
    const md = {
      getUserMedia: () => mic === "geweigerd" ? Promise.reject(new DOMException("Permission denied", "NotAllowedError")) : Promise.reject(new DOMException("geen apparaat", "NotFoundError")),
    };
    Object.defineProperty(navigator, "mediaDevices", { value: md, configurable: true });
  }, opts.mic);
  await page.route("**/api/v1/spraak/**", (r) => {
    const u = new URL(r.request().url());
    spraakCalls.push(`${r.request().method()} ${u.pathname}`);
    if (u.pathname.endsWith("/status")) return r.fulfill({ json: opts.status ?? status(opts.tts ?? false) });
    return r.fulfill({ json: { status: "ok", resultaat: { id: SES } } });
  });
  await page.route("**/api/v1/ai/chat", (r) => r.fulfill({ json: { onderwerp: null, uitkomst: "onbekend", bron: null, observed_at: new Date().toISOString() } }));
  await page.goto("/ai/chat");
  await ready(page);
  return { spraakCalls, fouten };
}

test("Spraak: geweigerde microfoon geeft een Nederlandse melding, het tekstveld werkt en er is geen console-fout (B15-001)", async ({ page }) => {
  const { fouten } = await stel(page, { mic: "geweigerd" });
  const knop = page.getByRole("button", { name: "Houd ingedrukt om te praten" });
  await knop.dispatchEvent("pointerdown");
  await expect(page.getByText(/Microfoon geweigerd/)).toBeVisible();
  await expect(page.getByTestId("privacy-indicator")).toHaveText("De microfoon is dicht.");
  await page.getByLabel("Je vraag").fill("Hoeveel apps zijn er?");
  await expect(page.getByLabel("Je vraag")).toHaveValue("Hoeveel apps zijn er?");
  expect(fouten.filter((f) => !/favicon|Failed to load resource/.test(f))).toEqual([]);
  await expectNoHorizontalScroll(page, "Spraak in de chat");
  await expectAccessible(page, "Spraak in de chat");
});

test("Spraak: spraakdienst uit (501) → knop uit met reden en het tekstveld werkt", async ({ page }) => {
  const { spraakCalls } = await stel(page, { mic: "geen_apparaat", status: GEEN_SPRAAK });
  const knop = page.getByRole("button", { name: "Houd ingedrukt om te praten" });
  await expect(knop).toHaveAttribute("aria-disabled", "true");
  await expect(page.getByText(/Spraak niet beschikbaar/)).toBeVisible();
  await knop.evaluate((e: HTMLButtonElement) => e.click());
  expect(spraakCalls.filter((c) => c.startsWith("POST"))).toEqual([]);
  await page.getByLabel("Je vraag").fill("Hoeveel apps zijn er?");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  await expect(page.locator("p", { hasText: /^Ik weet het niet\./ })).toBeVisible();
});

test("Spraak: gedempt geluid → geen uitspraakverzoek en het tekstantwoord blijft zichtbaar (B15-004)", async ({ page }) => {
  const { spraakCalls } = await stel(page, { mic: "geen_apparaat", tts: true });
  await expect(page.getByLabel(/Antwoord uitspreken/)).not.toBeChecked(); // standaard uit
  await page.getByLabel(/Antwoord uitspreken/).check();
  await page.getByLabel("Geluid dempen").check();
  await page.getByLabel("Je vraag").fill("Hoeveel apps zijn er?");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  await expect(page.locator("p", { hasText: /^Ik weet het niet\./ })).toBeVisible();
  await expect(page.getByText(/Geluid is gedempt/)).toBeVisible();
  expect(spraakCalls.filter((c) => /uitspraak|beurten/.test(c))).toEqual([]);
});

test("Spraak: zonder dempen volgt wel een uitspraakverzoek (positieve controle B15-004)", async ({ page }) => {
  const { spraakCalls } = await stel(page, { mic: "geen_apparaat", tts: true });
  await page.getByLabel(/Antwoord uitspreken/).check();
  await page.getByLabel("Je vraag").fill("Hoeveel apps zijn er?");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  await expect(page.locator("p", { hasText: /^Ik weet het niet\./ })).toBeVisible();
  await expect.poll(() => spraakCalls.filter((c) => /beurten/.test(c)).length).toBeGreaterThan(0);
  await expect.poll(() => spraakCalls.filter((c) => /uitspraak/.test(c)).length).toBeGreaterThan(0);
});

test("Spraak: eigen sessies wissen vraagt eerst een bevestiging", async ({ page }) => {
  const { spraakCalls } = await stel(page, { mic: "geen_apparaat", tts: true });
  await expect(page.getByText("Audio wordt niet opgeslagen. Transcripten blijven alleen tijdens deze sessie (max. 1 uur) en verdwijnen direct bij wissen.")).toBeVisible();
  await page.getByRole("button", { name: "Eigen spraaksessies wissen" }).click();
  expect(spraakCalls.filter((c) => c.startsWith("DELETE"))).toEqual([]);
  await page.getByRole("button", { name: "Annuleren" }).click();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
});
