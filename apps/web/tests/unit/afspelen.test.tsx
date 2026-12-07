/** Kaarten Afspelen en GPU-banen en het scherm Apparaten (S-G4-37): toestanden en de negatieve rijen (a) t/m (e). */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AfspelenBron, GpuBanenBron } from "@/app/media/Afspelen";
import { ApparatenScreen } from "@/app/media/apparaten/ApparatenScreen";
import { afspelenWeergave, apparaatRijen, gpuWeergave } from "@/app/media/afspeelweergave";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import type { JellyItems } from "@/app/media/jellyweergave";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: ((): Partial<ApiState<unknown>> => ({})) as (pad: string) => Partial<ApiState<unknown>>, rol: "admin" as string }));
vi.mock("@/lib/use-api", () => ({ useApi: (pad: string) => ({ reload: vi.fn(), ...proef.staat(pad) }) }));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));

const NU = Date.parse("2026-12-06T12:00:00Z");
const VERS = "2026-12-06T11:59:00Z";
const ID = "o_" + "a".repeat(32);
const JL: Koppeling = { id: "jl-1", app_id: "jelly-leon", catalog_app_id: "c", basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null } };
const lijst = (type: string, items: Record<string, unknown>[], tijd: string | null = VERS): JellyItems => ({
  type, items, next_cursor: null, meting: { status: "healthy", observed_at: tijd, reason_code: null },
});
const STAT = { id: ID, observed_at: VERS, device_class: "tv", role: "stock_native", window: "24h", sessies: 10, actief: 2, direct_play: 6, direct_stream: 1, transcodes: 3, hardware_transcodes: 1 };
const BAAN = { id: "a310_class", observed_at: VERS, topologie: "two_gpu", live: 1, mediaguard: 0, capaciteit: 3, stand: "ok" };
const ONGEMETEN = { id: "cpu", observed_at: VERS, topologie: "two_gpu", live: 2, mediaguard: null, capaciteit: null, stand: "unknown" };
const tekst = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const af = () => renderToStaticMarkup(<AfspelenBron koppeling={JL} oudeLijst={false} nu={NU} />);
const gpu = () => renderToStaticMarkup(<GpuBanenBron koppeling={JL} oudeLijst={false} nu={NU} />);
const scherm = () => renderToStaticMarkup(<ApparatenScreen />);

beforeEach(() => { vi.useFakeTimers({ now: NU, toFake: ["Date"] }); proef.staat = () => ({}); proef.rol = "admin"; });

