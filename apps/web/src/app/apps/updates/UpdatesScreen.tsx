"use client";

import Link from "next/link";
import { useEffect } from "react";
import { ActiePreview, DiffWeergave, RisicoBadge } from "@/components/ActiePreview";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { RolMelding } from "@/components/RolMelding";
import { SERVER_SUBNAV, Subnav } from "@/components/Subnav";
import { Button } from "@/components/ui/button";
import type { ActieVerzoek } from "@/lib/acties";
import { APP_DOEL, terugzetPunten } from "@/lib/appbeheer";
import type { CatalogList } from "@/lib/catalog";
import { HubApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { hasRole, ROLE_LABEL, useRole } from "@/lib/session";
import { useAction } from "@/lib/use-action";
import { useApi } from "@/lib/use-api";
import type { Role } from "@/lib/types";

/** Vormen van `GET /api/v1/updatecentrum/apps` en `/apps/{app}` (hub.updatecentrum, S-P5-52). */
export interface Beschikbaar {
  versie: string;
  versieverschil: string;
  samenvatting: string | null;
  schema_change: "ja" | "nee" | "onbekend";
  verwachte_onderbreking_s: number | string;
  herkomst: { image: string | null; digest: string | null; bron_commit: string | null; manifest_sha256: string | null };
}
export interface Versiestand {
  status: "onbekend" | "geen_aanbod" | "geen_updates" | "update_beschikbaar";
  reden: string | null;
  geinstalleerd: { tag: string | null; digest: string | null };
  bron: string;
  beschikbaar: Beschikbaar | null;
}
interface ActieStand { toegestaan: boolean; reden: string | null; code: string | null }
export interface UpdateRij {
  app: string;
  naam: string;
  versie: Versiestand;
  acties: Record<"app.update" | "app.rollback", ActieStand>;
  beschermd: boolean;
}
export interface Herstelpunt { id: string; gemaakt_op: string; snapshot: string | null; db_export: string | null; status: string; reden: string | null; telt: boolean }
export interface BeleidRegel { risk_class: string; goedkeuring_nodig: boolean; requires_backup: boolean; blokkades: { id: string; code: string; reden: string }[] }
export interface UpdateDetail extends UpdateRij { herstelpunten: Herstelpunt[]; beleid: Record<"app.update" | "app.rollback", BeleidRegel> }
export interface Herstelplan { stappen: string[]; dataset_snapshot: { snapshot: string | null; telt: boolean; verlopen: boolean }[]; database_export: string[]; herstelpunt_beschikbaar: boolean }
/** Stand van het terugzetplan (`POST .../terugzetplan`): alleen `toegestaan` toont de knop "Vorige versie". */
export type Terugzet = { stand: "laden" } | { stand: "toegestaan" } | { stand: "geweigerd"; schema: string; plan: Herstelplan | null; reden: string } | { stand: "fout"; fout: unknown };

const CATALOGUS_REDEN: Record<string, string> = {
  catalogus_niet_gelezen: "De Hub heeft de catalogus nog niet kunnen lezen.",
  versies_niet_vergelijkbaar: "De versies van deze app zijn niet met elkaar te vergelijken.",
  niet_gekoppeld: "Deze app staat niet in de catalogus van appstore-en-fork.",
};
const SCHEMA: Record<string, string> = { ja: "ja, de database verandert", nee: "nee", onbekend: "onbekend" };
const VERSIE_RE = /^\d{1,6}(\.\d{1,6}){1,3}$/;

export const redenOnbekend = (r: string | null) => (r && CATALOGUS_REDEN[r]) || `De catalogus van appstore-en-fork is niet bereikbaar of niet gelezen${r ? ` (${r})` : ""}.`;
export const onderbreking = (v: number | string) => (typeof v === "number" ? `ongeveer ${v} seconden` : "onbekend");

/** De body van `POST /api/v1/actions` voor een voorstel (target en parameters zoals het beleid ze eist). */
export const voorstelBody = (app: string, actie: "app.update" | "app.rollback", parameters: Record<string, unknown>) =>
  ({ action_id: actie, target: APP_DOEL(app), parameters, reason: `Hub updatecentrum: ${actie}` });

/** Alleen een catalogusapp krijgt `catalog_version`; voor een Custom App kent de Hub geen goedgekeurd doel (zoals `updateDoel`). */
export const GEEN_DOEL_UPDATE = "Bijwerken via de Hub kan alleen voor een catalogusapp; voor deze app kent de Hub nog geen goedgekeurde doelversie.";
export const GEEN_DOEL_TERUGZETTEN = "Terugzetten naar een eerdere versie kan pas zodra er een eerdere update-actie via de Hub is uitgevoerd of een eerdere catalogusversie bekend is.";
export const updateParameters = (d: UpdateDetail, wijze: string | undefined) =>
  wijze === "catalog_app" && d.versie.beschikbaar ? { catalog_version: d.versie.beschikbaar.versie } : null;

/** Waarom "Bijwerken" uit staat; leeg = bruikbaar. De server weigert daarna nogmaals. */
export function updateRedenen(d: UpdateDetail, wijze?: string): string[] {
  const r: string[] = [];
  if (wijze !== "catalog_app") r.push(GEEN_DOEL_UPDATE);
  const b = d.versie.beschikbaar;
  if (d.versie.status !== "update_beschikbaar" || !b) r.push("Er is geen update aangeboden.");
  else if (!VERSIE_RE.test(b.versie)) r.push("De doelversie heeft geen vaste versienummering; bijwerken kan nog niet via de Hub.");
  if (!d.herstelpunten.some((p) => p.telt)) r.push("Er is geen geverifieerd, recent herstelpunt (snapshot en database-export).");
  r.push(...d.beleid["app.update"].blokkades.map((x) => x.reden));
  return r;
}

export function Herstelpunten({ punten }: { punten: Herstelpunt[] }) {
  const goed = punten.find((p) => p.telt);
  if (goed) return <p data-testid="herstelpunt">Herstelpunt geverifieerd, van {formatDateTime(goed.gemaakt_op)}.</p>;
  return <p data-testid="herstelpunt">{punten.length ? "Herstelpunt verlopen of niet geverifieerd." : "Geen herstelpunt."}</p>;
}

function Terugzetten({ d, rol, terugzet, onVorige, bezig, heeftDoel }: { d: UpdateDetail; rol: Role | undefined; terugzet: Terugzet; onVorige: () => void; bezig: boolean; heeftDoel: boolean }) {
  if (terugzet.stand === "laden") return <Loading text="Terugzetplan controleren…" regels={1} />;
  if (terugzet.stand === "fout") return <ErrorPanel error={terugzet.fout} title="Terugzetplan ophalen mislukt" alert={false} />;
  if (terugzet.stand === "geweigerd") {
    const p = terugzet.plan;
    return (
      <Melding soort="gate" titel="Terugzetten met alleen de vorige versie is geblokkeerd" data-testid="terugzetten-geblokkeerd">
        <p>{terugzet.reden}</p>
        <p>Schemaverandering: {SCHEMA[terugzet.schema] ?? "onbekend"}.</p>
        {p ? (
          <div data-testid="herstelplan">
            <p className="font-semibold">Herstelplan (dataset en database)</p>
            <ol className="list-decimal pl-6">{p.stappen.map((s, i) => <li key={`${s}-${i}`}>{s}</li>)}</ol>
            <p>Dataset-snapshot: {p.dataset_snapshot.length ? p.dataset_snapshot.map((s) => `${s.snapshot ?? "onbekend"}${s.telt ? "" : " (verlopen)"}`).join(", ") : "geen"}.</p>
            <p>Database-export: {p.database_export.length ? p.database_export.join(", ") : "geen"}.</p>
            {!p.herstelpunt_beschikbaar && <p>Er is nu geen bruikbaar herstelpunt.</p>}
          </div>
        ) : null}
      </Melding>
    );
  }
  if (!hasRole(rol, "operator")) return null;
  const blokkades = d.beleid["app.rollback"].blokkades;
  if (blokkades.length) {
    return (
      <Melding soort="gate" titel="Terugzetten is door het beleid geblokkeerd" data-testid="terugzetten-beleid">
        <ul className="list-disc pl-6">{blokkades.map((b, i) => <li key={`${b.reden}-${i}`}>{b.reden}</li>)}</ul>
      </Melding>
    );
  }
  if (!heeftDoel) return <p data-testid="terugzetten-geen-doel">{GEEN_DOEL_TERUGZETTEN}</p>;
  return (
    <div className="flex flex-col gap-1">
      <p>Het schema is verenigbaar: terugzetten naar de vorige versie opent eerst een voorstel met preview. Er gebeurt nog niets.</p>
      <div><Button bezig={bezig} onClick={onVorige} data-testid="vorige-versie">Vorige versie</Button></div>
    </div>
  );
}

/** Detail van één app: versieverschil, risico, onderbreking, herstelpunt en de twee knoppen met hun poorten. Zuiver op props. */
export function AppUpdate({ d, rol, terugzet, voorstel, onBijwerken, onVorige, bezig, fout, wijze, heeftDoel }: {
  wijze?: string; heeftDoel: boolean; d: UpdateDetail; rol: Role | undefined; terugzet: Terugzet; voorstel: ActieVerzoek | null; onBijwerken: () => void; onVorige: () => void; bezig: boolean; fout?: unknown;
}) {
  const stand = d.versie;
  const b = stand.beschikbaar;
  const operator = hasRole(rol, "operator");
  const redenen = updateRedenen(d, wijze);
  const uit = redenen.length > 0;
  return (
    <article className="flex min-w-0 flex-col gap-3 rounded-lg border-2 border-border bg-card p-4" aria-labelledby={`upd-${d.app}`} data-testid="update-app" data-app={d.app}>
      <h2 id={`upd-${d.app}`} className="text-lg">{d.naam}</h2>
      <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[max-content_1fr]">
        <dt className="font-semibold">Huidige versie</dt>
        <dd>{stand.geinstalleerd.tag ?? "onbekend"}</dd>
        <dt className="font-semibold">Nieuwe versie</dt>
        <dd>{stand.status === "update_beschikbaar" && b ? b.versie : stand.status === "onbekend" ? "onbekend" : "geen update"}</dd>
        <dt className="font-semibold">Risicoklasse</dt>
        <dd><RisicoBadge klasse={d.beleid["app.update"].risk_class} /></dd>
        <dt className="font-semibold">Verwachte onderbreking</dt>
        <dd>{b ? onderbreking(b.verwachte_onderbreking_s) : "onbekend"}</dd>
        <dt className="font-semibold">Herkomst</dt>
        <dd>{b?.herkomst.image ? <code className="break-all">{b.herkomst.image}</code> : "onbekend"}{b?.herkomst.bron_commit ? <> · bron <code>{b.herkomst.bron_commit.slice(0, 12)}</code></> : null}</dd>
        <dt className="font-semibold">Herstelpunt</dt>
        <dd><Herstelpunten punten={d.herstelpunten} /></dd>
      </dl>

      {d.beschermd ? (
        <Melding soort="info" titel="Beschermde app" data-testid="beschermd">
          <p>Deze app blijft beschermd: bijwerken en terugzetten gaan hier niet via de Hub, zodat je kijkgeschiedenis en afspelen beschikbaar blijven.</p>
          <ul className="list-disc pl-6">{[...new Set(Object.values(d.acties).map((a) => a.reden).filter(Boolean))].map((r, i) => <li key={`${r}-${i}`}>{r}</li>)}</ul>
        </Melding>
      ) : stand.status === "onbekend" ? (
        <Melding soort="onbekend" titel="Updatestand onbekend" data-testid="catalogus-onbekend"><p>{redenOnbekend(stand.reden)}</p></Melding>
      ) : (
        <>
          {stand.status === "geen_aanbod" && <p>Deze versie is door de catalogus afgekeurd en wordt niet aangeboden.</p>}
          {b && (
            <div className="flex flex-col gap-2">
              <DiffWeergave regels={[{ soort: "gewijzigd", veld: "Versie", was: stand.geinstalleerd.tag ?? "onbekend", wordt: b.versie }]} />
              <p>{b.samenvatting ?? "De catalogus geeft geen lijst met nieuwe functies."}</p>
              <p>Schemaverandering: {SCHEMA[b.schema_change]}.</p>
            </div>
          )}
          {!operator ? (
            <RolMelding>Je kijkt als {ROLE_LABEL[rol ?? "viewer"]}: bijwerken en terugzetten kan pas vanaf de rol operator.</RolMelding>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="flex flex-col gap-1">
                <div>
                  <Button variant="primair" uit={uit} bezig={bezig} aria-describedby={uit ? `reden-${d.app}` : undefined} onClick={onBijwerken} data-testid="bijwerken">Bijwerken</Button>
                </div>
                {uit && (
                  <ul id={`reden-${d.app}`} className="list-disc pl-6" data-testid="bijwerken-reden">{redenen.map((r, i) => <li key={`${r}-${i}`}>{r}</li>)}</ul>
                )}
              </div>
              <Terugzetten d={d} rol={rol} terugzet={terugzet} onVorige={onVorige} bezig={bezig} heeftDoel={heeftDoel} />
            </div>
          )}
        </>
      )}
      {fout ? <ErrorPanel error={fout} title="Voorstel maken mislukt" /> : null}
      {voorstel ? (
        <div className="flex flex-col gap-2">
          <ActiePreview v={voorstel} kop="h3" />
          <p><Link href={`/goedkeuringen/${voorstel.request_id}`}>Open het voorstel om te bevestigen</Link></p>
        </div>
      ) : null}
    </article>
  );
}

function AppRij({ rij, rol, wijze }: { rij: UpdateRij; rol: Role | undefined; wijze: string | undefined }) {
  const detail = useApi<UpdateDetail>(`/api/v1/updatecentrum/apps/${encodeURIComponent(rij.app)}`);
  const operator = hasRole(rol, "operator");
  const uitgevoerd = useApi<{ items: ActieVerzoek[] }>(operator && !rij.beschermd ? "/api/v1/actions?action_id=app.update&status=uitgevoerd&limit=50" : null);
  const herstelVan = uitgevoerd.data && !uitgevoerd.stale ? terugzetPunten(uitgevoerd.data.items, rij.app)[0]?.request_id : undefined;
  const plan = useAction<unknown>();
  const voorstel = useAction<ActieVerzoek>();
  const toetsbaar = operator && !rij.beschermd;
  const { run } = plan;
  useEffect(() => {
    if (toetsbaar) void run(`/api/v1/updatecentrum/apps/${encodeURIComponent(rij.app)}/terugzetplan`, { body: {} });
  }, [toetsbaar, run, rij.app]);
  const e = plan.error;
  const terugzet: Terugzet = e
    ? e.code === "terugzetten_alleen_tag_geweigerd"
      ? { stand: "geweigerd", schema: String(e.details.schema_change ?? "onbekend"), plan: (e.details.herstelplan as Herstelplan | undefined) ?? null, reden: e.message }
      : { stand: "fout", fout: e }
    : plan.result ? { stand: "toegestaan" } : { stand: "laden" };
  if (detail.error && !detail.data) return <ErrorPanel error={detail.error} title={`Updatestand van ${rij.naam} ophalen mislukt`} onRetry={() => void detail.reload()} alert={false} />;
  if (!detail.data) return <Loading text={`Updatestand van ${rij.naam} laden…`} />;
  const stel = (actie: "app.update" | "app.rollback", parameters: Record<string, unknown>) => void voorstel.run("/api/v1/actions", { body: voorstelBody(rij.app, actie, parameters), variant: actie });
  return (
    <AppUpdate
      d={detail.data}
      rol={rol}
      terugzet={terugzet}
      voorstel={voorstel.result}
      bezig={voorstel.busy}
      fout={voorstel.error}
      wijze={wijze}
      heeftDoel={Boolean(herstelVan)}
      onBijwerken={() => { const p = detail.data && updateParameters(detail.data, wijze); if (p) stel("app.update", p); }}
      onVorige={() => { if (herstelVan) stel("app.rollback", { herstel_van: herstelVan }); }}
    />
  );
}

export function UpdatesScreen() {
  const rol = useRole();
  const lijst = useApi<{ items: UpdateRij[]; observed_at: string }>("/api/v1/updatecentrum/apps", 300_000);
  const catalogus = useApi<CatalogList>("/api/v1/apps?limit=100", 300_000);
  const wijzen = new Map((catalogus.data?.items ?? []).map((a) => [a.runtime_id, a.installatiewijze]));
  const err = lijst.error instanceof HubApiError ? lijst.error : null;
  return (
    <>
      <PageHeader
        title="Updates"
        kruimel={[{ label: "Server", href: "/server" }, { label: "Apps", href: "/apps" }, { label: "Updates" }]}
        intro="Per app de huidige en de nieuwe versie, het risico, de verwachte onderbreking en of er een herstelpunt is. Bijwerken en terugzetten openen altijd eerst een voorstel."
        meta={lijst.data ? `Bijgewerkt ${formatDateTime(lijst.data.observed_at)}` : undefined}
      />
      <Subnav items={SERVER_SUBNAV} label="Server" />
      <div className="flex flex-col gap-4" data-testid="updates">
        {err && !lijst.data ? (
          <ErrorPanel error={err} title="Updates ophalen mislukt" onRetry={() => void lijst.reload()} />
        ) : !lijst.data ? (
          <Loading text="Updates laden…" />
        ) : lijst.data.items.length === 0 ? (
          <Melding soort="info" titel="Geen apps in de catalogus" data-testid="updates-leeg"><p>Er zijn nog geen apps om bij te werken. Vernieuw eerst de inventaris.</p></Melding>
        ) : (
          lijst.data.items.map((r) => <AppRij key={r.app} rij={r} rol={rol} wijze={wijzen.get(r.app)} />)
        )}
      </div>
    </>
  );
}
