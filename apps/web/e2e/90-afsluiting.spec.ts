/**
 * Afsluitende scenario's (desktop): NAS offline → onbekend/verouderd (nooit groen), browser offline met service
 * worker, rolrechten (kijker kan niets wijzigen), client-IP niet te vervalsen via X-Forwarded-For, en nog steeds
 * geen enkele schrijfaanroep tot aan de afzonderlijke proef met één goedgekeurde herstart op de fake NAS.
 */
import { documentatieAdres } from "../tests/adressen";
import { expect, request as pwRequest, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { ADMIN, KIND, VIEWER, control, expectAccessible, nasMutations, ready, setNas, shot, stackState } from "./helpers";

test.describe.configure({ mode: "serial" });

test("NAS offline: vernieuwen faalt eerlijk, inventaris wordt verouderd/onbekend en Home toont ‘onbekend’", async ({ page }, info) => {
  await setNas(false);
  try {
    await page.goto("/server");
    await ready(page);
    await page.getByTestId("inventaris-vernieuwen").click();
    await expect(page.getByTestId("vernieuwen-status")).toContainText("niet volledig gelukt", { timeout: 60_000 });
    await expect(page.getByTestId("sectie-pools")).toContainText("Verouderd");
    await expect(page.getByTestId("onbekend-pools")).toContainText("unreachable");
    // O-03: de laatst bekende pool blijft zichtbaar (gedempt), maar nooit meer als gezond.
    await expect(page.getByTestId("sectie-pools")).toContainText("testpool");
    await expect(page.getByTestId("sectie-pools").locator('[data-status="healthy"]')).toHaveCount(0);
    await shot(page, info, "server-nas-offline");
    await page.goto("/");
    await ready(page);
    await expect(page.getByTestId("kaart-opslag")).toContainText("Laatst bekend");
    await expect(page.getByTestId("kaart-opslag")).toContainText("Verouderd");
    await expect(page.getByTestId("waarde-opslag")).toContainText("laatst bekende waarde, verouderd");
    await expect(page.getByTestId("kaart-opslag").locator('[data-status="healthy"]')).toHaveCount(0);
    await expect(page.getByTestId("totaalstatus")).not.toContainText("Alles gezond");
    await shot(page, info, "home-nas-offline");
  } finally {
    await setNas(true);
  }
  await page.goto("/server");
  await ready(page);
  await page.getByTestId("inventaris-vernieuwen").click();
  await expect(page.getByTestId("vernieuwen-status")).toHaveText("Inventaris vernieuwd.", { timeout: 60_000 });
  await expect(page.getByTestId("sectie-pools")).toContainText("Gezond");
});

test("browser offline: duidelijke offline-status; app-schil uit de service worker, gegevens onbekend", async ({ page, context }) => {
  await page.goto("/instellingen/apparaat");
  await ready(page);
  await expect(page.getByTestId("pwa-status")).toHaveAttribute("data-state", "actief", { timeout: 30_000 });
  await page.goto("/server");
  await ready(page);
  await context.setOffline(true);
  try {
    await expect(page.getByTestId("offline-banner")).toBeVisible();
    await expect(page.getByTestId("offline-banner")).toContainText("Gegevens zijn niet actueel");
    // Herladen terwijl offline: de bewaarde schil laadt, maar gegevens blijven onbekend (nooit uit een oude kopie).
    await page.reload();
    await expect(page.getByTestId("offline-banner")).toBeVisible();
    await expect(page.getByTestId("error-panel")).toContainText("Geen verbinding met de Hub");
    // Een nog nooit bezochte pagina: de offlinepagina.
    await page.goto("/kosten");
    await expect(page.getByTestId("offline-pagina")).toContainText("Geen verbinding met de Hub");
  } finally {
    await context.setOffline(false);
  }
  await page.goto("/server");
  await ready(page);
  await expect(page.getByTestId("offline-banner")).toHaveCount(0);
  await expect(page.getByTestId("sectie-pools")).toContainText("Gezond");
});

test("rolrechten: beheerder maakt een kijker; de kijker kan niets invullen, meten of koppelen", async ({ page, browser }) => {
  // Oud anker: /instellingen#gebruikers stuurt door naar de subpagina.
  await page.goto("/instellingen#gebruikers");
  await expect(page).toHaveURL(/\/instellingen\/toegang$/);
  await ready(page);
  const users = page.getByTestId("gebruikers");
  await users.getByRole("button", { name: "Gebruiker toevoegen" }).click();
  await users.getByLabel("Gebruikersnaam").fill(VIEWER.username);
  await users.getByLabel("Eerste wachtwoord").fill(VIEWER.password);
  await expect(users.getByRole("button", { name: "Gebruiker aanmaken" })).toHaveAttribute("aria-disabled", "true");
  await users.getByLabel(/^Kijker/).check();
  await users.getByRole("button", { name: "Gebruiker aanmaken" }).click();
  await expect(users).toContainText(`Gebruiker ${VIEWER.username} aangemaakt.`);

  const opgegevenAdres = documentatieAdres(9);
  const ctx = await browser.newContext({ storageState: undefined, extraHTTPHeaders: { "X-Forwarded-For": opgegevenAdres } });
  const v = await ctx.newPage();
  await v.goto("/inloggen");
  await v.getByLabel("Gebruikersnaam").fill(VIEWER.username);
  await v.getByLabel("Wachtwoord").fill(VIEWER.password);
  await v.getByRole("button", { name: "Inloggen" }).click();
  await expect(v).toHaveURL(/\/$/);
  await ready(v);
  await v.goto("/onboarding/besluit/D03");
  await ready(v);
  await expect(v.getByText("Invullen kan alleen een beheerder.")).toBeVisible();
  await expect(v.getByTestId("opslaan")).toHaveCount(0);
  await expect(v.getByTestId("meten")).toHaveCount(0);
  await expect(v.getByText("Meten kan vanaf de rol operator.")).toBeVisible();
  await v.goto("/onboarding/truenas");
  await ready(v);
  await expect(v.getByTestId("key-opslaan")).toHaveCount(0);
  await expect(v.getByTestId("verbinding-testen")).toHaveCount(0);
  await v.goto("/kosten");
  await expect(v.getByText("Een beheerder kan het budget wijzigen.")).toBeVisible();
  await expect(v.getByRole("button", { name: "Budget opslaan" })).toHaveCount(0);
  await v.goto("/server");
  await ready(v);
  await expect(v.getByTestId("inventaris-vernieuwen")).toHaveCount(0);
  await expectAccessible(v, "server als kijker");
  // Diensten en noodaccount: kijker ziet geen koppel-, rotatie- of intrekknoppen (RolMelding).
  await v.goto("/instellingen/diensten");
  await ready(v);
  await expect(v.getByTestId("rolmelding")).toBeVisible();
  await expect(v.getByTestId("dienst-koppelen")).toHaveCount(0);
  const bestaandeApps = v.getByRole("region", { name: "Bestaande apps" });
  await expect(bestaandeApps.getByRole("heading", { name: "MediaGuard" })).toBeVisible();
  await expect(bestaandeApps.locator("input, form")).toHaveCount(0);
  await expect(v.getByRole("button", { name: /Intrekken|Ontkoppelen|Rotatie/ })).toHaveCount(0);
  await v.goto("/instellingen/noodaccount");
  await ready(v);
  await expect(v.getByTestId("rolmelding")).toBeVisible();
  await expect(v.getByTestId("noodaccount-instellen")).toHaveCount(0);
  // Incidenten: kijker kan lezen maar niet erkennen of oplossen.
  await v.goto("/problemen");
  await ready(v);
  await expect(v.getByTestId("incidenten-inbox")).toBeVisible();
  await expect(v.getByTestId("oplossen")).toHaveCount(0);
  // De API weigert het ook (niet alleen de UI): rechtstreekse schrijfpoging als kijker → 403.
  const res = await v.evaluate(async () => {
    const csrf = document.cookie.split("; ").find((c) => c.startsWith("hub_csrf="))?.split("=")[1] ?? "";
    const r = await fetch("/api/v1/truenas/api-key", {
      method: "PUT",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ api_key: "kijker-probeert-dit-0123456789" }),
    });
    return { status: r.status, body: await r.json() };
  });
  expect(res.status).toBe(403);
  expect(res.body.code).toBe("forbidden");
  // Een vervalste X-Forwarded-For van de browser wordt niet overgenomen: de sessie toont het echte adres.
  await v.goto("/instellingen#sessies");
  await expect(v).toHaveURL(/\/instellingen\/account$/);
  await ready(v);
  await expect(v.getByTestId("sessies")).toContainText("127.0.0.1");
  await expect(v.getByTestId("sessies")).not.toContainText(opgegevenAdres);
  await ctx.close();
});

