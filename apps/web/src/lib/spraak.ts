/**
 * Spraak in de AI-chat (S-P5-59; B15-001, B15-004, EX49). Pure besturing zonder React, zodat alles met een nagebootste
 * microfoon en nagebootste Hub getest kan worden. Regels:
 * - Push-to-talk: de microfoon is alleen open tussen indrukken en loslaten; geen achtergrondluisteren.
 * - Herkende tekst komt altijd eerst in het tekstveld; er wordt nooit stil verzonden (EX49).
 * - Audio blijft in het geheugen van de opname en gaat alleen via de Hub; nooit naar localStorage, sessionStorage of
 *   IndexedDB.
 * - Een geweigerde microfoon, een ontbrekende `mediaDevices` of 501 van de spraakdienst is geen fout: tekst blijft werken.
 * - B15-004: bij gedempt geluid wordt er niets afgespeeld en gaat er geen uitspraakverzoek naar de Hub.
 */
import { apiAudio, apiRequest } from "./api";
import { uuidv4 } from "./uuid";

export const SPRAAK = "/api/v1/spraak";
/** Onder deze zekerheid van de spraakherkenning toont het scherm een waarschuwing (EX49). */
export const ZEKERHEID_DREMPEL = 0.7;

export type Lezing<T> = { status: "ok"; resultaat: T } | { status: "onbekend"; reden: string; detail?: string; melding_nl?: string };
export interface Status { capabilities: Record<string, string>; consent_text_version?: string }
export interface Sessie { id: string }
export interface Transcript { id: string; text?: string; stt_confidence?: number | null; confirmed?: boolean; needs_confirmation?: boolean }
export interface Intentie { decision: string; proposal_ref?: string | null; message_nl?: string | null; answer?: string | null }

export interface Opname { stop: () => Promise<Blob>; annuleer: () => void }
export interface SpraakDeps {
  mediaDevices?: { getUserMedia: (c: { audio: boolean }) => Promise<{ getTracks: () => { stop: () => void }[] }> };
  /** Maakt een opname van de stream (MediaRecorder); standaard in de browser, in tests nagebootst. */
  maakOpname: (stream: { getTracks: () => { stop: () => void }[] }) => Opname;
  api: <T>(pad: string, opts?: { method?: "GET" | "POST" | "DELETE"; body?: unknown; rawBody?: Blob; contentType?: string }) => Promise<T>;
  audio: (pad: string) => Promise<Blob | unknown>;
  speel: (audio: Blob) => Promise<void>;
  gedempt: () => boolean;
}

export const browserDeps = (gedempt: () => boolean): SpraakDeps => ({
  mediaDevices: typeof navigator !== "undefined" ? navigator.mediaDevices : undefined,
  maakOpname: (stream) => {
    const brokken: Blob[] = [];
    const rec = new MediaRecorder(stream as MediaStream);
    rec.ondataavailable = (e) => brokken.push(e.data);
    rec.start();
    const klaar = () => stream.getTracks().forEach((t) => t.stop());
    return {
      stop: () => new Promise<Blob>((ok) => { rec.onstop = () => { klaar(); ok(new Blob(brokken, { type: rec.mimeType || "audio/webm" })); }; rec.stop(); }),
      annuleer: () => { rec.ondataavailable = null; rec.onstop = null; if (rec.state !== "inactive") rec.stop(); klaar(); },
    };
  },
  api: async <T,>(pad: string, opts: { method?: "GET" | "POST" | "DELETE"; body?: unknown; rawBody?: Blob; contentType?: string } = {}) =>
    (await apiRequest<T>(pad, opts)).data,
  audio: (pad) => apiAudio(pad),
  speel: async (blob) => { const url = URL.createObjectURL(blob); try { await new Audio(url).play(); } finally { URL.revokeObjectURL(url); } },
  gedempt,
});

export const MELDING = {
  geweigerd: "Microfoon geweigerd. Spraak staat uit; typen werkt gewoon. Je kunt de microfoon in de browserinstellingen weer toestaan.",
  niet_ondersteund: "Deze browser of verbinding ondersteunt geen microfoon. Typen werkt gewoon.",
  niet_beschikbaar: "Spraak niet beschikbaar. Spraakherkenning is nog niet ingesteld; typ je vraag.",
  uitspraak_niet_beschikbaar: "Uitspraak niet beschikbaar. Het antwoord blijft als tekst staan.",
  fout: "Dat lukte nu niet. Probeer het zo opnieuw; typen werkt gewoon.",
  gedempt: "Geluid is gedempt: er wordt niets uitgesproken. Het antwoord blijft als tekst staan.",
} as const;

