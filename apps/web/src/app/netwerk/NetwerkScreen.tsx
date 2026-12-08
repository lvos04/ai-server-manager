"use client";

import { useState, type ReactNode } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness, useNow } from "@/components/Freshness";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { ResponsiveList } from "@/components/ResponsiveList";
import { RolMelding } from "@/components/RolMelding";
import { ErnstLabel, StatusBadge, ZekerheidLabel } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { HubApiError } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import {
  BASIS,
  CATEGORIE,
  DEKKING,
  DNS_NIET_AL_HET_VERKEER,
  MARKERING,
  MEETLABEL,
  bronStatus,
  classificatie,
  magMacZien,
  magVoorstellen,
  meetLabel,
  redenTekst,
  type Apparaat,
  type Bevinding,
  type Bron,
  type DnsSamenvatting,
  type Gegeven,
  type Historie,
  type Lezing,
  type Pagina,
  type Peers,
  type Tunnels,
  type Verkeer,
  type Voorstel,
} from "@/lib/netwerk";
import { ROLE_LABEL, useRole } from "@/lib/session";
import { healthView, zekerheidVan } from "@/lib/status";
import type { Role } from "@/lib/types";
import { useAction } from "@/lib/use-action";
import { useApi } from "@/lib/use-api";

/** Elke lezing in één vaste volgorde: Hub-fout → laden → onbekend → nog niet beschikbaar → inhoud (nooit een lege lijst bij een storing). */
function Lezen<T>({ pad, verversen = 60_000, laadtekst, children }: { pad: string; verversen?: number; laadtekst: string; children: (data: T, herlaad: () => void) => ReactNode }) {
  const r = useApi<Lezing<T>>(pad, verversen);
  const err = r.error instanceof HubApiError ? r.error : null;
  if (err && !r.data) return <ErrorPanel error={err} title="Ophalen bij de Hub mislukt" onRetry={() => void r.reload()} />;
  if (!r.data) return <Loading text={laadtekst} regels={2} />;
  if (r.data.status === "onbekend")
    return (
      <Melding soort="onbekend" titel="Onbekend" data-testid="onbekend">
        <p>{redenTekst(r.data.reden)} Er is daarom niets te tonen; dat betekent niet dat er niets is.</p>
      </Melding>
    );
  if (r.data.status === "niet_beschikbaar")
    return (
      <Melding soort="nogniet" titel="Nog niet beschikbaar" data-testid="niet-beschikbaar">
        <p>{r.data.reden}</p>
      </Melding>
    );
  return <>{children(r.data.resultaat, () => void r.reload())}</>;
}

/** Status van één peer of tunnel met versheid (V-120). */
function MetingStatus({ status, observedAt }: { status: string; observedAt: string | null }) {
  const nu = useNow(60_000).getTime();
  return <StatusBadge view={bronStatus({ source_id: "", status, reason_code: null, observed_at: observedAt }, nu).view} />;
}

function BronRegel({ bron, naam }: { bron: Bron | null | undefined; naam: string }) {
  const { view, verouderd } = bronStatus(bron, useNow(60_000).getTime());
  return (
    <div className="flex flex-col gap-2" data-testid="bronstatus">
      <StatusBadge view={view} testId="bron-badge" />
      <Freshness observedAt={bron?.observed_at} bron={naam} verouderd={verouderd} label="Laatste meting" />
    </div>
  );
}

export function MeetLabel({ gegeven }: { gegeven: Pick<Gegeven, "label" | "reden"> }) {
  const code = meetLabel(gegeven.label);
  return (
    <span className="inline-flex min-h-8 w-fit items-center rounded-sm border-2 border-dashed border-border-strong px-2 font-mono text-sm" data-meetlabel={code}>
      {MEETLABEL[code].woord}
      {code === "niet_beschikbaar" && gegeven.reden ? <span className="sr-only"> ({gegeven.reden})</span> : null}
    </span>
  );
}

