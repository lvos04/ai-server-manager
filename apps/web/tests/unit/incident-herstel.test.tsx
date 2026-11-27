import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { HerstelVoorstelKaart } from "@/app/problemen/IncidentDetail";
import type { HerstelVoorstel } from "@/lib/incidents";

it("opent alleen de preview van een opgeslagen herstelvoorstel", () => {
  const voorstel: HerstelVoorstel = {
    incident_id: crypto.randomUUID(),
    request_id: crypto.randomUUID(),
    uitvoerbaar: false,
    veilige_modus: false,
    voorstel: { action_id: "app.restart", target: {}, parameters: {}, risk_claim: "R1", expires_in_seconds: 300, reason: "Crash" },
    reden: "goedkeuring_nodig",
    advies: "Een beheerder beoordeelt de preview.",
  };
  const kaart = (v: HerstelVoorstel) => renderToStaticMarkup(<HerstelVoorstelKaart v={v} Sub="h3" />);
  expect(kaart(voorstel)).toContain(`href="/goedkeuringen/${voorstel.request_id}"`);
  expect(kaart({ ...voorstel, request_id: undefined })).not.toContain('href="/goedkeuringen/');
  const gestopt = kaart({ ...voorstel, voorstel: null, veilige_modus: true, reden: "veilige_modus", advies: "Onderzoek de oorzaak." });
  expect(gestopt).toContain("Onderzoek de oorzaak.");
  expect(gestopt).not.toContain('href="/goedkeuringen/');
});
