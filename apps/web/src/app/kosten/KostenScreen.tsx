"use client";

import { useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Field } from "@/components/Field";
import { Loading } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { METERS, PERIODEN, verbindingsuitval, type Kostenoverzicht, type Meter, type Periode, type Richting } from "@/lib/kosten";
import { hasRole, useRole } from "@/lib/session";
import { useApi } from "@/lib/use-api";
import { BudgetPaneel } from "./BudgetPaneel";
import { KostenRapport } from "./KostenRapport";

function vandaag() {
  const nu = new Date();
  return [nu.getFullYear(), String(nu.getMonth() + 1).padStart(2, "0"), String(nu.getDate()).padStart(2, "0")].join("-");
}

export function KostenScreen() {
  const rol = useRole();
  const [periode, zetPeriode] = useState<Periode>("dag");
  const [datum, zetDatum] = useState(vandaag);
  const [meter, zetMeter] = useState<Meter>("p1_net");
  const [richting, zetRichting] = useState<Richting>("import");
  const query = new URLSearchParams({ periode, datum, meterrol: meter, richting: meter === "p1_net" ? richting : "import" });
  const magLezen = hasRole(rol, "viewer");
  const pad = magLezen && datum ? "/api/v1/kosten?" + query : null;
  return <>
    <PageHeader title="Kosten" intro="Bekijk het energieverbruik en de kosten per meter." />
    {magLezen && <div className="stack">
      <div className="card grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <Field id="kosten-periode" label="Periode">{(aria) => <select {...aria} value={periode} onChange={(e) => zetPeriode(e.target.value as Periode)}>
          {Object.entries(PERIODEN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>}</Field>
        <Field id="kosten-datum" label="Datum" help={!datum ? "Kies een datum om het tijdvak te bekijken." : undefined}>{(aria) =>
          <input {...aria} className="min-w-0" type="date" min="0002-01-01" max="9998-12-31" required value={datum} onChange={(e) => zetDatum(e.target.value)} />}
        </Field>
        <Field id="kosten-meter" label="Meter">{(aria) => <select {...aria} value={meter} onChange={(e) => zetMeter(e.target.value as Meter)}>
          {Object.entries(METERS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>}</Field>
        {meter === "p1_net" && <Field id="kosten-richting" label="Richting">{(aria) => <select {...aria} value={richting} onChange={(e) => zetRichting(e.target.value as Richting)}>
          <option value="import">Afname</option><option value="export">Teruglevering</option>
        </select>}</Field>}
      </div>
      {pad && <Overzicht key={pad} pad={pad} beheerder={rol === "admin"} />}
    </div>}
  </>;
}

function Overzicht({ pad, beheerder }: { pad: string; beheerder: boolean }) {
  const overzicht = useApi<Kostenoverzicht>(pad, 60_000, verbindingsuitval);
  return <>
    {overzicht.error && <ErrorPanel title="Kosten ophalen mislukt" error={overzicht.error} onRetry={overzicht.reload} />}
    {overzicht.data ? <>
      <KostenRapport data={overzicht.data} verouderd={overzicht.stale} />
      <BudgetPaneel beheerder={beheerder} stand={overzicht.stale ? "onbekend" : overzicht.data.budgetstatus} ververs={overzicht.reload} />
      <Button type="button" variant="secundair" className="self-start" disabled={overzicht.loading} onClick={overzicht.reload}>Kosten vernieuwen</Button>
    </> : !overzicht.error && <Loading text="Kosten ophalen…" />}
  </>;
}