export type StartUitkomst = { soort: "opname"; opname: Opname } | { soort: "geweigerd" | "niet_ondersteund" };

/** Indrukken om te praten. Een weigering is een gewone uitkomst, nooit een `console.error`. */
export async function startOpname(d: SpraakDeps): Promise<StartUitkomst> {
  if (!d.mediaDevices?.getUserMedia) return { soort: "niet_ondersteund" };
  try {
    return { soort: "opname", opname: d.maakOpname(await d.mediaDevices.getUserMedia({ audio: true })) };
  } catch {
    return { soort: "geweigerd" };
  }
}

/**
 * Push-to-talk-besturing: de microfoon is alleen open zolang er ingedrukt wordt. Wordt er losgelaten of geannuleerd
 * terwijl `getUserMedia` nog bezig is, dan stopt de opname direct zodra de stream er is (alle tracks dicht).
 */
export function pushToTalk(d: SpraakDeps) {
  let gedrukt = false;
  let opname: Opname | null = null;
  let poging = 0; // generatie: elke los/annuleer maakt een nog lopende start ongeldig
  return {
    async druk(): Promise<StartUitkomst | { soort: "afgebroken" }> {
      if (gedrukt || opname) return { soort: "afgebroken" };
      const mijn = ++poging;
      gedrukt = true;
      const s = await startOpname(d);
      if (mijn !== poging || !gedrukt) { // losgelaten, geannuleerd of opnieuw gedrukt tijdens het starten
        if (s.soort === "opname") s.opname.annuleer();
        return { soort: "afgebroken" };
      }
      if (s.soort === "opname") { (opname as Opname | null)?.annuleer(); opname = s.opname; } else gedrukt = false;
      return s;
    },
    /** Loslaten: geeft de lopende opname terug (of `null`). */
    los(): Opname | null {
      gedrukt = false;
      poging++;
      const o = opname;
      opname = null;
      return o;
    },
    /** Annuleren zonder te verzenden. `true` als er iets actiefs was. */
    annuleer(): boolean {
      const actief = gedrukt || opname !== null;
      gedrukt = false;
      poging++;
      opname?.annuleer();
      opname = null;
      return actief;
    },
  };
}

/** Een mislukte aanroep (404, 409, 500) wordt een Nederlandse melding, nooit een onafgevangen promise. */
export async function probeer(f: () => Promise<void>, melding: (m: string) => void): Promise<void> {
  try { await f(); } catch { melding(MELDING.fout); }
}

export type SpraakUitkomst =
  | { soort: "transcript"; id: string; tekst: string; laag: boolean }
  | { soort: "niet_beschikbaar"; melding: string }
  | { soort: "leeg" };

/** Zekerheid onbekend of onder de drempel, of de dienst vraagt zelf om bevestiging → waarschuwing (EX49). */
export function isLageZekerheid(t: Pick<Transcript, "stt_confidence" | "needs_confirmation">): boolean {
  return t.needs_confirmation === true || typeof t.stt_confidence !== "number" || t.stt_confidence < ZEKERHEID_DREMPEL;
}

/** Loslaten: de audio gaat via de Hub naar de dienst. De herkende tekst wordt teruggegeven, nooit verzonden. */
export async function verwerkSpraak(d: SpraakDeps, sessie: string, opname: Opname): Promise<SpraakUitkomst> {
  const audio = await opname.stop();
  if (audio.size === 0) return { soort: "leeg" };
  const r = await d.api<Lezing<Transcript>>(`${SPRAAK}/sessies/${sessie}/spraakbeurten`, { method: "POST", rawBody: audio, contentType: audio.type || "audio/webm" });
  if (r.status !== "ok") return { soort: "niet_beschikbaar", melding: r.melding_nl || MELDING.niet_beschikbaar };
  const t = r.resultaat;
  if (typeof t.text !== "string" || !t.text.trim()) return { soort: "leeg" };
  return { soort: "transcript", id: t.id, tekst: t.text, laag: isLageZekerheid(t) };
}

export async function maakSessie(d: SpraakDeps, apparaat: string): Promise<string | null> {
  const r = await d.api<Lezing<Sessie>>(`${SPRAAK}/sessies`, { method: "POST", body: { device_id: apparaat, input_mode: "push_to_talk" } });
  return r.status === "ok" ? r.resultaat.id : null;
}

export type IntentieUitkomst =
  | { soort: "voorstel"; verwijzing: string; melding: string }
  | { soort: "antwoord"; tekst: string }
  | { soort: "onbekend"; melding: string };

