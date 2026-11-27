"use client";

import { LineChart, type Punt, type Reeks } from "@/components/LineChart";
import { Melding } from "@/components/Melding";
import { brontijd, formatDateTime } from "@/lib/format";
import { dekkingTekst, getalwaarde, METERS, periodeTekst, waardeTekst, type Kostencijfer, type Kostenoverzicht, type Meetdekking } from "@/lib/kosten";

const REEKSEN: Reeks[] = [
  { key: "gemeten", label: "Gemeten", kleur: "var(--chart-1)" },
  { key: "geschat", label: "≈ Geschat", kleur: "var(--chart-2)", geschat: true },
];

function Cijfer({ titel, cijfer, dekking }: { titel: string; cijfer: Kostencijfer; dekking?: Meetdekking }) {
  return <div className="min-w-0 space-y-1">
    <h3>{titel}</h3>
    <p className="font-semibold">{waardeTekst(cijfer)}</p>
    <p className="text-sm">{dekking ? dekkingTekst(dekking) : cijfer.bron === "hub.D09" ? "Meetdekking niet van toepassing op het maandplafond" : "Meetdekking onbekend"}</p>
    <p className="text-sm text-muted-foreground">Bron: {cijfer.bron} · {periodeTekst(cijfer.tijdvak)}</p>
    {cijfer.observed_at && <p className="text-sm text-muted-foreground">Laatst bijgewerkt <time dateTime={cijfer.observed_at}>{formatDateTime(cijfer.observed_at)}</time></p>}
    {cijfer.aanname && <p className="text-sm">Aanname: {cijfer.aanname}</p>}
  </div>;
}

function Kostengrafiek({ data }: { data: Kostenoverzicht }) {
  const rijen = new Map(data.reeks.map((rij) => [brontijd(rij.stroomkosten.tijdvak.van_utc), rij]));
  const punten: Punt[] = [];
  for (const [t, rij] of rijen) {
    if (!Number.isFinite(t)) continue;
    const cijfer = rij.stroomkosten;
    const waarde = getalwaarde(cijfer);
    punten.push({ t, gemeten: cijfer.measurement_quality === "measured" ? waarde : null, geschat: cijfer.measurement_quality === "estimated" ? waarde : null });
  }
  const datum = new Intl.DateTimeFormat("nl-NL", {
    timeZone: data.gevraagd.tijdzone ?? "UTC",
    ...(data.periode === "dag" ? { hour: "2-digit", minute: "2-digit", timeZoneName: "shortOffset" } : { day: "numeric", month: "short" }),
  });
  const totaal = data.totaal.stroomkosten;
  function punttekst(punt: Punt) {
    const rij = rijen.get(punt.t)!;
    const c = rij.stroomkosten;
    return [waardeTekst(c), dekkingTekst(rij.meetdekking), "Bron: " + c.bron, c.aanname].filter(Boolean).join(" · ");
  }
  return <LineChart titel={data.periode === "dag" ? "Stroomkosten per uur" : "Stroomkosten per dag"}
    reeksen={REEKSEN} punten={punten} eenheid={totaal.eenheid ?? ""} bron={totaal.bron}
    tijdlabel={(t) => datum.format(t)} punttekst={punttekst} bijgewerkt={totaal.observed_at}
    verouderdSinds={totaal.reden === "meting_verouderd" ? brontijd(totaal.observed_at) : null} />;
}

export function KostenRapport({ data, verouderd }: { data: Kostenoverzicht; verouderd: boolean }) {
  const { totaal } = data;
  const bronOud = [totaal.verbruik, totaal.stroomkosten].some((cijfer) => cijfer.reden === "meting_verouderd");
  return <>
    {(verouderd || bronOud) && <Melding soort="onbekend" titel="Verouderde gegevens">
      <p>{verouderd ? "Verversen is mislukt. Je ziet de laatst opgehaalde gegevens." : "De energiebron heeft geen recente meting geleverd."}</p>
    </Melding>}
    <section className="card stack" aria-labelledby="kosten-totaal">
      <h2 id="kosten-totaal">{METERS[data.meterrol]}{data.meterrol === "p1_net" ? (data.richting === "import" ? " · afname" : " · teruglevering") : ""}</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <Cijfer titel="Variabele stroomkosten" cijfer={totaal.stroomkosten} dekking={totaal.meetdekking} />
        <Cijfer titel="Verbruik" cijfer={totaal.verbruik} dekking={totaal.meetdekking} />
      </div>
      <Kostengrafiek data={data} />
    </section>
    <section className="card stack" aria-labelledby="kosten-overig">
      <h2 id="kosten-overig">Overige posten</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <Cijfer titel="Externe diensten" cijfer={data.externe_diensten} />
        <Cijfer titel="Cloudbudget per maand" cijfer={data.cloudbudget} />
      </div>
    </section>
  </>;
}
