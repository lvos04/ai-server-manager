import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, expectNoHorizontalScroll, ready } from "./helpers";

// home-control-hub wordt nagebootst via de browser; de breedtes komen uit de viewport-projecten van playwright.config.ts.
// Alleen fictieve namen en documentatie-adressen (V-063).
const NU = () => new Date().toISOString();
const MAC = "aa:bb:cc:dd:ee:0f";
const bron = (id: string) => ({ source_id: id, status: "healthy", reason_code: "ok", observed_at: NU() });
const ok = (resultaat: object) => ({ status: "ok", resultaat });
const apparaat = (extra: object = {}) => ({
  id: "a1", mac: MAC, mac_masked: false, mac_randomized: false, display_name: "Voorbeeldapparaat", vendor: null, classification: "onbekend",
  status: "online", ip_address: "192.0.2.10", first_seen: NU(), last_seen: NU(), observed_at: NU(), source_id: "netalertx", ...extra,
});
const ANTWOORD: Record<string, () => object> = {
  apparaten: () => ok({ items: [apparaat()], next_cursor: null, source: bron("netalertx") }),
  historie: () => ok({ items: [{ id: "o1", ip_address: "192.0.2.10", first_seen: NU(), last_seen: NU() }], next_cursor: null, device: apparaat(), events: [{ kind: "nieuw_apparaat", observed_at: NU(), details: {} }], source: bron("netalertx") }),
  dns: () => ok({ source: bron("adguard_home"), resolver: { status: "actief", protection_enabled: true, version: "v0" }, coverage: "alleen_dns_via_adguard", observed_at: NU(), totals: { queries: 1200, blocked: 80 }, top_blocked_categories: { domeinen: { "tracker.voorbeeld.test": 40 } }, note_nl: null }),
  verkeer: () => ok({ items: [{ onderwerp: { type: "apparaat", id: "a1", display_name: "Voorbeeldapparaat" }, bestemmingen: { label: "niet_beschikbaar", reden: "dns_niet_per_app_of_apparaat_bewaard" }, bandbreedte: { label: "niet_beschikbaar", reden: "geen_host_of_routerbron" } }], next_cursor: null, dns: { label: "geobserveerd", bestemmingen: [] }, toelichting_nl: "DNS-gegevens zijn niet al het netwerkverkeer.", source: bron("adguard_home") }),
  vpn: () => ({ status: "niet_beschikbaar", reden: "Tailscale is nog niet als bron ingesteld of staat uit.", capability: "network.vpn.status.read" }),
  tunnels: () => ok({ source: bron("cloudflared"), items: [] }),
  bevindingen: () => ok({ items: [{ id: "b1", categorie: "nieuw_apparaat", regel: "nieuw_apparaat", ernst: "laag", zekerheid: 0.6, status: "open", uitleg_nl: "Er is een nieuw apparaat gezien.", bewijs: [{ soort: "regeltoets", regel: "nieuw_apparaat" }], device_id: "a1", created_at: NU(), updated_at: NU() }], next_cursor: null }),
};

async function stel(page: Page, opts: { rol?: string; onbekend?: boolean } = {}): Promise<string[]> {
  const posts: string[] = [];
  await page.route("**/api/v1/netwerk/**", async (r) => {
    const url = new URL(r.request().url());
    if (r.request().method() === "POST") {
      posts.push(url.pathname);
      return r.fulfill({ json: ok({ status: "voorstel", approval_required: true, applied: false, executable: true, policy_change_id: "v1", message_nl: "Voorstel ingediend bij de Hub; niets is gewijzigd." }) });
    }
    if (opts.onbekend) return r.fulfill({ json: { status: "onbekend", reden: "bron_niet_bereikbaar" } });
    const deel = url.pathname.endsWith("/historie") ? "historie" : url.pathname.split("/").pop() ?? "";
    return r.fulfill({ json: (ANTWOORD[deel] ?? (() => ({ status: "onbekend", reden: "bron_niet_beschikbaar" })))() });
  });
  if (opts.rol) {
    await page.route("**/api/v1/auth/me", async (r) => {
      const body = await (await r.fetch()).json();
      await r.fulfill({ json: { ...body, user: { ...body.user, role: opts.rol } } });
    });
  }
  await page.goto("/netwerk");
  await ready(page);
  return posts;
}

const TABBLADEN = ["Apparaten", "DNS en trackers", "Netwerkprestatie", "VPN en tunnels", "Verdachte signalen"];

