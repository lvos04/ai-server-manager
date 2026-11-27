"use client";

import Link from "next/link";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { Subnav } from "@/components/Subnav";
import { hasRole, useRole } from "@/lib/session";
import { useMeting } from "@/lib/use-meting";
import { isUuid } from "@/lib/uuid";
import { Flowconcept } from "./Flowconcept";
import { IncidentFeedback } from "./IncidentFeedback";
import { IncidentAntwoord } from "./IncidentAntwoord";
import { Tegoed, useTegoed } from "./Tegoed";

const schermen = [
  { href: "/ai", label: "Overzicht" }, { href: "/ai/chat", label: "Chat" },
  { href: "/ai/veiligheid", label: "Veiligheid" }, { href: "/ai/aanbevelingen", label: "Aanbevelingen" },
  { href: "/ai/automatiseringsvoorstellen", label: "Automatiseringsvoorstellen" },
];

function VasteRegels() {
  const bron = useMeting<{ items: { id: string; titel: string }[] }>("/api/v1/runbooks");
  return <section className={bronKaart(bron.stale)} aria-labelledby="vaste-regels"><h2 id="vaste-regels">Vaste regels en runbooks</h2>
    <Leesstand naam="Runbooks" bron={bron} />
    {bron.data && <ul>{bron.data.items.map(r => <li key={r.id}>{r.titel}</li>)}</ul>}
    <Link href="/problemen" className="losse-link">Bekijk incidentonderzoek</Link>
  </section>;
}

const ontbreekt = {
  veiligheid: "De Hub heeft geen testrapport voor deze versie. De vrijgavestatus is onbekend.",
  aanbevelingen: "De Hub heeft nog geen aanbevelingen met gemeten effect.",
};

function Chat({ incident }: { incident?: string }) {
  const rol = useRole();
  const tegoed = useTegoed();
  return <>
    <Melding soort="nogniet" titel="Vrije chat nog niet beschikbaar">
      <p>De Hub kan een gekozen incident uitleggen met lokale bronnen.</p>
    </Melding>
    <Tegoed bron={tegoed} />
    {hasRole(rol, "viewer") && isUuid(incident) ? <IncidentAntwoord key={`${rol}-${incident}`} id={incident} operator={hasRole(rol, "operator")} opDiagnose={tegoed.reload} />
      : <Link className="losse-link" href="/problemen">Kies een incident</Link>}
    {rol === "admin" && isUuid(incident) && <Link className="losse-link" href={`/ai/aanbevelingen?incident=${incident}`}>Beoordeel dit incidentadvies</Link>}
    <VasteRegels />
  </>;
}

function Overzicht() {
  const bron = useTegoed();
  return <><Tegoed bron={bron} /><VasteRegels /></>;
}

export function AiSchermen({ onderdeel, incident }: { onderdeel: "overzicht" | "chat" | "automatiseringsvoorstellen" | keyof typeof ontbreekt; incident?: string }) {
  const titel = schermen.find(s => s.href === `/ai/${onderdeel}`)?.label ?? "AI";
  return <><PageHeader title={titel} /><Subnav items={schermen} label="AI-onderdelen" />
    <div className="stack">
      {onderdeel === "overzicht" && <Overzicht />}
      {onderdeel === "chat" && <Chat incident={incident} />}
      {onderdeel === "automatiseringsvoorstellen" && <Flowconcept />}
      {(onderdeel === "veiligheid" || onderdeel === "aanbevelingen") && <Melding soort="nogniet" titel="Nog niet beschikbaar"><p>{ontbreekt[onderdeel]}</p></Melding>}
      {onderdeel === "aanbevelingen" && (isUuid(incident)
        ? <IncidentFeedback id={incident} /> : <Link className="losse-link" href="/problemen">Kies een incident voor feedback</Link>)}
    </div>
  </>;
}
