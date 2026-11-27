"use client";

import Link from "next/link";
import { Leesstand } from "@/components/Leesstand";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { Subnav } from "@/components/Subnav";
import { hasRole, useRole } from "@/lib/session";
import { useMeting } from "@/lib/use-meting";
import { isUuid } from "@/lib/uuid";
import { IncidentAntwoord } from "./IncidentAntwoord";
import { Tegoed } from "./Tegoed";

const schermen = [
  { href: "/ai", label: "Overzicht" }, { href: "/ai/chat", label: "Chat" },
  { href: "/ai/veiligheid", label: "Veiligheid" }, { href: "/ai/aanbevelingen", label: "Aanbevelingen" },
  { href: "/ai/automatiseringsvoorstellen", label: "Automatiseringsvoorstellen" },
];

function VasteRegels() {
  const bron = useMeting<{ items: { id: string; titel: string }[] }>("/api/v1/runbooks");
  return <section className="card stack" aria-labelledby="vaste-regels"><h2 id="vaste-regels">Vaste regels en runbooks</h2>
    <Leesstand naam="Runbooks" bron={bron} />
    {bron.data && <ul>{bron.data.items.map(r => <li key={r.id}>{r.titel}</li>)}</ul>}
    <Link href="/problemen" className="losse-link">Bekijk incidentonderzoek</Link>
  </section>;
}

const ontbreekt = {
  veiligheid: "De Hub heeft geen testrapport voor deze versie. De vrijgavestatus is onbekend.",
  aanbevelingen: "De Hub levert nog geen aanbevelingen met effectmeting of afzonderlijk wisbare feedbackdata.",
  automatiseringsvoorstellen: "De Hub levert nog geen automatiseringsvoorstellen met een bijbehorend zandbakresultaat.",
};

export function AiSchermen({ onderdeel, incident }: { onderdeel: "overzicht" | "chat" | keyof typeof ontbreekt; incident?: string }) {
  const rol = useRole();
  const titel = schermen.find(s => s.href === `/ai/${onderdeel}`)?.label ?? "AI";
  return <><PageHeader title={titel} /><Subnav items={schermen} label="AI-onderdelen" />
    <div className="stack">
      {onderdeel === "overzicht" && <><Tegoed /><VasteRegels /></>}
      {onderdeel === "chat" && <>
        <Melding soort="nogniet" titel="Vrije chat nog niet beschikbaar">
          <p>De Hub kan een gekozen incident uitleggen met lokale bronnen.</p>
        </Melding>
        <Tegoed />
        {hasRole(rol, "viewer") && isUuid(incident) ? <IncidentAntwoord key={`${rol}-${incident}`} id={incident} operator={hasRole(rol, "operator")} />
          : <Link className="losse-link" href="/problemen">Kies een incident</Link>}
        <VasteRegels />
      </>}
      {onderdeel !== "chat" && onderdeel !== "overzicht" && <Melding soort="nogniet" titel="Nog niet beschikbaar"><p>{ontbreekt[onderdeel]}</p></Melding>}
    </div>
  </>;
}
