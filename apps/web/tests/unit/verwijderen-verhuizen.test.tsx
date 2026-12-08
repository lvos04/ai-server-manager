/** Verwijderen en verhuizen (S-P5-61, B08-006): geen dataset onder "Wordt verwijderd", tweestapsbevestiging, beschermde apps zonder knop. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HubApiError } from "@/lib/api";
import type { CatalogDetail } from "@/lib/catalog";
import type { PlanLezing, Verhuisplan, Verwijderplan } from "@/lib/verwijderen";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ rol: "operator", api: {} as Record<string, Partial<ApiState<unknown>>>, posts: [] as unknown[] }));
vi.mock("@/lib/session", () => {
  const rank: Record<string, number> = { kind: 0, viewer: 1, operator: 2, admin: 3 };
  return { useRole: () => proef.rol, hasRole: (r: string | undefined, min: string) => r !== undefined && rank[r]! >= rank[min]!, ROLE_LABEL: {} };
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => undefined }) }));
vi.mock("@/lib/use-api", () => ({
  useApi: (pad: string | null) => (pad === null ? { data: undefined, error: undefined, reload: vi.fn() } : { reload: vi.fn(), ...(pad.endsWith("verwijderplan") ? proef.api.verwijder : proef.api.verhuis) }),
}));
vi.mock("@/lib/use-action", () => ({ useAction: () => ({ busy: false, error: null, run: async (...a: unknown[]) => { proef.posts.push(a); return null; } }) }));

const { VerwijderenVerhuizen, VerwijderPlanKaart, BevestigStap } = await import("@/app/apps/[id]/VerwijderenVerhuizen");
const { bevestigingKlopt } = await import("@/lib/verwijderen");

const NU = new Date("2026-12-08T12:00:00Z");
const app = (naam = "immich"): CatalogDetail => ({ naam, titel: "Immich" }) as unknown as CatalogDetail;
const VERWIJDER: Verwijderplan = {
  status: "klaar", blokkades: [], wordt_verwijderd: [{ soort: "app", naam: "immich" }], blijft_bewaard: ["immich-media", "mediaguard-db"],
  herstelpunt_geldig_tot: "2026-12-09T10:00:00Z",
  herstelkaart: { gemaakt_op: "2026-12-08T10:00:00Z", rpo_uren: 24, catalogus_app: "immich", versie: "1.2", instructie_nl: "Koppel de opslag weer aan." },
};
const VERHUIS: Verhuisplan = {
  status: "beschikbaar", reden: null, melding_nl: null, datasets: [{ rol: "data", soort: "data", grootte_bytes: 5 * 1024 ** 3 }],
  geheimen: [{ naam: "DB_WACHTWOORD", invoeren_in: "Kluis van de Hub op de doelhost" }], stappen: ["Maak een export.", "Importeer op de doelhost."], opnieuw_kiezen: ["pool"],
  herstelkaart: { bron: "De oorspronkelijke app en datasets blijven in gebruik.", doel: "Doel.", terugweg: "Blijf bij een afwijking de bron-app gebruiken.", geldig_tot: "2026-12-09T10:00:00Z" },
};
const ok = <T,>(plan: T): Partial<ApiState<unknown>> => ({ data: { status: "ok", plan, observed_at: NU.toISOString() } satisfies PlanLezing<T> });
const toon = (naam = "immich") => renderToStaticMarkup(<VerwijderenVerhuizen app={app(naam)} />);

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(NU); proef.rol = "operator"; proef.posts = []; proef.api = { verwijder: ok(VERWIJDER), verhuis: ok(VERHUIS) }; });
afterEach(() => vi.useRealTimers());

const deel = (h: string, testid: string) => h.split(`data-testid="${testid}"`)[1]!.split("</ul>")[0]!;

describe("Verwijderen en verhuizen", () => {
  it("negatief (B08-006): geen dataset onder Wordt verwijderd; Immich media en MediaGuard DB staan onder Blijft bewaard", () => {
    const h = toon();
    const weg = deel(h, "wordt-verwijderd");
    const blijft = deel(h, "blijft-bewaard");
    expect(weg).toContain("immich");
    expect(weg).not.toMatch(/immich-media|mediaguard-db|[Dd]ataset/);
    expect(blijft).toContain("immich-media");
    expect(blijft).toContain("mediaguard-db");
    expect(h).toContain("Data verwijderen is een aparte actie met het hoogste risico");
    expect(proef.posts).toEqual([]); // niets verstuurd bij tonen
  });
  it("negatief: het verzoek naar de API bevat nooit een vlag of dataset; één bevestiging doet niets", () => {
    const stap1 = toon();
    expect(stap1).toContain('data-testid="verwijderen-doorgaan"');
    expect(stap1).not.toContain("verwijderen-definitief"); // stap 2 is er nog niet
    expect(stap1).not.toContain("bevestig-naam");
    expect(proef.posts).toEqual([]);
    const leeg = renderToStaticMarkup(<BevestigStap naam="immich" invoer="" onInvoer={() => undefined} onBevestig={() => proef.posts.push("post")} />);
    expect(leeg).toMatch(/<button[^>]*aria-disabled="true"[^>]*data-testid="verwijderen-definitief"|<button[^>]*data-testid="verwijderen-definitief"[^>]*aria-disabled="true"/);
    expect(proef.posts).toEqual([]);
  });
  it("de definitieve knop is pas actief bij de exacte appnaam", () => {
    for (const fout of ["", "immic", "Immich", " immich", "immich "]) expect(bevestigingKlopt("immich", fout)).toBe(false);
    expect(bevestigingKlopt("immich", "immich")).toBe(true);
    const goed = renderToStaticMarkup(<BevestigStap naam="immich" invoer="immich" onInvoer={() => undefined} onBevestig={() => undefined} />);
    expect(goed).not.toContain('aria-disabled="true"');
    const fout = renderToStaticMarkup(<BevestigStap naam="immich" invoer="immic" onInvoer={() => undefined} onBevestig={() => undefined} />);
    expect(fout).toContain('aria-disabled="true"');
  });
  it("negatief: Emby en andere beschermde apps hebben geen knop maar wel uitleg", () => {
    const beschermd = (code: string) => { proef.api = { verwijder: { error: new HubApiError(403, code, "Het platform stopt, updatet of verwijdert Emby nooit.") }, verhuis: { error: new HubApiError(403, code, "Het platform stopt, updatet of verwijdert Emby nooit.") } }; };
    for (const code of ["emby_nooit_door_platform", "mediaguard_upgradebewijs_ontbreekt", "appbeheer_bij_eigenaar"]) {
      beschermd(code);
      const h = toon("emby");
      expect(h).not.toContain("<button");
      expect(h).toContain("Beschermde app");
      expect(h).not.toContain("verhuisplan");
    }
    beschermd("emby_nooit_door_platform");
    expect(toon("emby")).toContain("Emby blijft beschikbaar");
  });
  it("negatief: planner onbereikbaar toont een Nederlandse melding en geen knop Verwijderen", () => {
    proef.api = { verwijder: { data: { status: "onbekend", reden: "planner_niet_bereikbaar", observed_at: NU.toISOString() } }, verhuis: { data: { status: "onbekend", reden: "planner_niet_bereikbaar", observed_at: NU.toISOString() } } };
    const h = toon();
    expect(h).toContain("De planner is nu niet bereikbaar.");
    expect(h).not.toContain("<button");
    expect(h).not.toContain("Verwijderen…");
  });
  it("negatief: viewer ziet het plan maar geen verwijderknop; kind ziet niets en vraagt niets", () => {
    proef.rol = "viewer";
    const v = toon();
    expect(v).toContain('data-testid="verwijderplan"');
    expect(v).not.toContain("<button");
    proef.rol = "kind";
    expect(toon()).toBe("");
  });
  it("geblokkeerd plan (geen herstelpunt) heeft geen knop; verhuisplan is dan geblokkeerd", () => {
    proef.api = {
      verwijder: ok({ ...VERWIJDER, status: "geblokkeerd", blokkades: [{ code: "herstelpunt_ontbreekt", melding_nl: "Er is geen door de Hub bevestigd herstelpunt voor deze app." }], herstelkaart: null } satisfies Verwijderplan),
      verhuis: ok({ ...VERHUIS, status: "geblokkeerd", reden: "herstelpunt_ontbreekt", melding_nl: "Zonder herstelpunt geen verhuisplan.", stappen: [], herstelkaart: null } satisfies Verhuisplan),
    };
    const h = toon();
    expect(h).toContain("Er is geen door de Hub bevestigd herstelpunt");
    expect(h).not.toContain("verwijderen-doorgaan");
    expect(h).toContain("Verhuizen is geblokkeerd");
    expect(h).not.toContain("verhuisstappen");
  });
  it("positief: verwijderplan, herstelkaart en verhuisplan met leesbare stappen en een omkeerbare tussenstap", () => {
    const h = toon();
    expect(h).toContain("Verwijderen · stap 1 van 2");
    expect(h).toContain('data-testid="herstelkaart"');
    expect(h).toContain("gemaakt 2026-12-08".replace("gemaakt", "Gemaakt"));
    expect(h).toContain("TrueNAS-web-UI");
    expect(h).not.toMatch(/terminal|shell|ssh|zfs |docker /i);
    expect(h).toContain("Maak een export.");
    expect(h).toContain("Importeer op de doelhost.");
    expect(h).toContain('data-testid="omkeerbaar"');
    expect(h).toContain("Blijf bij een afwijking de bron-app gebruiken.");
    expect(h).toContain("DB_WACHTWOORD");
    expect(h).not.toMatch(/\b\d{1,3}(\.\d{1,3}){3}\b/); // geen IP-adres
    expect(h).toContain("Dit plan voert niets uit");
  });
  it("de plankaart kent geen knop zonder rechten", () => {
    const h = renderToStaticMarkup(<VerwijderPlanKaart app={app()} plan={VERWIJDER} kanKiezen={false} onVolgende={() => undefined} />);
    expect(h).not.toContain("<button");
  });
});