test("Netwerk: echt scherm met tabbladen, geen Nog niet beschikbaar-pagina", async ({ page }) => {
  await stel(page);
  await expect(page.getByRole("heading", { level: 1, name: "Netwerk" })).toBeVisible();
  await expect(page.getByTestId("not-yet-available")).toHaveCount(0);
  await expect(page.getByRole("tab")).toHaveCount(6);
  await expect(page.getByTestId("classificatie").first()).toHaveText("Onbekend");
  await expect(page.locator("main")).not.toContainText(/malware/i);
  await expect(page.locator("main")).toContainText(MAC);
  await page.getByRole("button", { name: "Historie Voorbeeldapparaat" }).click();
  await expect(page.getByTestId("historie")).toContainText("Voor het eerst gezien");
  await expectNoHorizontalScroll(page, "Netwerk apparaten");
  // Na het openen van Historie op 360px kan de vaste kopbalk anders een filterveld half bedekken tijdens de axe-meting.
  await page.evaluate(() => window.scrollTo(0, 0));
  await expectAccessible(page, "Netwerk apparaten");
});

test("Netwerk: DNS, prestatie met labels, VPN nog niet beschikbaar en signalen", async ({ page }) => {
  await stel(page);
  await page.getByRole("tab", { name: "DNS en trackers" }).click();
  await expect(page.getByTestId("dns-zin")).toContainText("DNS-gegevens zijn niet al het netwerkverkeer");
  await page.getByRole("tab", { name: "Netwerkprestatie" }).click();
  for (const w of ["geobserveerd", "geschat", "niet beschikbaar"]) await expect(page.getByText(w, { exact: true }).first()).toBeVisible();
  await page.getByRole("tab", { name: "VPN en tunnels" }).click();
  await expect(page.getByTestId("niet-beschikbaar")).toContainText("Tailscale is nog niet als bron ingesteld");
  await page.getByRole("tab", { name: "Verdachte signalen" }).click();
  await expect(page.getByTestId("bevinding-b1")).toContainText("Nieuw apparaat (onbekend)");
  await expectNoHorizontalScroll(page, "Netwerk signalen");
  await expectAccessible(page, "Netwerk signalen");
});

test("Netwerk: uitzondering aanvragen is een voorstel; de knop is uit tot alles is ingevuld", async ({ page }) => {
  const posts = await stel(page);
  await page.getByRole("tab", { name: "DNS en trackers" }).click();
  await page.getByRole("button", { name: "Uitzondering aanvragen" }).click();
  const paneel = page.getByTestId("uitzondering-paneel");
  const knop = paneel.getByRole("button", { name: "Voorstel indienen" });
  await expect(knop).toHaveAttribute("aria-disabled", "true");
  await knop.evaluate((e: HTMLButtonElement) => e.click());
  expect(posts).toEqual([]);
  await paneel.getByLabel("Domeinnaam").fill("voorbeeld.test");
  await paneel.getByLabel("Waarom").fill("Site werkt niet");
  await knop.click();
  await expect(paneel.getByTestId("voorstel-uitkomst")).toContainText("niets is gewijzigd");
  expect(posts).toEqual(["/api/v1/netwerk/dns/voorstellen"]);
});

test("Netwerk: viewer ziet geen MAC-adres en geen knoppen om iets aan te vragen", async ({ page }) => {
  await stel(page, { rol: "viewer" });
  await expect(page.locator("main")).not.toContainText(MAC);
  await expect(page.getByRole("columnheader", { name: "MAC-adres" })).toHaveCount(0);
  await expect(page.locator("main")).not.toContainText("MAC-adres:");
  await page.getByRole("tab", { name: "DNS en trackers" }).click();
  await expect(page.getByRole("button", { name: "Uitzondering aanvragen" })).toHaveCount(0);
  await page.getByRole("tab", { name: "Verdachte signalen" }).click();
  await expect(page.getByRole("button", { name: "Maatregel voorstellen" })).toHaveCount(0);
});

test("Netwerk: home-control-hub onbereikbaar geeft Onbekend met reden op elk tabblad", async ({ page }) => {
  await stel(page, { onbekend: true });
  for (const tab of TABBLADEN) {
    await page.getByRole("tab", { name: tab }).click();
    const panel = page.getByRole("tabpanel");
    await expect(panel.getByTestId("onbekend").first()).toContainText("home-control-hub is niet bereikbaar.");
    await expect(panel.locator("table")).toHaveCount(0);
  }
  await expectAccessible(page, "Netwerk onbekend");
});
