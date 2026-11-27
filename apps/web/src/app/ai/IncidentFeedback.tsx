"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Freshness } from "@/components/Freshness";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { BevestigDialoog } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { useSession } from "@/lib/session";
import { useAction } from "@/lib/use-action";
import { useBronstand, useMeting } from "@/lib/use-meting";

type Waardering = "bruikbaar" | "onbruikbaar";
type Feedback = {
  eigen: { waardering: Waardering } | null;
  ervaring: { bruikbaar: number; onbruikbaar: number } | null;
};
const waarderingen: Record<Waardering, string> = { bruikbaar: "Bruikbaar", onbruikbaar: "Onbruikbaar" };
const aantal = (n: unknown) => typeof n === "number" && Number.isSafeInteger(n) && n >= 0;

function Beoordeling({ id }: { id: string }) {
  const pad = `/api/v1/ai/feedback/${id}`;
  const lezing = useMeting<Feedback>(pad);
  // Het feedbackregister levert de stand bij uitlezen, geen afzonderlijke datum van de beoordeling.
  const bron = useBronstand(lezing, lezing.lastOk);
  const wijziging = useAction();
  const [laatste, kiesHandeling] = useState<"opslaan" | "verwijderen">("opslaan");
  const [dialoog, open] = useState(false);
  const wisknop = useRef<HTMLButtonElement>(null);
  const eigen = bron.data?.eigen;
  const geldig = eigen === null || (!!eigen && Object.hasOwn(waarderingen, eigen.waardering));
  const ervaring = bron.data?.ervaring;
  const beschikbaar = geldig && !bron.stale && !bron.loading && !bron.error && !wijziging.busy;
  async function bewaar(waardering: Waardering) {
    if (!beschikbaar || eigen?.waardering === waardering) return;
    kiesHandeling("opslaan");
    await wijziging.run(pad, { method: "PUT", body: { waardering, alleen_waardering: true }, variant: waardering });
    await bron.reload();
  }
  async function verwijder() {
    if (!beschikbaar || !eigen) return;
    kiesHandeling("verwijderen");
    await wijziging.run(pad, { method: "DELETE", variant: "verwijderen" });
    await bron.reload();
  }
  return <section className={bronKaart(bron.stale)} aria-labelledby="feedback-titel">
    <h2 id="feedback-titel">Feedback op het incidentadvies</h2>
    <Link className="losse-link" href={`/problemen/${id}`}>Bekijk het bronincident</Link>
    <Leesstand bron={bron} naam="Incidentfeedback" />
    {bron.data && <>
      <p role="status">{!geldig ? "Eigen beoordeling onbekend." : eigen
        ? `${bron.stale ? "Laatst bekende beoordeling" : "Je beoordeling"} · ${waarderingen[eigen.waardering]}`
        : bron.stale ? "Eigen beoordeling onbekend." : "Je hebt geen feedback bij dit incident."}</p>
      {ervaring && aantal(ervaring.bruikbaar) && aantal(ervaring.onbruikbaar) &&
        <dl className="kv"><dt>Bruikbaar gemeld voor deze runbookversie</dt><dd>{ervaring.bruikbaar}</dd>
          <dt>Onbruikbaar gemeld voor deze runbookversie</dt><dd>{ervaring.onbruikbaar}</dd></dl>}
      {!ervaring && <p>Er is geen telling beschikbaar voor deze runbookversie.</p>}
      {geldig && <div className="flex flex-wrap gap-2" role="group" aria-label="Beoordeel dit advies">
        {(["bruikbaar", "onbruikbaar"] as const).map(w => <Button key={w} variant="secundair" uit={!beschikbaar || eigen?.waardering === w}
          aria-pressed={eigen?.waardering === w} onClick={() => void bewaar(w)}>{waarderingen[w]}</Button>)}
        {eigen && <Button ref={wisknop} variant="gevaar" uit={!beschikbaar} onClick={() => open(true)}>Verwijder feedbackdata</Button>}
      </div>}
      {bron.stale && <p>Lees de feedback opnieuw om je beoordeling te wijzigen.</p>}
      <Freshness bron="Hub · feedbackregister" label="Uitgelezen" observedAt={bron.bronTijd} verouderd={bron.stale} />
    </>}
    {wijziging.error && <ErrorPanel error={wijziging.error} title={wijziging.error.status === 0
      ? "Geen bevestiging ontvangen voor de feedbackwijziging" : `Feedback ${laatste} mislukt`} />}
    <BevestigDialoog open={dialoog && beschikbaar && !!eigen} onOpenChange={open} titel="Je feedback bij dit incident verwijderen?"
      bevestig="Verwijder mijn feedback" gevaar terugNaar={wisknop} onBevestig={() => void verwijder()}>
      <p>Je verwijdert je eigen beoordeling en toelichting bij dit incident. De Hub bewaart het incident, het auditspoor en de logboeken.</p>
    </BevestigDialoog>
  </section>;
}

export function IncidentFeedback({ id }: { id: string }) {
  const { state } = useSession();
  return state.status === "auth" && state.me.user.role === "admin"
    ? <Beoordeling key={`${state.me.user.id}-${id}`} id={id} />
    : <p>Alleen een beheerder kan eigen incidentfeedback lezen of wijzigen.</p>;
}
