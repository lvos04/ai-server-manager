import type { HubApiError } from "@/lib/api";
import { JELLY_KAARTEN, jellyWeergave, type JellyItems, type JellyKaartDef, type JellyWeergave } from "./jellyweergave";

/** Vaste woorden van de plugin (B03-069); al het andere wordt "onbekend", nooit ruwe servertekst. */
export const KLASSE_LABEL: Record<string, string> = {
  tv: "Tv", browser: "Browser", mobile: "Mobiel", desktop: "Desktop", other: "Overig", unknown: "Onbekend",
};
export const ROL_LABEL: Record<string, string> = {
  jelly_leon_web: "Jelly Leon web", jelly_leon_app: "Jelly Leon-app", official_app_serverweb: "Officiële app of serverweb",
  stock_native: "Standaard-app van het apparaat", unknown: "Onbekend",
};
export const klasseLabel = (v: unknown) => (typeof v === "string" && Object.hasOwn(KLASSE_LABEL, v) ? KLASSE_LABEL[v]! : "Onbekend");
export const rolLabel = (v: unknown) => (typeof v === "string" && Object.hasOwn(ROL_LABEL, v) ? ROL_LABEL[v]! : "Onbekend");

export const NIET_AANGELEVERD = "niet aangeleverd";
export const AFSPELEN_PIN_TEKST = "Jelly Leon nog niet gekoppeld";
const OPAAK = /^o_[0-9a-f]{32}$/;
const heel = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const naarBoven = (deel: number, totaal: number) => Math.floor((deel * 100) / totaal);

type Meer = { traceId?: string };

/** Basisstaat van een kaart; `leegLijst` en 409 krijgen eigen tekst. De eigen cijfers komen er in `waarden` bij. */
export function basis(kaartIdx: number, antwoord: JellyItems | null, fout: HubApiError | undefined, laden: boolean, nu: number, oud: boolean) {
  const leegLijst = antwoord !== null && antwoord.next_cursor === null && antwoord.items.length === 0;
  // Een synthetisch item laat jellyWeergave de tijd- en statuscontrole doen; de eigen cijfers controleren we hierna.
  const kaart = { ...JELLY_KAARTEN[kaartIdx], veld: "x" } as unknown as JellyKaartDef;
  const w = jellyWeergave(kaart, antwoord ? { ...antwoord, items: [{ x: 0 }], next_cursor: antwoord.next_cursor } : null, fout, laden, nu, oud);
  return { w, leegLijst };
}

/** Waarden van `playback_stats`: afspeelsessies van de laatste 24 uur, samengeteld over apparaatklasse en rol. */
export interface AfspeelWaarden {
  sessies: number;
  actief: number;
  /** Afgeronde procenten naar beneden; `null` zonder sessies (geen deling door nul, geen verzonnen 0 %). */
  directPlayPct: number | null;
  transcodes: number;
  hardwarePct: number | null;
}

function afspeelWaarden(a: JellyItems): AfspeelWaarden | null {
  if (a.next_cursor !== null || a.items.length === 0) return null;
  let sessies = 0, actief = 0, dp = 0, tr = 0, hw = 0;
  for (const r of a.items) {
    if (r === null || typeof r !== "object") return null;
    const ids = typeof r.id === "string" && OPAAK.test(r.id);
    if (!ids || r.window !== "24h" || !heel(r.sessies) || !heel(r.actief) || !heel(r.direct_play) || !heel(r.direct_stream) || !heel(r.transcodes) || !heel(r.hardware_transcodes)) return null;
    if (r.direct_play + r.direct_stream + r.transcodes > r.sessies || r.actief > r.sessies || r.hardware_transcodes > r.transcodes) return null;
    sessies += r.sessies; actief += r.actief; dp += r.direct_play; tr += r.transcodes; hw += r.hardware_transcodes;
  }
  return { sessies, actief, directPlayPct: sessies === 0 ? null : naarBoven(dp, sessies), transcodes: tr, hardwarePct: tr === 0 ? null : naarBoven(hw, tr) };
}

/**
 * Kaart "Jelly Leon · Afspelen" (H1, B03-069): de plugin levert alleen een venster van 24 uur. Mislukte starts en
 * momenten "GPU's vol" over 7 dagen worden niet aangeleverd en blijven daarom "niet aangeleverd", nooit 0.
 * Geen pin (409): "Jelly Leon nog niet gekoppeld". Geen sessies in het venster: "Nog geen afspeelgegevens".
 */
export function afspelenWeergave(antwoord: JellyItems | null, fout: HubApiError | undefined, laden: boolean, nu: number, oud: boolean): JellyWeergave & { af: AfspeelWaarden | null; leegTekst: string } & Meer {
  const { w, leegLijst } = basis(3, antwoord, fout, laden, nu, oud);
  const leegTekst = "Nog geen afspeelgegevens";
  if (!antwoord) {
    if (fout?.status === 409) return { ...w, reden: AFSPELEN_PIN_TEKST, af: null, leegTekst };
    return { ...w, af: null, leegTekst, traceId: fout?.traceId };
  }
  if (w.staat !== "gevuld" && w.staat !== "verouderd") return { ...w, af: null, leegTekst };
  if (leegLijst) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, af: null, leegTekst };
  const af = afspeelWaarden(antwoord);
  if (af === null) return { staat: "onbekend", waarde: null, observedAt: w.observedAt, reden: "Geen volledige telling in het antwoord.", af: null, leegTekst };
  return { ...w, staat: w.staat === "gevuld" && af.sessies === 0 ? "leeg" : w.staat, waarde: af.directPlayPct, af, leegTekst };
}

