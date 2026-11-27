"use client";

import Link from "next/link";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { PageHeader } from "@/components/PageHeader";
import { Subnav } from "@/components/Subnav";
import { hasRole, useRole, useSession } from "@/lib/session";
import { useMeting } from "@/lib/use-meting";
import { isUuid } from "@/lib/uuid";
import { Aanbevelingen } from "./Aanbevelingen";
import { Veiligheidsrapport } from "./Veiligheidsrapport";
import { VrijeChat } from "./VrijeChat";
import { Flowconcept } from "./Flowconcept";
import { IncidentFeedback } from "./IncidentFeedback";
import { IncidentAntwoord, useHerstelvoorstel, useIncidentKennis } from "./IncidentAntwoord";
import { Tegoed, useTegoed } from "./Tegoed";

const schermen = [
  { href: "/ai", label: "Overzicht" }, { href: "/ai/chat", label: "Chat" },
  { href: "/ai/veiligheid", label: "Veiligheid" }, { href: "/ai/aanbevelingen", label: "Aanbevelingen" },
  { href: "/ai/automatiseringsvoorstellen", label: "Automatiseringsvoorstellen" },
];

function VasteRegels() {
  const bron = useMeting<{ items: { id: string; titel: string }[] }>("/api/v1/runbooks");
  return <section className={bronKaart(bron.stale)} aria-labelledby="vaste-regels"><h2 id="vaste-regels">Vaste regels en stappenplannen</h2>
    <Leesstand naam="Stappenplannen" bron={bron} />
    {bron.data && <ul>{bron.data.items.map(r => <li key={r.id}>{r.titel}</li>)}</ul>}
    <Link href="/problemen" className="losse-link">Bekijk incidentonderzoek</Link>
  </section>;
}

function Chat({ incident }: { incident?: string }) {
  const rol = useRole();
  const tegoed = useTegoed();
  const kennis = useIncidentKennis(incident);
  const chatIncident = kennis.data && isUuid(incident) && kennis.data.incident?.ref === `/api/v1/incidents/${incident}` ? incident : undefined;
  const operator = hasRole(rol, "operator");
  const voorstel = useHerstelvoorstel(chatIncident, operator, kennis);
  return <>
    <Tegoed bron={tegoed} />
    {hasRole(rol, "viewer") && isUuid(incident) ? <IncidentAntwoord key={`${rol}-${incident}`} id={incident} operator={operator} opDiagnose={tegoed.reload} lezing={kennis} voorstel={voorstel} />
      : <Link className="losse-link" href="/problemen">Kies een incident</Link>}
    {rol === "admin" && isUuid(incident) && <Link className="losse-link" href={`/ai/aanbevelingen?incident=${incident}`}>Beoordeel dit incidentadvies</Link>}
    <VasteRegels />
    <VrijeChat key={chatIncident ?? "algemeen"} incident={chatIncident} kennis={kennis.data} magLogs={operator} voorstel={voorstel} />
  </>;
}

function Overzicht() {
  const bron = useTegoed();
  return <><Tegoed bron={bron} /><VasteRegels /></>;
}

export function AiSchermen({ onderdeel, incident }: { onderdeel: "overzicht" | "chat" | "automatiseringsvoorstellen" | "veiligheid" | "aanbevelingen"; incident?: string }) {
  const { state } = useSession();
  const gebruiker = state.status === "auth" ? state.me.user : null;
  const titel = schermen.find(s => s.href === `/ai/${onderdeel}`)?.label ?? "AI";
  return <><PageHeader title={titel} /><Subnav items={schermen} label="AI-onderdelen" />
    <div className="stack">
      {onderdeel === "overzicht" && <Overzicht />}
      {onderdeel === "chat" && gebruiker && hasRole(gebruiker.role, "viewer") && <Chat key={`${gebruiker.id}-${gebruiker.role}-${incident}`} incident={incident} />}
      {onderdeel === "automatiseringsvoorstellen" && gebruiker && <Flowconcept key={`${gebruiker.id}-${gebruiker.role}`} />}
      {onderdeel === "veiligheid" && hasRole(gebruiker?.role, "viewer") && <Veiligheidsrapport />}
      {onderdeel === "aanbevelingen" && (gebruiker?.role === "admin" ? <Aanbevelingen key={gebruiker.id} />
        : <p>Alleen een beheerder kan de runbookadviezen lezen.</p>)}
      {onderdeel === "aanbevelingen" && (isUuid(incident)
        ? <IncidentFeedback id={incident} /> : <Link className="losse-link" href="/problemen">Kies een incident voor feedback</Link>)}
    </div>
  </>;
}
