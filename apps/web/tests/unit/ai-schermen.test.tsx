import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AiSchermen } from "@/app/ai/AiSchermen";
import { Bronnen } from "@/app/ai/IncidentAntwoord";
import { Kredietstand } from "@/app/ai/Tegoed";

const nu = new Date("2026-01-10T12:00:00Z");
const saldo = { status: "beschikbaar", maand: "2026-01", aanbieder: "Ingestelde aanbieder", modelkeuze: "Ingestelde keuze", inbegrepen: 20, gereserveerd: 8, beschikbaar: 12, max_per_taak: 4 };

describe("Kredietbewaking", () => {
  it("toont de ingestelde keuze, bedragen en beschikbare ruimte uit de bron", () => {
    const html = renderToStaticMarkup(<Kredietstand saldo={{ ...saldo, aanbieder: "Beheerderskeuze" }} nu={nu} oud={false} />);
    expect(html).toContain("Beheerderskeuze");
    expect(html).toContain("12 eenheden");
    expect(html).toContain("<meter");
  });
  it.each([
    ["uitgeschakeld", "AI staat uit."], ["d09_open", "geen geteste keuze"], ["tegoed_onbekend", "Tegoed onbekend"],
    ["tegoed_op", "Tegoed op. Externe hulp staat uit."],
  ])("houdt vaste regels bereikbaar bij %s", (status, tekst) => {
    const html = renderToStaticMarkup(<Kredietstand saldo={{ ...saldo, status, beschikbaar: 0 }} nu={nu} oud={false} />);
    expect(html).toContain(tekst);
    expect(html).toContain("De vaste regels blijven werken.");
    expect(html).not.toContain("<meter");
  });
  it.each([[true, saldo], [false, { ...saldo, maand: "2025-12" }], [false, { ...saldo, inbegrepen: null }],
    [false, { ...saldo, beschikbaar: 99 }], [false, { ...saldo, max_per_taak: 0 }]] as const)(
    "kent zonder actuele, onderling kloppende waarden geen krediet toe", (oud, s) => {
      const html = renderToStaticMarkup(<Kredietstand saldo={s} nu={nu} oud={oud} />);
      expect(html).toContain("Tegoed onbekend");
      expect(html).not.toMatch(/<meter|data-status="healthy"/);
    });
});

it("bindt de uitleg aan het gekozen incident en citeert alleen getypeerde logfeiten", () => {
  const id = "proef";
  const k = { incident: { ref: "/api/v1/incidents/proef", regel: "reden_bron", status: "open", zekerheid: 0.9, observed_at: nu.toISOString() },
    inventaris: { status: "ok", verouderd: false, observed_at: nu.toISOString() },
    logs_toegestaan: true, logs: [{ ref: "log:3", niveau: "error", bericht: "vrije_proeftekst", observed_at: nu.toISOString() }], runbook: null };
  const html = renderToStaticMarkup(<Bronnen kennis={k} id={id} oud={false} magLogs />);
  expect(html).toContain("monitoringbron");
  expect(html).toContain("<blockquote");
  expect(html).toContain("Logregel 3 · Fout");
  expect(html).not.toContain("vrije_proeftekst");
  expect(renderToStaticMarkup(<Bronnen kennis={k} id={id} oud={false} magLogs={false} />)).not.toContain("<blockquote");
  expect(renderToStaticMarkup(<Bronnen kennis={k} id="ander" oud={false} magLogs />)).not.toContain("<blockquote");
  expect(renderToStaticMarkup(<Bronnen kennis={k} id={id} oud magLogs />)).toContain("Ik weet het niet");
});


it.each(["veiligheid", "aanbevelingen"] as const)("houdt %s zonder bron herkenbaar en alleen leesbaar", (onderdeel) => {
  const html = renderToStaticMarkup(<AiSchermen onderdeel={onderdeel} />);
  expect(html).toContain("Nog niet beschikbaar");
  expect(html).toContain(onderdeel === "veiligheid" ? "vrijgavestatus is onbekend" : "afzonderlijk wisbare feedbackdata");
  expect(html).not.toMatch(/<button|<form|data-status="healthy"/);
});
