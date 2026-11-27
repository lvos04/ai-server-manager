/**
 * Acties, previews en goedkeuringen in de browser (S-P2-170; ontwerp docs/ontwerp/HUB_P2_ONTWERP.md S-061 t/m S-066).
 *
 * Alleen getypte velden uit `GET /api/v1/actions/{id}` en `GET /api/v1/policy`; vrije tekst (de reden van een voorstel,
 * een weigeringsreden, een foutbericht van de executor) komt nooit in beeld. De server beslist over elk recht; de UI
 * leest alleen de sessierol uit `GET /api/v1/auth/me` om bediening te verbergen.
 */
import { FLOWHERSTEL, flowDiff, flowStatus } from "./flowherstel";
import { formatTime } from "./format";
import { HubApiError } from "./api";
import type { StatusView } from "./status";
import { isUuid } from "./uuid";

export type RisicoKlasse = "R0" | "R1" | "R2" | "R3";

export interface Blokkade {
  id: string;
  code: string;
  reden: string;
}

export interface Goedkeuring {
  approval_id: string;
  approved_by: string;
  approved_at: string | null;
  expires_at: string | null;
  preview_hash: string;
  resource_etag: string;
  policy_hash: string;
  risk_class: string;
  backup_checkpoint_id: string | null;
  gebruikt_op: string | null;
  vervallen_op: string | null;
  vervallen_reden: string | null;
}

export interface Preview {
  omschrijving?: string;
  requires_backup?: boolean;
  kritiek?: boolean;
  huidig?: unknown;
  wijziging?: unknown;
  dataretentie?: string;
  terugdraaien?: string;
}

export interface ActieVerzoek {
  request_id: string;
  status: string;
  action_id: string;
  target: Record<string, unknown>;
  actor: { type: string; id: string };
  risk_class: string;
  risk_claim: string | null;
  risk_claim_genegeerd: boolean;
  rule_ids: string[];
  goedkeuring_nodig: boolean;
  policy_hash: string;
  uitvoerder: string;
  resource_etag: string | null;
  preview_hash: string | null;
  preview: Preview | null;
  blokkades: Blokkade[];
  goedkeuring: Goedkeuring | null;
  resultaat: Record<string, unknown> | null;
  aangemaakt_op: string | null;
  bijgewerkt_op: string | null;
  geldig_tot: string | null;
  gestart_op: string | null;
  uitgevoerd_op: string | null;
}

export interface ActieLijst {
  items: ActieVerzoek[];
  next_cursor: string | null;
  bijgewerkt_op: string;
}

export interface BeleidsActie {
  action_id: string;
  omschrijving: string;
  uitvoerder: string;
  doel: string;
  risk_class: string;
  risk_class_kritiek: string | null;
  risk_class_custom_app: string | null;
  requires_backup: boolean;
  cooldown_seconden: number | null;
}

export interface Beleid {
  policy_hash: string;
  acties: BeleidsActie[];
  verboden: { id: string; code: string; reden: string }[];
  gereserveerd: { id: string; code: string; reden: string }[];
  beschermd: { id: string; app: string; acties: string[] | null; reden: string }[];
  kritieke_apps?: string[];
}

export const WACHTLIJST = "/api/v1/actions?status=wacht_op_goedkeuring&limit=50";

export function risicoKlasse(v: string | null | undefined): RisicoKlasse | null {
  return v === "R0" || v === "R1" || v === "R2" || v === "R3" ? v : null;
}

/** ONTWERPTAAL §4.5: het woord staat altijd bij de klasse. */
export const RISICO_WOORD: Record<RisicoKlasse, string> = {
  R0: "Alleen lezen",
  R1: "Omkeerbaar",
  R2: "Goedkeuring nodig",
  R3: "Destructief — extra bevestiging",
};

const STATUS: Record<string, StatusView> = {
  concept: { tone: "neutral", label: "Schemaconcept" },
  wacht_op_goedkeuring: { tone: "gate", label: "Wacht op goedkeuring" },
  klaar: { tone: "neutral", label: "Klaar om uit te voeren", icon: "open" },
  goedgekeurd: { tone: "info", label: "Goedgekeurd, nog niet uitgevoerd" },
  afgewezen: { tone: "neutral", label: "Afgewezen", icon: "min" },
  geweigerd: { tone: "down", label: "Geweigerd door het beleid" },
  bezig: { tone: "info", label: "Uitvoering bezig" },
  uitgevoerd: { tone: "neutral", label: "Uitgevoerd en gecontroleerd", icon: "geslaagd" },
  mislukt: { tone: "down", label: "Mislukt" },
  afwijking: { tone: "degraded", label: "Gestopt: afwijking na uitvoering" },
  onbekend: { tone: "unknown", label: "Uitkomst onbekend" },
  verlopen: { tone: "paused", label: "Verlopen" },
};

