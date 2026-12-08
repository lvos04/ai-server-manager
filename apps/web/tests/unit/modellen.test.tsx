/** Scherm Lokale modellen (S-P5-63): vijf soorten, standaard uit (nooit storing), GPU uit met reden D08, geen tweede producent. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>>, rol: "admin" as string }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ reload: vi.fn(), ...proef.staat }) }));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));
vi.mock("next/navigation", () => ({ usePathname: () => "/apps/modellen", useRouter: () => ({ push: () => undefined }) }));

const { ModellenScreen } = await import("@/app/apps/modellen/ModellenScreen");

const soort = (sleutel: string, kind: string, titel: string, producent: string | null, afnemers: string[], extra: object = {}) =>
  ({ sleutel, kind, titel, producent, status: "uit", reden: null, afnemers, terugval: `Terugval ${titel}: typen blijft werken.`, installeerbaar: producent !== null, ...extra });
const DATA = {
  observed_at: "2026-12-08T12:00:00Z",
  gpu: { keuze_beschikbaar: false, standaard: "geen", tekst: "uit (geen GPU; meting D08 ontbreekt)" },
  soorten: [
    soort("spraakherkenning", "stt", "Spraakherkenning", "stt", ["jelly-leon"]),
    soort("uitspraak", "tts", "Uitspraak", "tts", ["zoeken-en-persoonlijke-ai"]),
    soort("taalmodel", "llm", "Taalmodel", "ollama", ["zoeken-en-persoonlijke-ai"]),
    soort("vertaling", "mt", "Vertaling", null, ["jelly-leon"], { status: "niet_beschikbaar", reden: "Nog niet beschikbaar: wacht op S-P5-103.", installeerbaar: false }),
    soort("embeddings", "embeddings", "Embeddings", null, [], { status: "niet_beschikbaar", reden: "Uit door besluit BG-06: er is geen actieve producent.", installeerbaar: false }),
  ],
};
const render = () => renderToStaticMarkup(<ModellenScreen />);

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-12-08T12:00:00Z")); proef.rol = "admin"; proef.staat = { data: DATA }; });
afterEach(() => vi.useRealTimers());

describe("Lokale modellen", () => {
  it("toont alle vijf modelsoorten met producent, afnemers en klassieke terugval", () => {
    const h = render();
    for (const s of DATA.soorten) expect(h).toContain(`soort-${s.sleutel}`);
    expect(h).toContain("Jelly Leon");
    expect(h).toContain("Zoeken en persoonlijke AI");
    expect(h).toContain("Terugval Spraakherkenning: typen blijft werken.");
    expect(h).toContain("geen (besluit BG-06)");
    expect(h).toContain("S-P5-103");
  });
  it("een uitgeschakelde model-app heet uit, nooit storing", () => {
    const h = render();
    expect(h).toMatch(/data-testid="status">uit</);
    expect(h).toMatch(/data-testid="status">niet beschikbaar</);
    expect(h).not.toMatch(/storing/i);
  });
  it("GPU staat uit met reden D08 en de knop is aria-disabled", () => {
    const h = render();
    expect(h).toContain("uit (geen GPU; meting D08 ontbreekt)");
    expect(h).toContain('aria-disabled="true"');
    expect(h).toContain("besluit D08 heeft nog geen meting");
  });
  it("admin en operator zien Installeren alleen bij een installeerbare producent (niet bij mt of embeddings)", () => {
    for (const rol of ["admin", "operator"]) {
      proef.rol = rol;
      expect(render().match(/data-testid="installeren"/g)).toHaveLength(3);
    }
  });
  it.each(["viewer", "kind"])("%s ziet geen installatieknop", (rol) => {
    proef.rol = rol;
    expect(render()).not.toContain('data-testid="installeren"');
  });
  it("een actieve producent krijgt geen installatieknop meer (geen tweede producent)", () => {
    proef.staat = { data: { ...DATA, soorten: [soort("spraakherkenning", "stt", "Spraakherkenning", "stt", ["jelly-leon"], { status: "actief", installeerbaar: false })] } };
    const h = render();
    expect(h).toContain("actief");
    expect(h).not.toContain('data-testid="installeren"');
  });
  it("een fout toont het foutpaneel en laden de laadtekst", () => {
    proef.staat = { data: undefined, error: new HubApiError(503, "dienst_onbereikbaar", "Hub niet bereikbaar") };
    expect(render()).toContain("Modellen ophalen mislukt");
    proef.staat = { data: undefined };
    expect(render()).toContain("Modellen laden");
  });
});
