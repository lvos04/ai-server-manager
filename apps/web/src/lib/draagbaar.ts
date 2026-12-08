/** Draagbare export en herstel (B01-012, S-P5-54): alleen de echte routes onder /api/v1/backups/draagbaar. */
import { apiRequest, HubApiError } from "./api";
import { uuidv4 } from "./uuid";

const BASIS = "/api/v1/backups/draagbaar";
export const MIN_WACHTZIN = 12;

export interface Onderdeel { aanwezig: boolean; leesbaar: boolean; schema_version: number | null; aantal: number; wijziging: string }
export interface Proefplan {
  schema_version: number; herstelbaar: boolean; onderdelen: Record<string, Onderdeel>; keyset_fingerprint: string | null;
  uitkomst: "toepasbaar" | "ongeldig" | "doel_niet_leeg" | "al_hersteld"; doel_leeg: boolean; doeladres_nodig: boolean;
}
export interface Herstelresultaat { status: "hersteld" | "al_hersteld"; keyset_fingerprint: string }

export const ONDERDEELNAAM: Record<string, string> = {
  configuratie: "Instellingen", gebruikers_en_rollen: "Gebruikers en rollen", besluiten: "Besluiten", diensten: "Diensten",
  appcatalogus: "Appcatalogus", koppelingen: "Koppelingen met bestaande apps", auditspoor: "Auditspoor", hub_sleutels: "Hub-sleutels",
};
/** Onderdelen die na herstel opnieuw gekoppeld moeten worden (zie `WIJZIGING` in de API). */
export const OPNIEUW_KOPPELEN = ["configuratie", "diensten", "koppelingen"] as const;

export type Stand = "aanwezig" | "ontbreekt" | "nieuwere versie";

export function onderdeelStand(o: Onderdeel, planVersie: number): Stand {
  if (!o.aanwezig) return "ontbreekt";
  if (o.schema_version !== null && o.schema_version > planVersie) return "nieuwere versie";
  return o.leesbaar ? "aanwezig" : "ontbreekt";
}

/** Reden waarom "Herstellen" uit staat, of null. Klik doet dan niets (V-065). */
export function herstelReden(plan: Proefplan | null, adres: string, klaar: boolean): string | null {
  if (!klaar) return "De sessie wordt nog gecontroleerd.";
  if (!plan) return "Doe eerst het proefherstel.";
  if (plan.uitkomst === "doel_niet_leeg") return "Deze Hub is niet leeg. Herstellen kan alleen op een lege Hub.";
  if (plan.uitkomst === "al_hersteld") return "Deze bundel is al verwerkt.";
  const mist = Object.entries(plan.onderdelen).filter(([, o]) => onderdeelStand(o, plan.schema_version) !== "aanwezig").map(([n]) => ONDERDEELNAAM[n] ?? n);
  if (mist.length) return `Een verplicht onderdeel ontbreekt of is te nieuw: ${mist.join(", ")}.`;
  if (plan.uitkomst === "ongeldig" || !plan.herstelbaar) return "De wachtzin is onjuist of de bundel is onleesbaar.";
  if (!adres.trim()) return "Vul het nieuwe NAS-adres in.";
  return null;
}

export function naarBase64(buf: ArrayBuffer): string {
  const b = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000));
  return btoa(s);
}

type F = typeof fetch;

export async function startExport(wachtzin: string, fetchImpl?: F): Promise<string> {
  const r = await apiRequest<{ job_id: string }>(`${BASIS}/export`, { method: "POST", body: { wachtzin }, fetchImpl });
  return r.data.job_id;
}

/** Wacht tot de bundel klaar is (409 bundel_niet_beschikbaar = nog bezig) en geeft de bytes. */
export async function haalBundel(jobId: string, fetchImpl: F = fetch, wacht: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)), pogingen = 60): Promise<Blob> {
  for (let i = 0; i < pogingen; i++) {
    let res: Response;
    try { res = await fetchImpl(`${BASIS}/export/${jobId}`, { credentials: "same-origin", cache: "no-store" }); }
    catch { throw new HubApiError(0, "network_error", "De Hub is niet bereikbaar. Controleer je verbinding en probeer het opnieuw."); }
    if (res.ok) return res.blob();
    let b: { code?: string; message?: string; details?: { status?: string } } = {};
    try { b = await res.json() as typeof b; } catch { /* geen JSON */ }
    if (res.status === 409 && b.code === "bundel_niet_beschikbaar" && b.details?.status === "running") { await wacht(1000); continue; }
    if (res.status === 409 && b.details?.status === "failed") throw new HubApiError(409, "export_mislukt", "De export is mislukt. Probeer het opnieuw.");
    throw new HubApiError(res.status, b.code ?? "unexpected_response", b.message ?? `Onverwacht antwoord van de Hub (HTTP ${res.status}).`);
  }
  throw new HubApiError(0, "export_duurt_te_lang", "De export duurt langer dan verwacht. Probeer het later opnieuw.");
}

export interface Invoer { bundel: string; wachtzin: string; setupcode: string }
const kop = (i: Invoer) => (i.setupcode ? { "X-Hub-Setupcode": i.setupcode } : undefined);

export async function proefherstel(i: Invoer, fetchImpl?: F): Promise<Proefplan> {
  return (await apiRequest<Proefplan>(`${BASIS}/proefherstel`, { method: "POST", body: { bundel: i.bundel, wachtzin: i.wachtzin }, headers: kop(i), skipUnauthorizedEvent: true, fetchImpl })).data;
}

export async function herstel(i: Invoer, doeladres: string, sleutel: string = uuidv4(), fetchImpl?: F): Promise<Herstelresultaat> {
  return (await apiRequest<Herstelresultaat>(`${BASIS}/herstel`, {
    method: "POST", idempotencyKey: sleutel, body: { bundel: i.bundel, wachtzin: i.wachtzin, doeladres: { nas_adres: doeladres.trim() } }, headers: kop(i), skipUnauthorizedEvent: true, fetchImpl,
  })).data;
}

/** Nette Nederlandse tekst voor een API-fout; nooit een kale 500 (V-041) en nooit de ingevoerde geheimen. */
export function foutTekst(e: unknown): string {
  if (e instanceof HubApiError) {
    if (e.code === "recente_aanmelding_nodig") return "Meld u opnieuw aan als beheerder (maximaal vijf minuten geleden) en probeer het dan nog eens.";
    if (e.status >= 500) return "De Hub kon dit niet afronden. Probeer het later opnieuw.";
    return e.message;
  }
  return "Er ging iets mis. Probeer het opnieuw.";
}