test("kind (O-05): eigen schil Home · Kijken · Zoeken · Ik, geen zijbalk of systeemstatus; beheerroutes kindvriendelijk 403", async ({ page, browser }, info) => {
  await page.goto("/instellingen/toegang");
  await ready(page);
  const users = page.getByTestId("gebruikers");
  await users.getByRole("button", { name: "Gebruiker toevoegen" }).click();
  await users.getByLabel("Gebruikersnaam").fill(KIND.username);
  await users.getByLabel("Eerste wachtwoord").fill(KIND.password);
  await users.getByLabel(/^Kind/).check();
  await users.getByRole("button", { name: "Gebruiker aanmaken" }).click();
  await expect(users).toContainText(`Gebruiker ${KIND.username} aangemaakt.`);

  for (const width of [390, 1440]) {
    const ctx = await browser.newContext({ storageState: undefined, viewport: { width, height: 900 } });
    const k = await ctx.newPage();
    await k.goto("/inloggen");
    await k.getByLabel("Gebruikersnaam").fill(KIND.username);
    await k.getByLabel("Wachtwoord").fill(KIND.password);
    await k.getByRole("button", { name: "Inloggen" }).click();
    await expect(k.getByTestId("kind-home")).toBeVisible();
    await expect(k.getByTestId("kind-nav").getByRole("link")).toHaveText(["Home", "Kijken", "Zoeken", "Ik"]);
    await expect(k.getByTestId("sidebar")).toHaveCount(0);
    await expect(k.getByTestId("systeemstatus")).toHaveCount(0);
    await expect(k.locator("body")).not.toContainText("Problemen");
    await expectAccessible(k, `kind home ${width}`);
    if (width === 390) await shot(k, info, "kind-home");
    await k.goto("/server");
    await expect(k.getByTestId("kind-403")).toContainText("Dit scherm is niet voor jou");
    await expectAccessible(k, `kind 403 ${width}`);
    await k.goto("/media");
    await expect(k.getByTestId("kind-403")).toBeVisible();
    await expect(k.locator("body")).not.toContainText(/Watch Together|Intro en aftiteling|Mediakwaliteit|Bekijk problemen/);
    await k.getByTestId("kind-nav").getByRole("link", { name: "Kijken" }).click();
    await expect(k.locator("main h1")).toHaveText("Kijken");
    // De API weigert kind zelf ook (de UI is nooit de poortwachter).
    const status = await k.evaluate(async () => (await fetch("/api/v1/inventory")).status);
    expect(status).toBe(403);
    // S-G4-36 (b): ook de kwaliteitsroutes weigeren een kind zelf (403), de kaart en de inbox staan er niet.
    const kwaliteit = await k.evaluate(async () => {
      const basis = "/api/v1/adapterkoppelingen/00000000-0000-4000-8000-000000000000/jelly-leon";
      return [(await fetch(`${basis}/items?type=quality_summary`)).status, (await fetch(`${basis}/items?type=quality_finding`)).status, (await fetch(`${basis}/evidence/o_${"b".repeat(32)}`)).status];
    });
    expect(kwaliteit).toEqual([403, 403, 403]);
    // S-G4-37 (b): ook Apparaten, Afspelen en GPU-banen: kinderschil-403 op het scherm en 403 op de API.
    await k.goto("/media/apparaten");
    await expect(k.getByTestId("kind-403")).toBeVisible();
    await expect(k.locator("body")).not.toContainText(/Apparaten \(Jelly Leon\)|GPU-banen|Direct Play/);
    const apparaten = await k.evaluate(async () => {
      const basis = "/api/v1/adapterkoppelingen/00000000-0000-4000-8000-000000000000/jelly-leon";
      return Promise.all(["device", "playback_stats", "gpu_lane"].map(async (t) => (await fetch(`${basis}/items?type=${t}`)).status));
    });
    expect(apparaten).toEqual([403, 403, 403]);
    // S-G4-34 (b): Aanbevelingen (kaart en detail): kinderschil-403 op het scherm en 403 op de API.
    await k.goto("/media/aanbevelingen");
    await expect(k.getByTestId("kind-403")).toBeVisible();
    await expect(k.locator("body")).not.toContainText(/Aanbevelingen \(Jelly Leon\)|NDCG@10|Evaluatiehistorie/);
    const aanbevelingen = await k.evaluate(async () => {
      const basis = "/api/v1/adapterkoppelingen/00000000-0000-4000-8000-000000000000/jelly-leon";
      return Promise.all(["recommender_status", "recommender_evaluation"].map(async (t) => (await fetch(`${basis}/items?type=${t}`)).status));
    });
    expect(aanbevelingen).toEqual([403, 403]);
    await ctx.close();
  }
});

