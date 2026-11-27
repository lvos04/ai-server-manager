"use client";

import { useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Melding } from "@/components/Melding";
import { Button } from "@/components/ui/button";
import { toonbareFout, vasteFout } from "@/lib/acties";
import { useOnline } from "@/lib/pwa";
import { hasRole, useRole } from "@/lib/session";
import { useAction } from "@/lib/use-action";

const gebeurtenissen = {
  "app.health.changed": "De gezondheid van een app verandert",
  "alert.instance.fired": "Er wordt een waarschuwing gemeld",
  "backup.run.failed": "Een back-up mislukt",
};
type Gebeurtenis = keyof typeof gebeurtenissen;
type Concept = { status: string; concept?: { type: string; disabled?: boolean; label?: string }[] };

function ConceptVan({ wanneer }: { wanneer: Gebeurtenis }) {
  const a = useAction<Concept>();
  const online = useOnline();
  const tabbladen = Array.isArray(a.result?.concept) ? a.result.concept.filter(n => n?.type === "tab") : [];
  const uitgeschakeld = a.result?.status === "concept" && tabbladen.length === 1
    && tabbladen[0]?.disabled === true && tabbladen[0].label === wanneer;
  return <>
    <Button uit={!online} bezig={a.busy} aria-describedby="concept-uitleg" onClick={() => {
      if (online && !a.busy) void a.run("/api/v1/ai/flowconcept", { body: { wanneer, dan: "toon_eventtype" } });
    }}>Maak een concept</Button>
    <p id="concept-uitleg">{online ? "Het concept bevat een handmatige testgebeurtenis en blijft uitgeschakeld." : "Maak opnieuw verbinding om een concept te maken."}</p>
    {a.error && <ErrorPanel error={toonbareFout(a.error)} vast={vasteFout} title="Concept maken mislukt" />}
    {a.result && !a.error && <div aria-live="polite">
      {uitgeschakeld ? <dl className="kv"><dt>Trigger</dt><dd>{gebeurtenissen[wanneer]}</dd>
        <dt>Actie</dt><dd>Toon het gebeurtenistype in het lokale debugvenster.</dd>
        <dt>Stand bij aanmaken</dt><dd>Uitgeschakeld</dd></dl> : <p>Het antwoord bevat geen herkenbaar uitgeschakeld concept.</p>}
    </div>}
  </>;
}

export function Flowconcept() {
  const operator = hasRole(useRole(), "operator");
  const [wanneer, kies] = useState<Gebeurtenis>("app.health.changed");
  return <section className="card stack" aria-labelledby="concept-titel"><h2 id="concept-titel">Flowconcept</h2>
    {operator ? <>
      <label htmlFor="concept-trigger">Wanneer</label>
      <select id="concept-trigger" value={wanneer} onChange={e => {
        if (Object.hasOwn(gebeurtenissen, e.target.value)) kies(e.target.value as Gebeurtenis);
      }}>{Object.entries(gebeurtenissen).map(([code, naam]) => <option key={code} value={code}>{naam}</option>)}</select>
      <ConceptVan key={wanneer} wanneer={wanneer} />
    </> : <p>Een operator of beheerder kan een concept maken.</p>}
    <Melding soort="nogniet" titel="Zandbakresultaat nog niet beschikbaar"><p>De Hub heeft geen gemeten uitvoering van dit concept.</p></Melding>
  </section>;
}
