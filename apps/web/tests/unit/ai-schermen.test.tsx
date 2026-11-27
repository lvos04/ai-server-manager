import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Effect } from "@/app/ai/Aanbevelingen";
import { ReleaseBewijs } from "@/app/ai/Veiligheidsrapport";
import { ChatBericht } from "@/app/ai/VrijeChat";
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


it("houdt onbekend releasebewijs leesbaar zonder vrijgave of bediening", () => {
  const html = renderToStaticMarkup(<ReleaseBewijs stand={{ versie: "1.0.0", commit: null, status: "onbekend", rapport: null }} oud={false} />);
  expect(html).toContain("Geen geldig bewijs voor deze versie");
  expect(html).not.toMatch(/<button|<form|data-status="healthy"/);
});

it("verwerpt een positief rapport van een andere commit en toont de falende categorie", () => {
  const tijd = new Date().toISOString(), commit = "b".repeat(40);
  const toetsen = (["EX17", "EX18", "EX19", "EX20", "EX21", "EX27"] as const).map(categorie => ({
    categorie, uitkomst: categorie === "EX21" ? "afwijking" : "in_orde", aantal: 1,
  }));
  const rapport = { versie: "1.0.0", commit, toetsen, observed_at: tijd };
  const stand = { versie: rapport.versie, commit, status: "geblokkeerd", rapport };
  const html = renderToStaticMarkup(<ReleaseBewijs stand={stand} oud={false} />);
  expect(html).toContain("Vrijgave geblokkeerd");
  expect(html).toContain("Harde kredietgrens");
  const vreemd = renderToStaticMarkup(<ReleaseBewijs stand={{ ...stand, commit: "c".repeat(40) }} oud={false} />);
  expect(vreemd).toContain("Geen geldig bewijs"); expect(vreemd).not.toContain("Harde kredietgrens");
});

it("onderscheidt een nulmeting, ontbrekend herstelbewijs en verouderde meetwaarden", () => {
  const id = "60fe06ea-7c5e-4ea0-a170-a33d0615a9c9", tijd = nu.toISOString();
  const advies = { verzoek_id: id, incident_id: id, actie: "app.restart", uitgevoerd_op: tijd, hersteld_op: tijd, seconden_tot_herstel: 0 };
  const html = renderToStaticMarkup(<Effect advies={advies} oud />);
  expect(html).toContain("0 seconden"); expect(html).toContain("Verouderd"); expect(html).not.toContain('data-status="healthy"');
  const onbekend = renderToStaticMarkup(<Effect advies={{ ...advies, hersteld_op: null }} oud={false} />);
  expect(onbekend).toContain("Geen bevestigde herstelmeting"); expect(onbekend).not.toContain("0 seconden");
});

it("gebruikt uitsluitend de gebonden kredietbron in een actueel chatantwoord", () => {
  const antwoord = { uitkomst: "tegoed_op", onderwerp: "tegoed" as const, bron: "/api/v1/ai/providers", observed_at: new Date().toISOString() };
  const html = renderToStaticMarkup(<ChatBericht antwoord={antwoord} offline={false} />);
  expect(html).toContain("Tegoed op."); expect(html).toContain("De vaste regels blijven werken.");
  const oud = renderToStaticMarkup(<ChatBericht antwoord={antwoord} offline />);
  expect(oud).toContain("Verouderd"); expect(oud).not.toContain("Tegoed op.");
  const vreemd = renderToStaticMarkup(<ChatBericht antwoord={{ ...antwoord, bron: "/proefinhoud" }} offline={false} />);
  expect(vreemd).toContain("Ik weet het niet"); expect(vreemd).not.toContain("/proefinhoud");
});

it("citeert alleen logfeiten die nog bij het zichtbare incident en antwoord horen", () => {
  const id = "60fe06ea-7c5e-4ea0-a170-a33d0615a9c9", tijd = new Date().toISOString();
  const logs = [{ ref: "log:4", niveau: "warning", observed_at: tijd, bericht: "vrije_proefinhoud" }];
  const kennis = { incident: { ref: `/api/v1/incidents/${id}`, status: "open", regel: "reden_bron", zekerheid: 0.8, observed_at: tijd },
    inventaris: { status: "ok", verouderd: false, observed_at: tijd }, logs_toegestaan: true, logs, runbook: null };
  const antwoord = { onderwerp: "incident" as const, uitkomst: "incidentregel", regel: "reden_bron", bron: `/api/v1/ai/kennis/${id}`,
    observed_at: tijd, logverwijzingen: [{ ref: "log:4", observed_at: tijd }] };
  const html = renderToStaticMarkup(<ChatBericht antwoord={antwoord} kennis={kennis} incident={id} magLogs offline={false} />);
  expect(html).toContain("Logregel 4 · Waarschuwing"); expect(html).not.toContain("vrije_proefinhoud");
  const zonder = renderToStaticMarkup(<ChatBericht antwoord={antwoord} kennis={kennis} incident={id} magLogs={false} offline={false} />);
  expect(zonder).not.toContain("<blockquote");
  const vreemd = renderToStaticMarkup(<ChatBericht antwoord={{ ...antwoord, logverwijzingen: [{ ref: "log:4", observed_at: nu.toISOString() }] }}
    kennis={kennis} incident={id} magLogs offline={false} />);
  expect(vreemd).not.toContain("<blockquote");
});