test("kind (S-G4-35, negatief b): geen enkele Jelly Leon-kaart, link of subroute zichtbaar of bereikbaar, op elke breedte; de API geeft 403", async ({ browser }) => {
  const basis = "/api/v1/adapterkoppelingen/00000000-0000-4000-8000-000000000000/jelly-leon";
  for (const width of [360, 390, 768, 1440]) {
    const ctx = await browser.newContext({ storageState: undefined, viewport: { width, height: 900 } });
    const k = await ctx.newPage();
    await k.goto("/inloggen");
    await k.getByLabel("Gebruikersnaam").fill(KIND.username);
    await k.getByLabel("Wachtwoord").fill(KIND.password);
    await k.getByRole("button", { name: "Inloggen" }).click();
    await expect(k.getByTestId("kind-home")).toBeVisible();
    for (const pad of ["/media", "/media/aanbevelingen", "/media/apparaten"]) {
      await k.goto(pad);
      await expect(k.getByTestId("kind-403")).toContainText("Dit scherm is niet voor jou");
      await expect(k.getByTestId("media-jelly")).toHaveCount(0);
      await expect(k.locator('[data-testid^="jelly-"]')).toHaveCount(0);
      await expect(k.locator('a[href^="/media"]')).toHaveCount(0);
      await expect(k.locator("body")).not.toContainText(/Jelly Leon|Watch Together|Mediakwaliteit|GPU-banen|Aanbevelingen|Direct Play|Intro en aftiteling/);
    }
    const statussen = await k.evaluate(async (b) => {
      const routes = ["watch_together_stats", "recommender_status", "recommender_evaluation", "quality_summary", "quality_finding", "device", "playback_stats", "gpu_lane", "segment_coverage"]
        .map((t) => `${b}/items?type=${t}`);
      routes.push(`${b}/evidence/o_${"b".repeat(32)}`, `${b}/bibliotheek`, "/api/v1/adapterkoppelingen/jelly-leon/registraties");
      return Promise.all(routes.map(async (u) => (await fetch(u)).status));
    }, basis);
    expect(statussen.every((s) => s === 403)).toBe(true);
    await ctx.close();
  }
});