/** Bevestig de tekst en laat de dienst de bedoeling bepalen. Een actie wordt hoogstens een voorstel (gewone goedkeuring). */
export async function bevestigEnBepaal(d: SpraakDeps, sessie: string, transcript: string): Promise<IntentieUitkomst> {
  await d.api(`${SPRAAK}/sessies/${sessie}/transcripten/${transcript}/bevestigen`, { method: "POST" });
  const r = await d.api<Lezing<Intentie>>(`${SPRAAK}/sessies/${sessie}/transcripten/${transcript}/intentie`, { method: "POST" });
  if (r.status !== "ok") return { soort: "onbekend", melding: r.melding_nl || MELDING.niet_beschikbaar };
  const i = r.resultaat;
  if (i.proposal_ref) return { soort: "voorstel", verwijzing: "/goedkeuringen", melding: i.message_nl || "Er is een voorstel gemaakt. Er is niets uitgevoerd; keur het voorstel eerst goed." };
  return { soort: "antwoord", tekst: i.answer || i.message_nl || "Geen antwoord." };
}

export type UitspraakUitkomst = { soort: "gedempt" | "niet_beschikbaar" | "gespeeld" };

/** B15-004: gedempt → geen verzoek, geen audio. Anders de tekst als beurt en dan de uitspraak ophalen. */
export async function spreekUit(d: SpraakDeps, sessie: string, tekst: string): Promise<UitspraakUitkomst> {
  if (d.gedempt()) return { soort: "gedempt" };
  const beurt = await d.api<Lezing<Transcript>>(`${SPRAAK}/sessies/${sessie}/beurten`, { method: "POST", body: { text: tekst.slice(0, 4000) } });
  if (beurt.status !== "ok") return { soort: "niet_beschikbaar" };
  const wav = await d.audio(`${SPRAAK}/sessies/${sessie}/transcripten/${beurt.resultaat.id}/uitspraak`);
  if (!(wav instanceof Blob)) return { soort: "niet_beschikbaar" };
  if (d.gedempt()) return { soort: "gedempt" }; // tijdens het ophalen gedempt: toch niets afspelen
  await d.speel(wav);
  return { soort: "gespeeld" };
}

/** Eigen spraaksessies wissen: telkens de eerste pagina ophalen en wissen zolang er een `next_cursor` is (een cursor schuift mee bij wissen), max. 20 pagina's. */
export async function wisEigenSessies(d: SpraakDeps): Promise<number> {
  let n = 0;
  for (let pagina = 0; pagina < 20; pagina++) {
    const lijst = await d.api<Lezing<{ items: { id: string }[]; next_cursor?: string | null }>>(`${SPRAAK}/sessies`);
    if (lijst.status !== "ok" || lijst.resultaat.items.length === 0) break;
    for (const s of lijst.resultaat.items) await d.api(`${SPRAAK}/sessies/${s.id}`, { method: "DELETE" });
    n += lijst.resultaat.items.length;
    if (!lijst.resultaat.next_cursor) break; // er is geen volgende pagina
  }
  return n;
}

/** Opt-in voor microfoon en spraakverwerking op dit apparaat (B15-005); pas na een bevestiging van de gebruiker. */
export async function geefToestemming(d: SpraakDeps, apparaat: string, versie: string): Promise<boolean> {
  for (const kind of ["microphone", "stt_processing"] as const) {
    const r = await d.api<Lezing<unknown>>(`${SPRAAK}/toestemmingen`, { method: "POST", body: { device_id: apparaat, kind, consent_text_version: versie, bevestiging: true } });
    if (r.status !== "ok") return false;
  }
  return true;
}

let geheugenId: string | null = null;
const SLEUTEL = "spraak-apparaat-id";
/**
 * Stabiel apparaat-ID zodat toestemming per apparaat een herlaadbeurt overleeft. Het is een willekeurige ID en dus
 * GEEN audio en geen tekst: alleen dit ene ID staat in `localStorage` (valt terug op geheugen als dat niet kan).
 */
export function apparaatId(): string {
  try {
    const bewaard = localStorage.getItem(SLEUTEL);
    if (bewaard && /^browser-[0-9a-f]{8}$/.test(bewaard)) return bewaard;
    const nieuw = `browser-${uuidv4().slice(0, 8)}`;
    localStorage.setItem(SLEUTEL, nieuw);
    return nieuw;
  } catch {
    return (geheugenId ??= `browser-${uuidv4().slice(0, 8)}`);
  }
}
