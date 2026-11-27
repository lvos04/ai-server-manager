import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Page from "@/app/kosten/page";
import { HubApiError } from "@/lib/api";
import { periodeTekst, waardeTekst, type Kostenoverzicht } from "@/lib/kosten";
import type { Role } from "@/lib/types";
import type { ApiState } from "@/lib/use-api";
import { kostenMeting } from "./fixtures/kosten";

const stand = vi.hoisted(() => ({ overzicht: {} as Partial<ApiState<Kostenoverzicht>>, rol: "admin" as Role }));
vi.mock(import("@/lib/session"), async (importOriginal) => ({
  ...(await importOriginal()), useRole: () => stand.rol,
}));
vi.mock("@/lib/use-api", () => ({ useApi: (pad: string) => ({
  ...(pad.endsWith("/budget") ? { data: null } : stand.overzicht), reload: vi.fn(),
}) }));

const pagina = () => renderToStaticMarkup(<Page />).replace(/<[^>]+>/g, " ");

describe("Kosten", () => {
  beforeEach(() => {
    stand.rol = "admin";
    stand.overzicht = { data: kostenMeting() };
  });

  it("toont zonder meter geen geldbedrag en verklaart waarom de dekking onbekend is", () => {
    const data = stand.overzicht.data!;
    data.reeks = [];
    for (const cijfer of [data.totaal.verbruik, data.totaal.stroomkosten])
      Object.assign(cijfer, { waarde: null, measurement_quality: "unknown", reden: "meterrol_afwezig", aanname: null, observed_at: null });
    data.totaal.meetdekking.measurement_quality = "unknown";
    const scherm = pagina();
    expect(scherm).toContain("Onbekend · Voor deze post is geen meter aanwezig.");
    expect(scherm).toContain("Meetdekking onbekend");
    expect(scherm).not.toMatch(/€\s*\d|\d[\d,.]*\s*(?:€|EUR)/);
  });

  it("vermeldt bij een schatting de bron, aanname en gemeten uren van de woningdag", () => {
    const scherm = pagina();
    expect(scherm).toContain("≈ € 6,25 · geschat");
    expect(scherm).toContain("24 van 25 uur gemeten · 1 uur geschat");
    expect(scherm).toContain("home-control-hub");
    expect(scherm).toContain("De schatting geldt voor het volledige uur.");
    expect(scherm).toContain("Toon als tabel");
  });

  it("houdt lege bronintervallen leesbaar in de tabel zonder een numerieke grafiekas", () => {
    const data = stand.overzicht.data!;
    for (const rij of [data.totaal, ...data.reeks]) {
      for (const cijfer of [rij.stroomkosten, rij.verbruik])
        Object.assign(cijfer, { waarde: null, measurement_quality: "unknown", reden: "geen_meterwaarde", observed_at: null, aanname: null });
      Object.assign(rij.meetdekking, { gemeten_intervallen: 0, geschatte_intervallen: 0 });
    }
    const html = renderToStaticMarkup(<Page />);
    expect(html).not.toContain('role="img"');
    expect(html).not.toMatch(/€\s*\d/);
    expect(html).toContain("Toon als tabel");
    expect(html).toContain("De meter heeft geen bruikbare waarde geleverd.");
  });

  it("toont bij de airco alleen de gedeelde buitenunit", () => {
    stand.overzicht.data!.meterrol = "airco_outdoor";
    const scherm = pagina();
    expect(scherm).toContain("Buitenunit (gedeeld)");
    expect(scherm).not.toMatch(/binnenunit/i);
  });

  it("benoemt een verouderde bron en bewaart de oorspronkelijke meettijd", () => {
    const c = stand.overzicht.data!.totaal.stroomkosten;
    Object.assign(c, { measurement_quality: "unknown", waarde: null, reden: "meting_verouderd", aanname: null });
    const scherm = renderToStaticMarkup(<Page />);
    expect(scherm).toContain("Verouderde gegevens");
    expect(scherm).toContain("Onbekend · Verouderd");
    expect(scherm).toContain(`dateTime="${c.observed_at}"`);
    expect(scherm).not.toContain("€ 6,25");
  });

  it("onderscheidt ophalen, een fout en de laatst bekende weergave", () => {
    stand.overzicht = { loading: true };
    expect(pagina()).toContain("Kosten ophalen…");
    expect(pagina()).not.toContain("Onbekend");
    stand.overzicht = { error: new HubApiError(503, "storing", "De Hub is niet bereikbaar.") };
    expect(pagina()).toContain("Opnieuw proberen");
    expect(pagina()).not.toContain("Toon als tabel");
    Object.assign(stand.overzicht, { data: kostenMeting(), stale: true });
    expect(pagina()).toContain("Verouderde gegevens");
    expect(pagina()).toContain("een actuele vergelijking met de grens ontbreekt");
  });

  it("toont een kijker de waarschuwing zonder budgetformulier", () => {
    stand.rol = "viewer";
    stand.overzicht.data!.budgetstatus = "overschreden";
    const scherm = pagina();
    expect(scherm).toContain("Budget overschreden voor de netafname");
    expect(scherm).not.toContain("Budget opslaan");
  });

  it("behoudt een echte nul en kleine waarden en toont geen waarde bij onbekende kwaliteit", () => {
    const cijfer = kostenMeting().reeks[0]!.stroomkosten;
    expect(waardeTekst({ ...cijfer, waarde: "0" })).toBe("€ 0 · gemeten");
    expect(waardeTekst({ ...cijfer, waarde: "0.00024" })).toBe("€ 0,00024 · gemeten");
    expect(waardeTekst({ ...cijfer, waarde: "0", measurement_quality: "unknown" })).toMatch(/^Onbekend/);
    expect(waardeTekst({ ...cijfer, observed_at: null })).toMatch(/^Onbekend/);
    expect(periodeTekst(kostenMeting("week").gevraagd)).toMatch(/19 okt.*25 okt/);
    expect(periodeTekst(kostenMeting("maand").gevraagd)).toMatch(/1 okt.*31 okt/);
  });
});
