/** Kaart Mediakwaliteit, problemen-inbox en herstel (S-G4-36): toestanden en de negatieve rijen (a) t/m (d). */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BewijsPaneel, HerstelGeblokkeerd, MediakwaliteitBron, ProblemenInbox, bevatPrivacyveld } from "@/app/media/Mediakwaliteit";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import { kwaliteitWeergave, type JellyItems } from "@/app/media/jellyweergave";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: ((): Partial<ApiState<unknown>> => ({})) as (pad: string) => Partial<ApiState<unknown>> }));
vi.mock("@/lib/use-api", () => ({ useApi: (pad: string) => ({ reload: vi.fn(), ...proef.staat(pad) }) }));

const NU = Date.parse("2026-12-06T12:00:00Z");
const VERS = "2026-12-06T11:59:00Z";
const OUD = "2026-12-06T11:30:00Z";
const FID = "o_" + "b".repeat(32);
const SAMENVATTING = {
  id: "totaal", observed_at: VERS, files_known: 10, validation: "niet_gevalideerd_nas",
  open: { hoog: 2, middel: 1, aanwijzing: 0, onbekend: 0 },
  coverage: { level0_pct: 100, level1_pct: 50, level1_5_pct: 20, level2_pct: 10, level3_pct: 0 },
};
const BEVINDING = {
  id: FID, finding_id: FID, type: "storage_read_error", category: "opslag", severity: "hoog", status: "open", coverage_level: "1",
  reason_code: null, ranges: [], verification: { reproduced: true, runs: 2 }, has_evidence: true,
};
const MG: Koppeling = { id: "mg-1", app_id: "mediaguard", catalog_app_id: "c", basis_url: "https://mg.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null } };
const JL: Koppeling = { ...MG, id: "jl-1", app_id: "jelly-leon", basis_url: "https://jelly.example" };
const lijst = (type: string, items: Record<string, unknown>[], tijd: string | null = VERS): JellyItems => ({
  type, items, next_cursor: null, meting: { status: "healthy", observed_at: tijd, reason_code: null },
});
const w = (a: JellyItems | null, fout?: HubApiError, laden = false, oud = false) => kwaliteitWeergave(a, fout, laden, NU, oud);
const kaart = () => renderToStaticMarkup(<MediakwaliteitBron koppeling={JL} oudeLijst={false} nu={NU} mediaguardLink="https://mg.example" />);
const tekst = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("Kaart Mediakwaliteit", () => {
  beforeEach(() => { proef.staat = () => ({}); });

  it("vers: open problemen met het aantal hoog, bron, bijgewerkt, dekking, validatielabel en de knop Bekijk problemen", () => {
    proef.staat = () => ({ data: lijst("quality_summary", [SAMENVATTING]) });
    const h = kaart();
    const t = tekst(h);
    expect(h).toContain('data-staat="gevuld"');
    expect(t).toContain("3 open problemen · gemeten");
    expect(t).toContain("Open problemen 3, waarvan 2 hoog");
    expect(t).toContain("Bekende bestanden 10");
    expect(t).toContain("structuur 50 % · steekproef 20 % · volledig 10 %");
    expect(t).toContain("Jelly Leon · kwaliteitscontrole");
    expect(t).toContain("Bijgewerkt");
    expect(t).toContain("NIET GEVALIDEERD (echte NAS)");
    expect(t).toContain("Bekijk problemen");
  });

  it("(a) zonder pin: Onbekend met de pintekst, nooit groen en nooit '0 problemen'", () => {
    expect(w(null, new HubApiError(409, "not_linked", "x"))).toMatchObject({ staat: "onbekend", waarde: null, mk: null, reden: "Hub-toegang tot Jelly Leon nog niet ingesteld (pin ontbreekt)" });
    proef.staat = () => ({ error: new HubApiError(409, "not_linked", "x") });
    const h = kaart();
    expect(h).toContain('data-staat="onbekend"');
    expect(tekst(h)).toContain("Hub-toegang tot Jelly Leon nog niet ingesteld (pin ontbreekt)");
    expect(tekst(h)).not.toMatch(/\b0 (open )?problemen|· gemeten|Bekijk problemen|\d+ open/);
    expect(h).not.toContain("jelly-mediakwaliteit-aantallen");
  });

  it("zonder meettijd of met een onvolledig antwoord is de kaart onbekend, geen getal", () => {
    expect(w(lijst("quality_summary", [SAMENVATTING], null))).toMatchObject({ staat: "onbekend", waarde: null, mk: null });
    const kapot = { ...SAMENVATTING, open: { hoog: 2 } };
    expect(w(lijst("quality_summary", [kapot]))).toMatchObject({ staat: "onbekend", waarde: null, mk: null });
    expect(w(lijst("quality_summary", [{ ...SAMENVATTING, open: { ...SAMENVATTING.open, hoog: -1 } }]))).toMatchObject({ staat: "onbekend" });
  });

  it("leeg: nul open problemen is 'Geen open problemen'; een lege lijst is 'Nog geen kwaliteitscontrole gedraaid'; 501 is niet beschikbaar (module uit)", () => {
    const nul = { ...SAMENVATTING, open: { hoog: 0, middel: 0, aanwijzing: 0, onbekend: 0 } };
    expect(w(lijst("quality_summary", [nul]))).toMatchObject({ staat: "leeg", leegTekst: "Geen open problemen" });
    expect(w(lijst("quality_summary", []))).toMatchObject({ staat: "leeg", waarde: null, mk: null, leegTekst: "Nog geen kwaliteitscontrole gedraaid" });
    expect(w(null, new HubApiError(501, "capability_unavailable", "x"))).toMatchObject({ staat: "niet_beschikbaar", reden: expect.stringContaining("module uit") });
    proef.staat = () => ({ error: new HubApiError(501, "capability_unavailable", "x") });
    const h = kaart();
    expect(h).toContain('data-staat="niet_beschikbaar"');
    expect(tekst(h)).not.toMatch(/\b0 problemen|Geen open problemen/);
  });

  it("fout: toont het trace_id, geen getal", () => {
    proef.staat = () => ({ error: new HubApiError(502, "source_unavailable", "De Hub kon de gegevens niet veilig lezen.", {}, "trace-123") });
    const h = kaart();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("trace_id: trace-123");
    expect(tekst(h)).not.toMatch(/open problemen/);
  });

  it("verouderd: een oude meting is verouderd en nooit actueel", () => {
    proef.staat = () => ({ data: lijst("quality_summary", [SAMENVATTING], OUD) });
    const h = kaart();
    expect(h).toContain('data-staat="verouderd"');
    expect(tekst(h)).toContain("Laatst bekend");
    expect(tekst(h)).not.toContain("· gemeten");
  });
});

describe("Problemen-inbox, bewijs en herstel", () => {
  const inbox = () => renderToStaticMarkup(<ProblemenInbox koppeling={JL} mediaguardLink="https://mg.example" />);

  it("rijen voor ernst hoog en voor media.storage.read_failed, met ernst-, zekerheids- en validatielabel en een link naar Jelly Leon", () => {
    const inc = { id: "i-1", titel: "Opslag niet leesbaar", ernst: "waarschuwing", ernst_bron: "hoog", status: "open", actief: true, bron: "jelly-leon", heropend: 0, aantal_gebeurtenissen: 3, eerste_gebeurtenis: VERS, laatste_gebeurtenis: VERS };
    proef.staat = (pad) => pad.includes("/incidents")
      ? { data: { items: [inc], next_cursor: null } }
      : { data: lijst("quality_finding", [BEVINDING, { ...BEVINDING, id: "o_" + "e".repeat(32), severity: "middel" }]) };
    const h = inbox();
    const t = tekst(h);
    expect((h.match(/data-testid="bevinding-rij"/g) ?? []).length).toBe(1);
    expect(t).toContain("Opslag niet leesbaar");
    expect(t).toContain("Hoog");
    expect(h).toContain('data-zekerheid="zeker"');
    expect(t).toContain("NIET GEVALIDEERD (echte NAS)");
    expect(t).toContain("Opslag niet leesbaar");
    expect(h).toContain('href="/problemen/i-1"');
    expect(h).toContain('href="https://jelly.example"');
    expect(t).toContain("Open in Jelly Leon");
    expect(h).toMatch(/rel="noopener noreferrer"/);
    expect(t).toContain("Toon bewijs");
  });

  it("zonder problemen: een eerlijke lege inbox", () => {
    proef.staat = (pad) => pad.includes("/incidents") ? { data: { items: [], next_cursor: null } } : { data: lijst("quality_finding", []) };
    expect(tekst(inbox())).toContain("Geen open problemen met ernst hoog.");
  });

  it("een fout van de inbox toont het trace_id", () => {
    proef.staat = (pad) => pad.includes("/incidents") ? {} : { error: new HubApiError(502, "source_unavailable", "De Hub kon de gegevens niet veilig lezen.", {}, "trace-9") };
    expect(tekst(inbox())).toContain("trace_id: trace-9");
  });

  it("(c) het bewijspaneel toont alleen meetwaarden, vensters en detector, ook als het antwoord meer meestuurt", () => {
    const bewijs = { id: FID, windows: [{ start_s: 10, end_s: 12.5 }], measurements: { offset_s: 1.5, regels: ["tekst"] }, detector: { name: "quality.1", version: "1", thresholds: { stil_db: -50 } }, verification: { reproduced: true, runs: 2 } };
    proef.staat = () => ({ data: bewijs });
    const t = tekst(renderToStaticMarkup(<BewijsPaneel koppeling={JL} bewijsId={FID} />));
    expect(t).toContain("quality.1 1");
    expect(t).toContain("10 s – 12,5 s");
    expect(t).toContain("offset_s : 1,5");
    expect(t).not.toMatch(/regels|tekst/);
    for (const extra of [{ title: "Pilot aflevering" }, { file_name: "film.mkv" }, { path: "x" }, { thumbnail: "x" }, { log_excerpt: [{ line: "geheim" }] }]) {
      proef.staat = () => ({ data: { ...bewijs, ...extra } });
      const h = renderToStaticMarkup(<BewijsPaneel koppeling={JL} bewijsId={FID} />);
      expect(tekst(h)).toContain("Bewijs geweigerd");
      expect(h).not.toMatch(/Pilot aflevering|film\.mkv|geheim|offset_s/);
    }
    expect(bevatPrivacyveld({ measurements: { offset_s: 1 }, windows: [{ start_s: 1 }] })).toBe(false);
  });

  it("(c) een detectornaam of -versie buiten de pluginlijst (bestandsnaam, titel) bereikt het paneel nooit", () => {
    for (const naam of ["the.matrix.1999.1080p.mkv", "breaking_bad.s01e01", "quality.9", "Quality.1"]) {
      proef.staat = () => ({ data: { id: FID, windows: [], measurements: {}, detector: { name: naam, version: "film.mkv" } } });
      const t = tekst(renderToStaticMarkup(<BewijsPaneel koppeling={JL} bewijsId={FID} />));
      expect(t).toContain("Detector onbekend");
      expect(t).not.toMatch(/matrix|breaking|quality\.9|Quality|film/);
    }
    for (const naam of ["quality.0", "quality.1.5", "quality.inventory", "quality.sample"]) {
      proef.staat = () => ({ data: { id: FID, windows: [], measurements: {}, detector: { name: naam, version: "1" } } });
      expect(tekst(renderToStaticMarkup(<BewijsPaneel koppeling={JL} bewijsId={FID} />))).toContain(`${naam} 1`);
    }
  });

  it("een onbekend bevindingstype toont 'Bevinding' en nooit de ruwe servertekst; echte typen krijgen een Nederlands label", () => {
    proef.staat = (pad) => pad.includes("/incidents") ? {} : { data: lijst("quality_finding", [
      { ...BEVINDING, type: "the.matrix.1999.mkv", category: "breaking_bad" },
      { ...BEVINDING, id: "o_" + "c".repeat(32), type: "audio_dropout", category: "audio" },
    ]) };
    const t = tekst(inbox());
    expect(t).not.toMatch(/matrix|breaking_bad/);
    expect(t).toContain("Bevinding");
    expect(t).toContain("Audio-uitval");
  });

  it("(d) herstel is alleen de vaste tekst met een https-link: geen knop, geen formulier, nooit javascript: of http:", () => {
    const h = renderToStaticMarkup(<HerstelGeblokkeerd mediaguardLink="https://mg.example" />);
    expect(tekst(h)).toContain("Herstel via de Hub is nog niet toegestaan door het platformcontract. Doe het in MediaGuard.");
    expect(h).toContain('href="https://mg.example"');
    expect(h).not.toMatch(/<button|<form|onclick|javascript:/i);
    const geen = renderToStaticMarkup(<HerstelGeblokkeerd mediaguardLink={null} />);
    expect(geen).not.toContain("href=");
  });
});
