import type { ActieVerzoek, DiffRegel, Preview } from "./acties";
import { UUID } from "./backups";

export const FLOWHERSTEL = "automation.flows.restore";

export function menselijkHerstel(v: ActieVerzoek) {
  return v.action_id === FLOWHERSTEL && v.actor?.type === "user" && v.risk_class === "R2"
    && v.target?.app_id === "home-control-hub" && v.target.resource === "node_red";
}

function record(x: unknown): Record<string, unknown> {
  return x !== null && typeof x === "object" && !Array.isArray(x) ? x as Record<string, unknown> : {};
}

export function herstelbewijs(v: ActieVerzoek) {
  const rb = record(v.resultaat?.readback);
  const id = rb.snapshot_id;
  const sha = rb.checksum_sha256;
  if (v.status !== "uitgevoerd" || !menselijkHerstel(v) || rb.gelezen !== true || rb.gelijk_aan_momentopname !== true
    || typeof id !== "string" || !UUID.test(id) || typeof sha !== "string" || !/^[0-9a-f]{64}$/.test(sha)
    || v.resultaat?.after_hash !== `sha256:${sha}`) return null;
  return id;
}

export function flowStatus(v: ActieVerzoek, oud = false) {
  if (v.status === "uitgevoerd" && (oud || (v.action_id === FLOWHERSTEL && !herstelbewijs(v)))) return "onbekend";
  return v.status;
}

const NODE_ID = /^[0-9a-f]{1,16}(?:\.[0-9a-f]{1,16})?$/i;
const TYPES = new Set(["tab", "subflow", "inject", "debug", "change", "switch", "link in", "link out", "link call",
  "catch", "status", "comment", "function", "delay", "trigger", "junction", "hub-events", "hub-action"]);
const VELDEN = new Set(["name", "label", "x", "y", "z", "wires", "type", "disabled", "d", "info", "rules", "outputs", "props", "repeat", "topic", "payload", "func", "links"]);

const AANTALLEN = {
  toegevoegd: "Toegevoegde nodes", verwijderd: "Verwijderde nodes", gewijzigd: "Gewijzigde nodes", ongewijzigd: "Ongewijzigde nodes",
};

/** De eigenaarsroute bindt de volledige vervanging aan één momentopname en twee controlesommen. */
function eigenaarsSamenvatting(diff: unknown[]): DiffRegel[] | null {
  const rij = record(diff[0]);
  if (diff.length !== 1 || rij.object !== "node_red" || rij.operation !== "terugzetten"
    || typeof rij.key !== "string" || !UUID.test(rij.key) || typeof rij.credentials_terugzetten !== "boolean"
    || !Object.keys(rij).every(k => ["object", "operation", "key", "changes", "aantallen", "credentials_terugzetten"].includes(k))
    || !Array.isArray(rij.changes) || rij.changes.length !== 1) return null;
  const wijziging = record(rij.changes[0]);
  const sha = /^[a-f0-9]{64}$/;
  if (wijziging.field !== "checksum_sha256" || typeof wijziging.before !== "string" || !sha.test(wijziging.before)
    || typeof wijziging.after !== "string" || !sha.test(wijziging.after)
    || !Object.keys(wijziging).every(k => ["field", "before", "after"].includes(k))) return null;
  const aantallen = record(rij.aantallen);
  if (!Object.keys(aantallen).every(k => Object.hasOwn(AANTALLEN, k))) return null;
  const regels: DiffRegel[] = [
    { soort: "gewijzigd", veld: "Doelmomentopname", wordt: rij.key },
    { soort: "gewijzigd", veld: "Controlesom van de volledige flowset", was: wijziging.before, wordt: wijziging.after },
    { soort: "gewijzigd", veld: "Inloggegevens bij het herstel", wordt: rij.credentials_terugzetten ? "terugzetten" : "huidige behouden" },
  ];
  for (const [sleutel, veld] of Object.entries(AANTALLEN)) {
    const aantal = aantallen[sleutel];
    if (typeof aantal !== "number" || !Number.isSafeInteger(aantal) || aantal < 0) return null;
    regels.push({ soort: "gewijzigd", veld, wordt: String(aantal) });
  }
  return regels;
}

/** Het voorstel kan een gebonden samenvatting of een eerder opgeslagen vergelijking per node bevatten. */
export function flowDiff(preview: Preview | null | undefined): { regels: DiffRegel[]; onveilig: boolean } {
  const onveilig = { regels: [], onveilig: true };
  const w = record(preview?.wijziging);
  if (!Object.keys(w).every(k => ["soort", "eigenaar", "preview_hash_eigenaar", "requires_backup", "diff"].includes(k))) return onveilig;
  if (w.soort !== FLOWHERSTEL || w.eigenaar !== "home-control-hub") return onveilig;
  if (Array.isArray(w.diff)) {
    const regels = eigenaarsSamenvatting(w.diff);
    return regels ? { regels, onveilig: false } : onveilig;
  }
  const diff = record(w.diff);
  const aantallen = record(diff.aantallen);
  if (diff.afgekapt !== false || diff.waarden_getoond !== false
    || !Object.keys(diff).every(k => ["aantallen", "afgekapt", "waarden_getoond", "gelijk", "toegevoegd", "verwijderd", "gewijzigd"].includes(k))) return onveilig;
  const regels: DiffRegel[] = [];
  for (const soort of ["toegevoegd", "verwijderd", "gewijzigd"] as const) {
    const rijen = diff[soort];
    if (!Array.isArray(rijen) || rijen.length !== aantallen[soort]) return onveilig;
    for (const rij of rijen) {
      const r = record(rij);
      if (typeof r.id !== "string" || !NODE_ID.test(r.id) || typeof r.type !== "string" || !TYPES.has(r.type)
        || !(r.z === null || (typeof r.z === "string" && NODE_ID.test(r.z)))
        || !Object.keys(r).every(k => ["id", "type", "z", ...(soort === "gewijzigd" ? ["velden"] : [])].includes(k))) return onveilig;
      let omschrijving = r.type;
      if (soort === "gewijzigd") {
        if (!Array.isArray(r.velden) || !r.velden.length || !r.velden.every(k => typeof k === "string" && VELDEN.has(k))) return onveilig;
        omschrijving += ` · velden ${r.velden.join(", ")}`;
      }
      regels.push({ soort, veld: `Node ${r.id}${r.z ? ` · flow ${r.z}` : ""}`, ...(soort === "verwijderd" ? { was: omschrijving } : { wordt: omschrijving }) });
    }
  }
  // Een herstel met alleen een wijziging van inloggegevens levert geen veldregels op bij de Hub.
  return regels.length ? { regels, onveilig: false } : onveilig;
}