// --- Apparaten ---------------------------------------------------------------------------------------------------------
function HistorieVan({ id, toonMac }: { id: string; toonMac: boolean }) {
  return (
    <Lezen<Historie> pad={`${BASIS}/apparaten/${id}/historie`} laadtekst="Historie laden…">
      {(h) => (
        <div className="flex flex-col gap-2" data-testid="historie">
          {toonMac && h.device && !h.device.mac_masked ? <p>MAC-adres: <span className="font-mono">{h.device.mac}</span></p> : null}
          <h4 className="font-semibold">Adressen</h4>
          {h.items?.length ? (
            <ul>{h.items.map((o) => <li key={o.id}>{o.ip_address} · {formatDateTime(o.first_seen)} tot {formatDateTime(o.last_seen)}</li>)}</ul>
          ) : <p>Geen adressen bekend.</p>}
          <h4 className="font-semibold">Signalen</h4>
          {h.events?.length ? (
            <ul>{h.events.map((e, i) => <li key={i}>{SIGNAAL[e.kind] ?? "Signaal"} · {formatDateTime(e.observed_at)}</li>)}</ul>
          ) : <p>Geen signalen bekend.</p>}
        </div>
      )}
    </Lezen>
  );
}
const SIGNAAL: Record<string, string> = { nieuw_apparaat: "Voor het eerst gezien", ip_gewijzigd: "Ander adres", weer_online: "Weer online", offline: "Offline" };

