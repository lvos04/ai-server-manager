"use client";

import { CirclePause, ExternalLink } from "lucide-react";
import Link from "next/link";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness, useNow } from "@/components/Freshness";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { JellyKaart } from "@/components/JellyKaart";
import { StatusBadge } from "@/components/StatusBadge";
import { buttonVariants } from "@/components/ui/button";
import { ADAPTERS, allePaginas, type Koppeling, type Pagina } from "@/app/instellingen/diensten/adapterweergave";
import type { HubApiError } from "@/lib/api";
import { formatDateTime, formatNumber, formatTime } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { AanbevelingenBron } from "./Aanbevelingen";
import { AfspelenBron, GpuBanenBron } from "./Afspelen";
import { MediakwaliteitBron } from "./Mediakwaliteit";
import { OndertitelsBron } from "./Ondertitels";
import {
  INTRO_BRON, JELLY_KAARTEN, introAftitelingWeergave, jellyLink, jellyWeergave, watchTogetherWeergave,
  type IntroWaarden, type JellyItems, type JellyKaartDef, type WatchTogetherWaarden,
} from "./jellyweergave";
import {
  KETEN, KOPPELSCHERM, installatie, MSO_ONBEKEND, ketenLink, mediaguardWeergave, msoWeergave,
  type Cijfer, type MediaGuardOverzicht, type MediaGuardWeergave, type MsoWeergave,
} from "./mediaweergave";

const EIGENAAR = { mediaguard: "MediaGuard", "media-source-optimizer": "MSO" };

function verbindingsuitval(error: HubApiError) {
  return error.status === 0 || [502, 503, 504].includes(error.status);
}

function Koppellink({ children = "Naar instellingen voor diensten" }: { children?: string }) {
  return <Link className={buttonVariants({ variant: "link" })} href={KOPPELSCHERM}>{children}</Link>;
}

/** Een getal met meetkwaliteit (Peil C-07). Verouderd: grijs met "Laatst gemeten …", nooit als actueel. */
export function CijferTegel({ cijfer, bron }: { cijfer: Cijfer; bron: string }) {
  const { waarde, zekerheid, verouderd } = cijfer;
  const getal = waarde === null || zekerheid === "onbekend" ? null : (zekerheid === "geschat" ? "≈ " : "") + formatNumber(waarde);
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border border-border p-3" data-testid={"cijfer-" + cijfer.id}>
      <h4 className="font-semibold">{cijfer.titel}</h4>
      {getal === null ? (
        <p className="text-2xl font-semibold">
          Onbekend
          {cijfer.observedAt ? <span className="block text-sm font-semibold text-stale-ink">Laatst gemeten · {formatTime(cijfer.observedAt)}</span> : null}
        </p>
      ) : verouderd ? (
        <p className="text-2xl text-stale-ink">
          {getal}
          <span className="block text-sm font-semibold">Laatst gemeten{cijfer.observedAt ? " · " + formatTime(cijfer.observedAt) : ""} · {zekerheid}</span>
        </p>
      ) : (
        <p className="text-2xl font-semibold">{getal} <span className="text-sm text-muted-foreground">· {zekerheid}</span></p>
      )}
      {getal !== null && verouderd ? <StatusBadge view={{ tone: "stale", label: "Verouderd" }} /> : null}
      {cijfer.reden ? <p className="text-sm">{getal === null ? "Onbekend: " : ""}{cijfer.reden}</p> : null}
      <Freshness bron={bron} label="Gemeten" observedAt={cijfer.observedAt} verouderd={cijfer.observedAt !== null && verouderd} />
    </div>
  );
}

function janee(v: boolean | null) {
  return v === null ? "onbekend" : v ? "ja" : "nee";
}

