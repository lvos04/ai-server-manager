import { expect, test, type Page, type Route } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// Antwoorden van de planner worden via de Hub-routes nagebootst in de browser; de breedtes komen uit de viewport-projecten.
const NU = () => new Date().toISOString();
const VERWIJDER = {
  status: "klaar", blokkades: [], wordt_verwijderd: [{ soort: "app", naam: "media-source-optimizer" }],
  blijft_bewaard: ["mso-data", "mediaguard-db"], herstelpunt_geldig_tot: null,
  herstelkaart: { gemaakt_op: "2026-12-08T10:00:00Z", rpo_uren: 24, catalogus_app: "media-source-optimizer", versie: "1.2", instructie_nl: "Koppel de opslag weer aan." },
};
const VERHUIS = {
  status: "beschikbaar", reden: null, melding_nl: null, datasets: [{ rol: "data", soort: "data", grootte_bytes: 1024 ** 3 }],
  geheimen: [{ naam: "DB_WACHTWOORD", invoeren_in: "Kluis van de Hub op de doelhost" }], stappen: ["Maak een export.", "Importeer op de doelhost."], opnieuw_kiezen: [],
  herstelkaart: { bron: "De oorspronkelijke app en datasets blijven in gebruik.", doel: "Doel.", terugweg: "Blijf bij een afwijking de bron-app gebruiken.", geldig_tot: "2026-12-09T10:00:00Z" },
};

async function appId(page: Page, runtime: string): Promise<string> {
  await page.goto("/apps");
  await ready(page);
  const items = ((await (await page.request.get("/api/v1/apps?limit=200")).json()) as { items: { id: string; runtime_id: string }[] }).items;
  const a = items.find((i) => i.runtime_id === runtime);
  expect(a, `app ${runtime} in de catalogus`).toBeTruthy();
  return a!.id;
}

async function open(page: Page, runtime: string, antwoorden: { verwijder?: object | number; verhuis?: object | number }, rol?: string): Promise<void> {
  const id = await appId(page, runtime);
  const geef = (a: object | number | undefined, plan: object) => (r: Route) =>
    typeof a === "number" ? r.fulfill({ status: a, json: { code: "emby_nooit_door_platform", message: "Het platform verwijdert Emby nooit." } })
      : r.fulfill({ json: a ?? { status: "ok", plan, observed_at: NU() } });
  await page.route("**/api/v1/verwijderen/*/verwijderplan", geef(antwoorden.verwijder, VERWIJDER));
  await page.route("**/api/v1/verwijderen/*/verhuisplan", geef(antwoorden.verhuis, VERHUIS));
  if (rol) {
    await page.route("**/api/v1/auth/me", async (r) => {
      const body = await (await r.fetch()).json();
      await r.fulfill({ json: { ...body, user: { ...body.user, role: rol } } });
    });
  }
  await page.goto(`/apps/${id}?tab=acties`);
  await ready(page);
}

test("Verwijderen: plan splitst wat verdwijnt en wat blijft; één bevestiging doet niets, de exacte appnaam activeert de knop", async ({ page }) => {
  await open(page, "media-source-optimizer", {});
  const blok = page.getByTestId("verwijderen-verhuizen");
  await expect(blok.getByTestId("wordt-verwijderd")).not.toContainText("mso-data");
  await expect(blok.getByTestId("blijft-bewaard")).toContainText("mediaguard-db");
  await expect(blok.getByTestId("herstelkaart")).toBeVisible();
  await expect(blok.getByTestId("verhuisstappen")).toContainText("Maak een export.");
  const posts: string[] = [];
  page.on("request", (r) => { if (r.method() === "POST" && new URL(r.url()).pathname === "/api/v1/actions") posts.push(r.url()); });
  await blok.getByTestId("verwijderen-doorgaan").click();
  await page.waitForTimeout(300);
  expect(posts).toEqual([]);
  const knop = blok.getByTestId("verwijderen-definitief");
  await expect(knop).toHaveAttribute("aria-disabled", "true");
  await knop.evaluate((e: HTMLButtonElement) => e.click());
  await blok.getByLabel(/Typ .* om te bevestigen/).fill("fout");
  await knop.evaluate((e: HTMLButtonElement) => e.click());
  await page.waitForTimeout(300);
  expect(posts).toEqual([]);
  await blok.getByLabel(/Typ .* om te bevestigen/).fill("media-source-optimizer");
  await expect(knop).not.toHaveAttribute("aria-disabled", "true");
  await expectNoHorizontalScroll(page, "Verwijderen en verhuizen");
  // Na het invullen staat de rij Terugzetten half onder de vaste kopbalk; axe telt dat als te klein doel (zie 48-netwerk).
  await page.evaluate(() => window.scrollTo(0, 0));
  await expectAccessible(page, "Verwijderen en verhuizen");
});

test("Verwijderen: planner onbereikbaar geeft een melding en geen knop Verwijderen", async ({ page }) => {
  const onbekend = { status: "onbekend", reden: "planner_niet_bereikbaar", observed_at: NU() };
  await open(page, "media-source-optimizer", { verwijder: onbekend, verhuis: onbekend });
  const blok = page.getByTestId("verwijderen-verhuizen");
  await expect(blok.getByTestId("planner-onbekend").first()).toContainText("De planner is nu niet bereikbaar.");
  await expect(blok.getByRole("button")).toHaveCount(0);
});

test("Verwijderen: geblokkeerd verhuisplan zonder herstelpunt toont geen stappen", async ({ page }) => {
  await open(page, "media-source-optimizer", {
    verwijder: { status: "ok", plan: { ...VERWIJDER, status: "geblokkeerd", blokkades: [{ code: "herstelpunt_ontbreekt", melding_nl: "Er is geen door de Hub bevestigd herstelpunt voor deze app." }], herstelkaart: null }, observed_at: NU() },
    verhuis: { status: "ok", plan: { ...VERHUIS, status: "geblokkeerd", reden: "herstelpunt_ontbreekt", melding_nl: "Zonder herstelpunt geen verhuisplan.", stappen: [], herstelkaart: null }, observed_at: NU() },
  });
  const blok = page.getByTestId("verwijderen-verhuizen");
  await expect(blok.getByTestId("verwijderen-geblokkeerd")).toBeVisible();
  await expect(blok.getByTestId("verhuis-geblokkeerd")).toContainText("Zonder herstelpunt");
  await expect(blok.getByRole("button")).toHaveCount(0);
});

test("Verwijderen: Emby (beschermd) heeft geen knop, wel uitleg", async ({ page }) => {
  await open(page, "emby", { verwijder: 403, verhuis: 403 });
  const blok = page.getByTestId("verwijderen-verhuizen");
  await expect(blok.getByTestId("verwijderen-beschermd")).toContainText("Emby blijft beschikbaar");
  await expect(blok.getByRole("button")).toHaveCount(0);
});

test("Verwijderen: viewer ziet het plan zonder knop", async ({ page }) => {
  await open(page, "media-source-optimizer", {}, "viewer");
  const blok = page.getByTestId("verwijderen-verhuizen");
  await expect(blok.getByTestId("verwijderplan")).toBeVisible();
  await expect(blok.getByRole("button")).toHaveCount(0);
});