/** De tijd van het verzoek en de bereikbaarheid gelden voor elke weergave van dezelfde actiestatus. */
export function statusView(v: ActieVerzoek, stand: { stale: boolean; bronTijd: string | null }): StatusView {
  const status = flowStatus(v);
  const view: StatusView = Object.hasOwn(STATUS, status) ? STATUS[status]! : { tone: "unknown", label: "Onbekende status" };
  if (!stand.stale) return view;
  const tijd = stand.bronTijd ? `stand van ${formatTime(stand.bronTijd)}` : "tijdstip onbekend";
  if (view.tone === "down" || view.tone === "degraded" || view.tone === "unknown") {
    return { tone: view.tone, label: `${view.label} · ${tijd}` };
  }
  return stand.bronTijd ? { tone: "stale", label: `Verouderd · ${tijd}` } : { tone: "unknown", label: "Tijdstip onbekend" };
}

const ACTIE_WERKWOORD: Record<string, string> = {
  "app.install": "Installeren",
  "app.uninstall": "Verwijderen",
  "app.update": "Bijwerken",
  "app.rollback": "Terugzetten",
  "app.stop": "Stoppen",
  "app.start": "Starten",
  "app.restart": "Herstarten",
};

export function werkwoord(actionId: string): string {
  return ACTIE_WERKWOORD[actionId] ?? "Goedkeuren";
}

const DOEL_VELDEN = ["app_id", "zone_id", "group_id", "scene_id", "dataset", "snapshot", "resource", "host_id", "link_id"] as const;
const DOEL_RE = /^[A-Za-z0-9][A-Za-z0-9_.@/:-]{0,199}$/;

/** Alleen bekende doelvelden met een vaste vorm (zoals ``veilig_doel`` in de API). */
export function doelVelden(target: Record<string, unknown> | null | undefined): [string, string][] {
  return DOEL_VELDEN.flatMap((k) => {
    const w = target?.[k];
    return typeof w === "string" && DOEL_RE.test(w) ? [[k, w] as [string, string]] : [];
  });
}

/** De naam van het doel (vaste vorm), of null als het doel geen herkenbare naam heeft. */
export function doelNaam(target: Record<string, unknown> | null | undefined): string | null {
  for (const k of DOEL_VELDEN) {
    const w = target?.[k];
    if (typeof w === "string" && DOEL_RE.test(w)) return w;
  }
  return null;
}

/** R3: de gevaarknop werkt alleen bij exact dezelfde naam (geen trim, geen hoofdletterongevoeligheid). */
export function naamKlopt(invoer: string, naam: string | null): boolean {
  return naam !== null && invoer === naam;
}

// ------------------------------------------------------------------ weigeren (R-ONTWERP-1)
/** Vaste weigeringsredenen. Alleen deze teksten verschijnen ooit weer in beeld; een andere reden is vrije tekst. */
export const WEIGER_REDENEN = [
  "Het doel klopt niet.",
  "De wijziging is niet nodig.",
  "Het risico is te groot.",
  "Eerst een back-up maken.",
  "Op een ander moment uitvoeren.",
] as const;

export const REDEN_ONTOONBAAR = "Afgewezen — reden niet weer te geven";

export function weigerReden(resultaat: Record<string, unknown> | null | undefined): string {
  const m = resultaat?.message;
  return typeof m === "string" && (WEIGER_REDENEN as readonly string[]).includes(m) ? `Afgewezen — ${m}` : REDEN_ONTOONBAAR;
}

// ------------------------------------------------------------------ vervallen
const VELD_LABEL: Record<string, string> = {
  preview_hash: "de preview",
  resource_etag: "het doel",
  policy_hash: "het risicobeleid",
  risk_class: "de risicoklasse",
  action_scope: "de reikwijdte",
  backup_checkpoint_id: "het herstelpunt",
};

export const VOORSTEL_VERLOPEN = "Voorstel verlopen. Vraag een nieuw voorstel aan.";

export function vervallenTekst(velden: string[]): string {
  const namen = [...new Set(velden.map((v) => VELD_LABEL[v] ?? "een gebonden veld"))];
  const lijst = namen.length > 1 ? `${namen.slice(0, -1).join(", ")} en ${namen.at(-1)}` : (namen[0] ?? "een gebonden veld");
  return `Goedkeuring vervallen: ${lijst} ${namen.length > 1 ? "zijn" : "is"} gewijzigd na de preview. Vraag een nieuw voorstel aan.`;
}

