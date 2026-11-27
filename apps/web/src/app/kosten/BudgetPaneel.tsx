"use client";

import { useState, type FormEvent } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Field } from "@/components/Field";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { Button } from "@/components/ui/button";
import { apiRequest, HubApiError } from "@/lib/api";
import { PERIODEN, type Budgetstatus, type Periode, type Stroombudget } from "@/lib/kosten";
import { useApi } from "@/lib/use-api";

const PAD = "/api/v1/kosten/budget";
const STATUS = {
  uit: "De budgetwaarschuwing staat uit.",
  onbekend: "Onbekend · een actuele vergelijking met de grens ontbreekt.",
  binnen_grens: "De netafname ligt binnen het ingestelde budget.",
  overschreden: "Budget overschreden voor de netafname.",
};

function BudgetFormulier({ huidig, opslaan, bezig }: {
  huidig: Stroombudget | null;
  opslaan: (volgend: Stroombudget) => Promise<void>;
  bezig: boolean;
}) {
  const [grens, zetGrens] = useState(huidig?.grens ?? "");
  const [periode, zetPeriode] = useState<Periode>(huidig?.periode ?? "maand");
  const [valuta, zetValuta] = useState(huidig?.valuta ?? "EUR");
  function verstuur(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void opslaan({ grens: grens.replace(",", "."), valuta, periode });
  }
  return <form className="stack" onSubmit={verstuur}>
    <div className="grid gap-4 md:grid-cols-3">
      <Field id="budgetgrens" label="Waarschuwingsgrens" help="Vul een bedrag in met maximaal twee decimalen.">
        {(aria) => <input {...aria} type="text" inputMode="decimal" required pattern="[0-9]{1,12}([.,][0-9]{1,2})?" value={grens} onChange={(e) => zetGrens(e.target.value)} />}
      </Field>
      <Field id="budget-valuta" label="Valuta" help="Drie letters, bijvoorbeeld EUR.">
        {(aria) => <input {...aria} type="text" required pattern="[A-Z]{3}" maxLength={3} value={valuta} onChange={(e) => zetValuta(e.target.value.toUpperCase())} />}
      </Field>
      <Field id="budget-periode" label="Budgetperiode">{(aria) =>
        <select {...aria} value={periode} onChange={(e) => zetPeriode(e.target.value as Periode)}>
          {Object.entries(PERIODEN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>}
      </Field>
    </div>
    <div className="flex flex-wrap gap-2">
      <Button type="submit" disabled={bezig}>Budget opslaan</Button>
      {huidig?.grens != null && <Button type="button" variant="secundair" disabled={bezig}
        onClick={() => void opslaan({ ...huidig, grens: null })}>Waarschuwing uitzetten</Button>}
    </div>
  </form>;
}

export function BudgetPaneel({ beheerder, stand, ververs }: {
  beheerder: boolean;
  stand: Budgetstatus | undefined;
  ververs: () => Promise<void>;
}) {
  const budget = useApi<Stroombudget | null>(PAD);
  const [bezig, zetBezig] = useState(false);
  const [feedback, zetFeedback] = useState("");
  const [fout, zetFout] = useState<unknown>();
  async function opslaan(volgend: Stroombudget) {
    zetBezig(true);
    zetFeedback("");
    zetFout(undefined);
    try {
      await apiRequest<Stroombudget>(PAD, { method: "PUT", body: volgend, ifMatch: budget.etag ?? undefined });
      zetFeedback(volgend.grens === null ? "De waarschuwing is uitgezet." : "Het budget is opgeslagen.");
      await Promise.all([budget.reload(), ververs()]);
    } catch (e) {
      zetFout(e);
      if (e instanceof HubApiError && e.status === 412) await Promise.all([budget.reload(), ververs()]);
    } finally {
      zetBezig(false);
    }
  }
  const huidig = budget.data;
  return <section className="card stack" aria-labelledby="budget-titel">
    <h2 id="budget-titel">Budgetwaarschuwing</h2>
    <p>De grens geldt voor de variabele kosten van netafname in de lopende budgetperiode.</p>
    {budget.error ? <ErrorPanel title="Budgetinstelling ophalen mislukt" error={budget.error} onRetry={budget.reload} /> :
      huidig === undefined ? <Loading text="Budgetinstelling ophalen…" regels={1} /> : <>
        {stand === "overschreden" ? <Melding soort="beperkt" titel={STATUS.overschreden} /> : <p>{STATUS[stand ?? "onbekend"]}</p>}
        {huidig?.grens != null && <p>Ingestelde grens: {huidig.grens.replace(".", ",")} {huidig.valuta} per {huidig.periode}.</p>}
        {beheerder ? <BudgetFormulier key={budget.etag ?? "nieuw"} huidig={huidig} opslaan={opslaan} bezig={bezig || budget.loading} />
          : <p>Een beheerder kan het budget wijzigen.</p>}
      </>}
    {fout != null && <ErrorPanel error={fout} title="Budget opslaan mislukt" />}
    <p aria-live="polite">{feedback}</p>
  </section>;
}