/** Balk "gepauzeerd": alleen een melding. De noodstop opheffen kan op dit scherm niet (geen actieknoppen). */
export function Pauzebalk({ sinds }: { sinds: string | null }) {
  return (
    <div role="status" data-testid="pauzebalk"
      className="flex gap-3 rounded-lg border-2 border-paused bg-paused-bg p-4 text-paused-ink [&>svg]:mt-0.5 [&>svg]:size-5 [&>svg]:shrink-0 [&>svg]:text-paused">
      <CirclePause aria-hidden="true" />
      <div className="flex flex-col gap-1">
        <p className="font-bold">MediaGuard is gepauzeerd (noodstop)</p>
        <p>Sinds {sinds ? <time dateTime={sinds}>{formatDateTime(sinds)}</time> : "onbekend"}. MediaGuard zoekt, importeert en encodeert niet zolang de noodstop aan staat.</p>
      </div>
    </div>
  );
}

export function MediaGuardKaart({ mg }: { mg: MediaGuardWeergave }) {
  const titel = "mediaguard-" + mg.id;
  return (
    <article className="card min-w-0" aria-labelledby={titel}>
      <h3 id={titel} className="text-lg font-semibold">MediaGuard</h3>
      <p className="text-sm break-all text-muted-foreground">Installatie · {mg.installatie}</p>
      {mg.noodstop.actief ? <Pauzebalk sinds={mg.noodstop.sinds} /> : null}
      <section aria-label="Mediaservers" className="flex flex-col gap-1">
        <h4 className="font-semibold">Mediaservers</h4>
        {mg.servers === null ? (
          <p>Onbekend: {mg.serversReden}</p>
        ) : mg.servers.length === 0 ? <p>MediaGuard volgt geen mediaserver.</p> : (
          <ul className="divide-y divide-border">
            {mg.servers.map((s, i) => (
              <li key={i} className="flex flex-wrap gap-x-4 py-2">
                <span className="font-semibold wrap-anywhere">{s.label}</span>
                <span>Verbonden · {janee(s.verbonden)}</span>
                <span>Kijkpauze actief · {janee(s.kijkpauze)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {mg.noodstop.actief === null ? (
        <p>
          Noodstop · onbekend: {mg.noodstop.reden}
          {mg.noodstop.observedAt ? <span className="text-stale-ink"> · laatst gemeten <time dateTime={mg.noodstop.observedAt}>{formatTime(mg.noodstop.observedAt)}</time></span> : null}
        </p>
      ) : null}
      {mg.noodstop.actief === false ? <p data-testid="noodstop-uit">Noodstop · uit · gemeten</p> : null}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {mg.cijfers.map((c) => <CijferTegel key={c.id} cijfer={c} bron="MediaGuard" />)}
      </div>
    </article>
  );
}

export function MsoKaart({ mso }: { mso: MsoWeergave }) {
  const titel = "mso-" + mso.id;
  const g = mso.gezondheid;
  return (
    <article className="card min-w-0" aria-labelledby={titel}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 id={titel} className="text-lg font-semibold">Media Source Optimizer (MSO)</h3>
        {mso.adres ? (
          <a className={buttonVariants({ variant: "link" })} href={mso.adres} rel="noreferrer"><ExternalLink aria-hidden="true" /> Open in MSO</a>
        ) : null}
      </div>
      <p className="text-sm break-all text-muted-foreground">Installatie · {mso.installatie}</p>
      <div className="flex flex-col gap-1" data-testid="mso-gezondheid">
        <h4 className="font-semibold">Gezondheid (openbare verbindingstest)</h4>
        {g.zekerheid === "onbekend" ? <p className="font-semibold">Onbekend</p> : g.verouderd ? (
          <p className="text-stale-ink">{g.tekst}<span className="block text-sm font-semibold">Laatst gemeten{g.observedAt ? " · " + formatTime(g.observedAt) : ""} · gemeten</span></p>
        ) : <p className="font-semibold">{g.tekst} <span className="text-sm text-muted-foreground">· gemeten</span></p>}
        {g.zekerheid !== "onbekend" && g.verouderd ? <StatusBadge view={{ tone: "stale", label: "Verouderd" }} /> : null}
        {g.reden ? <p className="text-sm">{g.reden}</p> : null}
        <Freshness bron="MSO · openbare verbindingstest" label="Gemeten" observedAt={g.observedAt} verouderd={g.verouderd} />
      </div>
      <dl className="flex flex-col gap-2">
        <div>
          <dt className="font-semibold">Open wijzigingen</dt>
          <dd>{MSO_ONBEKEND}{mso.adres ? <> · <a href={mso.adres} rel="noreferrer">bekijk ze in MSO</a></> : null}</dd>
        </div>
        <div>
          <dt className="font-semibold">Kosten</dt>
          <dd>{MSO_ONBEKEND} · herkomst: MSO</dd>
        </div>
      </dl>
    </article>
  );
}

/** Leest het alleen-lezen overzicht van één MediaGuard-installatie; een fout of twijfel blijft zichtbaar onbekend. */
export function MediaGuardBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const { data, error, loading, stale } = useApi<MediaGuardOverzicht>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/mediaguard`, 60_000, verbindingsuitval,
  );
  // Een weigering mag geen eerdere meting blijven tonen; bij verbindingsuitval blijft die grijs staan.
  const overzicht = data && (!error || verbindingsuitval(error)) ? data : null;
  const fout = loading && !data ? "wordt opgehaald" : error ? error.message : "geen bevestigde meting";
  return <MediaGuardKaart mg={mediaguardWeergave(koppeling, overzicht, nu, oudeLijst || stale, fout)} />;
}

/** Leest één itemtype van één gekoppelde Jelly Leon-installatie; een fout of twijfel blijft zichtbaar onbekend. */
export function JellyKaartBron({ koppeling, kaart, oudeLijst, nu }: { koppeling: Koppeling; kaart: JellyKaartDef; oudeLijst: boolean; nu: number }) {
  const { data, error, loading, stale } = useApi<JellyItems>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/jelly-leon/items?type=${kaart.type}&limit=200`, 60_000, verbindingsuitval,
  );
  // Een weigering mag geen eerdere meting blijven tonen; bij verbindingsuitval blijft die grijs staan.
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const w = jellyWeergave(kaart, antwoord, error, loading, nu, oudeLijst || stale);
  return <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} {...w} reden={w.reden} />;
}

function Rij({ term, children, testid }: { term: string; children: React.ReactNode; testid: string }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-3" data-testid={testid}>
      <dt className="text-muted-foreground">{term}</dt>
      <dd className="font-semibold">{children}</dd>
    </div>
  );
}

/** Lijst met aantallen op een kaart; verouderd is gearceerd (O-03), nooit als actueel. */
function Aantallen({ testid, verouderd, children }: { testid: string; verouderd: boolean; children: React.ReactNode }) {
  return (
    <dl
      className={verouderd ? "arcering flex flex-col gap-1 rounded-md border-2 border-dashed border-stale px-3 py-2 text-sm" : "flex flex-col gap-1 text-sm"}
      data-testid={testid}
    >
      {children}
    </dl>
  );
}

/** Aantallen van Watch Together, elk met eenheid; het synchronisatiegetal zonder meting is onbekend, geen nul. */
function WatchTogetherAantallen({ w, verouderd }: { w: WatchTogetherWaarden; verouderd: boolean }) {
  return (
    <Aantallen testid="jelly-watch-together-aantallen" verouderd={verouderd}>
      <Rij testid="wt-deelnemers" term="Deelnemers">
        {formatNumber(w.deelnemers)} deelnemers, waarvan {formatNumber(w.volgers)} {w.volgers === 1 ? "volger" : "volgers"}
      </Rij>
      <Rij testid="wt-vpn" term="Via VPN">{formatNumber(w.vpn)} deelnemers</Rij>
      <Rij testid="wt-buiten" term="Van buiten">{formatNumber(w.buiten)} deelnemers</Rij>
      <Rij testid="wt-transcoderend" term="Transcoderend">{formatNumber(w.transcoderend)} deelnemers</Rij>
      <Rij testid="wt-p95" term="Synchronisatie p95 (24 uur)">{w.p95Ms === null ? "onbekend" : `${formatNumber(w.p95Ms)} ms`}</Rij>
    </Aantallen>
  );
}

/** Aantallen van Intro en aftiteling; de schatting van de achterstand draagt altijd het label "geschat" (T-03). */
function IntroAantallen({ w, verouderd }: { w: IntroWaarden; verouderd: boolean }) {
  return (
    <Aantallen testid="jelly-intro-aftiteling-aantallen" verouderd={verouderd}>
      <Rij testid="ia-aftiteling" term="Dekking aftiteling">{formatNumber(w.dekkingAftiteling)} %</Rij>
      <Rij testid="ia-review" term="Open reviewitems">{formatNumber(w.reviewOpen)} {w.reviewOpen === 1 ? "item" : "items"}</Rij>
      <Rij testid="ia-achterstand" term="Achterstand">{w.achterstand === null ? "onbekend" : `${formatNumber(w.achterstand)} ${w.achterstand === 1 ? "bestand" : "bestanden"}`}</Rij>
      {w.schattingDagen !== null ? (
        <Rij testid="ia-schatting" term="Tijd tot ingehaald">
          <span>≈ {formatNumber(w.schattingDagen)} {w.schattingDagen === 1 ? "dag" : "dagen"}</span>
          {" "}<span className="text-muted-foreground">· geschat</span>
        </Rij>
      ) : null}
      <Rij testid="ia-laatste" term="Laatste analyse">
        {w.laatsteAnalyse ? <time dateTime={w.laatsteAnalyse}>{formatDateTime(w.laatsteAnalyse)}</time> : "nog niet gedraaid"}
      </Rij>
      <Rij testid="ia-status" term="Status">{verouderd ? "Verouderd" : "Gemeten"}</Rij>
    </Aantallen>
  );
}

/**
 * Kaart Watch Together (S-G4-33): actieve groepen, deelnemers, VPN en buiten, transcoderend en synchronisatie p95.
 * Meldingen over een groep staan in de incidentinbox; de kaart verwijst ernaar. De link opent Jelly Leon, de Hub doet niets.
 */
export function WatchTogetherBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const kaart = JELLY_KAARTEN[0];
  const { data, error, loading, stale } = useApi<JellyItems>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/jelly-leon/items?type=${kaart.type}&limit=200`, 60_000, verbindingsuitval,
  );
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { wt, ...w } = watchTogetherWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const link = jellyLink(koppeling);
  const beperkt = koppeling.gezondheid?.status === "degraded";
  return (
    <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst="Nu geen Watch Together-groepen" {...w} reden={w.reden}>
      {wt && w.staat !== "leeg" ? <WatchTogetherAantallen w={wt} verouderd={w.staat === "verouderd"} /> : null}
      {beperkt ? (
        <Melding soort="beperkt" titel="Jelly Leon meldt Beperkt.">
          Tijdens de v1-overgang is dat te verwachten zolang MediaGuard nog aan Emby gekoppeld is (controle watch_together_mediaguard).
        </Melding>
      ) : null}
      <p className="text-sm" data-testid="wt-incidenten">
        Meldingen over groepen staan in de <Link href="/problemen">incidentinbox bij Problemen</Link>.
      </p>
      {link ? (
        <div>
          <a href={link} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="wt-openen">
            <ExternalLink aria-hidden="true" />
            Openen in Jelly Leon<span className="sr-only"> (opent in een nieuw tabblad)</span>
          </a>
        </div>
      ) : (
        <p className="text-sm" data-testid="wt-openen-geen">Geen veilig adres bekend; stel de koppeling in bij Diensten.</p>
      )}
    </JellyKaart>
  );
}

/**
 * Kaart Intro en aftiteling (Jelly Leon) (S-G4-38): dekking, open reviewitems en achterstand uit `segment_coverage`,
 * alleen aantallen. Module uit is "leeg (module uit)", nooit "0 % dekking". De knop is een deeplink naar Jelly Leon,
 * de Hub beoordeelt niets.
 */
export function IntroAftitelingBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const kaart = JELLY_KAARTEN[4];
  const { data, error, loading, stale } = useApi<JellyItems>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/jelly-leon/items?type=${kaart.type}&limit=200`, 60_000, verbindingsuitval,
  );
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { ia, ...w } = introAftitelingWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const link = jellyLink(koppeling);
  return (
    <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst="leeg (module uit)" bron={INTRO_BRON} {...w} reden={w.reden}>
      {ia ? <IntroAantallen w={ia} verouderd={w.staat === "verouderd"} /> : null}
      {link && w.staat !== "leeg" ? (
        <div>
          <a href={link} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="ia-beoordelen">
            <ExternalLink aria-hidden="true" />
            Beoordelen in Jelly Leon<span className="sr-only"> (opent in een nieuw tabblad)</span>
          </a>
        </div>
      ) : null}
    </JellyKaart>
  );
}