export const GPU_NAAM: Record<string, string> = { a310_class: "A310-klasse", uhd770_class: "UHD 770-klasse", gpu: "GPU", cpu: "CPU" };
export const TOPOLOGIE_LABEL: Record<string, string> = {
  two_gpu: "twee GPU's", a310_only: "alleen A310-klasse", uhd770_only: "alleen UHD 770-klasse", single_other: "één andere GPU", none: "geen GPU", onbekend: "onbekend",
};

export interface GpuBaan {
  id: string;
  naam: string;
  /** Alleen `true` bij een gemeten capaciteit én een gelezen MediaGuard-waarde; anders ongemeten. */
  gemeten: boolean;
  live: number | null;
  mediaguard: number | null;
  capaciteit: number | null;
  stand: "ok" | "full" | "unknown";
}
export interface GpuWaarden { topologie: string; banen: GpuBaan[] }

const telOfNull = (v: unknown) => (v === null ? null : heel(v) ? v : undefined);

function gpuWaarden(a: JellyItems): GpuWaarden | null {
  if (a.next_cursor !== null || a.items.length === 0) return null;
  const banen: GpuBaan[] = [];
  let topologie = "onbekend";
  for (const r of a.items) {
    if (r === null || typeof r !== "object") return null;
    const live = telOfNull(r.live), mg = telOfNull(r.mediaguard), cap = telOfNull(r.capaciteit);
    if (typeof r.id !== "string" || !Object.hasOwn(GPU_NAAM, r.id) || live === undefined || mg === undefined || cap === undefined) return null;
    if (r.stand !== "ok" && r.stand !== "full" && r.stand !== "unknown") return null;
    if (typeof r.topologie !== "string" || !Object.hasOwn(TOPOLOGIE_LABEL, r.topologie)) return null;
    topologie = r.topologie;
    // Een stand ok/full zonder capaciteit of MediaGuard-waarde is tegenstrijdig: de baan geldt als ongemeten.
    const gemeten = cap !== null && mg !== null && live !== null && r.stand !== "unknown";
    banen.push({ id: r.id, naam: GPU_NAAM[r.id]!, gemeten, live, mediaguard: mg, capaciteit: cap, stand: gemeten ? r.stand : "unknown" });
  }
  return { topologie, banen };
}

/** Kaart "GPU-banen (Jelly Leon)" (H2): per nodeklasse gemeten of ongemeten; geen enkele gemeten baan is onbekend. */
export function gpuWeergave(antwoord: JellyItems | null, fout: HubApiError | undefined, laden: boolean, nu: number, oud: boolean): JellyWeergave & { gpu: GpuWaarden | null; leegTekst: string } & Meer {
  const { w, leegLijst } = basis(5, antwoord, fout, laden, nu, oud);
  const leegTekst = "Geen GPU-banen gemeld";
  if (!antwoord) {
    if (fout?.status === 409) return { ...w, reden: AFSPELEN_PIN_TEKST, gpu: null, leegTekst };
    return { ...w, gpu: null, leegTekst, traceId: fout?.traceId };
  }
  if (w.staat !== "gevuld" && w.staat !== "verouderd") return { ...w, gpu: null, leegTekst };
  if (leegLijst) return { ...w, staat: w.staat === "gevuld" ? "leeg" : w.staat, waarde: null, gpu: null, leegTekst };
  const gpu = gpuWaarden(antwoord);
  if (gpu === null) return { staat: "onbekend", waarde: null, observedAt: w.observedAt, reden: "Geen volledige telling in het antwoord.", gpu: null, leegTekst };
  if (!gpu.banen.some((b) => b.gemeten)) return { ...w, staat: "onbekend", waarde: null, reden: "Geen enkele baan is gemeten.", gpu, leegTekst };
  return { ...w, waarde: null, gpu, leegTekst };
}

export interface ApparaatRij { id: string; klasse: string; rol: string; devices: number; inactive: number }

/** Apparaatklasse × rol uit `device`; alleen aantallen. `null` bij een onvolledig of afwijkend antwoord. */
export function apparaatRijen(a: JellyItems): ApparaatRij[] | null {
  if (a.next_cursor !== null) return null;
  const uit: ApparaatRij[] = [];
  for (const r of a.items) {
    if (r === null || typeof r !== "object") return null;
    if (typeof r.id !== "string" || !OPAAK.test(r.id) || !heel(r.devices) || !heel(r.inactive) || r.inactive > r.devices) return null;
    if (typeof r.device_class !== "string" || !Object.hasOwn(KLASSE_LABEL, r.device_class) || typeof r.role !== "string" || !Object.hasOwn(ROL_LABEL, r.role)) return null;
    uit.push({ id: r.id, klasse: r.device_class, rol: r.role, devices: r.devices, inactive: r.inactive });
  }
  return uit;
}