export function ApparatenLijst({ pagina, rol, zoek, onVolgende }: { pagina: Pagina<Apparaat>; rol: Role | undefined; zoek: string; onVolgende?: () => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const toonMac = magMacZien(rol);
  const q = zoek.trim().toLowerCase();
  const alle = Array.isArray(pagina.items) ? pagina.items : [];
  const items = q ? alle.filter((a) => [a.display_name, a.vendor, a.ip_address].some((v) => v?.toLowerCase().includes(q))) : alle;
  return (
    <div className="flex flex-col gap-3">
      <BronRegel bron={pagina.source} naam="NetAlertX via home-control-hub" />
      <p aria-live="polite" data-testid="teller">{items.length} apparaten op deze pagina{q ? ` · zoekterm: ${zoek}` : ""}</p>
      {items.length === 0 ? (
        <Melding soort="info" titel="Geen apparaten" data-testid="geen-apparaten"><p>Er zijn geen apparaten die aan dit filter voldoen.</p></Melding>
      ) : (
        <ResponsiveList
          items={items}
          label="Apparaten"
          testId="apparaten"
          sleutel={(a) => a.id}
          rijTestId={(a) => `apparaat-${a.id}`}
          kolommen={[
            { kop: "Naam", cel: (a) => a.display_name || "Naam onbekend" },
            { kop: "Soort", cel: (a) => <span data-testid="classificatie">{classificatie(a.classification)}</span> },
            { kop: "Status", cel: (a) => <StatusBadge view={a.status === "online" ? { tone: "neutral", label: "Online", icon: "aan" } : { tone: "neutral", label: "Offline", icon: "min" }} /> },
            { kop: "Adres", cel: (a) => a.ip_address ?? "onbekend" },
            ...(toonMac ? [{ kop: "MAC-adres", cel: (a: Apparaat) => (a.mac_masked ? "verborgen" : <span className="font-mono">{a.mac}</span>) }] : []),
            { kop: "Eerst gezien", cel: (a) => formatDateTime(a.first_seen) },
            { kop: "Laatst gezien", cel: (a) => formatDateTime(a.last_seen) },
            {
              kop: "Historie",
              cel: (a) => (
                <Button variant="secundair" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>
                  Historie {a.display_name || "apparaat"}
                </Button>
              ),
            },
          ]}
        />
      )}
      {open ? <HistorieVan id={open} toonMac={toonMac} /> : null}
      {pagina.next_cursor && onVolgende ? <Button variant="secundair" onClick={onVolgende}>Volgende pagina</Button> : null}
    </div>
  );
}

export function ApparatenTab({ rol }: { rol: Role | undefined }) {
  const [zoek, setZoek] = useState("");
  const [status, setStatus] = useState("");
  const [sinds, setSinds] = useState("");
  const [cursors, setCursors] = useState<string[]>([]);
  const params = new URLSearchParams({ limit: "50" });
  if (status) params.set("status", status);
  if (sinds) params.set("nieuw_sinds", new Date(`${sinds}T00:00:00`).toISOString());
  const cursor = cursors.at(-1);
  if (cursor) params.set("cursor", cursor);
  return (
    <section aria-labelledby="kop-apparaten" className="flex flex-col gap-3">
      <h2 id="kop-apparaten" className="text-lg font-semibold">Apparaten</h2>
      <p>Een nieuw apparaat heet «Onbekend» tot iemand het herkent. Dat is geen oordeel over het apparaat.</p>
      <div className="flex flex-col items-stretch gap-4 sm:flex-row sm:flex-wrap sm:items-end" role="search" aria-label="Apparaten filteren">
        <label className="flex flex-col gap-1">Zoeken op naam of adres<input type="search" value={zoek} onChange={(e) => setZoek(e.target.value)} className="min-h-touch min-w-touch rounded-md border border-border-strong px-2" /></label>
        <label className="flex flex-col gap-1">Status
          <select value={status} onChange={(e) => { setStatus(e.target.value); setCursors([]); }} className="min-h-touch min-w-touch rounded-md border border-border-strong px-2">
            <option value="">Alle</option><option value="online">Online</option><option value="offline">Offline</option>
          </select>
        </label>
        <label className="flex flex-col gap-1">Nieuw sinds<input type="date" value={sinds} onChange={(e) => { setSinds(e.target.value); setCursors([]); }} className="min-h-touch min-w-touch rounded-md border border-border-strong px-2" /></label>
        {cursors.length ? <Button variant="secundair" onClick={() => setCursors([])}>Terug naar de eerste pagina</Button> : null}
      </div>
      <Lezen<Pagina<Apparaat>> pad={`${BASIS}/apparaten?${params}`} laadtekst="Apparaten laden…">
        {(p) => <ApparatenLijst pagina={p} rol={rol} zoek={zoek} onVolgende={() => p.next_cursor && setCursors([...cursors, p.next_cursor])} />}
      </Lezen>
    </section>
  );
}

// --- DNS en trackerblokkade --------------------------------------------------------------------------------------------
export function UitzonderingPaneel({ onKlaar }: { onKlaar: () => void }) {
  const actie = useAction<Lezing<Voorstel>>();
  const [domein, setDomein] = useState("");
  const [reden, setReden] = useState("");
  const [terug, setTerug] = useState("De uitzondering weer verwijderen.");
  const klaar = domein.trim() && reden.trim() && terug.trim().length >= 10;
  const r = actie.result;
  return (
    <section aria-labelledby="kop-uitzondering" className="rounded-lg border-2 border-border-strong p-4" data-testid="uitzondering-paneel">
      <h3 id="kop-uitzondering" className="font-bold">Uitzondering aanvragen</h3>
      <p>Dit maakt alleen een voorstel bij de Hub. Er verandert niets in AdGuard Home tot het voorstel is goedgekeurd en uitgevoerd.</p>
      <label className="mt-2 flex flex-col gap-1">Domeinnaam<input value={domein} onChange={(e) => setDomein(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2" /></label>
      <label className="mt-2 flex flex-col gap-1">Waarom<input value={reden} onChange={(e) => setReden(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2" /></label>
      <label className="mt-2 flex flex-col gap-1">Terugdraaiplan<input value={terug} onChange={(e) => setTerug(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2" /></label>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant="primair" uit={!klaar} bezig={actie.busy} aria-describedby="uitzondering-reden"
          onClick={() => void actie.run(`${BASIS}/dns/voorstellen`, { body: { rule_kind: "toestaan", pattern: domein, scope: "pilot", reason: reden, rollback_plan: terug, rollback_ttl_s: 86_400 }, variant: domein })}
        >
          Voorstel indienen
        </Button>
        <Button variant="secundair" onClick={onKlaar}>Annuleren</Button>
      </div>
      {!klaar ? <p id="uitzondering-reden" className="mt-1 text-sm">Vul een domeinnaam, een reden en een terugdraaiplan (minstens 10 tekens) in.</p> : null}
      <VoorstelUitkomst lezing={r} fout={actie.error} />
    </section>
  );
}

function VoorstelUitkomst({ lezing, fout }: { lezing: Lezing<Voorstel> | null; fout: HubApiError | null }) {
  if (fout) return <Melding soort="fout" titel="Niet gelukt" role="alert"><p>{fout.message}</p></Melding>;
  if (!lezing) return null;
  if (lezing.status === "niet_beschikbaar") return <Melding soort="nogniet" titel="Nog niet beschikbaar"><p>{lezing.reden}</p></Melding>;
  if (lezing.status === "onbekend") return <Melding soort="onbekend" titel="Onbekend"><p>{redenTekst(lezing.reden)} Er is geen voorstel ingediend.</p></Melding>;
  const v = lezing.resultaat;
  return (
    <Melding soort="info" titel={v.executable === false ? "Tekstadvies (niet uitvoerbaar)" : "Voorstel ingediend, wacht op goedkeuring"} role="status" data-testid="voorstel-uitkomst">
      <p>{v.message_nl}</p>
      <p>Goedkeuring nodig: {v.approval_required ? "ja" : "nee"} · uitgevoerd: {v.applied ? "ja" : "nee"}</p>
    </Melding>
  );
}

export function DnsWeergave({ dns, rol }: { dns: DnsSamenvatting; rol: Role | undefined }) {
  const [paneel, setPaneel] = useState(false);
  const domeinen = (dns.top_blocked_categories?.["domeinen"] ?? {}) as Record<string, number>;
  return (
    <div className="flex flex-col gap-3" data-testid="dns">
      <BronRegel bron={dns.source} naam="AdGuard Home via home-control-hub" />
      <dl className="grid gap-1 sm:grid-cols-[14rem_1fr]">
        <dt>Resolver</dt>
        <dd><StatusBadge view={healthView(dns.resolver.status === "actief" ? "healthy" : dns.resolver.status === "beperkt" ? "degraded" : "unknown")} /></dd>
        <dt>Dekking</dt>
        <dd data-testid="dekking">{DEKKING[dns.coverage] ?? DEKKING.onbekend}</dd>
        <dt>DNS-vragen</dt>
        <dd>{dns.totals ? formatNumber(dns.totals.queries) : "Onbekend (geen meting)"}</dd>
        <dt>Geblokkeerd (trackers en reclame)</dt>
        <dd>{dns.totals ? formatNumber(dns.totals.blocked) : "Onbekend (geen meting)"}</dd>
      </dl>
      {dns.note_nl ? <Melding soort="beperkt" titel="Let op"><p>{dns.note_nl}</p></Melding> : null}
      {Object.keys(domeinen).length ? (
        <div>
          <h3 className="font-semibold">Meest geblokkeerde domeinen</h3>
          <ul>{Object.entries(domeinen).map(([d, n]) => <li key={d}>{d}: {formatNumber(n)}</li>)}</ul>
        </div>
      ) : null}
      <p data-testid="dns-zin">{DNS_NIET_AL_HET_VERKEER}</p>
      {magVoorstellen(rol) ? (
        paneel ? <UitzonderingPaneel onKlaar={() => setPaneel(false)} /> : <Button variant="secundair" onClick={() => setPaneel(true)}>Uitzondering aanvragen</Button>
      ) : null}
    </div>
  );
}

export function DnsTab({ rol }: { rol: Role | undefined }) {
  return (
    <section aria-labelledby="kop-dns" className="flex flex-col gap-3">
      <h2 id="kop-dns" className="text-lg font-semibold">DNS en trackerblokkade</h2>
      <Lezen<DnsSamenvatting> pad={`${BASIS}/dns`} laadtekst="DNS-samenvatting laden…">{(d) => <DnsWeergave dns={d} rol={rol} />}</Lezen>
    </section>
  );
}

// --- Netwerkprestatie -------------------------------------------------------------------------------------------------
export function VerkeerWeergave({ v }: { v: Verkeer }) {
  return (
    <div className="flex flex-col gap-3" data-testid="verkeer">
      <BronRegel bron={v.source} naam="AdGuard Home via home-control-hub" />
      <dl className="grid gap-1 sm:grid-cols-[10rem_1fr]" aria-label="Uitleg van de labels">
        {Object.entries(MEETLABEL).map(([k, m]) => (
          <div key={k} className="contents"><dt><MeetLabel gegeven={{ label: k as Gegeven["label"] }} /></dt><dd>{m.uitleg}</dd></div>
        ))}
      </dl>
      <h3 className="font-semibold">DNS-bestemmingen (hele resolver)</h3>
      <p><MeetLabel gegeven={v.dns} /> {v.dns.toelichting ?? ""}</p>
      {v.dns.bestemmingen?.length ? (
        <ul>{v.dns.bestemmingen.map((b) => <li key={b.domein}><MeetLabel gegeven={b} /> {b.domein}: {formatNumber(b.geblokkeerd)} keer geblokkeerd</li>)}</ul>
      ) : null}
      <h3 className="font-semibold">Per apparaat of app</h3>
      {v.items?.length ? (
        <ul className="flex flex-col gap-2">
          {v.items.map((it, i) => (
            <li key={it.onderwerp.id ?? i}>
              <strong>{it.onderwerp.display_name || it.onderwerp.naam || "Naam onbekend"}</strong>
              <span className="block">Bestemmingen: <MeetLabel gegeven={it.bestemmingen} /></span>
              <span className="block">Bandbreedte: <MeetLabel gegeven={it.bandbreedte} /></span>
            </li>
          ))}
        </ul>
      ) : <p>Geen apparaten bekend.</p>}
      <p data-testid="verkeer-toelichting">{v.toelichting_nl || DNS_NIET_AL_HET_VERKEER}</p>
    </div>
  );
}

export function PrestatieTab() {
  return (
    <section aria-labelledby="kop-prestatie" className="flex flex-col gap-3">
      <h2 id="kop-prestatie" className="text-lg font-semibold">Netwerkprestatie</h2>
      <Lezen<Verkeer> pad={`${BASIS}/verkeer?limit=50`} laadtekst="Verkeersgegevens laden…">{(v) => <VerkeerWeergave v={v} />}</Lezen>
    </section>
  );
}

// --- VPN en tunnels ---------------------------------------------------------------------------------------------------
export function PeersWeergave({ p }: { p: Peers }) {
  return (
    <div className="flex flex-col gap-3" data-testid="vpn">
      <BronRegel bron={p.source} naam="Tailscale via home-control-hub" />
      {p.access_revoked ? <Melding soort="fout" titel="Toegang ingetrokken"><p>De sleutel van home-control-hub voor Tailscale is ingetrokken; alle peers tonen daarom Storing.</p></Melding> : null}
      {p.items?.length ? (
        <ResponsiveList
          items={p.items} label="VPN-peers" testId="peers" sleutel={(x) => x.id}
          kolommen={[
            { kop: "Naam", cel: (x) => x.display_name },
            { kop: "Status", cel: (x) => <MetingStatus status={x.status} observedAt={x.observed_at} /> },
            { kop: "Adres", cel: (x) => (x.tailnet_address ? <span className="font-mono">{x.tailnet_address}</span> : "onbekend") },
            { kop: "Sleutel verloopt", cel: (x) => (x.key_expires_at ? formatDateTime(x.key_expires_at) : "onbekend") },
            { kop: "Gemeten", cel: (x) => formatDateTime(x.observed_at) },
          ]}
        />
      ) : <Melding soort="info" titel="Geen peers"><p>Tailscale meldt geen peers.</p></Melding>}
    </div>
  );
}

export function TunnelsWeergave({ t }: { t: Tunnels }) {
  return (
    <div className="flex flex-col gap-3" data-testid="tunnels">
      <BronRegel bron={t.source} naam="Cloudflared via home-control-hub" />
      {t.items?.length ? t.items.map((x) => (
        <section key={x.id} className="rounded-lg border border-border p-4" aria-label={`Tunnel ${x.id}`}>
          <MetingStatus status={x.status} observedAt={x.observed_at} />
          <p>Certificaat verloopt: {x.cert_expires_at ? formatDateTime(x.cert_expires_at) : "onbekend"} · gemeten {formatDateTime(x.observed_at)}</p>
          {(x.findings ?? []).map((f) => (
            <Melding key={f.doel} soort="fout" titel={`Beheerdoel publiek bereikbaar: ${f.doel_nl}`} data-testid="beheerdoel-waarschuwing">
              <p>{f.uitleg_nl}</p>
            </Melding>
          ))}
        </section>
      )) : <Melding soort="info" titel="Geen tunnels"><p>Cloudflared meldt geen tunnels.</p></Melding>}
    </div>
  );
}

export function VpnTab() {
  return (
    <section aria-labelledby="kop-vpn" className="flex flex-col gap-3">
      <h2 id="kop-vpn" className="text-lg font-semibold">VPN en tunnels</h2>
      <h3 className="font-semibold">VPN (Tailscale)</h3>
      <Lezen<Peers> pad={`${BASIS}/vpn`} laadtekst="VPN-status laden…">{(p) => <PeersWeergave p={p} />}</Lezen>
      <h3 className="font-semibold">Tunnels (Cloudflared)</h3>
      <Lezen<Tunnels> pad={`${BASIS}/tunnels`} laadtekst="Tunnelstatus laden…">{(t) => <TunnelsWeergave t={t} />}</Lezen>
    </section>
  );
}

// --- Verdachte signalen en firewall-voorstel --------------------------------------------------------------------------
function bewijsRegel(b: Record<string, unknown>): string {
  return Object.entries(b)
    .filter(([, v]) => ["string", "number", "boolean"].includes(typeof v))
    .map(([k, v]) => `${k.replaceAll("_", " ")}: ${String(v)}`)
    .join(" · ");
}

export function MaatregelPaneel({ bevinding, onKlaar }: { bevinding: Bevinding; onKlaar: () => void }) {
  const actie = useAction<Lezing<Voorstel>>();
  const [maatregel, setMaatregel] = useState("firewall");
  const [reden, setReden] = useState("");
  const [terug, setTerug] = useState("De maatregel weer intrekken.");
  const klaar = reden.trim() && terug.trim().length >= 10;
  return (
    <section aria-labelledby={`kop-maatregel-${bevinding.id}`} className="rounded-lg border-2 border-border-strong p-4" data-testid="maatregel-paneel">
      <h4 id={`kop-maatregel-${bevinding.id}`} className="font-bold">Maatregel voorstellen</h4>
      <p>Een maatregel is altijd een voorstel dat iemand moet goedkeuren. Zonder bron die het kan uitvoeren (zoals bij de firewall) wordt het tekstadvies; de Hub voert hier nooit zelf iets uit.</p>
      <label className="mt-2 flex flex-col gap-1">Soort maatregel
        <select value={maatregel} onChange={(e) => setMaatregel(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2">
          <option value="firewall">Firewallregel (tekstadvies als er geen bron is)</option>
          <option value="dns_regel">DNS-regel</option>
          <option value="apparaat_blokkeren">Apparaat blokkeren</option>
        </select>
      </label>
      <label className="mt-2 flex flex-col gap-1">Waarom<input value={reden} onChange={(e) => setReden(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2" /></label>
      <label className="mt-2 flex flex-col gap-1">Terugdraaiplan<input value={terug} onChange={(e) => setTerug(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2" /></label>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          variant="primair" uit={!klaar} bezig={actie.busy} aria-describedby={`maatregel-reden-${bevinding.id}`}
          onClick={() => void actie.run(`${BASIS}/bevindingen/${bevinding.id}/voorstellen`, { body: { maatregel, reason: reden, rollback_plan: terug, rollback_ttl_s: 86_400 }, variant: maatregel })}
        >
          Voorstel indienen
        </Button>
        <Button variant="secundair" onClick={onKlaar}>Annuleren</Button>
      </div>
      {!klaar ? <p id={`maatregel-reden-${bevinding.id}`} className="mt-1 text-sm">Vul een reden en een terugdraaiplan (minstens 10 tekens) in.</p> : null}
      <VoorstelUitkomst lezing={actie.result} fout={actie.error} />
    </section>
  );
}

export function BevindingKaart({ b, rol, onGewijzigd }: { b: Bevinding; rol: Role | undefined; onGewijzigd?: () => void }) {
  const [paneel, setPaneel] = useState(false);
  const markeer = useAction<Lezing<Bevinding>>();
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-border p-4" aria-labelledby={`bev-${b.id}`} data-testid={`bevinding-${b.id}`}>
      <h3 id={`bev-${b.id}`} className="font-semibold">{CATEGORIE[b.categorie] ?? "Overig signaal"}</h3>
      <div className="flex flex-wrap gap-2">
        <ErnstLabel ernst={b.ernst} />
        <ZekerheidLabel zekerheid={zekerheidVan(b.zekerheid)} />
        <span className="font-semibold" data-testid="markering">{MARKERING[b.status]}</span>
      </div>
      <p>{b.uitleg_nl}</p>
      <details>
        <summary className="min-h-touch cursor-pointer">Bewijs ({b.bewijs?.length ?? 0})</summary>
        <ul data-testid="bewijs">{(b.bewijs ?? []).map((x, i) => <li key={i}>{bewijsRegel(x)}</li>)}</ul>
      </details>
      <p className="text-sm">Gezien op {formatDateTime(b.created_at)} · bijgewerkt {formatDateTime(b.updated_at)}</p>
      {markeer.error ? <Melding soort="fout" titel="Niet gelukt" role="alert"><p>{markeer.error.message}</p></Melding> : null}
      {markeer.result && markeer.result.status !== "ok" ? (
        <Melding soort="onbekend" titel="Onbekend"><p>{markeer.result.status === "onbekend" ? redenTekst(markeer.result.reden) : markeer.result.reden} De markering is niet opgeslagen.</p></Melding>
      ) : null}
      {magVoorstellen(rol) ? (
        <div className="flex flex-wrap gap-2" data-testid="bevinding-acties">
          {(["bevestigd", "onterecht", "opgelost"] as const).map((s) => (
            <Button key={s} variant="secundair" uit={b.status === s} bezig={markeer.busy}
              onClick={async () => { const r = await markeer.run(`${BASIS}/bevindingen/${b.id}/markering`, { body: { status: s }, variant: s }); if (r?.status === "ok") onGewijzigd?.(); }}>
              Markeer als {MARKERING[s].toLowerCase()}
            </Button>
          ))}
          {paneel ? null : <Button variant="primair" onClick={() => setPaneel(true)}>Maatregel voorstellen</Button>}
        </div>
      ) : null}
      {paneel ? <MaatregelPaneel bevinding={b} onKlaar={() => setPaneel(false)} /> : null}
    </section>
  );
}

export function SignalenTab({ rol }: { rol: Role | undefined }) {
  const [status, setStatus] = useState("open");
  const pad = `${BASIS}/bevindingen?limit=50${status ? `&status=${status}` : ""}`;
  return (
    <section aria-labelledby="kop-signalen" className="flex flex-col gap-3">
      <h2 id="kop-signalen" className="text-lg font-semibold">Verdachte signalen en firewall-voorstel</h2>
      <p>Elk signaal toont het bewijs, de ernst en hoe zeker de regel is. Een maatregel is altijd een voorstel met goedkeuring.</p>
      <label className="flex w-fit flex-col gap-1">Markering
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="min-h-touch rounded-md border border-border-strong px-2">
          <option value="open">Open</option><option value="bevestigd">Bevestigd</option><option value="onterecht">Onterecht</option><option value="opgelost">Opgelost</option><option value="">Alle</option>
        </select>
      </label>
      <Lezen<Pagina<Bevinding>> pad={pad} laadtekst="Signalen laden…">
        {(p, herlaad) => p.items?.length ? (
          <div className="flex flex-col gap-3">{p.items.map((b) => <BevindingKaart key={b.id} b={b} rol={rol} onGewijzigd={herlaad} />)}</div>
        ) : <Melding soort="info" titel="Geen signalen" data-testid="geen-signalen"><p>Er zijn geen signalen met deze markering.</p></Melding>}
      </Lezen>
    </section>
  );
}

// --- Rechten ----------------------------------------------------------------------------------------------------------
const RECHTEN: [string, Record<Role, boolean>][] = [
  ["Apparaten, DNS, prestatie, VPN en signalen bekijken", { admin: true, operator: true, viewer: true, kind: false }],
  ["Volledig MAC- en tailnet-adres zien", { admin: true, operator: true, viewer: false, kind: false }],
  ["Uitzondering aanvragen (voorstel)", { admin: true, operator: true, viewer: false, kind: false }],
  ["Signaal markeren", { admin: true, operator: true, viewer: false, kind: false }],
  ["Maatregel of firewallregel voorstellen", { admin: true, operator: true, viewer: false, kind: false }],
  ["Iets direct uitvoeren op router, DNS of firewall", { admin: false, operator: false, viewer: false, kind: false }],
];

export function RechtenTab({ rol }: { rol: Role | undefined }) {
  const rollen: Role[] = ["admin", "operator", "viewer", "kind"];
  return (
    <section aria-labelledby="kop-rechten" className="flex flex-col gap-3" data-testid="rechten">
      <h2 id="kop-rechten" className="text-lg font-semibold">Rechten</h2>
      <p>Jouw rol: <strong>{rol ? ROLE_LABEL[rol] : "onbekend"}</strong>. Niemand voert vanuit dit scherm direct iets uit: wijzigen gaat altijd via een voorstel met goedkeuring.</p>
      <ResponsiveList
        items={RECHTEN} label="Rechten per rol" testId="rechtenmatrix" sleutel={(r) => r[0]} tabelVanaf={768}
        kolommen={[{ kop: "Handeling", cel: (r) => r[0] }, ...rollen.map((x) => ({ kop: ROLE_LABEL[x], cel: (r: (typeof RECHTEN)[number]) => (r[1][x] ? "Ja" : "Nee") }))]}
      />
    </section>
  );
}

export const TABS = [
  ["apparaten", "Apparaten"],
  ["dns", "DNS en trackers"],
  ["prestatie", "Netwerkprestatie"],
  ["vpn", "VPN en tunnels"],
  ["signalen", "Verdachte signalen"],
  ["rechten", "Rechten"],
] as const;

export function NetwerkScreen() {
  const rol = useRole();
  return (
    <>
      <PageHeader
        title="Netwerk"
        intro="Apparaten, DNS en trackerblokkade, prestatie, VPN en tunnels en verdachte signalen uit home-control-hub. Dit scherm wijzigt niets: uitzonderingen en maatregelen zijn voorstellen die iemand goedkeurt."
      />
      {!magVoorstellen(rol) ? <RolMelding>Je kunt alles bekijken, zonder volledige MAC-adressen. Uitzonderingen aanvragen, markeren en maatregelen voorstellen is voor operators en beheerders.</RolMelding> : null}
      <Tabs defaultValue="apparaten">
        <TabsList aria-label="Onderdelen van Netwerk">
          {TABS.map(([k, t]) => <TabsTrigger key={k} value={k}>{t}</TabsTrigger>)}
        </TabsList>
        <TabsContent value="apparaten"><ApparatenTab rol={rol} /></TabsContent>
        <TabsContent value="dns"><DnsTab rol={rol} /></TabsContent>
        <TabsContent value="prestatie"><PrestatieTab /></TabsContent>
        <TabsContent value="vpn"><VpnTab /></TabsContent>
        <TabsContent value="signalen"><SignalenTab rol={rol} /></TabsContent>
        <TabsContent value="rechten"><RechtenTab rol={rol} /></TabsContent>
      </Tabs>
    </>
  );
}