/** Sectie Jelly Leon: zeven kaartplaatsen. Zonder koppeling staan ze grijs en verwijst de sectie naar Diensten. */
export function JellySectie({ koppelingen, verouderd, nu }: { koppelingen: Koppeling[]; verouderd: boolean; nu: number }) {
  const jelly = koppelingen.filter((k) => k.app_id === "jelly-leon");
  const mg = koppelingen.find((k) => k.app_id === "mediaguard");
  const mediaguardLink = mg ? jellyLink(mg) : null; // alleen een veilig https-adres
  return (
    <section aria-labelledby="media-jelly" className="flex flex-col gap-3" data-testid="media-jelly">
      <h2 id="media-jelly" className="text-xl font-semibold">Jelly Leon</h2>
      <p>Emby blijft de mediaserver. Deze kaarten tonen alleen aantallen uit de Jelly Leon-plugin; acties doe je in Jelly Leon zelf.</p>
      {jelly.length === 0 ? (
        <>
          <div className="card" data-testid="jelly-niet-gekoppeld">
            <h3 className="text-lg font-semibold">Jelly Leon is niet gekoppeld</h3>
            <p>Een beheerder kan de leesverbinding instellen.</p>
            <div><Koppellink /></div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {JELLY_KAARTEN.map((k) => (
              <JellyKaart key={k.id} id={k.id} titel={k.titel} eenheid={k.eenheid} staat="niet_gekoppeld" waarde={null} observedAt={null} reden={k.id === "afspelen" || k.id === "gpu-banen" || k.id === "aanbevelingen" || k.id === "ondertitels" ? "Jelly Leon nog niet gekoppeld" : "Zonder koppeling heeft de Hub hier geen gegevens."} />
            ))}
          </div>
        </>
      ) : jelly.map((k) => (
        <div key={k.id} className="flex flex-col gap-3">
          <p className="text-sm break-all text-muted-foreground">Installatie · {installatie(k)}</p>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {JELLY_KAARTEN.map((kaart) => kaart.id === "watch-together"
              ? <WatchTogetherBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} />
              : kaart.id === "intro-aftiteling"
              ? <IntroAftitelingBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} />
              : kaart.id === "mediakwaliteit"
              ? <MediakwaliteitBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} mediaguardLink={mediaguardLink} />
              : kaart.id === "aanbevelingen"
              ? <AanbevelingenBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} />
              : kaart.id === "afspelen"
              ? <AfspelenBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} />
              : kaart.id === "ondertitels"
              ? <OndertitelsBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} />
              : <GpuBanenBron key={kaart.id} koppeling={k} oudeLijst={verouderd} nu={nu} />)}
          </div>
          <p><Link href="/media/apparaten" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="media-apparaten-link">Apparaten (Jelly Leon)</Link></p>
        </div>
      ))}
    </section>
  );
}

