import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// S-G4-36: alleen de adapterlijst, de Jelly Leon-leesroutes en MediaGuard-adres zijn gesimuleerd; sessie en schil zijn de echte Hub.
const lijst = "**/api/v1/adapterkoppelingen?*";
const items = "**/api/v1/adapterkoppelingen/*/jelly-leon/items?*";
const bewijsRoute = "**/api/v1/adapterkoppelingen/*/jelly-leon/evidence/*";
const FID = "o_" + "b".repeat(32);
const verbinding = { status: "unknown", observed_at: null, reason_code: null };
const koppeling = (app_id: string, basis_url: string) => ({ id: randomUUID(), app_id, catalog_app_id: randomUUID(), basis_url, laatste4: "", ingevoerd_op: null, version: 1, verbinding, gezondheid: verbinding });
const SAMENVATTING = { id: "totaal", files_known: 10, validation: "niet_gevalideerd_nas", open: { hoog: 2, middel: 1, aanwijzing: 0, onbekend: 0 },
  coverage: { level0_pct: 100, level1_pct: 50, level1_5_pct: 20, level2_pct: 10, level3_pct: 0 } };
const BEVINDING = { id: FID, finding_id: FID, type: "storage_read_error", category: "opslag", severity: "hoog", status: "open", coverage_level: "1", reason_code: null,
  ranges: [], verification: { reproduced: true, runs: 2 }, has_evidence: true };
const BEWIJS = { id: FID, windows: [{ start_s: 10, end_s: 12.5 }], measurements: { offset_s: 1.5 }, detector: { name: "quality.1", version: "1", thresholds: { stil_db: -50 } }, verification: { reproduced: true, runs: 2 } };

async function simuleer(page: Page, opties: { jelly?: ReturnType<typeof koppeling>; mg?: ReturnType<typeof koppeling> | null; leesroute: (type: string, meting: object) => { status?: number; json: unknown }; bewijs?: unknown }) {
  const nu = new Date();
  await page.clock.install({ time: nu });
  const meting = { status: "healthy", observed_at: new Date(nu.getTime() - 60_000).toISOString(), reason_code: null };
  const lijstAntwoord = [opties.jelly ?? koppeling("jelly-leon", "https://jelly.example"), ...(opties.mg === null ? [] : [opties.mg ?? koppeling("mediaguard", "https://mg.example")])];
  await page.route(lijst, (r) => r.fulfill({ json: { items: lijstAntwoord, next_cursor: null } }));
  await page.route(items, (r) => {
    const type = new URL(r.request().url()).searchParams.get("type")!;
    if (type !== "quality_summary" && type !== "quality_finding") return r.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
    return r.fulfill(opties.leesroute(type, meting));
  });
  await page.route(bewijsRoute, (r) => r.fulfill({ json: opties.bewijs ?? BEWIJS }));
}
const vol = (type: string, meting: object) => ({ json: { type, items: [type === "quality_summary" ? SAMENVATTING : BEVINDING], next_cursor: null, meting } });
async function toon(page: Page, label: string) {
  await page.goto("/media");
  await ready(page);
  await expectNoHorizontalScroll(page, label);
  await expectAccessible(page, label);
}