export type Hashes = Pick<ActieVerzoek, "preview_hash" | "resource_etag" | "policy_hash">;
const HASH_VELDEN = ["preview_hash", "resource_etag", "policy_hash"] as const;

/** Waarom deze preview niet meer beslist kan worden, of null. `gezien` = de hashes die de gebruiker eerst zag. */
export function vervallen(v: ActieVerzoek, gezien: Hashes | null, nu: Date): string | null {
  if (v.status === "verlopen" || (v.geldig_tot !== null && Date.parse(v.geldig_tot) <= nu.getTime())) return VOORSTEL_VERLOPEN;
  if (gezien) {
    const anders = HASH_VELDEN.filter((k) => gezien[k] !== v[k]);
    if (anders.length) return vervallenTekst([...anders]);
  }
  const reden = v.goedkeuring?.vervallen_reden;
  if (reden?.startsWith("gewijzigd:") && !v.goedkeuring?.gebruikt_op) return vervallenTekst(reden.slice(10).split(","));
  return null;
}

// ------------------------------------------------------------------ diff (C-20)
export interface DiffRegel {
  soort: "gewijzigd" | "toegevoegd" | "verwijderd";
  veld: string;
  was?: string;
  wordt?: string;
}

const MAX_TEKST = 300;
const MAX_DIEPTE = 5;
const STUURTEKEN = /[\u0000-\u001f\u007f\u2028\u2029\u202a-\u202e\u2066-\u2069]/;

class Onveilig extends Error {}

function blad(w: unknown): string {
  if (w === null || w === undefined || w === "") return "(leeg)";
  if (typeof w === "boolean") return w ? "ja" : "nee";
  if (typeof w === "number") return Number.isFinite(w) ? String(w) : "(leeg)";
  if (typeof w === "string") {
    if (w.length > MAX_TEKST || STUURTEKEN.test(w)) throw new Onveilig();
    return w === "***" ? "*** (geheim, niet getoond)" : w;
  }
  throw new Onveilig();
}

function plat(w: unknown, pad: string, diepte: number, uit: Map<string, string>): void {
  if (diepte > MAX_DIEPTE) throw new Onveilig();
  if (Array.isArray(w)) {
    if (w.every((x) => x === null || typeof x !== "object")) {
      uit.set(pad, w.length ? w.map(blad).join(", ") : "(leeg)");
      return;
    }
    w.forEach((x, i) => plat(x, `${pad}[${i}]`, diepte + 1, uit));
    return;
  }
  if (w !== null && typeof w === "object") {
    const entries = Object.entries(w as Record<string, unknown>);
    if (!entries.length) uit.set(pad, "(leeg)");
    for (const [k, x] of entries) {
      if (STUURTEKEN.test(k) || k.length > 80) throw new Onveilig();
      plat(x, pad ? `${pad}.${k}` : k, diepte + 1, uit);
    }
    return;
  }
  uit.set(pad, blad(w));
}

export function isMsoActie(actie?: string) {
  return actie === "mso.sabnzbd.server_limits" || actie === "mso.qbittorrent.speed_limits";
}

/**
 * Was/Wordt per veld uit `preview.huidig` en `preview.wijziging`. `onveilig` = er staat een regel in die niet volledig
 * en veilig kan worden uitgelegd (te lang, stuurtekens, te diep of geen gewone waarde): dan blokkeert de goedkeuring.
 */
