import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Page from "@/app/zoeken/page";
import { Antwoordkaart } from "@/app/zoeken/ZoekScherm";
import type { Role } from "@/lib/types";
import type { ApiState } from "@/lib/use-api";
import { citeer, markeer, tijd, zekerheidUitNiveau, zoekpad, GEEN_FILTERS, type Antwoorduitkomst, type Lezing, type Passage } from "@/lib/zoeken";

const stand = vi.hoisted(() => ({ antwoord: {} as Partial<ApiState<unknown>>, rol: "admin" as Role }));
vi.mock(import("@/lib/session"), async (importOriginal) => ({ ...(await importOriginal()), useRole: () => stand.rol }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ ...stand.antwoord, reload: vi.fn() }) }));

const bron = { id: "11111111-1111-4111-8111-111111111111", naam: "Kinderfilms", soort: "jellyfin" };
const passage = (id: string, titel: string, fragment = "Een «draak» vliegt."): Passage =>
  ({ id, chunk_id: id, bron, titel, fragment, zichtbaar_omdat: { uitleg_nl: "Gedeeld met het gezin." } });
const ok = (u: Partial<Antwoorduitkomst>): Lezing<Antwoorduitkomst> =>
  ({ status: "ok", resultaat: { passages: [], antwoord: { status: "geen_antwoord", tekst: null }, ...u } });
const kaart = (l: Lezing<Antwoorduitkomst>) => {
  stand.antwoord = { data: l };
  return renderToStaticMarkup(<Antwoordkaart q="draak" />);
};

describe("Zoeken: pagina kiest op rol", () => {
  beforeEach(() => { stand.rol = "admin"; stand.antwoord = {}; });
  it("kind houdt de kinderschil-pagina", () => {
    stand.rol = "kind";
    const html = renderToStaticMarkup(<Page />);
    expect(html).toContain("Zoeken komt later.");
    expect(html).not.toContain('role="search"');
  });
  it("volwassene krijgt het zoekformulier en de lege toestand", () => {
    const html = renderToStaticMarkup(<Page />);
    expect(html).toContain('role="search"');
    expect(html).toContain("Typ een zoekvraag en kies Zoeken.");
    for (const label of ["Zoekvraag", "Soort", "Bron", "Gewijzigd vanaf", "Gewijzigd tot en met"]) expect(html).toContain(label);
  });
});

describe("Antwoordkaart", () => {
  it("toont tekst uit de dienst als tekst, nooit als HTML", () => {
    const html = kaart(ok({
      passages: [passage("P1", "<img src=x onerror=alert(1)>", "«<script>alert(2)</script>»")],
      antwoord: { status: "beschikbaar", tekst: "<b>vet</b> [P1]", citaten: ["P1"] },
      onzekerheid: { niveau: "laag", uitleg_nl: "Eén bron." },
    }));
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<b>");
    expect(html).toContain("&lt;script&gt;alert(2)&lt;/script&gt;");
    expect(html).toContain("&lt;b&gt;vet&lt;/b&gt;");
  });

  it("linkt een citaat naar zijn passage en laat een citaat zonder bron weg", () => {
    const html = kaart(ok({
      passages: [passage("P1", "Draken")],
      antwoord: { status: "beschikbaar", tekst: "Draken vliegen [P1]. Verzonnen [P7]. Niet geldig [P1].", citaten: ["P1"] },
      onzekerheid: { niveau: "middel" },
    }));
    expect(html).toContain('href="#passage-P1"');
    expect(html).toContain('aria-label="Bron 1: Draken"');
    expect(html).not.toContain("P7");
    expect(html).toContain('id="passage-P1"');
    expect(html).toContain("Onzeker");
  });

  it("antwoordfunctie uit: eerlijke melding en de passages met bron, geen antwoordtekst", () => {
    const html = kaart(ok({
      passages: [passage("P1", "Draken")],
      antwoord: { status: "capability_unavailable", tekst: null, melding_nl: "Er is geen lokale taalmodel-app." },
    }));
    expect(html).toContain("Geen antwoord: de antwoordfunctie staat uit");
    expect(html).toContain("Er is geen lokale taalmodel-app.");
    expect(html).not.toContain('data-testid="antwoordtekst"');
    expect(html).toContain("Gevonden passages (1)");
    expect(html).toContain("Kinderfilms");
    expect(html).toContain("Gedeeld met het gezin.");
  });

  it("geen dekkende bron: ik weet het niet", () => {
    for (const a of [
      { status: "bron_ontbreekt", tekst: null, melding_nl: "Geen bron dekt het antwoord." },
      { status: "beschikbaar", tekst: "Alleen [P9].", citaten: ["P9"] },
    ]) {
      const html = kaart(ok({ passages: [passage("P1", "Draken")], antwoord: a }));
      expect(html).toContain('data-testid="ik-weet-het-niet"');
      expect(html).toContain("Ik weet het niet.");
      expect(html).not.toContain('data-testid="antwoordtekst"');
    }
  });

  it("passage met verdachte opdracht wordt als zodanig benoemd", () => {
    const p = { ...passage("P1", "Notitie"), onbetrouwbaar: true };
    expect(kaart(ok({ passages: [p] }))).toContain("Niet aan het antwoord gegeven");
  });

  it("dienst onbereikbaar: onbekend met reden en code", () => {
    const html = kaart({ status: "onbekend", reden: "bron_niet_bereikbaar", detail: "verbinding_geweigerd" });
    expect(html).toContain("Antwoord onbekend");
    expect(html).toContain("De zoekdienst is niet bereikbaar.");
    expect(html).toContain("bron_niet_bereikbaar");
    expect(html).not.toContain("Gevonden passages");
  });
});

describe("Zoeken: hulpfuncties", () => {
  it("markeer splitst op de markering en laat de rest tekst", () => {
    expect(markeer("a «b» c «d")).toEqual([["a ", false], ["b", true], [" c «d", false]]);
  });
  it("citeer houdt alleen citaten met een passage", () => {
    const delen = citeer("x [P2] y [P1]", [passage("P1", "A")]);
    expect(delen.filter((d) => typeof d !== "string")).toHaveLength(1);
  });
  it("zekerheid is nooit zeker", () => {
    expect(["laag", "middel", "hoog", undefined].map(zekerheidUitNiveau)).toEqual(["waarschijnlijk", "onzeker", "weet_niet", "weet_niet"]);
  });
  it("tijd en zoekpad", () => {
    expect(tijd(83_000)).toBe("1:23");
    expect(tijd(3_723_000)).toBe("1:02:03");
    const pad = zoekpad("a b", { ...GEEN_FILTERS, soort: "files", van: "2026-01-01", tot: "2026-01-31" }, "c1");
    const p = new URL(pad, "http://h").searchParams;
    expect(p.get("q")).toBe("a b");
    expect(p.get("soort")).toBe("files");
    expect(new Date(p.get("gewijzigd_voor")!).getTime() - new Date(p.get("gewijzigd_na")!).getTime()).toBe(31 * 86_400_000);
    expect(p.get("cursor")).toBe("c1");
    expect(zoekpad("a", { ...GEEN_FILTERS, van: "onzin" })).toBe("/api/v1/zoeken?q=a");
  });
});
