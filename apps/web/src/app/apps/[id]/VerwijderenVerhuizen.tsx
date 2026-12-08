"use client";

import { ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import type { HubApiError } from "@/lib/api";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { Button } from "@/components/ui/button";
import { vasteFout } from "@/lib/acties";
import { APP_DOEL, EMBY_ZIN } from "@/lib/appbeheer";
import type { CatalogDetail } from "@/lib/catalog";
import { aantal } from "@/lib/format";
import { hasRole, useRole } from "@/lib/session";
import { useAction } from "@/lib/use-action";
import { useApi } from "@/lib/use-api";
import { isUuid } from "@/lib/uuid";
import { bevestigingKlopt, GROOTTE, isBeschermd, verwijderbaar, type PlanLezing, type Verhuisplan, type Verwijderplan } from "@/lib/verwijderen";

const PLANNER_REDEN: Record<string, string> = {
  planner_niet_gekoppeld: "De planner (jelly-leon-platform) is niet gekoppeld aan de Hub.",
  planner_niet_bereikbaar: "De planner is nu niet bereikbaar.",
  planner_niet_beschikbaar: "De planner geeft nu geen bruikbaar plan.",
};

export function PlannerOnbekend({ reden, detail }: { reden: string; detail?: string }) {
  return (
    <Melding soort="onbekend" titel="Plan onbekend" data-testid="planner-onbekend">
      <p>{PLANNER_REDEN[reden] ?? "Het plan is nu niet te lezen."} Er is geen plan, dus ook geen knop om te verwijderen. Probeer het later opnieuw.</p>
      <p className="text-sm">Code <code>{reden}</code>{detail ? <> · <code>{detail}</code></> : null}</p>
    </Melding>
  );
}

/** Beschermde app: alleen uitleg, geen knop (harde eis). */
export function BeschermdUitleg({ reden, emby }: { reden: string; emby: boolean }) {
  return (
    <Melding soort="info" icon={ShieldCheck} titel="Beschermde app" data-testid="verwijderen-beschermd">
      {emby ? <p className="font-semibold">{EMBY_ZIN}</p> : null}
      <p>{reden}</p>
      <p>Verwijderen en verhuizen staat voor deze app niet in de Hub.</p>
    </Melding>
  );
}

/** Stap 1: wat verdwijnt (alleen de app) en wat blijft (alle data, bij naam). */
export function VerwijderPlanKaart({ app, plan, kanKiezen, onVolgende }: { app: CatalogDetail; plan: Verwijderplan; kanKiezen: boolean; onVolgende: () => void }) {
  const klaar = verwijderbaar(plan);
  return (
    <section className="card stack" aria-labelledby="verwijderplan-kop" data-testid="verwijderplan">
      <h3 id="verwijderplan-kop" className="text-lg font-bold">Verwijderen · stap 1 van 2: controleer het plan</h3>
      <div>
        <h4 className="font-semibold">Wordt verwijderd</h4>
        <ul className="list-disc pl-6" data-testid="wordt-verwijderd">
          {plan.wordt_verwijderd.map((x) => <li key={x.naam}>De app <code>{x.naam}</code> (alleen de container)</li>)}
        </ul>
      </div>
      <div>
        <h4 className="font-semibold">Blijft bewaard</h4>
        <ul className="list-disc pl-6" data-testid="blijft-bewaard">
          <li>De configuratie van de app</li>
          {plan.blijft_bewaard === null ? <li>Welke datasets blijven staan is onbekend.</li>
            : plan.blijft_bewaard.length ? plan.blijft_bewaard.map((d) => <li key={d}>Dataset <code>{d}</code></li>)
              : <li>Geen dataset gevonden in de inventaris.</li>}
        </ul>
      </div>
      <p className="text-sm" data-testid="data-apart">Data verwijderen is een aparte actie met het hoogste risico en zit niet in deze stroom. Dit scherm heeft daar geen knop of keuze voor.</p>
      {plan.blokkades.length > 0 && (
        <Melding soort="beperkt" titel="Verwijderen is geblokkeerd" data-testid="verwijderen-geblokkeerd">
          <ul className="list-disc pl-6">{plan.blokkades.map((b) => <li key={b.code}>{b.melding_nl || b.code}</li>)}</ul>
        </Melding>
      )}
      {klaar && kanKiezen
        ? <Button className="self-start" variant="gevaar" onClick={onVolgende} data-testid="verwijderen-doorgaan">Verwijderen…<span className="sr-only">: {app.titel}</span></Button>
        : null}
    </section>
  );
}

/** Stap 2: de exacte appnaam; tot die klopt is de definitieve knop uit (aria-disabled, V-065). */
export function BevestigStap({ naam, invoer, onInvoer, onBevestig, bezig }: { naam: string; invoer: string; onInvoer: (v: string) => void; onBevestig: () => void; bezig?: boolean }) {
  const klopt = bevestigingKlopt(naam, invoer);
  return (
    <section className="card stack" aria-labelledby="bevestig-kop" data-testid="verwijderen-bevestigen">
      <h3 id="bevestig-kop" className="text-lg font-bold">Verwijderen · stap 2 van 2: typ de appnaam</h3>
      <label htmlFor="bevestig-naam">Typ <code>{naam}</code> om te bevestigen</label>
      <input id="bevestig-naam" type="text" autoComplete="off" autoCapitalize="none" spellCheck={false} value={invoer} onChange={(e) => onInvoer(e.target.value)} aria-describedby="bevestig-uitleg" />
      <p id="bevestig-uitleg" className="text-sm">Hierna volgt een voorstel dat een beheerder apart goedkeurt. Er wordt nu nog niets verwijderd.</p>
      <Button className="self-start" variant="gevaar" uit={!klopt} bezig={bezig} aria-describedby="bevestig-uitleg" onClick={onBevestig} data-testid="verwijderen-definitief">Verwijder de app (voorstel maken)</Button>
    </section>
  );
}

export function Herstelkaart({ plan }: { plan: Verwijderplan }) {
  const k = plan.herstelkaart;
  return (
    <section className="card stack" aria-labelledby="herstelkaart-kop" data-testid="herstelkaart">
      <h3 id="herstelkaart-kop" className="text-lg font-bold">Herstelkaart</h3>
      <dl className="kv">
        <dt>Waar de data staat</dt>
        <dd>{plan.blijft_bewaard === null ? "Onbekend" : plan.blijft_bewaard.length ? plan.blijft_bewaard.map((d) => <code key={d} className="block">{d}</code>) : "Geen dataset gevonden"}</dd>
        <dt>Herstelpunt</dt>
        <dd>{k ? `Gemaakt ${k.gemaakt_op ?? "op een onbekend moment"}${k.rpo_uren != null ? `, geldig binnen ${aantal(k.rpo_uren, "uur", "uur")}` : ""}` : "Geen bevestigd herstelpunt: verwijderen kan niet."}</dd>
        <dt>Zo komt de app terug</dt>
        <dd>{k ? <>Installeer <code>{k.catalogus_app ?? "de app"}</code>{k.versie ? ` ${k.versie}` : ""} opnieuw via de Hub of de TrueNAS-web-UI, met dezelfde datasets. {k.instructie_nl}</> : "Opnieuw installeren met dezelfde datasets, via de Hub of de TrueNAS-web-UI."}</dd>
      </dl>
    </section>
  );
}

export function VerhuisPlanKaart({ plan }: { plan: Verhuisplan }) {
  return (
    <section className="card stack" aria-labelledby="verhuisplan-kop" data-testid="verhuisplan" data-status={plan.status}>
      <h3 id="verhuisplan-kop" className="text-lg font-bold">Verhuizen naar een andere host</h3>
      <p>Dit plan voert niets uit en raakt de andere host niet: je doet de stappen zelf. De bron-app en haar datasets blijven in gebruik.</p>
      {plan.status !== "beschikbaar" && (
        <Melding soort="beperkt" titel={plan.status === "geblokkeerd" ? "Verhuizen is geblokkeerd" : "Laten staan"} data-testid="verhuis-geblokkeerd">
          <p>{plan.melding_nl ?? plan.reden ?? "Er is geen verhuisplan."}</p>
        </Melding>
      )}
      {plan.status === "beschikbaar" && (
        <>
          <ol className="list-decimal pl-6" data-testid="verhuisstappen">{plan.stappen.map((s, i) => <li key={i}>{s}</li>)}</ol>
          {plan.datasets.length > 0 && <ul className="list-disc pl-6" aria-label="Datasets per rol">{plan.datasets.map((d) => <li key={d.rol}>{d.rol} ({d.soort}, {GROOTTE(d.grootte_bytes)})</li>)}</ul>}
          {plan.geheimen.length > 0 && <p data-testid="verhuis-geheimen">Geheimen die je zelf opnieuw invoert (alleen de namen): {plan.geheimen.map((g) => <code key={g.naam} className="mr-2">{g.naam}</code>)}</p>}
          {plan.opnieuw_kiezen.length > 0 && <p>Op de doelhost kies je opnieuw: {plan.opnieuw_kiezen.join(", ")}.</p>}
          {plan.herstelkaart && (
            <div data-testid="omkeerbaar">
              <p className="font-semibold">Terugweg</p>
              <p>{plan.herstelkaart.bron}</p>
              <p>{plan.herstelkaart.terugweg}</p>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function Of<T>({ lezing, error, reload, toon }: { lezing: PlanLezing<T> | undefined; error: HubApiError | undefined; reload: () => void; toon: (p: T) => ReactNode }) {
  if (error) return <ErrorPanel vast={vasteFout} title="Plan ophalen mislukt" error={error} onRetry={reload} alert={false} />;
  if (!lezing) return <Loading text="Plan laden…" regels={2} />;
  if (lezing.status === "onbekend") return <PlannerOnbekend reden={lezing.reden} detail={lezing.detail} />;
  return <>{toon(lezing.plan)}</>;
}

export function VerwijderenVerhuizen({ app }: { app: CatalogDetail }) {
  const rol = useRole();
  const router = useRouter();
  const leesbaar = hasRole(rol, "viewer"); // kind ziet niets en vraagt niets
  const vw = useApi<PlanLezing<Verwijderplan>>(leesbaar ? `/api/v1/verwijderen/${encodeURIComponent(app.naam)}/verwijderplan` : null);
  const vh = useApi<PlanLezing<Verhuisplan>>(leesbaar ? `/api/v1/verwijderen/${encodeURIComponent(app.naam)}/verhuisplan` : null);
  const [stap, zetStap] = useState<1 | 2>(1);
  const [invoer, zetInvoer] = useState("");
  const actie = useAction<{ request_id: string }>();
  if (!leesbaar) return null;
  const beschermd = [vw.error, vh.error].find(isBeschermd);
  const operator = hasRole(rol, "operator");
  const bevestig = async () => {
    if (actie.busy || !bevestigingKlopt(app.naam, invoer)) return;
    // Geen vlag voor data: parameters blijft leeg (beleid: app.uninstall heeft geen parameters).
    const r = await actie.run("/api/v1/actions", { body: { action_id: "app.uninstall", target: APP_DOEL(app.naam), parameters: {}, reason: "Hub appdetail: app.uninstall" } });
    if (isUuid(r?.request_id)) router.push(`/goedkeuringen/${r.request_id}`);
  };
  return (
    <section className="stack" aria-labelledby="vv-kop" id="verwijderen-verhuizen" data-testid="verwijderen-verhuizen">
      <h2 id="vv-kop" className="text-lg">Verwijderen en verhuizen</h2>
      {beschermd ? <BeschermdUitleg reden={beschermd.message} emby={beschermd.code === "emby_nooit_door_platform"} /> : <>
        {!operator && <p data-testid="vv-alleen-lezen">Je kijkt mee: verwijderen en verhuizen kan pas vanaf de rol operator.</p>}
        <Of lezing={vw.data} error={vw.error} reload={() => void vw.reload()} toon={(plan) => <>
          <VerwijderPlanKaart app={app} plan={plan} kanKiezen={operator && stap === 1} onVolgende={() => zetStap(2)} />
          {operator && stap === 2 && verwijderbaar(plan) && <BevestigStap naam={app.naam} invoer={invoer} onInvoer={zetInvoer} onBevestig={() => void bevestig()} bezig={actie.busy} />}
          <Herstelkaart plan={plan} />
        </>} />
        <Of lezing={vh.data} error={vh.error} reload={() => void vh.reload()} toon={(plan) => <VerhuisPlanKaart plan={plan} />} />
        {actie.error ? <ErrorPanel vast={vasteFout} title="Voorstel maken mislukt" error={actie.error} /> : null}
      </>}
    </section>
  );
}
