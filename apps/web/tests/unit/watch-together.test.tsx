/** Kaart Watch Together op het scherm Media (S-G4-33): toestanden, aantallen met eenheid en de negatieve rijen (a), (c), (d). */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WatchTogetherBron } from "@/app/media/MediaScreen";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import { jellyLink, watchTogetherWeergave, type JellyItems } from "@/app/media/jellyweergave";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: {} as Partial<ApiState<unknown>> }));
vi.mock("@/lib/use-api", () => ({ useApi: () => ({ reload: vi.fn(), ...proef.staat }) }));

const NU = Date.parse("2026-12-04T12:00:00Z");
const VERS = "2026-12-04T11:59:00Z";
const OUD = "2026-12-04T11:30:00Z";
const RIJ = {
  active_groups: 2, participants: 5, followers: 1, vpn_participants: 2, external_participants: 1,
  transcoding_participants: 1, p95_drift_ms_24h: 120, laggard_events_24h: 3, decorator_active: true, decorator_status: "healthy",
};
const JL: Koppeling = {
  id: "jl-1", app_id: "jelly-leon", catalog_app_id: "c-jl", basis_url: "https://jelly.example", laatste4: "",
  ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null },
};
const antwoord = (rij: Record<string, unknown> = RIJ, tijd: string | null = VERS, status: "healthy" | "unknown" = "healthy"): JellyItems => ({
  type: "watch_together_stats", items: [rij], next_cursor: null, meting: { status, observed_at: tijd, reason_code: null },
});
const w = (a: JellyItems | null, fout?: HubApiError, laden = false, oud = false) => watchTogetherWeergave(a, fout, laden, NU, oud);
const html = (k: Koppeling = JL) => renderToStaticMarkup(<WatchTogetherBron koppeling={k} oudeLijst={false} nu={NU} />);
const tekst = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("Watch Together-kaart", () => {
  beforeEach(() => { proef.staat = {}; });

  it("vers: groepen en alle aantallen met eenheid, bron, laatst bijgewerkt en de link naar Jelly Leon", () => {
    proef.staat = { data: antwoord() };
    const h = html();
    const t = tekst(h);
    expect(h).toContain('data-staat="gevuld"');
    expect(t).toContain("2 actieve groepen · gemeten");
    expect(t).toContain("5 deelnemers, waarvan 1 volger");
    expect(t).toContain("Via VPN 2 deelnemers");
    expect(t).toContain("Van buiten 1 deelnemers");
    expect(t).toContain("Transcoderend 1 deelnemers");
    expect(t).toContain("Synchronisatie p95 (24 uur) 120 ms");
    expect(t).toContain("Jelly Leon-plugin");
    expect(t).toContain("Bijgewerkt");
    expect(h).toContain('href="https://jelly.example"');
    expect(t).toContain("Openen in Jelly Leon");
    expect(h).toContain('href="/problemen"');
    expect(h).not.toContain("<button");
  });

  it("leeg: nul groepen in een verse meting staat als 'Nu geen Watch Together-groepen', zonder getal en zonder aantallen", () => {
    proef.staat = { data: antwoord({ ...RIJ, active_groups: 0, participants: 0, followers: 0, vpn_participants: 0, external_participants: 0, transcoding_participants: 0, p95_drift_ms_24h: null }) };
    const h = html();
    expect(h).toContain('data-staat="leeg"');
    expect(tekst(h)).toContain("Nu geen Watch Together-groepen");
    expect(h).not.toContain("jelly-watch-together-aantallen");
    expect(h).not.toContain("Gezond");
  });

  it("(a) onbekend en niet gekoppeld zijn grijs en tonen geen getal en geen groen", () => {
    expect(w(antwoord(RIJ, null, "unknown"))).toMatchObject({ staat: "onbekend", waarde: null, wt: null });
    expect(w(null, new HubApiError(409, "not_linked", "x"))).toMatchObject({ staat: "onbekend", wt: null });
    expect(w(null, new HubApiError(501, "capability_unavailable", "x"))).toMatchObject({ staat: "niet_beschikbaar" });
    proef.staat = { data: antwoord(RIJ, null, "unknown") };
    const h = html();
    expect(h).toContain('data-staat="onbekend"');
    expect(h).not.toMatch(/Gezond|· gemeten|aantallen/);
    expect(tekst(h)).not.toMatch(/\b120 ms\b/);
  });

  it("(a) een plugin zonder actieve decorator meldt nul: dat is onbekend, nooit 'geen groepen'", () => {
    const rij = { ...RIJ, active_groups: 0, participants: 0, followers: 0, vpn_participants: 0, external_participants: 0, transcoding_participants: 0, decorator_active: false, decorator_status: "unknown" };
    expect(w(antwoord(rij))).toMatchObject({ staat: "onbekend", waarde: null, wt: null });
    expect(w(antwoord({ ...RIJ, decorator_status: "degraded" }))).toMatchObject({ staat: "onbekend" });
  });

  it("een ontbrekend, negatief, fractioneel of tegenstrijdig getal is onbekend; ontbrekende p95 is onbekend, geen nul", () => {
    for (const slecht of [{ participants: undefined }, { vpn_participants: -1 }, { followers: 1.5 }, { external_participants: "3" }, { p95_drift_ms_24h: "x" }, { active_groups: 0 }]) {
      expect(w(antwoord({ ...RIJ, ...slecht }))).toMatchObject({ staat: "onbekend", waarde: null, wt: null });
    }
    expect(w({ ...antwoord(), items: [RIJ, RIJ] })).toMatchObject({ staat: "onbekend" });
    proef.staat = { data: antwoord({ ...RIJ, p95_drift_ms_24h: null }) };
    expect(tekst(html())).toContain("Synchronisatie p95 (24 uur) onbekend");
  });

  it("(c) een antwoord dat de Hub weigert (naam, titel of adres in een veld) toont fout en geen getal", () => {
    proef.staat = { error: new HubApiError(502, "source_unavailable", "De Hub kon de gegevens niet veilig lezen.") };
    const h = html();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("De Hub kon de gegevens niet veilig lezen.");
    expect(h).not.toMatch(/aantallen|· gemeten/);
  });

  it("(d) een verouderde meting toont 'Verouderd' met het tijdstip en de laatst bekende aantallen, nooit actueel", () => {
    expect(w(antwoord(RIJ, OUD))).toMatchObject({ staat: "verouderd", waarde: 2 });
    proef.staat = { data: antwoord(RIJ, OUD) };
    const t = tekst(html());
    expect(t).toContain("Verouderd");
    expect(t).toMatch(/Laatst bekend · (\d{1,2}:\d{2}|\d{1,2} \p{L}+\.? 2026)/u);
    expect(t).toContain("5 deelnemers");
    expect(t).not.toContain("· gemeten");
  });

  it("laden: een skelet zonder waarde; niets is Onbekend", () => {
    proef.staat = { loading: true };
    const h = html();
    expect(h).toContain('data-staat="laden"');
    expect(h).not.toContain("Onbekend");
  });

  it("v1-overgang: meldt Jelly Leon Beperkt, dan staat de verwachte oorzaak op de kaart; anders niet", () => {
    proef.staat = { data: antwoord() };
    const beperkt = html({ ...JL, gezondheid: { status: "degraded", observed_at: VERS, reason_code: null } });
    expect(tekst(beperkt)).toContain("Jelly Leon meldt Beperkt");
    expect(tekst(beperkt)).toContain("v1-overgang");
    expect(tekst(beperkt)).toContain("watch_together_mediaguard");
    expect(tekst(html({ ...JL, gezondheid: { status: "healthy", observed_at: VERS, reason_code: null } }))).not.toContain("v1-overgang");
    expect(tekst(html())).not.toContain("v1-overgang");
  });

  it("de link naar Jelly Leon bestaat alleen bij een veilig https-adres, anders staat er een reden", () => {
    expect(jellyLink({ ...JL, basis_url: "https://jelly.example/" })).toBe("https://jelly.example");
    for (const url of ["http://jelly.example", "https://gebruiker:x@jelly.example", "https://jelly.example/?a=1", "javascript:alert(1)"]) {
      expect(jellyLink({ ...JL, basis_url: url })).toBeNull();
    }
    proef.staat = { data: antwoord() };
    const h = html({ ...JL, basis_url: "http://jelly.example" });
    expect(h).not.toContain('data-testid="wt-openen"');
    expect(tekst(h)).toContain("Geen veilig adres bekend");
  });
});
