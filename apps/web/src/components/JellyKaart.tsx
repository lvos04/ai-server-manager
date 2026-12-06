import type { ReactNode } from "react";
import { formatNumber, formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Freshness } from "./Freshness";
import { Loading } from "./Loading";
import { Melding } from "./Melding";
import { StatusBadge, Validatielabel } from "./StatusBadge";
import type { JellyStaat } from "@/app/media/jellyweergave";

const BADGE = {
  niet_gekoppeld: { tone: "unlinked", label: "Niet gekoppeld" },
  niet_beschikbaar: { tone: "not_yet", label: "Niet beschikbaar" },
  onbekend: { tone: "unknown", label: "Onbekend" },
  verouderd: { tone: "stale", label: "Verouderd" },
} as const;

/**
 * Kaart voor één Jelly Leon-gegeven (StatKaart C-05 met Versheid C-06 en Validatielabel C-09): titel, status, waarde
 * met eenheid, bron, laatst bijgewerkt. Onbekend, niet gekoppeld en fout tonen nooit een getal en nooit groen; een
 * vers gemeten waarde krijgt geen badge. De kaart heeft geen actieknop richting Jelly Leon.
 */
export function JellyKaart({
  id,
  titel,
  staat,
  waarde,
  eenheid,
  observedAt,
  reden,
  leegTekst,
  bron = "Jelly Leon-plugin",
  children,
}: {
  id: string;
  titel: string;
  staat: JellyStaat;
  waarde: number | null;
  eenheid: string;
  observedAt: string | null;
  reden?: ReactNode;
  /** Tekst bij een verse meting zonder activiteit (staat `leeg`). */
  leegTekst?: string;
  bron?: string;
  children?: ReactNode;
}) {
  const kopId = `jelly-${id}-titel`;
  const getal = waarde === null ? null : formatNumber(waarde);
  const grijs = staat !== "gevuld" && staat !== "laden" && staat !== "fout" && staat !== "leeg";
  return (
    <article
      className={cn(
        "flex min-w-0 flex-col gap-3 rounded-lg border border-border bg-card p-4",
        staat === "verouderd" ? "border-2 border-dashed border-stale" : grijs && "border-2 border-dashed border-unknown",
      )}
      aria-labelledby={kopId}
      data-testid={`jelly-${id}`}
      data-staat={staat}
    >
      <h3 id={kopId} className="text-lg leading-7 font-semibold">{titel}</h3>
      {staat in BADGE ? <div><StatusBadge view={BADGE[staat as keyof typeof BADGE]} /></div> : null}
      {staat === "laden" ? <Loading text={`${titel} ophalen…`} regels={2} /> : null}
      {staat === "fout" ? <Melding soort="onbekend" titel="Onbekend: ophalen mislukt.">{reden}</Melding> : null}
      {staat === "leeg" ? <p className="text-lg leading-7 font-semibold" data-testid={`jelly-${id}-waarde`}>{leegTekst ?? "Nu niets actief"}</p> : null}
      {staat === "gevuld" && getal !== null ? (
        <p className="text-3xl leading-9 font-semibold" data-testid={`jelly-${id}-waarde`}>
          {getal} <span className="text-lg font-semibold text-muted-foreground">{eenheid}</span>{" "}
          <span className="text-sm font-semibold text-muted-foreground">· gemeten</span>
        </p>
      ) : null}
      {staat === "verouderd" && getal !== null ? (
        <div className="arcering rounded-md border-2 border-dashed border-stale px-3 py-2">
          <p className="text-sm font-semibold text-unknown-ink">Laatst bekend{observedAt ? ` · ${formatTime(observedAt)}` : ""}</p>
          <p className="text-3xl leading-9 text-stale-ink" data-testid={`jelly-${id}-waarde`}>
            {getal} <span className="text-lg">{eenheid}</span>
            <span className="sr-only"> (laatst bekende waarde, verouderd)</span>
          </p>
        </div>
      ) : null}
      {grijs && (staat !== "verouderd" || getal === null) ? <p className="sr-only" aria-hidden={staat in BADGE ? true : undefined} data-testid={`jelly-${id}-waarde`}>onbekend</p> : null}
      {staat !== "laden" && staat !== "fout" && reden ? <div className="text-sm">{reden}</div> : null}
      {children}
      <Freshness bron={bron} label="Bijgewerkt" observedAt={observedAt} verouderd={staat === "verouderd"} />
      <Validatielabel>NIET GEVALIDEERD (echte NAS)</Validatielabel>
    </article>
  );
}
