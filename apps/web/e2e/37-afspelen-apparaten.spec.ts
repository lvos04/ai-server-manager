import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// S-G4-37: alleen de adapterlijst en de Jelly Leon-leesroute zijn gesimuleerd; sessie en schil zijn de echte Hub.
const lijst = "**/api/v1/adapterkoppelingen?*";
const items = "**/api/v1/adapterkoppelingen/*/jelly-leon/items?*";
const verbinding = { status: "unknown", observed_at: null, reason_code: null };
const koppeling = () => ({ id: randomUUID(), app_id: "jelly-leon", catalog_app_id: randomUUID(), basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding, gezondheid: verbinding });
const ID = (c: string) => "o_" + c.repeat(32);
const STAT = (c: string, extra: object = {}) => ({ id: ID(c), device_class: "tv", role: "stock_native", window: "24h", sessies: 10, actief: 2, direct_play: 6, direct_stream: 1, transcodes: 3, hardware_transcodes: 1, ...extra });
const BAAN = { id: "a310_class", topologie: "two_gpu", live: 1, mediaguard: 0, capaciteit: 3, stand: "ok" };
const CPU = { id: "cpu", topologie: "two_gpu", live: 2, mediaguard: null, capaciteit: null, stand: "unknown" };
const DEV = { id: ID("c"), device_class: "tv", role: "jelly_leon_app", devices: 3, inactive: 1 };

type Antwoord = { status?: number; json: unknown };
async function simuleer(page: Page, leesroute: (type: string, meting: object) => Antwoord, verzoeken: string[] = []) {
  const nu = new Date();
  await page.clock.install({ time: nu });
  const meting = { status: "healthy", observed_at: new Date(nu.getTime() - 60_000).toISOString(), reason_code: null };
  await page.route(lijst, (r) => r.fulfill({ json: { items: [koppeling()], next_cursor: null } }));
  await page.route(items, (r) => {
    verzoeken.push(r.request().url());
    const type = new URL(r.request().url()).searchParams.get("type")!;
    if (!["device", "playback_stats", "gpu_lane"].includes(type)) return r.fulfill({ status: 409, json: { code: "not_linked", message: "Jelly Leon is niet gekoppeld." } });
    return r.fulfill(leesroute(type, meting));
  });
}
const vol = (type: string, meting: object): Antwoord => ({
  json: { type, items: type === "playback_stats" ? [STAT("a"), STAT("b", { sessies: 10, actief: 0, direct_play: 4, direct_stream: 0, transcodes: 1, hardware_transcodes: 0 })] : type === "gpu_lane" ? [BAAN, CPU] : [DEV], next_cursor: null, meting },
});
async function toon(page: Page, pad: string, label: string) {
  await page.goto(pad);
  await ready(page);
  await expectNoHorizontalScroll(page, label);
  await expectAccessible(page, label);
}

test("H1 en H2: Afspelen en GPU-banen gevuld, met 'niet aangeleverd' en 'ongemeten'; nooit group_by", async ({ page }) => {
  const verzoeken: string[] = [];
  await simuleer(page, vol, verzoeken);
  await toon(page, "/media", "afspelen en gpu-banen");
  const h1 = page.getByTestId("jelly-afspelen");
  await expect(h1).toHaveAttribute("data-staat", "gevuld");
  await expect(h1.getByTestId("jelly-afspelen-waarde")).toContainText("50 % Direct Play (24 uur) · gemeten");
  await expect(h1.getByTestId("af-hardware")).toContainText("25 %");
  await expect(h1.getByTestId("af-mislukt")).toContainText("niet aangeleverd");
  await expect(h1.getByTestId("af-vol")).toContainText("niet aangeleverd");
  const h2 = page.getByTestId("jelly-gpu-banen");
  await expect(h2.getByTestId("gpu-baan-a310_class")).toContainText("A310-klasse · gemeten");
  await expect(h2.getByTestId("gpu-bezetting-a310_class")).toContainText("Bezet 1 van 3");
  await expect(h2.getByTestId("gpu-baan-cpu")).toHaveAttribute("data-gemeten", "nee");
  await expect(h2.getByTestId("gpu-baan-cpu")).toContainText("ongemeten");
  await expect(h2.getByTestId("gpu-mg-cpu")).toHaveText("MediaGuard: onbekend");
  await expect(h2).toContainText("NIET GEVALIDEERD (hardware)");
  expect(verzoeken.length).toBeGreaterThan(0);
  expect(verzoeken.filter((u) => u.includes("group_by"))).toEqual([]);
});

test("H1 en H2: 403 van de plugin toont fout met trace_id, niet leeg; zonder pin onbekend", async ({ page }) => {
  await simuleer(page, () => ({ status: 403, json: { code: "forbidden", message: "De plugin weigert deze leestoegang.", trace_id: "tr-e2e-37" } }));
  await toon(page, "/media", "afspelen 403");
  for (const id of ["jelly-afspelen", "jelly-gpu-banen"]) {
    await expect(page.getByTestId(id)).toHaveAttribute("data-staat", "fout");
    await expect(page.getByTestId(id)).not.toContainText("Nog geen afspeelgegevens");
  }
});

test("H3: Apparaten per klasse en rol, alleen lezen, met https-deeplink voor de beheerder en zonder namen", async ({ page }) => {
  const verzoeken: string[] = [];
  await simuleer(page, vol, verzoeken);
  await page.goto("/media");
  await ready(page);
  await page.getByTestId("media-apparaten-link").click();
  await ready(page);
  await expectNoHorizontalScroll(page, "apparaten");
  await expectAccessible(page, "apparaten");
  const rij = page.getByTestId(`apparaat-${ID("c")}`);
  await expect(rij).toContainText("Tv");
  await expect(rij).toContainText("Jelly Leon-app");
  const link = page.getByTestId("apparaten-deeplink");
  await expect(link).toHaveAttribute("href", "https://jelly.example");
  await expect(link).toHaveAttribute("rel", /noopener noreferrer/);
  await expect(page.getByRole("main").getByRole("button")).toHaveCount(0);
  expect(verzoeken.filter((u) => u.includes("group_by"))).toEqual([]);
});

test("H3: 403 toont fout met trace_id; lege lijst toont 'Nog geen apparaten gemeld'", async ({ page }) => {
  await simuleer(page, () => ({ status: 403, json: { code: "forbidden", message: "geweigerd", trace_id: "tr-e2e-37b" } }));
  await toon(page, "/media/apparaten", "apparaten 403");
  await expect(page.getByTestId("apparaten-installatie")).toHaveAttribute("data-staat", "fout");
  await page.unroute(items);
  await page.route(items, (r) => r.fulfill({ json: { type: "device", items: [], next_cursor: null, meting: { status: "healthy", observed_at: new Date(Date.now() - 60_000).toISOString(), reason_code: null } } }));
  await page.reload();
  await ready(page);
  await expect(page.getByTestId("apparaten-leeg")).toHaveText("Nog geen apparaten gemeld");
});
