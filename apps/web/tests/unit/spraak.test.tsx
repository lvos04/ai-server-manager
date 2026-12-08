/** Spraak in de AI-chat (S-P5-59): B15-001 (geweigerde microfoon), B15-004 (gedempt), EX49 (lage zekerheid), 501 BG-06. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  MELDING, apparaatId, bevestigEnBepaal, isLageZekerheid, maakSessie, probeer, pushToTalk, spreekUit, startOpname, verwerkSpraak, wisEigenSessies,
  type Opname, type SpraakDeps,
} from "@/lib/spraak";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ status: undefined as unknown }));
vi.mock("@/lib/use-api", () => ({ useApi: (): Partial<ApiState<unknown>> => ({ data: proef.status, reload: vi.fn() }) }));

const { SpraakWeergave } = await import("@/app/ai/Spraak");
const { VrijeChat, ChatBericht } = await import("@/app/ai/VrijeChat");

const SES = "11111111-1111-4111-8111-111111111111";
const TR = "22222222-2222-4222-8222-222222222222";
const ok = (resultaat: unknown) => ({ status: "ok", resultaat });
const onbekend = (melding_nl: string) => ({ status: "onbekend", reden: "capability_unavailable", melding_nl });

interface Proef { deps: SpraakDeps; calls: string[]; speel: ReturnType<typeof vi.fn>; getUserMedia: ReturnType<typeof vi.fn>; gedempt: { aan: boolean } }
function maak(antwoorden: Record<string, unknown> = {}, mediaFout?: Error): Proef {
  const calls: string[] = [];
  const gedempt = { aan: false };
  const speel = vi.fn(async () => undefined);
  const getUserMedia = vi.fn(async () => { if (mediaFout) throw mediaFout; return { getTracks: () => [{ stop: vi.fn() }] }; });
  const opname: Opname = { stop: async () => new Blob([new Uint8Array(64)], { type: "audio/webm" }), annuleer: vi.fn() };
  const deps: SpraakDeps = {
    mediaDevices: { getUserMedia },
    maakOpname: () => opname,
    api: async <T,>(pad: string, o?: { method?: string }) => {
      const sleutel = `${o?.method ?? "GET"} ${pad.replace(SES, "S").replace(TR, "T")}`;
      calls.push(sleutel);
      return (antwoorden[sleutel] ?? ok({ id: SES })) as T;
    },
    audio: async (pad) => { calls.push(`AUDIO ${pad.replace(SES, "S").replace(TR, "T")}`); return (antwoorden.audio as Blob | undefined) ?? new Blob([new Uint8Array(8)], { type: "audio/wav" }); },
    speel,
    gedempt: () => gedempt.aan,
  };
  return { deps, calls, speel, getUserMedia, gedempt };
}
const weergave = (extra: object = {}) => ({
  stand: "rust" as const, uitReden: null, tts: true, uitspraakAan: false, gedempt: false, melding: null, waarschuwing: false,
  toestemmingNodig: false, voorstel: null, transcriptKlaar: false, wisBevestiging: false, ...extra,
});
const h = () => ({ druk: vi.fn(), los: vi.fn(), annuleer: vi.fn(), toestemming: vi.fn(), uitspraak: vi.fn(), demp: vi.fn(), bevestig: vi.fn(), wisVraag: vi.fn(), wis: vi.fn(), annuleerWis: vi.fn() });
const toon = (extra: object = {}) => renderToStaticMarkup(<SpraakWeergave w={weergave(extra)} h={h()} />);

let fouten: ReturnType<typeof vi.spyOn>;
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date("2026-12-08T12:00:00Z")); fouten = vi.spyOn(console, "error").mockImplementation(() => undefined); });
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("B15-001: geweigerde microfoon", () => {
  it("weigering is een gewone uitkomst: Nederlandse melding, tekstveld werkt, 0 console.error", async () => {
    const p = maak({}, Object.assign(new Error("Permission denied"), { name: "NotAllowedError" }));
    expect((await startOpname(p.deps)).soort).toBe("geweigerd");
    expect(fouten).not.toHaveBeenCalled();
    const html = toon({ uitReden: MELDING.geweigerd });
    expect(html).toContain("Microfoon geweigerd");
    expect(html).toContain("typen werkt gewoon");
    expect(html).toContain('aria-disabled="true"');
    const chat = renderToStaticMarkup(<VrijeChat />);
    expect(chat).toContain('id="chat-vraag"');
    expect(chat).not.toMatch(/readonly/i);
  });
  it("zonder mediaDevices: niet ondersteund, tekst blijft werken", async () => {
    const p = maak();
    expect((await startOpname({ ...p.deps, mediaDevices: undefined })).soort).toBe("niet_ondersteund");
    expect(MELDING.niet_ondersteund).toContain("Typen werkt gewoon");
    expect(fouten).not.toHaveBeenCalled();
  });
});

describe("BG-06: spraak-app uit (501)", () => {
  it("verwerkSpraak geeft de melding van de dienst; knop uit met reden; tekstveld werkt", async () => {
    const p = maak({ [`POST /api/v1/spraak/sessies/S/spraakbeurten`]: onbekend("Spraakherkenning is niet beschikbaar.") });
    const u = await verwerkSpraak(p.deps, SES, { stop: async () => new Blob([new Uint8Array(8)]), annuleer: vi.fn() });
    expect(u).toEqual({ soort: "niet_beschikbaar", melding: "Spraakherkenning is niet beschikbaar." });
    proef.status = onbekend("x");
    const chat = renderToStaticMarkup(<VrijeChat />);
    expect(chat).toContain("Spraak niet beschikbaar");
    expect(chat).toContain('aria-disabled="true"');
    expect(chat).toContain('id="chat-vraag"');
    expect(chat).not.toContain("microfoon is open");
    proef.status = undefined;
  });
  it("zonder TTS is er geen uitspraakschakelaar maar een reden", () => {
    const html = toon({ tts: false });
    expect(html).not.toContain("Antwoord uitspreken");
    expect(html).toContain("Uitspraak niet beschikbaar");
  });
});

describe("EX49: lage zekerheid en bevestiging", () => {
  it.each([[0.4, true], [0.69, true], [0.7, false], [0.95, false]])("zekerheid %s → waarschuwing %s", (c, laag) => {
    expect(isLageZekerheid({ stt_confidence: c })).toBe(laag);
  });
  it("onbekende zekerheid of needs_confirmation telt als laag", () => {
    expect(isLageZekerheid({ stt_confidence: null })).toBe(true);
    expect(isLageZekerheid({ stt_confidence: 0.99, needs_confirmation: true })).toBe(true);
  });
  it("lage zekerheid: zichtbare waarschuwing en niets verzonden of bevestigd zonder klik", async () => {
    const p = maak({ "POST /api/v1/spraak/sessies/S/spraakbeurten": ok({ id: TR, text: "start de back-up", stt_confidence: 0.4 }) });
    const u = await verwerkSpraak(p.deps, SES, { stop: async () => new Blob([new Uint8Array(8)]), annuleer: vi.fn() });
    expect(u).toMatchObject({ soort: "transcript", tekst: "start de back-up", laag: true });
    expect(p.calls).toEqual(["POST /api/v1/spraak/sessies/S/spraakbeurten"]);
    expect(p.calls.some(c => c.includes("/ai/chat") || c.includes("bevestigen") || c.includes("intentie"))).toBe(false);
    expect(toon({ waarschuwing: true })).toContain("niet zeker");
    expect(toon()).not.toContain("niet zeker");
  });
});

describe("geen audio in browseropslag", () => {
  it("een volledige spraakronde raakt localStorage, sessionStorage en IndexedDB niet", async () => {
    const opslag = () => ({ setItem: vi.fn(), getItem: vi.fn(), removeItem: vi.fn() });
    const local = opslag(), sessie = opslag(), idb = { open: vi.fn() };
    vi.stubGlobal("localStorage", local); vi.stubGlobal("sessionStorage", sessie); vi.stubGlobal("indexedDB", idb);
    const p = maak({ "POST /api/v1/spraak/sessies/S/spraakbeurten": ok({ id: TR, text: "hallo", stt_confidence: 0.9 }) });
    const o = await startOpname(p.deps);
    if (o.soort !== "opname") throw new Error("opname verwacht");
    await verwerkSpraak(p.deps, SES, o.opname);
    expect(local.setItem).not.toHaveBeenCalled();
    expect(sessie.setItem).not.toHaveBeenCalled();
    expect(idb.open).not.toHaveBeenCalled();
  });
});

describe("gevaarlijke spraakopdracht", () => {
  it("wordt een voorstel met de gewone goedkeuring en nooit direct uitgevoerd", async () => {
    const p = maak({ "POST /api/v1/spraak/sessies/S/transcripten/T/intentie": ok({ decision: "proposal", proposal_ref: "/api/v1/actions/abc", message_nl: "Voorstel gemaakt." }) });
    const u = await bevestigEnBepaal(p.deps, SES, TR);
    expect(u).toMatchObject({ soort: "voorstel", verwijzing: "/goedkeuringen" });
    expect(p.calls.some(c => /\/actions|uitvoeren|apply/.test(c))).toBe(false);
    const html = toon({ voorstel: u });
    expect(html).toContain("Goedkeuringen");
    expect(html).toContain("Voorstel gemaakt.");
  });
});

describe("B15-004: gedempt apparaat speelt niets", () => {
  it("uitspraak aan + gedempt → 0 verzoeken, 0 afspelen, tekstantwoord blijft zichtbaar", async () => {
    const p = maak();
    p.gedempt.aan = true;
    expect(await spreekUit(p.deps, SES, "Er zijn 3 apps.")).toEqual({ soort: "gedempt" });
    expect(p.calls).toEqual([]);
    expect(p.speel).not.toHaveBeenCalled();
    const antwoord = renderToStaticMarkup(<ChatBericht antwoord={{ onderwerp: null, uitkomst: "onbekend", bron: null, observed_at: null }} offline={false} />);
    expect(antwoord).toContain("Ik weet het niet");
    expect(toon({ uitspraakAan: true, gedempt: true })).toContain("Geluid is gedempt");
  });
  it("gedempt tijdens het ophalen: toch niets afspelen", async () => {
    const p = maak();
    const api = p.deps.api;
    p.deps.api = (async (pad: string, o?: object) => { const r = await api(pad, o as never); p.gedempt.aan = true; return r; }) as SpraakDeps["api"];
    expect((await spreekUit(p.deps, SES, "tekst")).soort).toBe("gedempt");
    expect(p.speel).not.toHaveBeenCalled();
  });
  it("uitspraak niet beschikbaar (501) → melding, tekst blijft", async () => {
    const p = maak({ audio: undefined });
    p.deps.audio = async () => ({ status: "onbekend", reden: "capability_unavailable" });
    expect(await spreekUit(p.deps, SES, "tekst")).toEqual({ soort: "niet_beschikbaar" });
    expect(p.speel).not.toHaveBeenCalled();
  });
});

describe("positief: push-to-talk, bevestigen, wissen, uitspraak", () => {
  it("privacy-indicator is alleen open tijdens opnemen en meldt zich beleefd (aria-live)", () => {
    expect(toon({ stand: "opnemen" })).toContain("De microfoon is open");
    expect(toon({ stand: "opnemen" })).toContain('aria-live="polite"');
    expect(toon()).toContain("De microfoon is dicht");
    expect(toon()).toContain("Houd ingedrukt om te praten");
  });
  it("transcript komt ter bevestiging terug en wordt pas na een klik bevestigd", async () => {
    const p = maak({ "POST /api/v1/spraak/sessies/S/spraakbeurten": ok({ id: TR, text: "hoeveel apps", stt_confidence: 0.95 }),
      "POST /api/v1/spraak/sessies/S/transcripten/T/intentie": ok({ decision: "answer", answer: "Er zijn 3 apps." }) });
    expect(await maakSessie(p.deps, "browser-1")).toBe(SES);
    const o = await startOpname(p.deps);
    if (o.soort !== "opname") throw new Error("opname verwacht");
    const u = await verwerkSpraak(p.deps, SES, o.opname);
    expect(u).toMatchObject({ soort: "transcript", tekst: "hoeveel apps", laag: false });
    expect(p.calls.filter(c => c.includes("bevestigen"))).toHaveLength(0);
    expect(await bevestigEnBepaal(p.deps, SES, TR)).toEqual({ soort: "antwoord", tekst: "Er zijn 3 apps." });
    expect(p.calls.filter(c => c.includes("bevestigen"))).toHaveLength(1);
    expect(toon({ transcriptKlaar: true })).toContain("Bevestig tekst");
  });
  it("eigen sessies wissen: DELETE per sessie, met bevestiging in het scherm", async () => {
    const p = maak({ "GET /api/v1/spraak/sessies": ok({ items: [{ id: SES }, { id: TR }] }) });
    expect(await wisEigenSessies(p.deps)).toBe(2);
    expect(p.calls.filter(c => c.startsWith("DELETE"))).toHaveLength(2);
    expect(toon({ wisBevestiging: true })).toContain("Ja, wis mijn sessies");
    expect(toon()).toContain("Eigen spraaksessies wissen");
    expect(toon()).toContain("Audio wordt niet opgeslagen");
  });
  it("uitspraak aan en niet gedempt → één beurt, één uitspraakverzoek, één keer afspelen", async () => {
    const p = maak({ "POST /api/v1/spraak/sessies/S/beurten": ok({ id: TR }) });
    expect(await spreekUit(p.deps, SES, "Er zijn 3 apps.")).toEqual({ soort: "gespeeld" });
    expect(p.calls).toEqual(["POST /api/v1/spraak/sessies/S/beurten", "AUDIO /api/v1/spraak/sessies/S/transcripten/T/uitspraak"]);
    expect(p.speel).toHaveBeenCalledTimes(1);
  });
  it("uitspraak staat standaard uit", () => {
    expect(toon()).not.toContain("checked");
  });
});


describe("B-2: push-to-talk sluit de microfoon altijd (geen achtergrondluisteren)", () => {
  /** getUserMedia lost pas op als de test dat wil; annuleer stopt de tracks zoals de echte opname. */
  function traag() {
    let los!: () => void;
    const stop = vi.fn();
    const upload = vi.fn();
    const stream = { getTracks: () => [{ stop }, { stop }] };
    const p = maak();
    p.deps.mediaDevices = { getUserMedia: () => new Promise((ok) => { los = () => ok(stream); }) };
    p.deps.maakOpname = (s) => ({ stop: async () => { upload(); return new Blob(); }, annuleer: () => s.getTracks().forEach(t => t.stop()) });
    return { p, stop, upload, oplossen: () => los() };
  }
  for (const gebaar of ["los", "annuleer"] as const) {
    it(`${gebaar} vóór getUserMedia terugkomt: alle tracks direct dicht, 0 upload, geen opname`, async () => {
      const t = traag();
      const pt = pushToTalk(t.p.deps);
      const start = pt.druk();
      if (gebaar === "los") expect(pt.los()).toBeNull(); else expect(pt.annuleer()).toBe(true);
      t.oplossen();
      expect(await start).toEqual({ soort: "afgebroken" });
      expect(t.stop).toHaveBeenCalledTimes(2);
      expect(t.upload).not.toHaveBeenCalled();
      expect(pt.los()).toBeNull();
      expect(t.p.calls).toEqual([]);
    });
  }
  it("druk, los, druk tijdens getUserMedia: beide streams krijgen een stop, alleen de tweede uploadt", async () => {
    const oplos: ((s: { getTracks: () => { stop: () => void }[] }) => void)[] = [];
    const stops = [vi.fn(), vi.fn()];
    const upload = vi.fn();
    const p = maak();
    p.deps.mediaDevices = { getUserMedia: () => new Promise((ok) => { oplos.push(ok); }) };
    p.deps.maakOpname = (s) => ({ stop: async () => { upload(); s.getTracks().forEach((t) => t.stop()); return new Blob(); }, annuleer: () => s.getTracks().forEach((t) => t.stop()) });
    const pt = pushToTalk(p.deps);
    const d1 = pt.druk();
    expect(pt.los()).toBeNull();
    const d2 = pt.druk();
    oplos[0]!({ getTracks: () => [{ stop: stops[0]! }] });
    oplos[1]!({ getTracks: () => [{ stop: stops[1]! }] });
    expect(await d1).toEqual({ soort: "afgebroken" });
    expect((await d2).soort).toBe("opname");
    const o = pt.los();
    await o?.stop();
    expect(pt.annuleer()).toBe(false);
    expect(stops[0]!.mock.calls.length).toBeGreaterThanOrEqual(1);
    expect(stops[1]!.mock.calls.length).toBeGreaterThanOrEqual(1);
    expect(upload).toHaveBeenCalledTimes(1);
  });
  it("blur tijdens opnemen annuleert zonder iets te verzenden", async () => {
    const t = traag();
    const pt = pushToTalk(t.p.deps);
    const start = pt.druk();
    t.oplossen();
    expect((await start).soort).toBe("opname");
    expect(pt.annuleer()).toBe(true);
    expect(t.stop).toHaveBeenCalledTimes(2);
    expect(pt.los()).toBeNull();
    expect(pt.annuleer()).toBe(false);
  });
  it("de knop heeft pointercancel, pointerleave en blur als annuleer", () => {
    const f = h();
    const el = SpraakWeergave({ w: weergave(), h: f }) as { props: { children: { props: { children: unknown }[] }[] } };
    expect(JSON.stringify(el, (_k, v) => typeof v === "function" ? (v === f.annuleer ? "ANNULEER" : "fn") : v).match(/ANNULEER/g)).toHaveLength(3);
  });
});