test("kaart, inbox, bewijs en herstel: H1, H2 en H3 gevuld, met een https-deeplink en zonder uitvoerende knop", async ({ page }) => {
  await simuleer(page, { leesroute: vol });
  await toon(page, "mediakwaliteit gevuld");
  const kaart = page.getByTestId("jelly-mediakwaliteit");
  await expect(kaart).toHaveAttribute("data-staat", "gevuld");
  await expect(kaart.getByTestId("jelly-mediakwaliteit-waarde")).toContainText("3 open problemen · gemeten");
  await expect(kaart.getByTestId("mk-open")).toContainText("3, waarvan 2 hoog");
  await expect(kaart.getByTestId("mk-dekking")).toContainText("structuur 50 %");
  await expect(kaart.getByTestId("mk-validatie")).toContainText("niet gevalideerd");
  await expect(kaart).toContainText("Jelly Leon · kwaliteitscontrole");
  await expect(kaart).toContainText("Bijgewerkt");
  await kaart.getByTestId("mk-bekijk").click();
  const inbox = page.getByTestId("mk-inbox");
  await expect(inbox).toBeVisible();
  const rij = inbox.getByTestId("bevinding-rij");
  await expect(rij).toHaveCount(1);
  await expect(rij).toContainText("Opslag niet leesbaar");
  await expect(rij.locator('[data-ernst="hoog"]')).toBeVisible();
  await expect(rij.locator("[data-zekerheid]")).toBeVisible();
  await expect(rij).toContainText("NIET GEVALIDEERD (echte NAS)");
  const jelly = rij.getByTestId("mk-open-jelly");
  await expect(jelly).toHaveAttribute("href", "https://jelly.example");
  await expect(jelly).toHaveAttribute("rel", /noopener/);
  await expect(jelly).toContainText("Open in Jelly Leon");
  await rij.getByTestId("bewijs-toon").click();
  const paneel = inbox.getByTestId("bewijs-paneel");
  await expect(paneel).toContainText("quality.1 1");
  await expect(paneel).toContainText("offset_s");
  await expect(paneel).toContainText("10 s – 12,5 s");
  await expect(inbox.getByTestId("mk-herstel-tekst")).toHaveText("Herstel via de Hub is nog niet toegestaan door het platformcontract. Doe het in MediaGuard.");
  await expect(inbox.getByTestId("mk-herstel-link")).toHaveAttribute("href", "https://mg.example");
  await expectNoHorizontalScroll(page, "mediakwaliteit inbox");
  await expectAccessible(page, "mediakwaliteit inbox");
  // Geen enkele knop in de inbox voert iets uit: alleen "Toon bewijs" (lezen); geen herstel-, start- of schrijfknop.
  await expect(inbox.getByRole("button")).toHaveText(["Verberg bewijs"]);
});

test("(a) zonder pin: Onbekend met de pintekst, nooit groen en nooit '0 problemen'; module uit en leeg zijn eerlijk anders", async ({ page }) => {
  let modus: "pin" | "uit" | "nul" = "pin";
  await simuleer(page, { leesroute: () => ({ json: {} }) });
  await page.unroute(items);
  await page.route(items, (r) => {
    const type = new URL(r.request().url()).searchParams.get("type")!;
    const meting = { status: "healthy", observed_at: new Date(Date.now() - 60_000).toISOString(), reason_code: null };
    if (modus === "pin") return r.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
    if (modus === "uit") return r.fulfill({ status: 501, json: { code: "capability_unavailable", message: "Deze functie is niet beschikbaar in de plugin." } });
    return r.fulfill({ json: { type, items: [{ ...SAMENVATTING, open: { hoog: 0, middel: 0, aanwijzing: 0, onbekend: 0 } }], next_cursor: null, meting } });
  });
  await toon(page, "mediakwaliteit zonder pin");
  const kaart = page.getByTestId("jelly-mediakwaliteit");
  await expect(kaart).toHaveAttribute("data-staat", "onbekend");
  await expect(kaart).toContainText("Hub-toegang tot Jelly Leon nog niet ingesteld (pin ontbreekt)");
  await expect(kaart).not.toContainText(/\b0 (open )?problemen|· gemeten|Bekijk problemen/);
  await expect(kaart.locator('[data-status="healthy"]')).toHaveCount(0);
  modus = "uit";
  await page.reload();
  await ready(page);
  await expect(kaart).toHaveAttribute("data-staat", "niet_beschikbaar");
  await expect(kaart).toContainText("module uit");
  await expect(kaart).not.toContainText(/Geen open problemen|\b0 problemen/);
  modus = "nul";
  await page.reload();
  await ready(page);
  await expect(kaart).toHaveAttribute("data-staat", "leeg");
  await expect(kaart).toContainText("Geen open problemen");
});