test("diensten: intrekken pas na het typen van de app-id; daarna ‘Ingetrokken’ (neutraal)", async ({ page }) => {
  await page.goto("/instellingen/diensten");
  await ready(page);
  const dienst = page.getByTestId("dienst-home-control-hub");
  await dienst.getByRole("button", { name: /Intrekken/ }).click();
  const blok = dienst.getByTestId("intrek-blok");
  await expect(blok.getByTestId("intrekken-bevestigen")).toHaveAttribute("aria-disabled", "true");
  await blok.getByLabel("Typ home-control-hub om te bevestigen.").fill("home-control");
  await expect(blok.getByTestId("intrekken-bevestigen")).toHaveAttribute("aria-disabled", "true");
  await blok.getByLabel("Typ home-control-hub om te bevestigen.").fill("home-control-hub");
  await blok.getByTestId("intrekken-bevestigen").click();
  await expect(page.getByTestId("dienst-home-control-hub")).toHaveCount(0);
  await page.getByLabel(/Ingetrokken diensten tonen/).check();
  await expect(page.getByTestId("dienst-home-control-hub")).toContainText("Ingetrokken");
  await expect(page.getByTestId("dienst-home-control-hub").locator('[data-status="healthy"]')).toHaveCount(0);
});

test("executor koppelen via de eigen statuspagina, echt verstuurd in de browser (§3.9; review N-01)", async ({ page, browser, baseURL }) => {
  const st = stackState();
  // Tegen de alles-in-één image (HUB_E2E_BASE_URL) start de teststack geen executor; de rooktest dekt die image.
  test.skip(!st.executor_url && Boolean(process.env.HUB_E2E_BASE_URL), "geen executor in de stack tegen de image");
  expect(st.executor_url, "de teststack hoort de executor te starten").toBeTruthy();
  const executorUrl = st.executor_url!;
  // Hub: koppelcode (30 min) + vingerafdruk via de onboarding, zoals de beheerder dat doet.
  await page.goto("/onboarding/executor");
  await ready(page);
  await page.getByTestId("executor-koppelcode-maken").click();
  const code = await page.getByTestId("koppelcode-waarde").locator("code").getAttribute("data-waarde");
  const vinger = await page.getByTestId("koppelcode-vingerafdruk").locator("code").getAttribute("data-waarde");
  expect(code).toMatch(/^[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4}$/);
  expect(vinger).toMatch(/^[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4}$/);

  // Executor-statuspagina in een eigen context (geen Hub-sessie), zoals in een nieuw tabblad.
  const ctx = await browser.newContext({ locale: "nl-NL" });
  try {
    const ex = await ctx.newPage();
    const origins: string[] = [];
    ex.on("request", (r) => {
      if (r.method() === "POST") void r.allHeaders().then((h) => origins.push(h["origin"] ?? "(geen)"));
    });
    const eerste = await ex.goto(`${executorUrl}/`);
    expect(eerste?.headers()["referrer-policy"]).toBe("same-origin");
    await expect(ex.getByRole("heading", { name: "Koppelen" })).toBeVisible();
    // Contract 1.3 §3.7 punt 6: negatieve gevallen tegen de echte executor, met de echte formuliercode en cookie van
    // deze browsercontext. Elk geweigerd verzoek → 403, gaat niet naar de Hub en telt niet als poging.
    const csrf = await ex.locator('input[name="csrf"]').getAttribute("value");
    const form = { csrf: csrf!, hub_adres: baseURL!, koppelcode: code!, hub_vingerafdruk: vinger! };
    const weiger = async (headers: Record<string, string>, via = ctx.request) => {
      const r = await via.post(`${executorUrl}/koppelen`, { form, headers, maxRedirects: 0 });
      return { status: r.status(), tekst: await r.text() };
    };
    for (const [naam, headers] of [
      ["Origin: null", { Origin: "null" }],
      ["vreemde Origin", { Origin: "http://aanvaller.invalid" }],
      ["Sec-Fetch-Site: same-site", { Origin: executorUrl, "Sec-Fetch-Site": "same-site" }],
      ["Sec-Fetch-Site: cross-site", { Origin: executorUrl, "Sec-Fetch-Site": "cross-site" }],
    ] as const) {
      const r = await weiger(headers);
      expect(r.status, naam).toBe(403);
      expect(r.tekst, naam).toContain("herkomst_onjuist");
    }
    // Niet-toegestane Host (DNS-rebinding: Origin = Host = een publieke naam).
    const port = new URL(executorUrl).port;
    const host = await weiger({ Host: `rebind.example.com:${port}`, Origin: `http://rebind.example.com:${port}` });
    expect(host.status).toBe(403);
    expect(host.tekst).toContain("host_niet_toegestaan");
    // Geen cookie: een losse context zonder de formuliercookie.
    const zonderCookie = await pwRequest.newContext();
    try {
      const r = await weiger({ Origin: executorUrl }, zonderCookie);
      expect(r.status).toBe(403);
      expect(r.tekst).toContain("formuliercode_onjuist");
    } finally {
      await zonderCookie.dispose();
    }
    // Elk antwoord zette een nieuwe formuliercookie in deze context: laad de pagina opnieuw, zoals een gebruiker.
    await ex.goto(`${executorUrl}/`);
    await expect(ex.getByRole("heading", { name: "Koppelen" })).toBeVisible();
    // Eerst een verkeerde vingerafdruk: de executor koppelt niet en zegt waarom (veldfout), niets opgeslagen.
    await ex.getByLabel("Adres van de Hub").fill(baseURL!);
    await ex.getByLabel("Koppelcode").fill(code!);
    await ex.getByLabel("Vingerafdruk van de Hub").fill("AAAA-BBBB-CCCC-DDDD");
    await ex.getByRole("button", { name: "Koppelen met de Hub" }).click();
    await expect(ex.locator("#vinger-fout")).toBeVisible();
    await expect(ex.getByRole("heading", { name: "Koppelen" })).toBeVisible();
    // Daarna de juiste vingerafdruk met dezelfde code: de code is pas na een geslaagde koppeling verbruikt.
    await ex.getByLabel("Adres van de Hub").fill(baseURL!);
    await ex.getByLabel("Koppelcode").fill(code!);
    await ex.getByLabel("Vingerafdruk van de Hub").fill(vinger!);
    await ex.getByRole("button", { name: "Koppelen met de Hub" }).click();
    await expect(ex.locator("body")).toContainText("Gekoppeld met de Hub");
    // Het formulier is weg na de eerste koppeling (§3.7); de vingerafdruk staat ter vergelijking op de pagina.
    await ex.goto(`${executorUrl}/`);
    await expect(ex.getByRole("heading", { name: "Koppelen" })).toHaveCount(0);
    await expect(ex.locator("body")).toContainText(vinger!);
    // De browser stuurde bij beide POST's de echte oorsprong mee, nooit `null` (N-01).
    await expect.poll(() => origins.length).toBe(2);
    expect(new Set(origins)).toEqual(new Set([executorUrl]));

    // Contract 1.3 §3.7 punt 6 via §3.9 (R-VEILIG-5): het sleutelformulier en één beheeractie, echt verstuurd in de
    // browser tegen de nep-TrueNAS van de teststack. De sleutels komen nooit terug in de pagina.
    const sleutel = st.executor_sleutel;
    const nieuw = st.executor_sleutel_nieuw;
    expect(sleutel && nieuw, "de teststack hoort de schrijfsleutels van de executor te geven").toBeTruthy();
    await expect(ex.getByRole("heading", { name: "TrueNAS-schrijfsleutel" })).toBeVisible();
    // Stap 1: alleen de TLS-vingerafdruk van TrueNAS; de sleutel is nog niet verstuurd en niet bewaard.
    await ex.getByLabel("TrueNAS-API-sleutel met schrijfrechten").fill(sleutel!);
    await ex.getByRole("button", { name: "Sleutel testen en opslaan" }).click();
    await expect(ex.locator("body")).toContainText("Controleer de vingerafdruk van TrueNAS");
    expect(await ex.content()).not.toContain(sleutel!);
    // Stap 2: dezelfde sleutel nogmaals = bevestigen; live getest tegen precies dat certificaat en opgeslagen.
    await ex.getByLabel("TrueNAS-API-sleutel met schrijfrechten").fill(sleutel!);
    await ex.getByRole("button", { name: "Sleutel testen en opslaan" }).click();
    await expect(ex.locator("body")).toContainText("De schrijfsleutel is getest en opgeslagen.");
    await expect(ex.getByRole("heading", { name: "Ontkoppelen of sleutel vervangen" })).toBeVisible();
    await expect(ex.locator("body")).toContainText(`Eindigt op ${sleutel!.slice(-4)}`);
    expect(await ex.content()).not.toContain(sleutel!);
    // Beheer: de sleutel vervangen, met de huidige sleutel als bewijs (BN-2 a).
    await ex.getByLabel("Huidige TrueNAS-API-sleutel met schrijfrechten").fill(sleutel!);
    await ex.getByLabel("Nieuwe sleutel (alleen bij vervangen)").fill(nieuw!);
    await ex.getByRole("button", { name: "Sleutel vervangen" }).click();
    await expect(ex.locator("body")).toContainText("De schrijfsleutel is vervangen.");
    await expect(ex.locator("body")).toContainText(`Eindigt op ${nieuw!.slice(-4)}`);
    const pagina = await ex.content();
    expect(pagina).not.toContain(sleutel!);
    expect(pagina).not.toContain(nieuw!);
    // Ook bij deze drie POST's stuurde de browser de echte oorsprong mee.
    await expect.poll(() => origins.length).toBe(5);
    expect(new Set(origins)).toEqual(new Set([executorUrl]));
  } finally {
    await ctx.close();
  }
  // De Hub ziet de executor als gekoppeld (neutraal, geen groen: koppelen zegt niets over gezondheid).
  await expect(page.getByTestId("koppeling-gemeld")).toBeVisible({ timeout: 30_000 });
  await page.reload();
  await ready(page);
  await expect(page.getByTestId("executor-koppelen")).toContainText("Gekoppeld");
  await expect(page.getByTestId("executor-koppelen").locator('[data-status="healthy"]')).toHaveCount(0);
});