describe("H1 Jelly Leon · Afspelen", () => {
  it("vers: Direct Play-ratio, transcodes, aandeel hardware en eerlijk 'niet aangeleverd' voor wat de plugin niet levert", () => {
    proef.staat = () => ({ data: lijst("playback_stats", [STAT, { ...STAT, id: "o_" + "b".repeat(32), sessies: 10, actief: 0, direct_play: 4, direct_stream: 0, transcodes: 1, hardware_transcodes: 0 }]) });
    const t = tekst(af());
    expect(t).toContain("50 % Direct Play (24 uur) · gemeten");
    expect(t).toContain("Transcodes (24 uur) 4");
    expect(t).toContain("Aandeel hardware 25 %");
    expect(t).toMatch(/Mislukte starts \(7 dagen\) niet aangeleverd/);
    expect(t).toMatch(/GPU&#x27;s vol&quot; \(7 dagen\) niet aangeleverd/);
    expect(t).not.toMatch(/Mislukte starts \(7 dagen\) 0/);
  });
  it("leeg: 'Nog geen afspeelgegevens' bij lege lijst en bij nul sessies", () => {
    expect(afspelenWeergave(lijst("playback_stats", []), undefined, false, NU, false)).toMatchObject({ staat: "leeg", leegTekst: "Nog geen afspeelgegevens" });
    expect(afspelenWeergave(lijst("playback_stats", [{ ...STAT, sessies: 0, actief: 0, direct_play: 0, direct_stream: 0, transcodes: 0, hardware_transcodes: 0 }]), undefined, false, NU, false)).toMatchObject({ staat: "leeg", waarde: null });
  });
  it("(a) niet gekoppeld / zonder pin: onbekend, nooit groen, nooit 0 %", () => {
    proef.staat = () => ({ error: new HubApiError(409, "not_linked", "x") });
    const h = af();
    expect(h).toContain('data-staat="onbekend"');
    expect(tekst(h)).toContain("Jelly Leon nog niet gekoppeld");
    expect(tekst(h)).not.toMatch(/\d+ % Direct Play|· gemeten/);
  });
  it("tegenstrijdig, onbekende vaste woorden of oude meting: onbekend of verouderd, geen verzonnen getal", () => {
    expect(afspelenWeergave(lijst("playback_stats", [{ ...STAT, direct_play: 99 }]), undefined, false, NU, false)).toMatchObject({ staat: "onbekend", af: null });
    expect(afspelenWeergave(lijst("playback_stats", [{ ...STAT, window: "7d" }]), undefined, false, NU, false)).toMatchObject({ staat: "onbekend" });
    expect(afspelenWeergave(lijst("playback_stats", [STAT], "2026-12-06T11:00:00Z"), undefined, false, NU, false)).toMatchObject({ staat: "verouderd" });
  });
  it("fout toont het trace_id; 403 is fout, niet leeg", () => {
    proef.staat = () => ({ error: new HubApiError(403, "forbidden", "De plugin weigert deze leestoegang.", {}, "tr-123") });
    const h = af();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("trace_id: tr-123");
    expect(h).not.toContain('data-staat="leeg"');
  });
});

describe("H2 GPU-banen (Jelly Leon)", () => {
  it("gemeten baan met bezetting en MediaGuard; ongemeten baan is 'ongemeten' met 'MediaGuard: onbekend'", () => {
    proef.staat = () => ({ data: lijst("gpu_lane", [BAAN, ONGEMETEN]) });
    const h = gpu();
    const t = tekst(h);
    expect(t).toContain("A310-klasse · gemeten");
    expect(t).toContain("Bezet 1 van 3");
    expect(t).toContain("MediaGuard: 0");
    expect(t).toContain("CPU · ongemeten");
    expect(t).toContain("MediaGuard: onbekend");
    expect(t).toContain("NIET GEVALIDEERD (hardware)");
  });
  it("(d) een ongemeten baan wordt nooit als gemeten getoond, ook niet bij tegenstrijdige stand ok/full", () => {
    const w = gpuWeergave(lijst("gpu_lane", [BAAN, { ...ONGEMETEN, stand: "full" }, { ...BAAN, id: "gpu", mediaguard: null }]), undefined, false, NU, false);
    expect(w.gpu?.banen.map((b) => [b.id, b.gemeten])).toEqual([["a310_class", true], ["cpu", false], ["gpu", false]]);
    expect(w.gpu?.banen[1]?.stand).toBe("unknown");
  });
  it("geen enkele gemeten baan: kaart is onbekend; leeg en pin ontbreekt hebben eigen tekst", () => {
    expect(gpuWeergave(lijst("gpu_lane", [ONGEMETEN]), undefined, false, NU, false)).toMatchObject({ staat: "onbekend" });
    expect(gpuWeergave(lijst("gpu_lane", []), undefined, false, NU, false)).toMatchObject({ staat: "leeg" });
    expect(gpuWeergave(null, new HubApiError(409, "not_linked", "x"), false, NU, false)).toMatchObject({ staat: "onbekend", reden: "Jelly Leon nog niet gekoppeld" });
  });
  it("vrije tekst of een onbekende baan maakt het antwoord onbekend", () => {
    expect(gpuWeergave(lijst("gpu_lane", [{ ...BAAN, id: "Woonkamer" }]), undefined, false, NU, false)).toMatchObject({ staat: "onbekend", gpu: null });
    expect(gpuWeergave(lijst("gpu_lane", [{ ...BAAN, topologie: "Leons NAS" }]), undefined, false, NU, false)).toMatchObject({ staat: "onbekend", gpu: null });
  });
  it("403 toont fout met trace_id, niet leeg", () => {
    proef.staat = () => ({ error: new HubApiError(403, "forbidden", "geweigerd", {}, "tr-9") });
    const h = gpu();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("trace_id: tr-9");
  });
});

describe("H3 Apparaten (Jelly Leon)", () => {
  const DEV = { id: ID, observed_at: VERS, device_class: "tv", role: "jelly_leon_app", devices: 3, inactive: 1 };
  const data = (antwoord: JellyItems) => (pad: string) => (pad.includes("type=device") ? { data: antwoord } : { data: { items: [JL], next_cursor: null } });
  it("toont klasse, rol, aantallen en ondoorzichtig id; geen naam en geen gebruiker", () => {
    proef.staat = data(lijst("device", [DEV]));
    const t = tekst(scherm());
    expect(t).toContain("Tv");
    expect(t).toContain("Jelly Leon-app");
    expect(t).toContain(ID);
  });
  it("(e) een beheerder ziet de deeplink, een gewone gebruiker niet", () => {
    proef.staat = data(lijst("device", [DEV]));
    const admin = scherm();
    expect(admin).toContain('data-testid="apparaten-deeplink"');
    expect(admin).toContain('rel="noopener noreferrer"');
    for (const rol of ["viewer", "operator", "kind"]) {
      proef.rol = rol;
      const h = scherm();
      expect(h).not.toContain("apparaten-deeplink");
      expect(h).not.toContain("https://jelly.example");
    }
  });
  it("een http-adres geeft geen deeplink, ook niet voor een beheerder", () => {
    proef.staat = (pad) => (pad.includes("type=device") ? { data: lijst("device", [DEV]) } : { data: { items: [{ ...JL, basis_url: "http://jelly.example" }], next_cursor: null } });
    expect(scherm()).not.toContain("apparaten-deeplink");
  });
  it("(a) zonder pin: onbekend, geen aantallen; 403 is fout met trace_id; leeg is 'Nog geen apparaten gemeld'", () => {
    proef.staat = (pad) => (pad.includes("type=device") ? { error: new HubApiError(409, "not_linked", "x") } : { data: { items: [JL], next_cursor: null } });
    expect(scherm()).toContain("Jelly Leon nog niet gekoppeld");
    proef.staat = (pad) => (pad.includes("type=device") ? { error: new HubApiError(403, "forbidden", "geweigerd", {}, "tr-7") } : { data: { items: [JL], next_cursor: null } });
    const h = scherm();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("trace_id: tr-7");
    proef.staat = data(lijst("device", []));
    expect(tekst(scherm())).toContain("Nog geen apparaten gemeld");
  });
  it("apparaatRijen weigert een naam of onbekend woord in klasse of rol", () => {
    expect(apparaatRijen(lijst("device", [{ ...DEV, device_class: "Woonkamer-TV" }]))).toBeNull();
    expect(apparaatRijen(lijst("device", [{ ...DEV, role: "Leon" }]))).toBeNull();
    expect(apparaatRijen(lijst("device", [{ ...DEV, id: "tv-woonkamer" }]))).toBeNull();
    expect(apparaatRijen(lijst("device", [{ ...DEV, inactive: 9 }]))).toBeNull();
    expect(apparaatRijen(lijst("device", [DEV]))).toHaveLength(1);
  });
});