export function diffRegels(preview: Preview | null | undefined, actie?: string): { regels: DiffRegel[]; onveilig: boolean; gevolgen?: string[] } {
  if (actie === FLOWHERSTEL) return flowDiff(preview);
  if (isMsoActie(actie)) {
    const w = preview?.wijziging as Record<string, unknown> | undefined;
    if (w?.soort !== actie || !Array.isArray(w.diff) || !w.diff.length) return { regels: [], onveilig: true };
    const regels: DiffRegel[] = [];
    for (const rij of w.diff) {
      if (!rij || typeof rij.veld !== "string" || !/^[a-zA-Z0-9 ·]{1,100}$/.test(rij.veld) ||
          !Number.isSafeInteger(rij.was) || !Number.isSafeInteger(rij.wordt)) return { regels: [], onveilig: true };
      const eenheid = actie === "mso.qbittorrent.speed_limits" ? " B/s" : "";
      regels.push({ soort: "gewijzigd", veld: rij.veld, was: String(rij.was) + eenheid, wordt: String(rij.wordt) + eenheid });
    }
    return { regels, onveilig: false };
  }
  const wijziging = preview?.wijziging;
  if (!wijziging || typeof wijziging !== "object" || Array.isArray(wijziging)) return { regels: [], onveilig: true };
  try {
    const huidig = new Map<string, string>();
    if (preview?.huidig && typeof preview.huidig === "object") plat(preview.huidig, "", 0, huidig);
    if ((wijziging as Record<string, unknown>).soort === "verwijderen") return verwijderen(wijziging as Record<string, unknown>);
    const { soort: _soort, van, ...rest } = wijziging as Record<string, unknown>;
    void _soort;
    const nieuw = new Map<string, string>();
    plat(rest, "", 0, nieuw);
    const regels: DiffRegel[] = [];
    const vanTekst = van === undefined ? null : new Map<string, string>();
    if (vanTekst) plat({ v: van }, "", 0, vanTekst);
    for (const [veld, wordt] of nieuw) {
      if ((veld === "naar" || veld === "naar_catalogusversie") && vanTekst) {
        regels.push({ soort: "gewijzigd", veld, was: [...vanTekst.values()].join(", "), wordt });
        continue;
      }
      const was = huidig.get(veld);
      if (was === undefined) regels.push({ soort: "toegevoegd", veld, wordt });
      else if (was !== wordt) regels.push({ soort: "gewijzigd", veld, was, wordt });
    }
    return { regels, onveilig: false };
  } catch (e) {
    if (e instanceof Onveilig) return { regels: [], onveilig: true };
    throw e;
  }
}

/**
 * Verwijderen (app.uninstall, preview.py `_wijziging`): één regel "app: Was → (verwijderd)" en de opties als vaste
 * gevolgen. Een onbekend veld of een gevolg dat niet ja/nee is, blokkeert (HARDE EIS: geen misleiding bij dataverlies).
 */
function verwijderen(w: Record<string, unknown>): { regels: DiffRegel[]; onveilig: boolean; gevolgen: string[] } {
  const { soort: _s, app, alleen_containers, remove_ix_volumes, remove_images, ...over } = w;
  void _s;
  const jaNee = (x: unknown) => typeof x === "boolean";
  if (Object.keys(over).length || !jaNee(remove_ix_volumes) || !jaNee(remove_images) || (alleen_containers !== undefined && !jaNee(alleen_containers))) {
    return { regels: [], onveilig: true, gevolgen: [] };
  }
  const gevolgen = [
    ...(alleen_containers ? ["Alleen de containers van de app worden verwijderd."] : []),
    remove_ix_volumes ? "App-data in ix-volumes wordt verwijderd." : "App-data in ix-volumes blijft staan.",
    remove_images ? "Images worden verwijderd." : "Images blijven staan.",
  ];
  return { regels: [{ soort: "verwijderd", veld: "app", was: blad(app) }], onveilig: false, gevolgen };
}

/**
 * Vaste tekst per bekende foutcode van een actieroute (R-VEILIG-1). Het vrije bericht en `details` (ook die van de
 * executor) komen nooit in beeld; een onbekende code krijgt één vaste tekst.
 */
