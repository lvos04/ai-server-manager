import type { Kostencijfer, Kostenoverzicht, Meetdekking, Periode, Stroom, Tijdvak } from "@/lib/kosten";

const UUR = 3_600_000;
const MIDDERNACHT = Date.parse("2026-10-24T22:00:00Z");
const iso = (t: number) => new Date(t).toISOString();

function tijdvak(start: number, einde: number): Tijdvak {
  const dag = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Amsterdam" });
  const naLaatste = new Date(dag.format(einde - 1) + "T00:00:00Z");
  naLaatste.setUTCDate(naLaatste.getUTCDate() + 1);
  return { eerste_dag: dag.format(start), na_laatste_dag: naLaatste.toISOString().slice(0, 10),
    van_utc: iso(start), tot_utc: iso(einde), tijdzone: "Europe/Amsterdam" };
}

function stroom(vak: Tijdvak, uren: number, geschat: number): Stroom {
  const cijfer: Kostencijfer = {
    bron: "home-control-hub", tijdvak: vak, eenheid: "EUR", waarde: String(uren * 0.25),
    measurement_quality: geschat ? "estimated" : "measured", reden: null,
    aanname: geschat ? "De schatting geldt voor het volledige uur." : null, observed_at: vak.tot_utc,
  };
  const meetdekking: Meetdekking = { bron: "home-control-hub", measurement_quality: "measured",
    verwachte_intervallen: uren, gemeten_intervallen: uren - geschat, geschatte_intervallen: geschat };
  return { verbruik: { ...cijfer, eenheid: "kWh", waarde: String(uren) }, stroomkosten: cijfer, meetdekking };
}

/** Een woningdag van 25 uur. Week en maand bevatten dezelfde klokwissel. */
export function kostenMeting(periode: Periode = "dag"): Kostenoverzicht {
  const begin = periode === "dag" ? MIDDERNACHT : Date.parse(periode === "week" ? "2026-10-18T22:00:00Z" : "2026-09-30T22:00:00Z");
  const einde = periode === "maand" ? Date.parse("2026-10-31T23:00:00Z") : MIDDERNACHT + 25 * UUR;
  const reeks: Stroom[] = [];
  for (let t = begin; t < einde;) {
    const uren = periode === "dag" ? 1 : t === MIDDERNACHT ? 25 : 24;
    const tot = t + uren * UUR;
    reeks.push(stroom(tijdvak(t, tot), uren, t <= MIDDERNACHT + 2 * UUR && tot > MIDDERNACHT + 2 * UUR ? 1 : 0));
    t = tot;
  }
  if (periode === "dag") {
    // Verschillende uurbedragen met dezelfde dagsom, ook tijdens de beide uren van 02.00 uur.
    const uurbedragen = ["0.15", "0.20", "0.30", "0.35"];
    for (let i = 4; i < 24; i++) reeks[i]!.stroomkosten.waarde = uurbedragen[i % 4]!;
  }
  const gevraagd = tijdvak(begin, einde);
  const totaal = stroom(gevraagd, (einde - begin) / UUR, 1);
  const onbekend: Kostencijfer = { ...totaal.stroomkosten, waarde: null, eenheid: null, observed_at: null,
    measurement_quality: "unknown", aanname: null, reden: "leesroute_niet_vrijgegeven", bron: "media-source-optimizer" };
  return { periode, meterrol: "p1_net", richting: "import", gevraagd, totaal, reeks,
    externe_diensten: onbekend, cloudbudget: { ...onbekend, tijdvak: { eerste_dag: "2026-10-01", na_laatste_dag: "2026-11-01", tijdzone: "UTC", van_utc: iso(Date.parse("2026-10-01")), tot_utc: iso(Date.parse("2026-11-01")) }, bron: "hub.D09", reden: "maandbudget_onbekend" }, budgetstatus: "uit" };
}
