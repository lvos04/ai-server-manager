/** Kaart Intro en aftiteling (Jelly Leon) op het scherm Media (S-G4-38): toestanden, aantallen en de negatieve rijen (a) t/m (d). */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IntroAftitelingBron } from "@/app/media/MediaScreen";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import { introAftitelingWeergave, type JellyItems } from "@/app/media/jellyweergave";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>> }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ reload: vi.fn(), ...proef.staat }) }));

const NU = Date.parse("2026-12-06T12:00:00Z");
const VERS = "2026-12-06T11:59:00Z";
const OUD = "2026-12-06T11:30:00Z";
// Vorm van het item segment_coverage uit de plugin (SegmentsModule.Connector): per bibliotheek alleen aantallen en vaste woorden.
const RIJ = {
  id: "o_" + "a".repeat(32), library_id: "o_" + "a".repeat(32), episodes: 80, with_intro: 60, with_outro: 40, with_recap: 5,
  review_open: 7, backlog: 12, backlog_estimate_days: 2.5, backlog_estimate_kind: "schatting", publication: "shadow",
  last_run_utc: "2026-12-06T03:00:00Z",
};
const JL: Koppeling = {
  id: "jl-1", app_id: "jelly-leon", catalog_app_id: "c-jl", basis_url: "https://jelly.example", laatste4: "",
  ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null },
};
const antwoord = (items: Record<string, unknown>[] = [RIJ], tijd: string | null = VERS, status: "healthy" | "unknown" = "healthy"): JellyItems => ({
  type: "segment_coverage", items, next_cursor: null, meting: { status, observed_at: tijd, reason_code: null },
});
const w = (a: JellyItems | null, fout?: HubApiError, laden = false, oud = false) => introAftitelingWeergave(a, fout, laden, NU, oud);
const html = (k: Koppeling = JL) => renderToStaticMarkup(<IntroAftitelingBron koppeling={k} oudeLijst={false} nu={NU} />);
const tekst = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("Kaart Intro en aftiteling (Jelly Leon)", () => {
  beforeEach(() => { proef.staat = {}; vi.useFakeTimers(); vi.setSystemTime(NU); });
  afterEach(() => { vi.useRealTimers(); });

  it("vers: dekking, open reviewitems, achterstand met het label geschat, laatste analyse, status, bron en de knop", () => {
    proef.staat = { data: antwoord() };
    const h = html();
    const t = tekst(h);
    expect(h).toContain('data-staat="gevuld"');
    expect(t).toContain("Intro en aftiteling (Jelly Leon)");
    expect(t).toContain("75 % dekking intro · gemeten");
    expect(t).toContain("Dekking aftiteling 50 %");
    expect(t).toContain("Open reviewitems 7 items");
    expect(t).toContain("Achterstand 12 bestanden");
    expect(t).toContain("≈ 2,5 dagen · geschat");
    expect(t).toMatch(/Laatste analyse .*2026/);
    expect(t).toContain("Status Gemeten");
    expect(t).toContain("Jelly Leon connector");
    expect(t).toContain("Bijgewerkt");
    expect(h).toContain('href="https://jelly.example"');
    expect(t).toContain("Beoordelen in Jelly Leon");
    expect(h).not.toContain("<button");
  });

  it("(a) module uit: een verse lege lijst is 'leeg (module uit)', zonder getal, zonder aantallen en zonder groen", () => {
    expect(w(antwoord([]))).toMatchObject({ staat: "leeg", waarde: null, ia: null });
    proef.staat = { data: antwoord([]) };
    const h = html();
    const t = tekst(h);
    expect(h).toContain('data-staat="leeg"');
    expect(t).toContain("leeg (module uit)");
    expect(t).not.toMatch(/\d+\s*%|dekking|Gezond|· gemeten/);
    expect(h).not.toContain("jelly-intro-aftiteling-aantallen");
    expect(h).not.toContain("ia-beoordelen");
  });

  it("(a) nul afleveringen heeft geen dekking: onbekend, nooit '0 % dekking'", () => {
    expect(w(antwoord([{ ...RIJ, episodes: 0, with_intro: 0, with_outro: 0 }]))).toMatchObject({ staat: "onbekend", waarde: null, ia: null });
    proef.staat = { data: antwoord([{ ...RIJ, episodes: 0, with_intro: 0, with_outro: 0 }]) };
    expect(tekst(html())).not.toMatch(/\d+\s*%/);
  });

  it("(b) zonder pin of zonder meettijd is de kaart onbekend: grijs, geen getal, nooit groen", () => {
    expect(w(null, new HubApiError(409, "not_linked", "x"))).toMatchObject({ staat: "onbekend", waarde: null, ia: null });
    expect(w(antwoord([RIJ], null, "unknown"))).toMatchObject({ staat: "onbekend", waarde: null, ia: null });
    proef.staat = { error: new HubApiError(409, "not_linked", "x") };
    const h = html();
    expect(h).toContain('data-staat="onbekend"');
    expect(h).not.toMatch(/Gezond|· gemeten|aantallen/);
  });

  it("(d) de schatting heet altijd geschat en staat nooit als gemeten; zonder schatting van de plugin blijft het veld weg", () => {
    proef.staat = { data: antwoord() };
    const t = tekst(html());
    expect(t).toMatch(/≈ 2,5 dagen · geschat/);
    expect(t).not.toMatch(/2,5 dagen · gemeten|Achterstand[^·]*gemeten/);
    for (const rij of [{ ...RIJ, backlog_estimate_days: null }, { ...RIJ, backlog_estimate_days: undefined, backlog_estimate_kind: undefined }]) {
      proef.staat = { data: antwoord([rij]) };
      const z = tekst(html());
      expect(z).toContain("Achterstand 12 bestanden");
      expect(z).not.toMatch(/geschat|≈|dagen/);
    }
    // Een bibliotheek met achterstand maar zonder schatting maakt het totaal onvolledig: geen halve schatting.
    expect(w(antwoord([RIJ, { ...RIJ, backlog_estimate_days: null }])).ia?.schattingDagen).toBeNull();
    // Geen achterstand: niets te schatten.
    expect(w(antwoord([{ ...RIJ, backlog: 0, backlog_estimate_days: 0 }])).ia).toMatchObject({ achterstand: 0, schattingDagen: null });
  });

  it("achterstand zonder telling is onbekend, geen nul; een ander schattingssoort of een tegenstrijdig getal is onbekend", () => {
    expect(w(antwoord([{ ...RIJ, backlog: null, backlog_estimate_days: null }])).ia).toMatchObject({ achterstand: null, schattingDagen: null });
    proef.staat = { data: antwoord([{ ...RIJ, backlog: null, backlog_estimate_days: null }]) };
    expect(tekst(html())).toContain("Achterstand onbekend");
    for (const slecht of [{ backlog_estimate_kind: "gemeten" }, { with_intro: 81 }, { with_outro: 99 }, { review_open: -1 }, { episodes: 1.5 }, { review_open: "7" }, { backlog_estimate_days: -1 }, { last_run_utc: "morgen" }, { last_run_utc: "2026-12-07T00:00:00Z" }]) {
      expect(w(antwoord([{ ...RIJ, ...slecht }]))).toMatchObject({ staat: "onbekend", waarde: null, ia: null });
    }
    expect(w({ ...antwoord(), next_cursor: "1" })).toMatchObject({ staat: "onbekend" });
  });

  it("dekking telt over de bibliotheken en rondt naar beneden af", () => {
    const uit = w(antwoord([{ ...RIJ, episodes: 3, with_intro: 2, with_outro: 0, backlog: 0 }, { ...RIJ, id: "o_" + "b".repeat(32), episodes: 997, with_intro: 997, with_outro: 997, backlog: 0, last_run_utc: "2026-12-05T03:00:00Z" }]));
    expect(uit.ia).toMatchObject({ dekkingIntro: 99, dekkingAftiteling: 99, laatsteAnalyse: "2026-12-06T03:00:00.000Z" });
  });

  it("zonder analyse staat er 'nog niet gedraaid'", () => {
    proef.staat = { data: antwoord([{ ...RIJ, last_run_utc: null }]) };
    expect(tekst(html())).toContain("Laatste analyse nog niet gedraaid");
  });

  it("(c) een antwoord dat de Hub weigert (titel, aflevering of adres in een veld) toont fout en geen getal", () => {
    proef.staat = { error: new HubApiError(502, "source_unavailable", "De Hub kon de gegevens niet veilig lezen.") };
    const h = html();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("De Hub kon de gegevens niet veilig lezen.");
    expect(h).not.toMatch(/aantallen|· gemeten|\d+\s*%/);
  });

  it("verouderd: de laatst bekende aantallen gearceerd met tijd en badge Verouderd, nooit actueel; leeg en oud blijft verouderd", () => {
    expect(w(antwoord([RIJ], OUD))).toMatchObject({ staat: "verouderd", waarde: 75 });
    proef.staat = { data: antwoord([RIJ], OUD) };
    const t = tekst(html());
    expect(t).toContain("Verouderd");
    expect(t).toMatch(/Laatst bekend · (\d{1,2}:\d{2}|\d{1,2} \p{L}+\.? 2026)/u);
    expect(t).toContain("Status Verouderd");
    expect(t).not.toContain("· gemeten");
    expect(w(antwoord([], OUD))).toMatchObject({ staat: "verouderd", waarde: null, ia: null });
  });

  it("laden: een skelet zonder waarde; niets is Onbekend", () => {
    proef.staat = { loading: true };
    const h = html();
    expect(h).toContain('data-staat="laden"');
    expect(h).not.toContain("Onbekend");
  });

  it("de knop bestaat alleen bij een veilig https-adres en toont nooit een titel of aflevering", () => {
    proef.staat = { data: antwoord() };
    const h = html({ ...JL, basis_url: "http://jelly.example" });
    expect(h).not.toContain("ia-beoordelen");
    expect(tekst(html())).not.toMatch(/Aflevering|Seizoen|S\d{2}E\d{2}/i);
  });
});
