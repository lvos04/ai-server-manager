"use client";

import { useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { Button } from "@/components/ui/button";
import { toonbareFout, vasteFout } from "@/lib/acties";
import { useOnline } from "@/lib/pwa";
import { hasRole, useRole } from "@/lib/session";
import { useAction } from "@/lib/use-action";
import { useBronlijst } from "@/lib/use-meting";
import { isUuid } from "@/lib/uuid";

const gebeurtenissen = {
  "app.health.changed": "De gezondheid van een app verandert",
  "alert.instance.fired": "Er wordt een waarschuwing gemeld",
  "backup.run.failed": "Een back-up mislukt",
};
type Gebeurtenis = keyof typeof gebeurtenissen;
type Concept = { concept_id?: string; status: string; concept?: { id: string; type: string; disabled?: boolean; label?: string }[] };

interface Proef { concept_id: string; wanneer: Gebeurtenis; passend: number | null; afwijkend: number | null }

function Zandbak({ id, wanneer }: { id: string; wanneer: Gebeurtenis }) {
  const bron = useBronlijst<Proef>(`/api/v1/ai/flowconcept/${id}/zandbak`);
  const p = bron.data;
  const gemeten = p?.concept_id === id && p.wanneer === wanneer
    && Number.isSafeInteger(p.passend) && Number.isSafeInteger(p.afwijkend)
    && p.passend !== null && p.passend >= 0 && p.afwijkend !== null && p.afwijkend >= 0;
  return <section className={bronKaart(bron.stale)} aria-labelledby="zandbak-titel"><h3 id="zandbak-titel">Zandbakresultaat</h3>
    <Leesstand naam="Zandbakresultaat" bron={bron} />
    {p && (gemeten ? <>
      <p>{p.passend !== 1 || p.afwijkend !== 0 ? "Het filter wijkt af van de verwachte uitkomst."
        : bron.stale ? "Eerdere filterproef." : "Alleen de passende proefgebeurtenis bereikte de debuguitgang."}</p>
      <dl className="kv"><dt>Berichten bij de passende gebeurtenis</dt><dd>{p.passend}</dd>
        <dt>Berichten bij de controlegebeurtenis</dt><dd>{p.afwijkend}</dd></dl>
      <Freshness bron="Hub · lokale flowsimulator" label="Getest" observedAt={bron.bronTijd} verouderd={bron.stale} />
    </> : <p>Testbewijs voor dit concept onbekend.</p>)}
  </section>;
}

function ConceptVan({ wanneer }: { wanneer: Gebeurtenis }) {
  const a = useAction<Concept>();
  const online = useOnline();
  const tabbladen = Array.isArray(a.result?.concept) ? a.result.concept.filter(n => n?.type === "tab") : [];
  const uitgeschakeld = a.result?.status === "concept" && tabbladen.length === 1
    && tabbladen[0]?.disabled === true && tabbladen[0].label === wanneer;
  const id = a.result?.concept_id;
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
    {uitgeschakeld && isUuid(id) && tabbladen[0]?.id === id.replaceAll("-", "") && !a.error
      ? <Zandbak key={id} id={id} wanneer={wanneer} />
      : <p>{a.result ? "Geen gebonden zandbakmeting beschikbaar." : "Nog geen concept getest."}</p>}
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
  </section>;
}