describe("A-2/A-3/K-2: foutpaden, apparaat-ID en wissen over meer pagina's", () => {
  it("409 bij bevestigen wordt een Nederlandse melding, geen onafgevangen fout of console.error", async () => {
    const p = maak();
    p.deps.api = async () => { throw Object.assign(new Error("conflict"), { status: 409, code: "session_inactive" }); };
    const meldingen: string[] = [];
    await probeer(async () => { await bevestigEnBepaal(p.deps, SES, TR); }, m => meldingen.push(m));
    await probeer(async () => { await wisEigenSessies(p.deps); }, m => meldingen.push(m));
    expect(meldingen).toEqual([MELDING.fout, MELDING.fout]);
    expect(fouten).not.toHaveBeenCalled();
  });
  it("apparaat-ID blijft stabiel in localStorage (alleen het ID) en valt terug op geheugen", () => {
    const opslag = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => opslag.get(k) ?? null, setItem: (k: string, v: string) => opslag.set(k, v) });
    const a = apparaatId();
    expect(apparaatId()).toBe(a);
    expect([...opslag.values()]).toEqual([a]);
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("uit"); }, setItem: () => { throw new Error("uit"); } });
    expect(apparaatId()).toBe(apparaatId());
  });
  it("wisEigenSessies wist meer dan één pagina (telkens de eerste pagina opnieuw)", async () => {
    const p = maak();
    let rest = 120;
    p.deps.api = async <T,>(pad: string, o?: { method?: string }) => {
      if (o?.method === "DELETE") { rest--; return ok({}) as T; }
      return ok({ items: Array.from({ length: Math.min(50, rest) }, (_, i) => ({ id: `s${i}` })), next_cursor: rest > 50 ? "50" : null }) as T;
    };
    expect(await wisEigenSessies(p.deps)).toBe(120);
    expect(rest).toBe(0);
  });
});