test("fout toont het trace-id; een oude meting is verouderd, nooit actueel", async ({ page }) => {
  await simuleer(page, { leesroute: () => ({ status: 502, json: { code: "source_unavailable", message: "De Hub kon de gegevens niet veilig lezen.", trace_id: "trace-e2e-36" } }) });
  await toon(page, "mediakwaliteit fout");
  const kaart = page.getByTestId("jelly-mediakwaliteit");
  await expect(kaart).toHaveAttribute("data-staat", "fout");
  await expect(kaart).toContainText("trace_id: trace-e2e-36");
  await expect(kaart).not.toContainText(/open problemen|· gemeten/);
  await page.unroute(items);
  await page.route(items, (r) => r.fulfill({ json: { type: "quality_summary", items: [SAMENVATTING], next_cursor: null, meting: { status: "healthy", observed_at: new Date(Date.now() - 20 * 60_000).toISOString(), reason_code: null } } }));
  await toon(page, "mediakwaliteit verouderd");
  await expect(kaart).toHaveAttribute("data-staat", "verouderd");
  await expect(kaart).toContainText("Laatst bekend");
  await expect(kaart).not.toContainText("· gemeten");
});

test("(c) het bewijspaneel toont geen titel, bestandsnaam, pad of beeld, ook niet als de nepserver die meestuurt", async ({ page }) => {
  const vuil = { ...BEWIJS, title: "Geheime Titel", file_name: "geheim-bestand.mkv", thumbnail: "geheim-beeld", log_excerpt: [{ line: "geheime-logregel" }] };
  await simuleer(page, { leesroute: vol, bewijs: vuil });
  await page.goto("/media");
  await ready(page);
  await page.getByTestId("mk-bekijk").click();
  await page.getByTestId("bewijs-toon").click();
  const inbox = page.getByTestId("mk-inbox");
  await expect(inbox).toContainText("Bewijs geweigerd");
  await expect(page.locator("body")).not.toContainText(/Geheime Titel|geheim-bestand|geheim-beeld|geheime-logregel/);
  await expect(page.getByTestId("bewijs-paneel")).toHaveCount(0);
  await expect(page.locator("img")).toHaveCount(0);
});

test("(d) H3 stuurt geen enkel verzoek naar MediaGuard of een schrijvende route; de deeplink is alleen een link", async ({ page }) => {
  const verzoeken: string[] = [];
  page.on("request", (r) => verzoeken.push(`${r.method()} ${r.url()}`));
  await simuleer(page, { leesroute: vol });
  await page.goto("/media");
  await ready(page);
  await page.getByTestId("mk-bekijk").click();
  await page.getByTestId("bewijs-toon").click();
  await expect(page.getByTestId("mk-herstel")).toBeVisible();
  await expect(page.getByTestId("mk-herstel").getByRole("button")).toHaveCount(0);
  await expect(page.getByTestId("mk-herstel").locator("form")).toHaveCount(0);
  await expect(page.getByTestId("mk-herstel-link")).toHaveAttribute("href", /^https:\/\//);
  expect(verzoeken.filter((v) => /mg\.example|mediaguard/i.test(v) && !/\/api\/v1\/adapterkoppelingen/.test(v))).toEqual([]);
  expect(verzoeken.filter((v) => !v.startsWith("GET ") && !v.startsWith("OPTIONS ") && !v.startsWith("HEAD "))).toEqual([]);
  expect(verzoeken.filter((v) => /herstel|repair|apply|propose|rollback/i.test(v))).toEqual([]);
});

test("een onveilig MediaGuard-adres (http) geeft geen deeplink, alleen de tekst", async ({ page }) => {
  await simuleer(page, { leesroute: vol, mg: koppeling("mediaguard", "http://mg.example") });
  await page.goto("/media");
  await ready(page);
  await page.getByTestId("mk-bekijk").click();
  await expect(page.getByTestId("mk-herstel-tekst")).toBeVisible();
  await expect(page.getByTestId("mk-herstel-link")).toHaveCount(0);
  await expect(page.getByTestId("mk-herstel-geen")).toBeVisible();
});
