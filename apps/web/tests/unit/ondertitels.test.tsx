/** Kaart Nederlandse ondertitels op het scherm Media (S-P5-62): toestanden, aantallen, motorstand en de negatieve rijen. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OndertitelsBron } from "@/app/media/Ondertitels";
import { JellySectie } from "@/app/media/MediaScreen";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import { BEHEERPAGINA, ondertitelWeergave, type OndertitelAntwoord } from "@/app/media/ondertitelweergave";
import { HubApiError } from "@/lib/api";
import { isKindPath } from "@/lib/nav";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>> }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ reload: vi.fn(), ...proef.staat }) }));

const NU = Date.parse("2026-12-10T12:00:00Z");
const VERS = "2026-12-10T11:59:00Z";
const OUD = "2026-12-10T11:30:00Z";
const JL: Koppeling = {
  id: "jl-1", app_id: "jelly-leon", catalog_app_id: "c-jl", basis_url: "https://jelly.example", laatste4: "",
  ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null },
};
const antwoord = (extra: Partial<OndertitelAntwoord> = {}, tijd: string | null = VERS): OndertitelAntwoord => ({
  dekking: { total: 150, with_nl: 80, without_nl: 55, unknown: 15, measured_at: "2026-12-10T03:00:00Z", bibliotheken: 2 },
  beoordeling: { wacht: 3, vertalingen: 250 },
  motor: { stand: "uit", motor: "none", gemeld_op: "2026-12-10T10:00:00Z", reden: null },
  meting: { status: "healthy", observed_at: tijd, reason_code: null },
  ...extra,
});
const w = (a: OndertitelAntwoord | null, fout?: HubApiError, laden = false, oud = false) => ondertitelWeergave(a, fout, laden, NU, oud);
const html = (k: Koppeling = JL) => renderToStaticMarkup(<OndertitelsBron koppeling={k} oudeLijst={false} nu={NU} />);
const tekst = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("Kaart Nederlandse ondertitels", () => {
  beforeEach(() => { proef.staat = {}; vi.useFakeTimers(); vi.setSystemTime(NU); });
  afterEach(() => { vi.useRealTimers(); });

  it("vers: percentage naar beneden, aantallen, wachtende beoordelingen, motor, bron en de beheerknop", () => {
    proef.staat = { data: antwoord() };
    const h = html();
    const t = tekst(h);
    expect(h).toContain('data-staat="gevuld"');
    expect(t).toContain("53 % met Nederlandse ondertitels"); // 80/150 = 53,3 → 53
    expect(t).toContain("80 van 150 items");
    expect(t).toContain("Wacht op beoordeling 3 vertalingen");
    expect(t).toContain("Vertaalmotor Uit");
    expect(t).toContain("Jelly Leon · ondertitels");
    expect(h).toContain(`href="https://jelly.example${BEHEERPAGINA.replace("&", "&amp;")}"`);
    expect(h).toContain('target="_blank"');
    expect(h).not.toMatch(/data-status="healthy"|Storing/);
  });

  it("vertaalmotor uit is 'Uit' zonder badge, nooit storing; onbereikbaar en geweigerd zijn Beperkt; aan is nooit groen", () => {
    expect(w(antwoord()).ot?.motor).toMatchObject({ stand: "uit", tekst: "Uit", badge: null });
    for (const stand of ["onbereikbaar", "geweigerd"]) {
      expect(w(antwoord({ motor: { stand, motor: "mt_app", gemeld_op: VERS, reden: null } })).ot?.motor.badge).toEqual({ tone: "degraded", label: "Beperkt" });
    }
    proef.staat = { data: antwoord({ motor: { stand: "beschikbaar", motor: "mt_app", gemeld_op: VERS, reden: null } }) };
    const h = html();
    expect(tekst(h)).toContain("Aan (beschikbaar)");
    expect(h).not.toContain('data-status="healthy"');
  });

  it("motor zonder melding of met een onbekende stand: Onbekend met reden, grijs", () => {
    const geen = w(antwoord({ motor: { stand: "onbekend", motor: null, gemeld_op: null, reden: "geen_melding" } })).ot?.motor;
    expect(geen).toMatchObject({ stand: "onbekend", badge: { tone: "unknown" }, reden: "Jelly Leon heeft nog geen stand van de vertaalmotor gemeld." });
    expect(w(antwoord({ motor: { stand: "kapot", motor: null, gemeld_op: null, reden: null } })).ot?.motor.stand).toBe("onbekend");
  });

  it("(negatief) Jelly Leon niet gekoppeld: grijze kaart Niet gekoppeld met reden, geen getal en geen verzoek", () => {
    const h = renderToStaticMarkup(<JellySectie koppelingen={[]} verouderd={false} nu={NU} />);
    const kaart = h.slice(h.indexOf('data-testid="jelly-ondertitels"'));
    expect(kaart).toContain('data-staat="niet_gekoppeld"');
    expect(tekst(kaart)).toContain("Jelly Leon nog niet gekoppeld");
    expect(kaart).not.toMatch(/data-status="healthy"|· gemeten/);
  });

  it("(negatief) niet gepind (409): onbekend met reden, nooit groen of een getal; module uit (501): niet beschikbaar", () => {
    expect(w(null, new HubApiError(409, "not_linked", "x"))).toMatchObject({ staat: "onbekend", waarde: null, reden: expect.stringContaining("niet gepind") });
    expect(w(null, new HubApiError(501, "capability_unavailable", "x"))).toMatchObject({ staat: "niet_beschikbaar", reden: expect.stringContaining("module uit") });
    proef.staat = { error: new HubApiError(409, "not_linked", "x") };
    const h = html();
    expect(h).toContain('data-staat="onbekend"');
    expect(h).not.toMatch(/data-status="healthy"|· gemeten|%/);
  });

  it("tegenstrijdige aantallen of meer wachtend dan er zijn: onbekend, geen getal", () => {
    expect(w(antwoord({ dekking: { total: 10, with_nl: 8, without_nl: 8, unknown: 0, measured_at: null, bibliotheken: 1 } }))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(w(antwoord({ beoordeling: { wacht: 5, vertalingen: 2 } }))).toMatchObject({ staat: "onbekend", waarde: null });
    expect(w(antwoord({ meting: { status: "unknown", observed_at: VERS, reason_code: "meting_verouderd" } }))).toMatchObject({ staat: "verouderd" });
    expect(w(antwoord({ meting: { status: "unknown", observed_at: null, reason_code: "meettijd_onbekend" } }))).toMatchObject({ staat: "onbekend", waarde: null });
  });

  it("geen inventaris of nul items: leeg, nooit 0 %; motor en wachtrij blijven zichtbaar", () => {
    proef.staat = { data: antwoord({ dekking: null }) };
    const t = tekst(html());
    expect(t).toContain("Nog geen ondertitelinventaris");
    expect(t).not.toContain("0 %");
    expect(t).toContain("Vertaalmotor Uit");
    expect(w(antwoord({ dekking: { total: 0, with_nl: 0, without_nl: 0, unknown: 0, measured_at: null, bibliotheken: 1 } })).staat).toBe("leeg");
  });

  it("verouderd: laatst bekende waarde gearceerd, nooit als actueel", () => {
    expect(w(antwoord({}, OUD))).toMatchObject({ staat: "verouderd", waarde: 53 });
    expect(w(antwoord(), undefined, false, true).staat).toBe("verouderd");
  });

  it("geen veilig adres: geen link maar een uitleg (geen dode of onveilige link)", () => {
    proef.staat = { data: antwoord() };
    const h = html({ ...JL, basis_url: "http://jelly.example" });
    expect(h).not.toContain("configurationpage");
    expect(tekst(h)).toContain("Geen veilig adres bekend");
  });

  it("(kind) de kindschil heeft geen pad naar Media en ziet de kaart dus nooit", () => {
    expect(isKindPath("/media")).toBe(false);
  });
});
