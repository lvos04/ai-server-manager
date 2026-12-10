/** Sectie Jelly Leon op het scherm Media (S-G4-32): toestanden van de kaartbasis, met de negatieve rijen (a) en (e). */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { JellyKaartBron, JellySectie } from "@/app/media/MediaScreen";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import { JELLY_KAARTEN, jellyWeergave, type JellyItems } from "@/app/media/jellyweergave";
import { HubApiError } from "@/lib/api";
import { isKindPath } from "@/lib/nav";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>> }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ reload: vi.fn(), ...proef.staat }) }));

const NU = Date.parse("2026-12-04T12:00:00Z");
const VERS = "2026-12-04T11:59:00Z";
const OUD = "2026-12-04T11:30:00Z";
const WT = JELLY_KAARTEN[0];
const JL: Koppeling = {
  id: "jl-1", app_id: "jelly-leon", catalog_app_id: "c-jl", basis_url: "https://jelly.example", laatste4: "",
  ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null },
};
const antwoord = (extra: Partial<JellyItems["meting"]> = {}, items: JellyItems["items"] = [{ active_groups: 2 }], next_cursor: string | null = null): JellyItems => ({
  type: WT.type, items, next_cursor, meting: { status: "healthy", observed_at: VERS, reason_code: null, ...extra },
});
const tekst = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const kaart = (a: JellyItems | null, fout?: HubApiError, laden = false, oud = false) => jellyWeergave(WT, a, fout, laden, NU, oud);
const bron = () => renderToStaticMarkup(<JellyKaartBron koppeling={JL} kaart={WT} oudeLijst={false} nu={NU} />);

describe("Jelly Leon-kaart: toestanden", () => {
  beforeEach(() => { proef.staat = {}; });

  it("(a) niet gekoppeld: zeven grijze kaarten met Onbekend, geen getal en geen groen, met link naar Diensten", () => {
    const html = renderToStaticMarkup(<JellySectie koppelingen={[]} verouderd={false} nu={NU} />);
    expect(html.match(/data-staat="niet_gekoppeld"/g)).toHaveLength(7);
    expect(html).toContain('href="/instellingen/diensten"');
    expect(html).not.toMatch(/Gezond|· gemeten/);
    expect(tekst(html)).toContain("Niet gekoppeld");
  });

  it("(a) onbekend: meting onbekend geeft geen getal en geen groene status", () => {
    const w = kaart(antwoord({ status: "unknown", reason_code: "meettijd_onbekend" }));
    expect(w).toMatchObject({ staat: "onbekend", waarde: null });
    proef.staat = { data: antwoord({ status: "unknown", reason_code: "meettijd_onbekend" }) };
    const html = bron();
    expect(html).toContain('data-staat="onbekend"');
    expect(html).not.toMatch(/Gezond|· gemeten/);
    expect(html).toContain('data-testid="jelly-watch-together-waarde">onbekend');
  });

  it("(a) plugin kent de Hub niet (409) of biedt het type niet aan (501): onbekend, respectievelijk niet beschikbaar", () => {
    expect(kaart(null, new HubApiError(409, "not_linked", "x"))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(kaart(null, new HubApiError(501, "capability_unavailable", "x"))).toMatchObject({ staat: "niet_beschikbaar" });
  });

  it("laden: geen waarde en geen onbekend, een skelet", () => {
    proef.staat = { loading: true };
    const html = bron();
    expect(html).toContain('data-staat="laden"');
    expect(html).not.toContain("Onbekend");
  });

  it("fout: de reden staat er, geen getal", () => {
    proef.staat = { error: new HubApiError(502, "source_unavailable", "De Hub kon de gegevens niet veilig lezen.") };
    const html = bron();
    expect(html).toContain('data-staat="fout"');
    expect(tekst(html)).toContain("De Hub kon de gegevens niet veilig lezen.");
    expect(html).not.toContain("· gemeten");
  });

  it("(e) verouderd: een meting ouder dan de grens is verouderd, ook als de Hub nog 'healthy' zei", () => {
    const w = kaart(antwoord({ observed_at: OUD }));
    expect(w).toMatchObject({ staat: "verouderd", waarde: 2, observedAt: OUD });
    proef.staat = { data: antwoord({ observed_at: OUD }) };
    const t = tekst(bron());
    expect(t).toContain("Laatst bekend");
    expect(t).toContain("Verouderd");
    expect(t).not.toContain("· gemeten");
  });

  it("(e) verouderd van een andere dag: Laatst bekend toont de datum erbij", () => {
    const oud = "2026-11-03T11:30:00Z";
    proef.staat = { data: antwoord({ observed_at: oud }) };
    expect(tekst(bron())).toMatch(/Laatst bekend · \d{1,2} nov\.? 2026/);
  });

  it("(e) verouderd volgens de Hub en een lijst die niet meer ververst blijven verouderd, nooit actueel", () => {
    expect(kaart(antwoord({ status: "unknown", reason_code: "meting_verouderd", observed_at: OUD }))).toMatchObject({ staat: "verouderd" });
    expect(kaart(antwoord(), undefined, false, true)).toMatchObject({ staat: "verouderd" });
  });

  it("gevuld: waarde met eenheid, bron, laatst bijgewerkt en validatielabel; geen badge en geen actieknop", () => {
    proef.staat = { data: antwoord() };
    const html = bron();
    const t = tekst(html);
    expect(html.replace(/<[^>]+>/g, "")).toContain("2 actieve groepen · gemeten"); // ook zonder opmaak leesbaar
    expect(t).toContain("2 actieve groepen · gemeten");
    expect(t).toContain("Jelly Leon-plugin");
    expect(t).toContain("NIET GEVALIDEERD (echte NAS)");
    expect(html).not.toContain("<button");
    expect(html).not.toContain("data-slot=\"badge\"");
  });

  it("een onvolledige lezing, een ontbrekend of negatief veld en een toekomstige meettijd zijn geen getal", () => {
    expect(kaart(antwoord({}, [{ active_groups: 2 }], "5"))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(kaart(antwoord({}, [{ participants: 2 }]))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(kaart(antwoord({}, [{ active_groups: -1 }]))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(kaart(antwoord({ observed_at: "2026-12-04T12:30:00Z" }))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(kaart(antwoord({ observed_at: null }))).toMatchObject({ staat: "onbekend", waarde: null });
  });

  it("meerdere rijen worden opgeteld (per bibliotheek)", () => {
    expect(kaart(antwoord({}, [{ active_groups: 2 }, { active_groups: 3 }]))).toMatchObject({ staat: "gevuld", waarde: 5 });
  });

  it("gekoppeld: de sectie toont per installatie zeven kaarten en geen verwijzing naar niet-gekoppeld", () => {
    proef.staat = { data: antwoord() };
    const html = renderToStaticMarkup(<JellySectie koppelingen={[JL]} verouderd={false} nu={NU} />);
    expect(html.match(/data-testid="jelly-[a-z-]+" data-staat/g)).toHaveLength(7);
    expect(tekst(html)).not.toContain("Jelly Leon is niet gekoppeld");
  });

  it("(b) de kindschil heeft geen pad naar het scherm Media en dus geen sectie Jelly Leon", () => {
    expect(isKindPath("/media")).toBe(false);
  });
});