function NietGekoppeld({ app }: { app: string }) {
  return (
    <section className="card">
      <h3 className="text-lg font-semibold">{app} is niet gekoppeld</h3>
      <p>Een beheerder kan de leesverbinding instellen.</p>
      <div><Koppellink /></div>
    </section>
  );
}

export function MediaInhoud({ koppelingen, verouderd, nu }: { koppelingen: Koppeling[]; verouderd: boolean; nu: number }) {
  const mg = koppelingen.filter((k) => k.app_id === "mediaguard");
  const mso = koppelingen.filter((k) => k.app_id === "media-source-optimizer").map((k) => msoWeergave(k, nu, verouderd));
  if (!mg.length && !mso.length) {
    return (
      <div className="flex flex-col gap-6">
        <section className="card" data-testid="media-leeg">
          <h2 className="text-lg font-semibold">MediaGuard en MSO zijn nog niet gekoppeld</h2>
          <p>Zonder koppeling heeft de Hub geen mediagegevens. Een beheerder koppelt de apps onder Instellingen → Diensten.</p>
          <div><Koppellink /></div>
        </section>
        <JellySectie koppelingen={koppelingen} verouderd={verouderd} nu={nu} />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      {verouderd ? <StatusBadge view={{ tone: "stale", label: "Verouderde mediagegevens" }} /> : null}
      <section aria-labelledby="media-mediaguard" className="flex flex-col gap-3">
        <h2 id="media-mediaguard" className="text-xl font-semibold">MediaGuard</h2>
        {mg.length ? mg.map((k) => <MediaGuardBron key={k.id} koppeling={k} oudeLijst={verouderd} nu={nu} />) : <NietGekoppeld app="MediaGuard" />}
      </section>
      <section aria-labelledby="media-mso" className="flex flex-col gap-3">
        <h2 id="media-mso" className="text-xl font-semibold">Media Source Optimizer</h2>
        {mso.length ? mso.map((m) => <MsoKaart key={m.id} mso={m} />) : <NietGekoppeld app="MSO" />}
      </section>
      <section aria-labelledby="media-keten" className="card min-w-0">
        <h2 id="media-keten" className="text-xl font-semibold">Waarom ontbreekt dit?</h2>
        <p>Een ontbrekende film of aflevering loopt door deze schakels. Elke eigenaar toont de oorzaak in het eigen scherm.</p>
        <ol className="flex list-decimal flex-col gap-2 pl-6">
          {KETEN.map((s) => {
            const href = ketenLink(koppelingen, s.eigenaar, s.scherm);
            return (
              <li key={s.onderdeel}>
                <span className="font-semibold">{s.onderdeel}</span> · eigenaar {EIGENAAR[s.eigenaar]} ·{" "}
                {href === KOPPELSCHERM ? <Link href={href}>eerst koppelen</Link> : <a href={href} rel="noreferrer">open in {EIGENAAR[s.eigenaar]}</a>}
              </li>
            );
          })}
        </ol>
      </section>
      <JellySectie koppelingen={koppelingen} verouderd={verouderd} nu={nu} />
    </div>
  );
}

export function MediaScreen() {
  const { data, error, loading, stale, reload } = useApi<Pagina<Koppeling>>(ADAPTERS + "?limit=200", 60_000, verbindingsuitval, allePaginas);
  const nu = useNow(1000).getTime();
  return (
    <>
      <PageHeader title="Media" intro="Bekijk wat MediaGuard en MSO over je media melden. Acties doe je in de app zelf." />
      {error ? <ErrorPanel error={error} title="Mediagegevens ontbreken" onRetry={reload} /> : null}
      {loading && !data ? <Loading text="Koppelingen ophalen…" /> : null}
      {data && (!error || verbindingsuitval(error)) ? <MediaInhoud koppelingen={data.items} verouderd={stale} nu={nu} /> : null}
    </>
  );
}
