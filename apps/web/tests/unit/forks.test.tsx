/** Scherm Forks (S-P5-60, B08-005, EX48): rode controle = niet naar productie, onbekend is nooit "bij", rollen. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HubApiError } from "@/lib/api";
import type { Fork, Voorstel } from "@/lib/forks";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ api: {} as Record<string, Partial<ApiState<unknown>>>, rol: "operator" as string }));
vi.mock("@/lib/use-api", () => ({
  useApi: (pad: string) => ({ reload: vi.fn(), ...(pad.endsWith("/voorstel") ? proef.api.voorstel : proef.api.lijst) }),
}));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));
vi.mock("next/navigation", () => ({ usePathname: () => "/apps/forks", useRouter: () => ({ push: () => undefined }) }));

const { ForkDetail, ForkKaart, ForksScreen } = await import("@/app/apps/forks/ForksScreen");

const NU = new Date("2026-12-08T12:00:00Z");
const EIGEN = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678";
const UP = "0f1e2d3c4b5a69788796a5b4c3d2e1f001122334";
const POORT_GROEN = { aangeboden_commit: EIGEN, controlestatus: "geslaagd" as const, aanbiedbaar: true, reden_nl: null };
const POORT_ROOD = { aangeboden_commit: EIGEN, controlestatus: "mislukt" as const, aanbiedbaar: false, reden_nl: "De controles op deze commit zijn mislukt." };
const fork = (extra: Partial<Fork> = {}): Fork => ({
  key: "jellyfin-web", naam: "Jellyfin web", eigen_commit: EIGEN, vastgepinde_upstream_commit: UP, status: "achter", status_nl: "Achter op upstream",
  laatste_gelukte_meting: "2026-12-08T11:55:00Z", leeftijd_gelukte_meting_s: 300,
  laatste_bekende_stand: { upstream_commit: UP, fork_commit: EIGEN, commits_voor: 3, commits_achter: 7 },
  licentie: { upstream_licentie: "MIT", signalen: ["licentie_gewijzigd"] }, poort: POORT_GROEN, observed_at: "2026-12-08T11:59:00Z", ...extra,
});
const VOORSTEL: Voorstel = {
  van_upstream_commit: UP, naar_upstream_commit: "9".repeat(40), aantal_commits: 7, samenvatting: ["Herstel afspeellijst"], samenvatting_ingekort: false,
  verwachte_conflicten: ["src/speler.ts"], risico: "hoog", risico_reden: "1 bestand(en) met eigen patches wijzigen ook upstream.", uitkomst: "achter",
};
const detail = (f: Fork, rol = "operator", voorstel: Partial<ApiState<unknown>> = { data: { status: "ok", resultaat: VOORSTEL } }) => {
  proef.api.voorstel = voorstel;
  return renderToStaticMarkup(<ForkDetail f={f} rol={rol as never} />);
};

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(NU); proef.rol = "operator"; proef.api = {}; });
afterEach(() => vi.useRealTimers());

describe("Forks", () => {
  it("negatief (EX48): rode controle toont niet naar productie en een uitgeschakelde knop Samenvoegen met reden", () => {
    const h = detail(fork({ poort: POORT_ROOD }));
    expect(h).toContain("niet naar productie");
    expect(h).toContain("Controles rood");
    expect(h).toMatch(/<button[^>]*aria-disabled="true"[^>]*>Samenvoegen/);
    expect(h).toContain('aria-describedby="samenvoegen-reden-jellyfin-web"');
    expect(h).toContain('id="samenvoegen-reden-jellyfin-web"');
    expect(h).toContain("De controles op deze commit zijn mislukt.");
  });
  it("negatief: onbekende of lopende controle is ook niet naar productie", () => {
    for (const s of ["onbekend", "loopt"] as const) {
      const h = detail(fork({ poort: { ...POORT_ROOD, controlestatus: s, reden_nl: "Geen uitkomst." } }));
      expect(h).toContain("niet naar productie");
      expect(h).toContain("Controles onbekend");
      expect(h).toContain('aria-disabled="true"');
    }
  });
  it("negatief: upstream onbekend toont onbekend met leeftijd laatste meting, nooit bij", () => {
    const h = renderToStaticMarkup(<ForkKaart f={fork({ status: "onbekend", leeftijd_gelukte_meting_s: 7200 })} gekozen={false} onKies={() => undefined} />);
    expect(h).toContain("Upstream onbekend: laatste meting 2 uur geleden");
    expect(h).toContain('data-stand="onbekend"');
    expect(h).not.toContain("Bij met upstream");
    const nooit = renderToStaticMarkup(<ForkKaart f={fork({ status: "nooit", leeftijd_gelukte_meting_s: null, laatste_gelukte_meting: null })} gekozen={false} onKies={() => undefined} />);
    expect(nooit).toContain("nog nooit gemeten");
    expect(nooit).not.toContain("Bij met upstream");
  });
  it("negatief: viewer en kind zien geen actieknop Samenvoegen", () => {
    for (const rol of ["viewer", "kind"]) {
      const h = detail(fork(), rol);
      expect(h).not.toContain("Samenvoegen</button>");
      expect(h).not.toContain('data-testid="samenvoegen"');
    }
    proef.rol = "viewer";
    proef.api.lijst = { data: { status: "ok", resultaat: { items: [fork()] } } };
    const s = renderToStaticMarkup(<ForksScreen />);
    expect(s).toContain("kan pas vanaf de rol operator");
    expect(s).not.toContain("Samenvoegen</button>");
  });
  it("negatief: appstore-en-fork onbereikbaar of storing geeft een Nederlands paneel, geen lege lijst", () => {
    proef.api.lijst = { data: { status: "onbekend", reden: "bron_niet_bereikbaar", detail: "tijdslimiet" } };
    const h = renderToStaticMarkup(<ForksScreen />);
    expect(h).toContain("appstore-en-fork is nu niet bereikbaar.");
    expect(h).toContain("is onbekend");
    expect(h).not.toContain("Er staan nog geen forks");
    proef.api.lijst = { error: new HubApiError(500, "interne_fout", "Mislukt.") };
    expect(renderToStaticMarkup(<ForksScreen />)).toContain("Forks laden mislukt");
  });
  it("laden en leeg", () => {
    proef.api.lijst = {};
    expect(renderToStaticMarkup(<ForksScreen />)).toContain("Forks laden…");
    proef.api.lijst = { data: { status: "ok", resultaat: { items: [] } } };
    expect(renderToStaticMarkup(<ForksScreen />)).toContain("Er staan nog geen forks in het register.");
  });
  it("afwijkend toont nooit 0 achter; herschreven toont de eigen status", () => {
    const a = renderToStaticMarkup(<ForkKaart f={fork({ status: "afwijkend", status_nl: "Upstream wijkt af (aantal onbekend)", laatste_bekende_stand: null })} gekozen={false} onKies={() => undefined} />);
    expect(a).toContain("Achter op upstream: aantal onbekend");
    expect(a).not.toContain("0 commits");
    const h = renderToStaticMarkup(<ForkKaart f={fork({ status: "geschiedenis_herschreven", status_nl: "Geschiedenis van upstream is herschreven" })} gekozen={false} onKies={() => undefined} />);
    expect(h).toContain("Geschiedenis van upstream is herschreven");
    expect(h).not.toContain("Upstream onbekend");
  });
  it("positief: volledige kopieerbare SHA's, voor en achter, licentiepunten, voorstel met risico", () => {
    const k = renderToStaticMarkup(<ForkKaart f={fork()} gekozen={false} onKies={() => undefined} />);
    expect(k).toContain(`data-waarde="${EIGEN}"`);
    expect(k).toContain(`data-waarde="${UP}"`);
    expect(k).toContain("Achter op upstream: 7 commits achter");
    expect(k).toMatch(/commits-voor[^>]*>3</);
    expect(k).toMatch(/licentiepunten[^>]*>1 punt</);
    expect(k).toContain("Controles groen");
    expect(k).toContain("Aan te bieden voor productie.");
    expect(k).toContain("Laatste meting");
    const h = detail(fork());
    expect(h).toContain("Hoog risico");
    expect(h).toContain("Herstel afspeellijst");
    expect(h).toContain("src/speler.ts");
    expect(h).toContain("De licentie van upstream is gewijzigd.");
    expect(h).toContain("Dit is een voorstel dat goedgekeurd moet worden.");
    expect(h).not.toContain('aria-disabled="true"');
    expect(h).not.toContain("niet naar productie");
  });
  it("voorstel onbereikbaar: onbekend en Samenvoegen uit, ook bij groene controle", () => {
    const h = detail(fork(), "operator", { data: { status: "onbekend", reden: "bron_niet_bereikbaar" } });
    expect(h).toContain("Voorstel onbekend");
    expect(h).toContain('aria-disabled="true"');
    expect(h).toContain("Het samenvoegvoorstel is niet beschikbaar.");
  });
});