const ACTIE_FOUT: Record<string, string> = {
  invalid_setup_code: "Setupcode onjuist of verlopen. Herstart de app voor een nieuwe code.",
  invalid_credentials: "Gebruikersnaam of wachtwoord onjuist.",
  service_unreachable: "De gekoppelde dienst is niet bereikbaar. Controleer de verbinding.",
  my_house_unavailable: "De leesverbinding is niet beschikbaar.",
  unlink_refused: "De dienst heeft het ontkoppelen geweigerd.",
  unauthorized: "Meld je opnieuw aan.",
  forbidden: "Je hebt geen recht voor deze handeling.",
  validation_error: "De Hub kan deze invoer niet verwerken.",
  bad_request: "De Hub kan dit verzoek niet verwerken. Controleer de invoer.",
  precondition_failed: "De gegevens zijn intussen gewijzigd. Laad ze opnieuw.",
  conflict: "De stand is gewijzigd. Laad de gegevens opnieuw.",
  rate_limited: "Er zijn te veel verzoeken gedaan. Probeer het later opnieuw.",
  dependency_unavailable: "Een benodigde dienst is niet bereikbaar. Probeer het later opnieuw.",
  herstelbudget_op: "De twee herstelpogingen zijn gebruikt. Onderzoek de oorzaak in het incident.",
  herstel_gestopt: "Dit incident staat geen verdere herstelactie toe. Bekijk de actuele stand.",
  herstel_in_behandeling: "De vorige herstelpoging wacht nog op een bevestigde uitkomst.",
  runbook_gewijzigd: "Het stappenplan is gewijzigd. Vraag een nieuw voorstel aan.",
  terugzetrecept_gewijzigd: "De laatste bijwerking is gewijzigd. Vraag een nieuw herstelvoorstel aan.",
  terugzetrecept_ongeldig: "Het terugzetrecept hoort niet bij de laatste bijwerking van deze app.",
  crash_niet_bevestigd: "De actuele meting bevestigt geen crash van deze app.",
  doel_buiten_bereik: "De inventaris bevestigt het doel van dit voorstel niet.",
  updateproef_niet_groen: "Een geslaagde test voor deze update ontbreekt.",
  updateproef_gewijzigd: "Het testresultaat is gewijzigd. Vraag een nieuw updatevoorstel aan.",
  plan_gewijzigd: "Het plan is gewijzigd. Lees het opnieuw.",
  bevestiging_verouderd: "De bevestiging is verouderd. Lees de stand opnieuw.",
  policy_niet_beschikbaar: "Het risicobeleid kan niet worden gelezen.",
  actie_geweigerd: "Het risicobeleid weigert deze actie.",
  plan_vervallen: "Het installatieplan is verlopen. Maak een nieuw plan.",
  plan_geblokkeerd: "De controle vooraf blokkeert dit installatieplan.",
  plan_bewijs_gewijzigd: "Het installatieplan is gewijzigd. Maak een nieuw plan.",
  plan_status_past_niet: "De huidige stap staat geen voorstel toe. Lees het installatieplan opnieuw.",
  not_found: "Dit verzoek is niet gevonden.",
  status_past_niet: "Dit verzoek staat niet meer in de stand voor deze handeling. Lees de stand opnieuw.",
  goedkeuring_al_gebruikt: "Deze goedkeuring is al gebruikt. Keur het voorstel opnieuw goed.",
  goedkeuring_vervallen: "De goedkeuring is vervallen. Keur het voorstel opnieuw goed.",
  nog_bezig: "Dit verzoek wordt nog uitgevoerd. Wacht op de uitkomst.",
  actie_geblokkeerd: "Deze actie is nu geblokkeerd; er is niets uitgevoerd.",
  executor_niet_gekoppeld: "De executor is niet gekoppeld; er is niets uitgevoerd. Koppel hem op zijn eigen statuspagina.",
  executor_adres_onbekend: "Het adres van de executor is onbekend; er is niets uitgevoerd.",
  uitvoering_geweigerd: "De executor heeft de actie geweigerd; er is niets uitgevoerd.",
  hub_keyset_missing: "Plak eerst de Hub-sleutelset in my_house.",
  capability_unavailable: "Deze handeling is nog niet beschikbaar bij de uitvoerder; er is niets uitgevoerd.",
  uitvoering_mislukt: "De uitvoering is mislukt. Bekijk de uitvoering op deze pagina.",
  uitkomst_onbekend: "De uitkomst is onbekend. Laat de Hub de stand ophelderen.",
  network_error: "De Hub is niet bereikbaar. De uitkomst is onbekend tot de stand opnieuw is gelezen.",
  api_unavailable: "De Hub is niet bereikbaar. De uitkomst is onbekend tot de stand opnieuw is gelezen.",
};
export const ONBEKENDE_FOUT = "De Hub meldde een onbekende fout. Lees de stand opnieuw voordat je iets herhaalt.";

export function vasteFoutcode(e: unknown): string | undefined {
  if (e instanceof HubApiError && e.status === 501 && e.code === "capability_unavailable" && e.details.reason === "hub_keyset_missing") return "hub_keyset_missing";
  return e instanceof HubApiError && Object.hasOwn(ACTIE_FOUT, e.code) ? e.code : undefined;
}

export function vasteFout(e: unknown): string {
  const code = vasteFoutcode(e);
  return code ? ACTIE_FOUT[code]! : ONBEKENDE_FOUT;
}

/** Alleen vaste foutcodes en een geldige trace-identificatie komen op de lees- en herstelschermen. */
export function toonbareFout(e: unknown): unknown {
  if (!(e instanceof HubApiError)) return e;
  return new HubApiError(e.status, vasteFoutcode(e) ?? "onbekend", "", {}, isUuid(e.traceId) ? e.traceId : undefined);
}

/** Een getypte resultaatcode in woorden; nooit het vrije foutbericht. */
export function resultaatCode(resultaat: Record<string, unknown> | null | undefined): string | null {
  const c = resultaat?.code;
  return typeof c === "string" && /^[a-z][a-z0-9_]{0,63}$/.test(c) ? c : null;
}
