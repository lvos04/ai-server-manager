/** Zoekbronnen en privacy (S-P5-58): EX43 (geen indexeerknop zonder toestemming), EX44 (Verwijderd alleen na 0 teruggelezen), rollen, onbekend. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { beoordeelOpschoning, type Bron, type Lezing, type Opschoning, type RunsLijst, type Uitkomst } from "@/lib/bronnen";
import type { Role } from "@/lib/types";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ rol: "admin" as string, antwoorden: {} as Record<string, unknown> }));
vi.mock("@/lib/use-api", () => ({
  useApi: (pad: string | null): Partial<ApiState<unknown>> => ({ data: pad ? proef.antwoorden[pad] : undefined, reload: vi.fn() }),
}));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));
vi.mock("next/navigation", () => ({ usePathname: () => "/instellingen/bronnen", useRouter: () => ({ push: () => undefined }) }));

const { BronKaart, BronnenScreen, Opschoonuitkomst } = await import("@/app/instellingen/bronnen/BronnenScreen");

const ID = "11111111-1111-4111-8111-111111111111";
const TITELS = { "files.read": "Bestandsnamen en tekst lezen" };
const TOESTEMMING = { scopes: ["files.read"], granted_at: "2026-12-01T10:00:00Z", expires_at: null, consent_text_version: "1" };
const bron = (extra: Partial<Bron> = {}): Bron => ({
  id: ID, kind: "files", name: "Documenten", status: "active", consent: TOESTEMMING, scopes: ["files.read"], available_scopes: ["files.read"],
  allowed_paths: ["/documenten"], access: [{ principal_type: "role", principal_id: "admin" }], derived: { documenten: 4, chunks: 9, embeddings: 0, transcripten: 0 }, ...extra,
});
const uit = (extra: Partial<Bron> = {}): Bron => bron({ status: "concept", consent: null, scopes: [], derived: {}, ...extra });
const RUNS: Lezing<RunsLijst> = {
  status: "ok",
  resultaat: { items: [], laatste_indexrun: { id: "r1", kind: "ingest", status: "succeeded", started_at: "2026-12-08T11:00:00Z", finished_at: "2026-12-08T11:05:00Z", counts: { bestanden: 12, overgeslagen: 1 }, error_code: "bestand_onleesbaar", melding_nl: "Eén bestand was onleesbaar." } },
};
const kaart = (b: Bron, rol: Role | undefined, extra: object = {}) =>
  renderToStaticMarkup(
    <BronKaart bron={b} rol={rol} titels={TITELS} runs={RUNS} paneel="geen" bezig={false} onPaneel={vi.fn()} onToestemming={vi.fn()} onIntrekken={vi.fn()} onHerindexeren={vi.fn()} {...extra} />,
  );
const OPSCHOON = (extra: Partial<Opschoning> = {}): Opschoning => ({ gecontroleerd: true, run_status: "succeeded", fout: null, verwijderd: { documenten: 4, chunks: 9 }, resterend: { documenten: 0 }, resterende_documenten: 0, ...extra });

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-12-08T12:00:00Z")); proef.rol = "admin"; proef.antwoorden = {}; });
afterEach(() => { vi.useRealTimers(); });

describe("EX44: Verwijderd alleen op de teruggelezen aantallen van de dienst", () => {
  it("0 resterend en gecontroleerd → Verwijderd", () => {
    const u = beoordeelOpschoning(OPSCHOON());
    expect(u.soort).toBe("verwijderd");
    const html = renderToStaticMarkup(<Opschoonuitkomst uitkomst={u} />);
    expect(html).toContain("Verwijderd");
    expect(html).toContain("0 resterende documenten");
    expect(html).not.toContain("Niet gelukt");
  });
  it.each<[string, Opschoning | null]>([
    ["resterend > 0", OPSCHOON({ resterende_documenten: 2, gecontroleerd: false })],
    ["fout van de dienst", OPSCHOON({ fout: "purge_onvolledig", gecontroleerd: false })],
    ["aantal ontbreekt", OPSCHOON({ resterende_documenten: null })],
    ["niet gecontroleerd", OPSCHOON({ gecontroleerd: false })],
    ["geen opschoning in het antwoord", null],
  ])("%s → Niet gelukt met reden, nooit Verwijderd", (_naam, o) => {
    const u = beoordeelOpschoning(o);
    expect(u.soort).toBe("niet_gelukt");
    const html = renderToStaticMarkup(<Opschoonuitkomst uitkomst={u} />);
    expect(html).toContain("Niet gelukt");
    expect(html).not.toContain("Verwijderd");
    expect(u.soort === "niet_gelukt" && u.reden.length > 10).toBe(true);
  });
  it("resterend aantal staat in de reden", () => {
    expect(JSON.stringify(beoordeelOpschoning(OPSCHOON({ resterende_documenten: 3 })))).toContain("nog 3 documenten");
  });
});

describe("EX43: bron zonder toestemming", () => {
  it("heeft geen knop Opnieuw indexeren, ook niet als beheerder; wel Toestemming geven", () => {
    const html = kaart(uit(), "admin");
    expect(html).not.toContain("Opnieuw indexeren");
    expect(html).not.toContain("Indexstatus");
    expect(html).toContain("Uit (nog geen toestemming)");
    expect(html).toContain("Toestemming geven");
    expect(html).toContain("Niets: zonder toestemming wordt er niets gelezen.");
  });
  it("een gepauzeerde of ingetrokken bron heeft ook geen indexeerknop", () => {
    expect(kaart(bron({ status: "paused" }), "admin")).not.toContain("Opnieuw indexeren");
    expect(kaart(bron({ status: "revoked", consent: null }), "admin")).not.toContain("Opnieuw indexeren");
  });
});

describe("Rollen", () => {
  it.each<Role>(["viewer", "kind"])("%s ziet geen knoppen voor toestemming, intrekken of indexeren", (rol) => {
    for (const html of [kaart(bron(), rol), kaart(uit(), rol)]) {
      expect(html).not.toContain("Toestemming geven");
      expect(html).not.toContain("Toestemming intrekken");
      expect(html).not.toContain("Opnieuw indexeren");
      expect(html).not.toContain("<button");
    }
  });
  it("viewer krijgt de rolmelding op het scherm", () => {
    proef.rol = "viewer";
    expect(renderToStaticMarkup(<BronnenScreen />)).toContain("data-testid=\"rolmelding\"");
  });
});

describe("Dienst onbereikbaar", () => {
  it("lijst: Onbekend met reden, geen lege lijst", () => {
    proef.antwoorden["/api/v1/zoeken/bronnen"] = { status: "onbekend", reden: "bron_niet_bereikbaar" };
    const html = renderToStaticMarkup(<BronnenScreen />);
    expect(html).toContain("Onbekend");
    expect(html).toContain("De zoekdienst is niet bereikbaar.");
    expect(html).not.toContain("Nog geen bronnen");
  });
  it("indexstatus onbekend toont Onbekend met reden", () => {
    const html = kaart(bron(), "admin", { runs: { status: "onbekend", reden: "bron_niet_gekoppeld" } });
    expect(html).toContain("Onbekend");
    expect(html).toContain("De zoekdienst is niet gekoppeld aan de Hub.");
  });
});

describe("Bron met toestemming", () => {
  it("toont rechten, indexstatus met versheid, herindexeren en intrekken", () => {
    const html = kaart(bron(), "admin");
    expect(html).toContain("Aan");
    expect(html).toContain("rol admin");
    expect(html).toContain("Bestandsnamen en tekst lezen");
    expect(html).toContain("/documenten");
    expect(html).toContain("Laatste run voltooid");
    expect(html).toContain("12 bestanden, 1 overgeslagen");
    expect(html).toContain("Eén bestand was onleesbaar.");
    expect(html).toContain('data-testid="freshness"');
    expect(html).toContain("Opnieuw indexeren");
    expect(html).toContain("Toestemming intrekken");
  });
  it("lopende run toont voortgang en een bezige knop", () => {
    const run = RUNS.status === "ok" ? RUNS.resultaat.laatste_indexrun! : null;
    const loopt: Lezing<RunsLijst> = { status: "ok", resultaat: { items: [], laatste_indexrun: { ...run!, status: "running", finished_at: null } } };
    const html = kaart(bron(), "operator", { runs: loopt });
    expect(html).toContain("Bezig met indexeren");
    expect(html).toContain("Indexeren loopt…");
    expect(html).toContain('aria-busy="true"');
  });
  it("intrekpaneel toont wat verwijderd wordt en belooft Verwijderd pas na de dienst", () => {
    const html = kaart(bron(), "admin", { paneel: "intrekken" });
    expect(html).toContain("4 documenten, 9 tekstdelen");
    expect(html).toContain("pas als dat 0 is");
    expect(html).not.toContain("Opnieuw indexeren");
  });
  it("na intrekken zonder bevestiging van de dienst staat er Niet gelukt, niet Verwijderd", () => {
    const uitkomst: Uitkomst = beoordeelOpschoning(OPSCHOON({ resterende_documenten: 1, gecontroleerd: false }));
    const html = kaart(bron({ status: "revoked", consent: null }), "admin", { uitkomst });
    expect(html).toContain("Niet gelukt");
    expect(html).not.toContain(">Verwijderd<");
  });
  it("toestemmingspaneel: knop uit tot onderdeel gekozen en tekst bevestigd", () => {
    const tekst = { status: "ok" as const, resultaat: { version: "1", text_nl: "Jij beslist.", scopes: TITELS, scopes_per_kind: {} } };
    const html = kaart(uit(), "admin", { paneel: "toestemming", tekst });
    expect(html).toContain("Jij beslist.");
    expect(html).toMatch(/<button[^>]*aria-disabled="true"[^>]*>Toestemming geven/);
    expect(html).toContain("Kies minstens één onderdeel");
  });
});
