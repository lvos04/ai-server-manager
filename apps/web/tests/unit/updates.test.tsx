/** Scherm Updates (S-P5-53, B01-010/EX15): harde eisen voor Vorige versie, Bijwerken en beschermde apps. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActieVerzoek } from "@/lib/acties";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>>, rol: "operator" as string }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ reload: vi.fn(), ...proef.staat }) }));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));
vi.mock("next/navigation", () => ({ usePathname: () => "/apps/updates", useRouter: () => ({ push: () => undefined }) }));

const { AppUpdate, UpdatesScreen, voorstelBody, updateParameters } = await import("@/app/apps/updates/UpdatesScreen");
type Detail = Parameters<typeof AppUpdate>[0]["d"];
type Terugzet = Parameters<typeof AppUpdate>[0]["terugzet"];

const NU = new Date("2026-12-08T12:00:00Z");
const BELEID = { risk_class: "R2", goedkeuring_nodig: true, requires_backup: true, blokkades: [] };
const PUNT = { id: "p1", gemaakt_op: "2026-12-08T11:50:00Z", snapshot: "tank/apps/x@pre", db_export: "x.sql", status: "geverifieerd", reden: null, telt: true };
const GOED: Detail = {
  app: "sonarr", naam: "Sonarr", beschermd: false,
  versie: {
    status: "update_beschikbaar", reden: null, bron: "catalogus", geinstalleerd: { tag: "1.0", digest: null },
    beschikbaar: { versie: "1.1", versieverschil: "1.0 → 1.1", samenvatting: "Nieuwe zoekfunctie", schema_change: "nee", verwachte_onderbreking_s: 30,
      herkomst: { image: "registry.test/sonarr:1.1", digest: null, bron_commit: "abcdef1234567890", manifest_sha256: null } },
  },
  acties: { "app.update": { toegestaan: true, reden: null, code: null }, "app.rollback": { toegestaan: true, reden: null, code: null } },
  herstelpunten: [PUNT], beleid: { "app.update": BELEID, "app.rollback": BELEID },
};
const PLAN = { stappen: ["app stoppen", "dataset terugzetten", "database terugzetten"], dataset_snapshot: [{ snapshot: "tank/apps/x@pre", telt: true, verlopen: false }], database_export: ["x.sql"], herstelpunt_beschikbaar: true };
const geweigerd = (schema: string): Terugzet => ({ stand: "geweigerd", schema, plan: PLAN, reden: "Terugzetten met alleen de vorige tag is geweigerd." });
const nop = () => undefined;
const kaart = (d: Detail, terugzet: Terugzet = { stand: "toegestaan" }, rol = "operator", voorstel: ActieVerzoek | null = null, doel = true) =>
  renderToStaticMarkup(<AppUpdate d={d} rol={rol as never} terugzet={terugzet} voorstel={voorstel} onBijwerken={nop} onVorige={nop} bezig={false} wijze="catalog_app" heeftDoel={doel} />);

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(NU); proef.rol = "operator"; proef.staat = {}; });
afterEach(() => vi.useRealTimers());

describe("Updates", () => {
  it.each(["nee", "ja", "onbekend"])("negatief: bij schema %s verschijnt geen Vorige versie, wel het herstelplan", (schema) => {
    const h = kaart(GOED, geweigerd(schema));
    expect(h).not.toContain("Vorige versie");
    expect(h).toContain("terugzetten-geblokkeerd");
    expect(h).toContain("Herstelplan (dataset en database)");
    expect(h).toContain("tank/apps/x@pre");
    expect(h).toContain("x.sql");
  });
  it("negatief: tijdens laden of bij een fout van het terugzetplan geen Vorige versie", () => {
    expect(kaart(GOED, { stand: "laden" })).not.toContain("Vorige versie");
    expect(kaart(GOED, { stand: "fout", fout: new HubApiError(500, "interne_fout", "x") })).not.toContain("Vorige versie");
  });
  it("positief: bij een bewezen verenigbaar schema staat Vorige versie er", () => {
    expect(kaart(GOED)).toContain("Vorige versie");
  });
  it("negatief: zonder terugzetdoel geen Vorige versie maar een toelichting", () => {
    const h = kaart(GOED, { stand: "toegestaan" }, "operator", null, false);
    expect(h).not.toContain("Vorige versie");
    expect(h).toContain("terugzetten-geen-doel");
    expect(h).toContain("eerdere update-actie");
  });
  it("negatief: beleidsblokkade op terugzetten toont de redenen", () => {
    const d = { ...GOED, beleid: { ...GOED.beleid, "app.rollback": { ...BELEID, blokkades: [{ id: "x", code: "c", reden: "Terugzetten staat dicht." }] } } };
    const h = kaart(d);
    expect(h).toContain("Terugzetten staat dicht.");
    expect(h).not.toContain("Vorige versie");
  });
  it("negatief: een Custom App heeft geen Bijwerken-doel en Bijwerken is uit met reden", () => {
    expect(updateParameters(GOED, "custom_app")).toBeNull();
    expect(updateParameters(GOED, undefined)).toBeNull();
    const h = renderToStaticMarkup(<AppUpdate d={GOED} rol="operator" terugzet={{ stand: "toegestaan" }} voorstel={null} onBijwerken={nop} onVorige={nop} bezig={false} wijze="custom_app" heeftDoel />);
    expect(h).toMatch(/aria-disabled="true"[^>]*data-testid="bijwerken"/);
    expect(h).toContain("alleen voor een catalogusapp");
  });
  it("de verstuurde POST /api/v1/actions-body: app.update en app.rollback", () => {
    const doel = { host_id: "nas-primary", app_id: "sonarr" };
    expect(voorstelBody("sonarr", "app.update", updateParameters(GOED, "catalog_app")!)).toEqual({
      action_id: "app.update", target: doel, parameters: { catalog_version: "1.1" }, reason: "Hub updatecentrum: app.update",
    });
    const uuid = "11111111-1111-4111-8111-111111111111";
    const rb = voorstelBody("sonarr", "app.rollback", { herstel_van: uuid });
    expect(rb).toEqual({ action_id: "app.rollback", target: doel, parameters: { herstel_van: uuid }, reason: "Hub updatecentrum: app.rollback" });
    expect(rb.parameters).not.toEqual({});
  });
  it("negatief: zonder herstelpunt is Bijwerken uit met reden en doet een klik niets (V-065)", () => {
    const onBijwerken = vi.fn();
    const d = { ...GOED, herstelpunten: [] };
    const h = renderToStaticMarkup(<AppUpdate d={d} rol="operator" terugzet={{ stand: "toegestaan" }} voorstel={null} onBijwerken={onBijwerken} onVorige={nop} bezig={false} wijze="catalog_app" heeftDoel />);
    expect(h).toMatch(/<button[^>]*aria-disabled="true"[^>]*data-testid="bijwerken"/);
    expect(h).toContain("Er is geen geverifieerd, recent herstelpunt");
    expect(h).toContain('aria-describedby="reden-sonarr"');
    expect(h).toContain("Geen herstelpunt.");
    expect(onBijwerken).not.toHaveBeenCalled(); // Button blokkeert onClick bij `uit` (components.test)
  });
  it("negatief: een rode fork-poort (blokkade in het beleid) zet Bijwerken uit met de Nederlandse reden", () => {
    const d = { ...GOED, beleid: { ...GOED.beleid, "app.update": { ...BELEID, blokkades: [{ id: "f", code: "fork_poort_rood", reden: "De fork-poort is rood." }] } } };
    const h = kaart(d);
    expect(h).toContain("De fork-poort is rood.");
    expect(h).toMatch(/aria-disabled="true"[^>]*data-testid="bijwerken"/);
  });
  it("negatief: beschermde app (Emby) heeft geen knop en toont uitleg", () => {
    const d = { ...GOED, app: "emby", naam: "Emby", beschermd: true, acties: { "app.update": { toegestaan: false, reden: "Emby blijft beschikbaar.", code: "emby_nooit_door_platform" }, "app.rollback": { toegestaan: false, reden: "Emby blijft beschikbaar.", code: "emby_nooit_door_platform" } } };
    const h = kaart(d);
    expect(h).not.toContain("Bijwerken");
    expect(h).not.toContain("Vorige versie");
    expect(h).not.toContain("<button");
    expect(h).toContain("Beschermde app");
    expect(h).toContain("Emby blijft beschikbaar.");
  });
  it.each(["viewer", "kind"])("negatief: %s ziet geen actieknoppen", (rol) => {
    const h = kaart(GOED, { stand: "toegestaan" }, rol);
    expect(h).not.toContain("Bijwerken");
    expect(h).not.toContain("Vorige versie");
    expect(h).toContain("pas vanaf de rol operator");
  });
  it("negatief: catalogus weg geeft onbekend met reden, geen knoppen", () => {
    const d = { ...GOED, versie: { ...GOED.versie, status: "onbekend" as const, reden: "catalogus_niet_gelezen", beschikbaar: null } };
    const h = kaart(d);
    expect(h).toContain("catalogus-onbekend");
    expect(h).toContain("Updatestand onbekend");
    expect(h).toContain("De Hub heeft de catalogus nog niet kunnen lezen.");
    expect(h).not.toContain("Bijwerken");
  });
  it("negatief: scherm bij storing van de API toont een foutpaneel, geen stille lege lijst", () => {
    proef.staat = { error: new HubApiError(503, "api_unavailable", "x"), loading: false };
    const h = renderToStaticMarkup(<UpdatesScreen />);
    expect(h).toContain("error-panel");
    expect(h).not.toContain("updates-leeg");
  });
  it("scherm: laden en leeg", () => {
    proef.staat = { loading: true };
    expect(renderToStaticMarkup(<UpdatesScreen />)).toContain("Updates laden");
    proef.staat = { data: { items: [], observed_at: "2026-12-08T11:59:00Z" }, loading: false };
    expect(renderToStaticMarkup(<UpdatesScreen />)).toContain("updates-leeg");
  });
  it("positief: geldig herstelpunt toont versieverschil, risico, onderbreking en de actie-preview", () => {
    const v = {
      request_id: "11111111-1111-4111-8111-111111111111", status: "wacht_op_goedkeuring", action_id: "app.update", target: { app_id: "sonarr" },
      actor: { type: "user", id: "u" }, risk_class: "R2", risk_claim: null, risk_claim_genegeerd: false, rule_ids: [], goedkeuring_nodig: true,
      policy_hash: "h", uitvoerder: "executor", resource_etag: null, preview_hash: null, preview: { omschrijving: "Sonarr bijwerken" }, blokkades: [],
      goedkeuring: null, resultaat: null, aangemaakt_op: null, bijgewerkt_op: null, geldig_tot: null, gestart_op: null, uitgevoerd_op: null,
    } as ActieVerzoek;
    const zonder = kaart(GOED);
    expect(zonder).toContain("1.0");
    expect(zonder).toContain("1.1");
    expect(zonder).toContain("Nieuwe zoekfunctie");
    expect(zonder).toContain('data-risico="R2"');
    expect(zonder).toContain("ongeveer 30 seconden");
    expect(zonder).toContain("Herstelpunt geverifieerd");
    expect(zonder).toContain("Bijwerken");
    expect(zonder).not.toMatch(/aria-disabled="true"[^>]*data-testid="bijwerken"/);
    expect(zonder).not.toContain("actie-preview");
    expect(kaart(GOED, { stand: "toegestaan" }, "operator", v)).toContain("actie-preview");
  });
});