test("na alle scenario’s: geen enkele schrijfaanroep op de NAS; uitloggen sluit de sessie", async ({ page }) => {
  expect(await nasMutations()).toEqual([]);
  await page.goto("/instellingen/account");
  await ready(page);
  await page.getByTestId("uitloggen-instellingen").click();
  await expect(page).toHaveURL(/\/inloggen$/);
  const me = await page.evaluate(async () => (await fetch("/api/v1/auth/me")).status);
  expect(me).toBe(401);
  expect(ADMIN.username).toBe("beheerder");
});

test("goedgekeurde R1-herstart via de gekoppelde executor wordt teruggelezen en krijgt offline E15 op vier breedtes", async ({ page, context }) => {
  const st = stackState();
  test.skip(Boolean(process.env.HUB_E2E_BASE_URL) && !st.executor_url, "de externe imageproef heeft geen lokale executor");
  expect(st.executor_url).toBeTruthy();
  const login = await page.request.post("/api/v1/auth/login", { data: ADMIN });
  expect(login.status()).toBe(200);
  const app = "ai-server-manager-executor";
  const bron = await control("/nas/app", { naam: app, image: `ghcr.io/lvos04/${app}:test`, poort: Number(new URL(st.executor_url!).port), container_poort: 30410 });
  expect(bron.status).toBe(200);
  await page.goto("/server");
  await ready(page);
  await page.getByTestId("inventaris-vernieuwen").click();
  await expect(page.getByTestId("vernieuwen-status")).toHaveText("Inventaris vernieuwd.", { timeout: 60_000 });
  const csrf = (await page.context().cookies()).find(c => c.name === "hub_csrf")?.value ?? "";
  const voorstel = await page.request.post("/api/v1/actions", {
    headers: { "X-CSRF-Token": csrf, "Idempotency-Key": randomUUID() },
    data: { action_id: "app.restart", target: { host_id: "nas-primary", app_id: "my-house" }, reason: "Browserproef met goedkeuring" },
  });
  expect(voorstel.status(), await voorstel.text()).toBe(201);
  const v = await voorstel.json();
  expect([v.status, v.risk_class, v.blokkades]).toEqual(["wacht_op_goedkeuring", "R1", []]);
  await page.goto(`/goedkeuringen/${v.request_id}`);
  await ready(page);
  await expect(page.getByTestId("uitvoeren")).toHaveCount(0);
  await page.getByTestId("goedkeuren").click();
  await expect(page.getByTestId("verzoek-status")).toContainText("Goedgekeurd");
  expect(await nasMutations()).toEqual([]);
  await page.getByTestId("uitvoeren").click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Uitvoeren" }).click();
  await expect(page.getByTestId("uitvoering-eind")).toHaveText("Uitgevoerd en gecontroleerd");
  const detail = await (await page.request.get(`/api/v1/actions/${v.request_id}`)).json();
  expect(detail.resultaat.readback.staat).toBe("RUNNING");
  expect(await nasMutations()).toEqual(["app.redeploy"]);
  const kop = page.getByTestId("verzoek-status");
  const einde = page.getByTestId("uitvoering-eind");
  const brontijd = page.getByTestId("freshness").locator("time");
  const tijd = new Date(detail.bijgewerkt_op).toISOString();
  await expect(brontijd).toHaveAttribute("datetime", tijd);
  const tijdtekst = (await brontijd.innerText()).split(" (")[0];
  for (const width of [360, 390, 768, 1440]) {
    await test.step(`Bevestigde herstart → offline → herlezen op ${width} px`, async () => {
      await page.setViewportSize({ width, height: 900 });
      await expect(kop).toHaveText("Uitgevoerd en gecontroleerd");
      await expect(kop.locator("svg.lucide-check")).toBeVisible();
      await expect(einde).toHaveText("Uitgevoerd en gecontroleerd");
      await context.setOffline(true);
      try {
        await expect(kop).toHaveText(`Verouderd · stand van ${tijdtekst}`);
        await expect(kop).toHaveAttribute("data-status", "stale");
        await expect(kop.locator("svg.lucide-clock-alert")).toBeVisible();
        await expect(kop.locator("svg.lucide-check")).toHaveCount(0);
        await expect(einde).toHaveText("Laatst bekend: Uitgevoerd en gecontroleerd");
        await expect(brontijd).toHaveAttribute("datetime", tijd);
      } finally {
        await context.setOffline(false);
      }
      await expect(kop).toHaveAttribute("data-status", "neutral");
      await expect(einde).toHaveText("Uitgevoerd en gecontroleerd");
    });
  }
  expect(await nasMutations()).toEqual(["app.redeploy"]);
});
