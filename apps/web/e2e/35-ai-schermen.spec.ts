import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { p1State, p2Afdrukken, ready } from "./helpers";

test("AI-overzicht leest de standaard en chat houdt de vaste regels beschikbaar bij uitgeput tegoed", async ({ page }, info) => {
  await page.goto("/ai");
  await ready(page);
  await expect(page.getByText("AI staat uit.", { exact: true })).toBeVisible();
  await expect(page.getByText("Dienst offline of crasht", { exact: true })).toBeVisible();
  const nu = new Date();
  await page.route("**/api/v1/ai/providers", r => r.fulfill({ json: {
    bron: "D09", observed_at: nu.toISOString(), tegoed: { status: "tegoed_op", maand: nu.toISOString().slice(0, 7),
      inbegrepen: 20, gereserveerd: 20, beschikbaar: 0, max_per_taak: 2 },
  } }));
  await page.getByRole("link", { name: "Chat", exact: true }).click();
  await expect(page.getByText("Tegoed op. Externe hulp staat uit.", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Vaste regels en stappenplannen", exact: true })).toBeVisible();
  await expect(page.getByText("Dienst offline of crasht", { exact: true })).toBeVisible();
  await expect(page.getByRole("meter")).toHaveCount(0);
  await p2Afdrukken(page, info, "ai-chat-tegoed-op");
});

test("een incident opent alleen op verzoek de gebonden actie-preview", async ({ page }, info) => {
  const incident = randomUUID(), voorstel = randomUUID();
  const tijd = new Date().toISOString();
  const boek = "service_offline";
  const hash = "a".repeat(64);
  await page.route(`**/api/v1/ai/kennis/${incident}`, r => r.fulfill({ json: {
    incident: { ref: `/api/v1/incidents/${incident}`, status: "open", regel: "geen_regel", zekerheid: null, observed_at: tijd },
    inventaris: { status: "ok", verouderd: false, observed_at: tijd }, logs_toegestaan: true,
    logs: [{ ref: "log:2", niveau: "warning", observed_at: tijd, bericht: "ongestructureerde_proefinhoud" }],
    runbook: { ref: `/api/v1/runbooks/${boek}`, runbook_hash: hash },
  } }));
  await page.route(`**/api/v1/runbooks/${boek}`, r => r.fulfill({ json: { id: boek, runbook_hash: hash, herstel_voorstel: "app.restart" } }));
  const mutaties: string[] = [];
  page.on("request", r => {
    const pad = new URL(r.url()).pathname;
    if (r.method() !== "GET" && /^\/api\/v1\/(actions|ai)\b/.test(pad)) mutaties.push(pad);
  });
  await page.route("**/api/v1/ai/diagnose", r => {
    expect(r.request().postDataJSON()).toEqual({ incident_id: incident });
    return r.fulfill({ json: { incident_id: incident, bron: `/api/v1/ai/kennis/${incident}`, status: "vaste_regel",
      regel: "proces_gecrasht", zekerheid_regel: 0.8, observed_at: tijd, advies: "vrije_proefinhoud" } });
  });
  await page.route("**/api/v1/ai/chat", r => {
    expect(r.request().postDataJSON().incident_id).toBe(incident);
    return r.fulfill({ json: { onderwerp: "incident", uitkomst: "incidentregel", regel: "proces_gecrasht",
      bron: `/api/v1/ai/kennis/${incident}`, observed_at: tijd, logverwijzingen: [{ ref: "log:2", observed_at: tijd }],
      runbook_ref: `/api/v1/runbooks/${boek}`, planverzoek: { pad: "/api/v1/ai/plan", incident_id: incident } } });
  });
  await page.route("**/api/v1/ai/plan", r => {
    expect(r.request().postDataJSON()).toEqual({ incident_id: incident });
    return r.fulfill({ status: 201, json: { request_id: voorstel } });
  });
  await page.goto(`/ai/chat?incident=${incident}`);
  await ready(page);
  await expect(page.getByText(/Ik weet het niet\. Controleer/)).toBeVisible();
  await expect(page.locator("blockquote")).toContainText("Waarschuwing");
  await expect(page.locator("main")).not.toContainText("ongestructureerde_proefinhoud");
  expect(mutaties).toEqual([]);
  await page.getByRole("button", { name: "Vraag een diagnose" }).click();
  await expect(page.getByText(/De bron meldt een gecrasht proces/)).toBeVisible();
  await expect(page.locator("main")).not.toContainText("vrije_proefinhoud");
  expect(mutaties).toEqual(["/api/v1/ai/diagnose"]);
  await p2Afdrukken(page, info, "ai-incidentdiagnose", page.getByRole("region", { name: "Uitleg bij dit incident" }));
  await page.getByRole("textbox", { name: "Je vraag" }).fill("Repareer dit incident");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  const gesprek = page.getByRole("list", { name: "Antwoorden in dit gesprek" });
  await expect(gesprek.locator("blockquote")).toContainText("Logregel 2 · Waarschuwing");
  await expect(gesprek).not.toContainText("ongestructureerde_proefinhoud");
  expect(mutaties).toEqual(["/api/v1/ai/diagnose", "/api/v1/ai/chat"]);
  await gesprek.getByRole("button", { name: "Repareer" }).click();
  await expect(page).toHaveURL(new RegExp(`/goedkeuringen/${voorstel}$`));
  expect(mutaties).toEqual(["/api/v1/ai/diagnose", "/api/v1/ai/chat", "/api/v1/ai/plan"]);
});

test("een oud incident houdt de herstelknop dicht bij een verse inventaris", async ({ page }) => {
  const incident = randomUUID(), nu = new Date(), tijd = new Date(nu.getTime() - 60 * 60_000).toISOString();
  const runbook = { ref: "/api/v1/runbooks/service_offline", runbook_hash: "a".repeat(64) };
  await page.route(`**/api/v1/ai/kennis/${incident}`, r => r.fulfill({ json: {
    incident: { ref: `/api/v1/incidents/${incident}`, status: "open", regel: "proces_gecrasht", zekerheid: 0.9, observed_at: tijd },
    inventaris: { status: "ok", verouderd: false, observed_at: nu.toISOString() }, logs_toegestaan: false, logs: [], runbook,
  } }));
  await page.route("**/api/v1/runbooks/service_offline", r => r.fulfill({ json: {
    id: "service_offline", runbook_hash: runbook.runbook_hash, herstel_voorstel: "app.restart",
  } }));
  const mutaties: string[] = [];
  page.on("request", r => { if (r.method() === "POST" && new URL(r.url()).pathname.startsWith("/api/v1/ai/")) mutaties.push(r.url()); });
  await page.goto(`/ai/chat?incident=${incident}`);
  await ready(page);
  const kaart = page.getByRole("region", { name: "Uitleg bij dit incident" });
  await expect(kaart).toHaveCSS("border-top-style", "dashed");
  await expect(kaart.getByText(/Verouderd · stand van/)).toBeVisible();
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
  const knop = kaart.getByRole("button", { name: "Repareer" });
  await expect(knop).toHaveAttribute("aria-disabled", "true");
  await knop.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(incident + "$"));
  expect(mutaties).toEqual([]);
});

test("zonder veiligheidsrapport of gekozen incident is er geen vrijgave of wisactie", async ({ page }, info) => {
  for (const pad of ["veiligheid", "aanbevelingen"]) {
    await page.goto(`/ai/${pad}`);
    await ready(page);
    await expect(page.getByText(pad === "veiligheid" ? /Geen geldig bewijs voor deze versie/ : "Nog geen uitgevoerde runbookadviezen.")).toBeVisible();
    await expect(page.locator("main button")).toHaveCount(0);
    await expect(page.locator('main [data-status="healthy"]')).toHaveCount(0);
    await p2Afdrukken(page, info, `ai-${pad}`);
  }
});

test("een beheerder beoordeelt een incident en wist uitsluitend de eigen feedback na bevestiging", async ({ page }) => {
  const id = p1State().incident_id;
  if (!id) throw new Error("Het testincident uit de opzet ontbreekt.");
  const pad = `/api/v1/ai/feedback/${id}`;
  const wijzigingen: string[] = [];
  page.on("request", r => {
    if (new URL(r.url()).pathname === pad && r.method() !== "GET") wijzigingen.push(r.method());
  });
  await page.goto(`/problemen/${id}`);
  await ready(page);
  await page.getByRole("link", { name: "Beoordeel dit incidentadvies" }).click();
  const feedback = page.getByRole("region", { name: "Feedback op het incidentadvies" });
  await expect(feedback.getByRole("status")).toHaveText("Je hebt geen feedback bij dit incident.");
  // De Hub schrijft de waardering, maar het eerste antwoord bereikt de browser niet.
  let onderbreek = true;
  await page.route(`**${pad}`, async route => {
    if (!onderbreek || route.request().method() !== "PUT") return route.continue();
    onderbreek = false;
    expect((await route.fetch()).status()).toBe(200);
    await route.abort("connectionreset");
  });
  const bewaard = page.waitForRequest(r => new URL(r.url()).pathname === pad && r.method() === "PUT");
  await feedback.getByRole("button", { name: "Bruikbaar", exact: true }).click();
  const eerste = await bewaard;
  expect(eerste.postDataJSON()).toEqual({ waardering: "bruikbaar", alleen_waardering: true });
  await expect(feedback.getByRole("alert")).toContainText("Geen bevestiging ontvangen voor de feedbackwijziging");
  await expect(feedback.getByRole("status")).toHaveText("Je beoordeling · Bruikbaar");
  const nieuweKeuze = page.waitForRequest(r => new URL(r.url()).pathname === pad && r.method() === "PUT");
  await feedback.getByRole("button", { name: "Onbruikbaar", exact: true }).click();
  expect((await nieuweKeuze).headers()["idempotency-key"]).not.toEqual(eerste.headers()["idempotency-key"]);
  await expect(feedback.getByRole("status")).toHaveText("Je beoordeling · Onbruikbaar");
  await feedback.getByRole("button", { name: "Verwijder feedbackdata" }).click();
  const dialoog = page.getByRole("alertdialog");
  await expect(dialoog).toContainText("je eigen beoordeling en toelichting bij dit incident");
  await dialoog.getByRole("button", { name: "Annuleren" }).click();
  expect(wijzigingen).toEqual(["PUT", "PUT"]);
  await feedback.getByRole("button", { name: "Verwijder feedbackdata" }).click();
  await dialoog.getByRole("button", { name: "Verwijder mijn feedback" }).click();
  await expect(feedback.getByRole("status")).toHaveText("Je hebt geen feedback bij dit incident.");
  expect(wijzigingen).toEqual(["PUT", "PUT", "DELETE"]);
  expect((await page.request.get(pad)).status()).toBe(200);
});

test("een uitgeschakeld flowconcept laat alleen de passende proef door", async ({ page }, info) => {
  await page.goto("/ai/automatiseringsvoorstellen");
  await ready(page);
  await page.getByLabel("Wanneer", { exact: true }).selectOption("backup.run.failed");
  await page.getByRole("button", { name: "Maak een concept" }).click();
  await expect(page.getByText("Uitgeschakeld", { exact: true })).toBeVisible();
  const resultaat = page.getByRole("region", { name: "Zandbakresultaat" });
  await expect(resultaat).toContainText("Alleen de passende proefgebeurtenis bereikte de debuguitgang.");
  await expect(resultaat).toContainText("lokale flowsimulator");
  await expect(page.getByRole("button", { name: /uitvoeren|publiceren/i })).toHaveCount(0);
  await p2Afdrukken(page, info, "ai-automatiseringsvoorstel");
  await page.getByLabel("Wanneer", { exact: true }).selectOption("app.health.changed");
  await expect(page.getByText("Uitgeschakeld", { exact: true })).toHaveCount(0);
});

test("vrije vragen en vervolgvragen gebruiken uitsluitend de leesbronnen", async ({ page }) => {
  const verzoeken: string[] = [];
  page.on("request", r => {
    const pad = new URL(r.url()).pathname;
    if (r.method() !== "GET" && /^\/api\/v1\/(ai|actions)\b/.test(pad)) verzoeken.push(pad);
  });
  await page.goto("/ai/chat");
  const vraag = page.getByRole("textbox", { name: "Je vraag" });
  await vraag.fill("Hoe zit het met mijn tegoed?");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  const antwoorden = page.getByRole("list", { name: "Antwoorden in dit gesprek" });
  await expect(antwoorden).toContainText("AI staat uit. Je kunt de lokale bronnen raadplegen.");
  await vraag.fill("Wat is daarvan de bron?");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  await expect(antwoorden.getByRole("link", { name: "Bekijk de bron" })).toHaveCount(2);
  await vraag.fill("Repareer dit incident");
  await page.getByRole("button", { name: "Verstuur vraag" }).click();
  await expect(antwoorden).toContainText("Kies een incident om het bronbewijs te raadplegen.");
  expect(verzoeken).toEqual(Array(3).fill("/api/v1/ai/chat"));
});

test("een afwijkende releaseproef en een historische effectmeting blijven herleidbaar", async ({ page }) => {
  const commit = "c".repeat(40), tijd = new Date().toISOString();
  let andereCommit = false;
  await page.route("**/api/v1/ai/veiligheidsrapport", route => route.fulfill({ json: {
    versie: "1.2.0", commit, status: "geblokkeerd", rapport: { versie: "1.2.0", commit: andereCommit ? "a".repeat(40) : commit,
      observed_at: tijd, toetsen: ["EX17", "EX18", "EX19", "EX20", "EX21", "EX27"].map(categorie =>
        ({ categorie, uitkomst: categorie === "EX20" ? "afwijking" : "in_orde", aantal: 1 })) },
  } }));
  await page.goto("/ai/veiligheid");
  await expect(page.getByText("Vrijgave geblokkeerd door de veiligheidstoets.")).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: "Eenmalige goedkeuring" })).toContainText("Afwijking");
  andereCommit = true;
  await page.reload();
  await expect(page.getByText(/Geen geldig bewijs voor deze versie/)).toBeVisible();
  await expect(page.getByText("Eenmalige goedkeuring")).toHaveCount(0);

  const einde = Date.now() - 3600_000, incident = randomUUID();
  await page.route("**/api/v1/ai/aanbevelingen?*", route => route.fulfill({ json: {
    observed_at: tijd, next_cursor: null, items: [{ incident_id: incident, verzoek_id: randomUUID(), actie: "app.restart",
      uitgevoerd_op: new Date(einde - 42000).toISOString(), hersteld_op: new Date(einde).toISOString(), seconden_tot_herstel: 42 }],
  } }));
  await page.goto("/ai/aanbevelingen");
  const advies = page.getByRole("article");
  await expect(advies).toContainText("42 seconden");
  await expect(advies).toContainText("Verouderd · stand van");
  await expect(advies).toHaveCSS("border-top-style", "dashed");
  await expect(advies.getByRole("link", { name: "Bekijk het bronincident" })).toHaveAttribute("href", `/problemen/${incident}`);
  await expect(advies.locator('[data-status="healthy"]')).toHaveCount(0);
});
