/** Kaart "Verwachtingen" op scherm Server (S-P5-51, B02-009): toestanden, negatieve gevallen en beheerdersknop. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Verwachtingen, type Verwachting } from "@/app/server/Verwachtingen";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>>, rol: "admin" as string, paden: [] as string[] }));
vi.mock("@/lib/use-api", () => ({ useApi: (pad: string) => { proef.paden.push(pad); return { reload: vi.fn(), ...proef.staat }; } }));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));

const NU = new Date("2026-12-08T12:00:00Z");
const BEREKEND = "2026-12-08T11:55:00Z";
const GOED: Verwachting = {
  sleutel: "pool_vulling|tank", soort: "pool_vulling", metriek: "pool.gebruik", methode: "lineaire_trend_naar_grens",
  periode: { van: "2026-11-10T00:00:00Z", tot: "2026-12-08T11:00:00Z" }, aantal_meetpunten: 650, zekerheid: "middel",
  status: "verwacht", reden: null, verwachte_datum: "2027-01-02T00:00:00Z", verwachte_waarde: 100, eenheid: "%",
  onderwerp_id: "tank", verouderd: false, berekend_op: BEREKEND,
};
const WEINIG: Verwachting = {
  ...GOED, sleutel: "pool_vulling|klein", onderwerp_id: "klein", status: "geen_voorspelling", reden: "te_weinig_gegevens",
  methode: "alleen_huidige_waarde", aantal_meetpunten: 3, periode: { van: "2026-12-08T09:00:00Z", tot: "2026-12-08T11:00:00Z" },
  verwachte_datum: null, verwachte_waarde: null, zekerheid: "laag",
};
const kaart = () => renderToStaticMarkup(<Verwachtingen />);
const met = (items: Verwachting[]) => { proef.staat = { data: { items, berekend_op: BEREKEND }, loading: false }; };

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(NU); proef.rol = "admin"; proef.staat = {}; proef.paden = []; });
afterEach(() => vi.useRealTimers());

describe("Verwachtingen", () => {
  it("positief: uitkomst, eerlijke methode, zekerheid, periode, bijgewerkt, link en knop voor de beheerder", () => {
    met([GOED]);
    const h = kaart();
    expect(h).toContain("Pool raakt vol");
    expect(h).toContain("Verwacht</strong>");
    expect(h).toContain("ongeveer 100 %");
    expect(h).toMatch(/Een schatting op basis van een rechte lijn[^<]*geen vaststaand feit/);
    expect(h).toContain("<dd>middel</dd>");
    expect(h).toContain("kijkt maximaal 30 dagen vooruit");
    expect(h).toContain("Laatst bijgewerkt");
    expect(h).toContain("geschat");
    expect(h).toMatch(/href="\/server\/metrieken#opslag-titel"[^>]*>model en onderliggende meetwaarden/);
    expect(h).toContain("Dit klopt niet");
    expect(proef.paden).toEqual(["/api/v1/monitoring/voorspellingen"]);
  });
  it("negatief: te weinig gegevens heeft geen voorspellingsgetal en geen voorspellingsdatum", () => {
    met([{ ...WEINIG, verwachte_waarde: 87.5, verwachte_datum: "2027-03-04T00:00:00Z" }]); // zelfs als de API ze zou meesturen
    const h = kaart();
    expect(h).toContain("Er is nog geen voorspelling");
    expect(h).toContain("minstens 24 uur");
    expect(h).toContain("vanaf");
    expect(h).not.toMatch(/87[,.]5|2027|ongeveer|Verwacht<\/strong>|uitkomst/);
    expect(h).not.toContain("Dit klopt niet");
  });
  it("let_op met te weinig uurpunten blijft zichtbaar, met knop en zonder verleden datum als toekomst (B-2)", () => {
    met([{ ...GOED, status: "let_op", reden: "te_weinig_gegevens_voor_trend", verwachte_datum: BEREKEND, verwachte_waarde: 100,
      periode: { van: "2026-11-30T11:00:00Z", tot: "2026-12-08T11:00:00Z" }, aantal_meetpunten: 8 }]);
    const h = kaart();
    expect(h).toContain("Let op</strong>");
    expect(h).toContain("te weinig uurpunten voor een trendvoorspelling");
    expect(h).toContain("Dit klopt niet");
    expect(h).not.toMatch(/Er is nog geen voorspelling|vanaf/);
  });
  it("geen voorspelling: een moment in het verleden wordt niet getoond (B-2)", () => {
    met([{ ...WEINIG, periode: { van: "2026-11-01T00:00:00Z", tot: "2026-12-08T11:00:00Z" } }]);
    const h = kaart();
    expect(h).toContain("Er is nog geen voorspelling");
    expect(h).not.toContain("vanaf");
  });
  it("bron in storing zonder eerdere uitkomst: eerlijke tekst (A-3)", () => {
    met([{ ...WEINIG, reden: "bron_in_storing", periode: null, aantal_meetpunten: 0 }]);
    const h = kaart();
    expect(h).toContain("De bron levert momenteel geen metingen.");
    expect(h).not.toContain("0 meetpunten");
  });
  it.each(["viewer", "operator", "kind"])("negatief: %s ziet de knop 'Dit klopt niet' niet", (rol) => {
    proef.rol = rol;
    met([GOED]);
    const h = kaart();
    expect(h).toContain("Pool raakt vol");
    expect(h).not.toMatch(/Dit klopt niet|<button/);
  });
  it("negatief: API in storing geeft een Nederlands foutpaneel, geen gebroken kaart", () => {
    proef.staat = { error: new HubApiError(500, "interne_fout", "Mislukt"), loading: false };
    const h = kaart();
    expect(h).toContain("Er ging iets mis");
    expect(h).toContain("Opnieuw proberen");
    expect(h).toContain("Verwachtingen");
    expect(h).not.toMatch(/undefined|\[object/);
  });
  it("negatief: offline geeft een nette Nederlandse toestand; leeg ook", () => {
    proef.staat = { error: new HubApiError(0, "network_error", "De Hub is niet bereikbaar."), loading: false };
    expect(kaart()).toContain("Geen verbinding met de Hub");
    met([]);
    expect(kaart()).toContain("Er zijn nog geen verwachtingen");
  });
  it("laden en verouderd: skelet; laatst bekende stand gemarkeerd", () => {
    proef.staat = { loading: true };
    expect(kaart()).toContain('aria-busy="true"');
    proef.staat = { data: { items: [GOED], berekend_op: BEREKEND }, stale: true, error: new HubApiError(0, "network_error", "x") };
    const h = kaart();
    expect(h).toContain("laatst bekende stand");
    expect(h).toContain("border-dashed");
  });
});
