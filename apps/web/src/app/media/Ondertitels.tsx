"use client";

import { ExternalLink } from "lucide-react";
import { JellyKaart } from "@/components/JellyKaart";
import { StatusBadge } from "@/components/StatusBadge";
import { buttonVariants } from "@/components/ui/button";
import { ADAPTERS, type Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import type { HubApiError } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import { JELLY_KAARTEN, jellyLink } from "./jellyweergave";
import { BEHEERPAGINA, ONDERTITEL_BRON, ondertitelWeergave, type OndertitelAntwoord, type OndertitelWaarden } from "./ondertitelweergave";

const verbindingsuitval = (e: HubApiError) => e.status === 0 || e.status >= 500;
const meervoud = (n: number, een: string, meer: string) => `${formatNumber(n)} ${n === 1 ? een : meer}`;

function Rij({ term, testid, children }: { term: string; testid: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-3" data-testid={testid}>
      <dt className="text-muted-foreground">{term}</dt>
      <dd className="font-semibold">{children}</dd>
    </div>
  );
}

/** Aantallen en motorstand; verouderd is gearceerd (O-03), nooit als actueel. Alleen aantallen, nooit een titel. */
function Aantallen({ ot, verouderd }: { ot: OndertitelWaarden; verouderd: boolean }) {
  const { dekking: d, motor } = ot;
  return (
    <div className={verouderd ? "arcering flex flex-col gap-2 rounded-md border-2 border-dashed border-stale px-3 py-2 text-sm" : "flex flex-col gap-2 text-sm"}>
      <dl className="flex flex-col gap-1" data-testid="ot-aantallen">
        {d && d.totaal > 0 ? (
          <>
            <Rij term="Met Nederlands" testid="ot-met">{formatNumber(d.met)} van {meervoud(d.totaal, "item", "items")}</Rij>
            <Rij term="Zonder Nederlands" testid="ot-zonder">{meervoud(d.zonder, "item", "items")}</Rij>
            <Rij term="Taal onbekend" testid="ot-onbekend">{meervoud(d.onbekend, "item", "items")}</Rij>
          </>
        ) : null}
        <Rij term="Wacht op beoordeling" testid="ot-wacht">{meervoud(ot.wacht, "vertaling", "vertalingen")}</Rij>
        <Rij term="Vertaalmotor" testid="ot-motor">
          {motor.tekst}
          {motor.gemeldOp ? <span className="font-normal text-muted-foreground"> · gemeld <time dateTime={motor.gemeldOp}>{formatDateTime(motor.gemeldOp)}</time></span> : null}
        </Rij>
        {d?.gemetenOp ? (
          <Rij term="Inventaris gemeten" testid="ot-gemeten"><time dateTime={d.gemetenOp}>{formatDateTime(d.gemetenOp)}</time></Rij>
        ) : null}
      </dl>
      {motor.badge ? <div><StatusBadge view={motor.badge} /></div> : null}
      {motor.reden ? <p className="text-muted-foreground" data-testid="ot-motor-reden">{motor.reden}</p> : null}
    </div>
  );
}

/**
 * Kaart "Nederlandse ondertitels" (S-P5-62, B03-049): dekking, vertalingen die op beoordeling wachten en de stand van de
 * vertaalmotor. De Hub leest alleen; beoordelen en instellen gebeurt op de beheerpagina in Jelly Leon.
 */
export function OndertitelsBron({ koppeling, oudeLijst, nu }: { koppeling: Koppeling; oudeLijst: boolean; nu: number }) {
  const kaart = JELLY_KAARTEN[6];
  const { data, error, loading, stale } = useApi<OndertitelAntwoord>(
    `${ADAPTERS}/${encodeURIComponent(koppeling.id)}/jelly-leon/ondertitels`, 60_000, verbindingsuitval,
  );
  const antwoord = data && (!error || verbindingsuitval(error)) ? data : null;
  const { ot, traceId, ...w } = ondertitelWeergave(antwoord, error, loading, nu, oudeLijst || stale);
  const reden = w.staat === "fout" && traceId ? <>{w.reden} (trace_id: <code>{traceId}</code>)</> : w.reden;
  const link = jellyLink(koppeling);
  return (
    <JellyKaart id={kaart.id} titel={kaart.titel} eenheid={kaart.eenheid} leegTekst="Nog geen ondertitelinventaris" bron={ONDERTITEL_BRON} {...w} reden={reden}>
      {ot ? <Aantallen ot={ot} verouderd={w.staat === "verouderd"} /> : null}
      {link ? (
        <div>
          <a href={link + BEHEERPAGINA} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: "secundair", size: "klein" })} data-testid="ot-beheren">
            <ExternalLink aria-hidden="true" />
            Beheren in Jelly Leon<span className="sr-only"> (opent in een nieuw tabblad)</span>
          </a>
        </div>
      ) : (
        <p className="text-sm" data-testid="ot-beheren-geen">Geen veilig adres bekend; stel de koppeling in bij Diensten.</p>
      )}
    </JellyKaart>
  );
}
