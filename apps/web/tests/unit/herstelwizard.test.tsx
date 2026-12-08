/** Export en herstelwizard (S-P5-55, B01-012): harde eisen uit het ontwerp. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HubApiError } from "@/lib/api";
import type { Proefplan } from "@/lib/draagbaar";
import type { SessionState } from "@/lib/session";

const proef = vi.hoisted(() => ({ state: { status: "setup" } as SessionState }));
vi.mock("@/lib/session", async () => ({
  ...(await vi.importActual<Record<string, unknown>>("@/lib/session")),
  useSession: () => ({ state: proef.state, refresh: vi.fn(), logout: vi.fn() }),
  useRole: () => (proef.state.status === "auth" ? proef.state.me.user.role : undefined),
}));
vi.mock("next/navigation", () => ({ usePathname: () => "/", useRouter: () => ({ push: () => undefined }) }));

const { HerstelWizard, AdresStap, HerstelActie, ProefOverzicht, Resultaat } = await import("@/app/eerste-start/herstel/HerstelWizard");
const { ExportScherm, ExportWeergave } = await import("@/app/backups/exporteren/ExportScherm");
const dr = await import("@/lib/draagbaar");
const api = await import("@/lib/api");

const WACHTZIN = "geheime-wachtzin-12345";
const GEHEIM = "testgeheim-abcdef-987";
const NAMEN = ["configuratie", "gebruikers_en_rollen", "besluiten", "diensten", "appcatalogus", "koppelingen", "auditspoor", "hub_sleutels"];
const onderdeel = (extra = {}) => ({ aanwezig: true, leesbaar: true, schema_version: 1, aantal: 2, wijziging: "Overnemen.", ...extra });
const plan = (extra: Partial<Proefplan> = {}, per: Record<string, object> = {}): Proefplan => ({
  schema_version: 1, herstelbaar: true, keyset_fingerprint: "ab12", uitkomst: "toepasbaar", doel_leeg: true, doeladres_nodig: true,
  onderdelen: Object.fromEntries(NAMEN.map((n) => [n, onderdeel(per[n])])), ...extra,
});
const ME = (role: string) => ({ status: "auth", me: { user: { role } } }) as unknown as SessionState;
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let logs: unknown[][];
beforeEach(() => {
  vi.useFakeTimers(); vi.setSystemTime(new Date("2026-12-08T12:00:00Z"));
  proef.state = { status: "setup" };
  logs = [];
  vi.spyOn(console, "log").mockImplementation((...a) => { logs.push(a); });
  vi.spyOn(console, "error").mockImplementation((...a) => { logs.push(a); });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe("Herstelwizard", () => {
  it("B2: de eerste start heeft een link naar /eerste-start/herstel", async () => {
    const { FirstStart } = await import("@/app/eerste-start/FirstStart");
    const h = renderToStaticMarkup(<FirstStart />);
    expect(h).toMatch(/href="\/eerste-start\/herstel"[^>]*>Herstellen uit een bundel</);
  });
  it("B1: 401 unauthorized op proefherstel en herstel (foute setupcode) meldt de gebruiker niet af", async () => {
    const seen: string[] = [];
    const target = new EventTarget();
    const g = globalThis as unknown as { window?: EventTarget };
    const prev = g.window;
    g.window = target;
    target.addEventListener(api.UNAUTHORIZED_EVENT, () => seen.push("uit"));
    try {
      const f = vi.fn(async () => json(401, { code: "unauthorized", message: "De setupcode klopt niet.", details: {} }));
      const i = { bundel: "AAAA", wachtzin: WACHTZIN, setupcode: "FOUT" };
      await expect(dr.proefherstel(i, f as never)).rejects.toMatchObject({ status: 401, code: "unauthorized" });
      await expect(dr.herstel(i, "nas.test", "s", f as never)).rejects.toMatchObject({ status: 401 });
      expect(seen).toEqual([]);
      await expect(api.apiRequest("/api/v1/inventory", { fetchImpl: f as never })).rejects.toBeDefined();
      expect(seen).toEqual(["uit"]);
    } finally { g.window = prev; }
  });
  it("A3: een ontbrekend onderdeel wordt als reden genoemd, ook bij uitkomst ongeldig", () => {
    const p = plan({ uitkomst: "ongeldig", herstelbaar: false }, { koppelingen: { aanwezig: false } });
    expect(dr.herstelReden(p, "x", true)).toContain("Koppelingen met bestaande apps");
    expect(dr.herstelReden(plan({ uitkomst: "ongeldig", herstelbaar: false }), "x", true)).toContain("wachtzin is onjuist");
  });
  it("A1: autoComplete van de geheimvelden", () => {
    const h = renderToStaticMarkup(<ExportWeergave stand="invullen" onSubmit={() => undefined} />);
    expect(h.match(/autoComplete="new-password"|autocomplete="new-password"/gi)).toHaveLength(2);
    const w = renderToStaticMarkup(<HerstelWizard />);
    expect(w).toMatch(/autoComplete="one-time-code"|autocomplete="one-time-code"/i);
  });
  it("negatief: op een niet-lege Hub (ook rechtstreekse route) geen formulier en geen herstelknop", () => {
    for (const s of [ME("admin"), { status: "anon" } as SessionState]) {
      proef.state = s;
      const h = renderToStaticMarkup(<HerstelWizard />);
      expect(h).toContain("herstel-blokkade");
      expect(h).toContain("alleen op een lege Hub");
      expect(h).not.toMatch(/<form|<input|Herstellen<\/button>|Proefherstel<\/button>/);
    }
  });
  it("negatief: ontbrekend of nieuwer onderdeel zet Herstellen uit met reden", () => {
    const p = plan({}, { koppelingen: { aanwezig: false, leesbaar: false, schema_version: null }, auditspoor: { schema_version: 2 } });
    const reden = dr.herstelReden(p, "nas.test", true);
    expect(reden).toContain("Koppelingen met bestaande apps");
    const h = renderToStaticMarkup(<HerstelActie reden={reden} onClick={() => undefined} />);
    expect(h).toContain('aria-disabled="true"');
    expect(h).toContain("herstel-reden");
    const o = renderToStaticMarkup(<ProefOverzicht plan={p} />);
    expect(o).toContain("ontbreekt");
    expect(o).toContain("nieuwere versie");
    expect(o).toContain("aanwezig");
    expect(dr.herstelReden(plan(), "nas.test", true)).toBeNull();
    expect(dr.herstelReden(plan(), "  ", true)).toContain("NAS-adres");
    expect(dr.herstelReden(plan({ uitkomst: "doel_niet_leeg", herstelbaar: false }), "x", true)).toContain("niet leeg");
    expect(dr.herstelReden(plan(), "x", false)).toContain("sessie");
  });
  it("negatief: het NAS-adresveld is leeg en nooit vooringevuld uit de bundel", () => {
    const h = renderToStaticMarkup(<AdresStap aantal={8} reden="Vul het nieuwe NAS-adres in." onSubmit={() => undefined} />);
    expect(h).toMatch(/<input[^>]*name="nas_adres"/);
    expect(h).not.toMatch(/name="nas_adres"[^>]*value=/);
    expect(h).not.toMatch(/<input[^>]*value=/);
    expect(h).toContain('aria-disabled="true"');
  });
  it("negatief: geen terminalstap en geheimen nergens in de HTML of het consolelog", () => {
    proef.state = { status: "setup" };
    const alles = [
      renderToStaticMarkup(<HerstelWizard />),
      renderToStaticMarkup(<ProefOverzicht plan={plan()} />),
      renderToStaticMarkup(<Resultaat r={{ status: "hersteld", keyset_fingerprint: "ab12" }} plan={plan()} />),
      renderToStaticMarkup(<ExportWeergave stand="klaar" onSubmit={() => undefined} />),
      renderToStaticMarkup(<ExportWeergave stand="invullen" onSubmit={() => undefined} />),
    ].join("");
    for (const w of [WACHTZIN, GEHEIM]) expect(alles).not.toContain(w);
    expect(alles).not.toMatch(/terminal|ssh|docker |\bcli\b|kopieer dit commando/i);
    expect(alles).toMatch(/type="password"/);
    expect(alles).not.toMatch(/type="password"[^>]*value=/);
    expect(logs).toEqual([]);
  });
  it("negatief: een API-fout geeft een nette Nederlandse melding, geen kale 500 en geen geheimen", async () => {
    const f = vi.fn(async () => json(500, { code: "interne_fout", message: `Boem ${WACHTZIN}` }));
    const e = await dr.proefherstel({ bundel: "AAAA", wachtzin: WACHTZIN, setupcode: "ABC" }, f as never).catch((x) => x);
    expect(e).toBeInstanceOf(HubApiError);
    expect(dr.foutTekst(new HubApiError(500, "interne_fout", `x ${WACHTZIN}`))).toBe("De Hub kon dit niet afronden. Probeer het later opnieuw.");
    expect(dr.foutTekst(new HubApiError(403, "recente_aanmelding_nodig", "x"))).toContain("opnieuw aan");
    expect(dr.foutTekst(new Error(WACHTZIN))).not.toContain(WACHTZIN);
  });
  it.each(["viewer", "operator", "kind"])("negatief: %s ziet geen exportknop", (rol) => {
    proef.state = ME(rol);
    const h = renderToStaticMarkup(<ExportScherm />);
    expect(h).toContain("rolmelding");
    expect(h).not.toMatch(/<form|Exporteren en downloaden/);
  });
  it("positief: beheerder ziet de export met waarschuwing en wachtzinvelden", () => {
    proef.state = ME("admin");
    const h = renderToStaticMarkup(<ExportScherm />);
    expect(h).toContain("De wachtzin wordt nergens bewaard");
    expect(h).toContain("Exporteren en downloaden");
  });
  it("positief: export met wachtzin en download, daarna herstel op een lege Hub tot opnieuw koppelen nodig", async () => {
    const aanroepen: { pad: string; body?: Record<string, unknown>; kop: Record<string, string> }[] = [];
    let bezig = true;
    const f = vi.fn(async (pad: string, init?: RequestInit) => {
      aanroepen.push({ pad, body: init?.body ? JSON.parse(String(init.body)) : undefined, kop: (init?.headers ?? {}) as Record<string, string> });
      if (pad.endsWith("/export")) return json(202, { job_id: "j1" });
      if (pad.endsWith("/export/j1")) {
        if (bezig) { bezig = false; return json(409, { code: "bundel_niet_beschikbaar", message: "x", details: { status: "running" } }); }
        return new Response("BUNDEL", { status: 200 });
      }
      if (pad.endsWith("/proefherstel")) return json(200, plan());
      return json(200, { status: "hersteld", keyset_fingerprint: "ab12" });
    });
    const id = await dr.startExport(WACHTZIN, f as never);
    const wacht = vi.fn(async () => undefined);
    const blob = await dr.haalBundel(id, f as never, wacht);
    expect(await blob.text()).toBe("BUNDEL");
    expect(wacht).toHaveBeenCalledTimes(1);
    expect(aanroepen[0]!.body).toEqual({ wachtzin: WACHTZIN });

    const inv = { bundel: dr.naarBase64(new TextEncoder().encode("BUNDEL").buffer as ArrayBuffer), wachtzin: WACHTZIN, setupcode: "ABCD" };
    const p = await dr.proefherstel(inv, f as never);
    expect(dr.herstelReden(p, "nas.test", true)).toBeNull();
    const r = await dr.herstel(inv, " nas.test ", "sleutel-1", f as never);
    const h = aanroepen.at(-1)!;
    expect(h.pad).toBe("/api/v1/backups/draagbaar/herstel");
    expect(h.body).toMatchObject({ doeladres: { nas_adres: "nas.test" } });
    expect(h.kop["X-Hub-Setupcode"]).toBe("ABCD");
    expect(h.kop["Idempotency-Key"]).toBe("sleutel-1");
    const html = renderToStaticMarkup(<Resultaat r={r} plan={p} />);
    expect(html).toContain("Opnieuw koppelen nodig");
    expect(html).toContain("Diensten");
    expect(html).not.toContain(WACHTZIN);
    expect(logs).toEqual([]);
  });
});
