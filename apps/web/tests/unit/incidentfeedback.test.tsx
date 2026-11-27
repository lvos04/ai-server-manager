import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, expect, it, vi } from "vitest";
import type * as Metingen from "@/lib/use-meting";
import { IncidentFeedback } from "@/app/ai/IncidentFeedback";

const proef = vi.hoisted(() => ({ rol: "admin", oud: false, tijd: "", data: undefined as unknown, gelezen: [] as string[] }));
vi.mock("@/lib/session", () => ({ useSession: () => ({ state: { status: "auth", me: { user: { role: proef.rol, id: "beheerproef" } } } }) }));
vi.mock("@/lib/use-meting", async (origineel) => ({
  ...await origineel<typeof Metingen>(),
  useMeting: (pad: string) => {
    proef.gelezen.push(pad);
    return { data: proef.data, lastOk: proef.tijd, stale: proef.oud, loading: false, reload: async () => {} };
  },
}));
const scherm = () => renderToStaticMarkup(<IncidentFeedback id="proef" />);
beforeEach(() => {
  proef.rol = "admin";
  proef.oud = false;
  proef.tijd = new Date().toISOString();
  proef.gelezen = [];
  proef.data = { eigen: { waardering: "bruikbaar", toelichting: "vrije-proefnotitie" }, ervaring: { bruikbaar: 2, onbruikbaar: 0 } };
});

it("toont de eigen keuze en telling en houdt vrije toelichting buiten het scherm", () => {
  const html = scherm();
  expect(html).toContain("Je beoordeling · Bruikbaar");
  expect(html).toContain("Bruikbaar gemeld voor deze runbookversie</dt><dd>2");
  expect(html).toContain("Verwijder feedbackdata");
  expect(html).not.toContain("vrije-proefnotitie");
});
it.each(["viewer", "operator"])("leest als %s geen beheerfeedback", rol => {
  proef.rol = rol;
  expect(scherm()).not.toMatch(/<button|vrije-proefnotitie|Je beoordeling/);
  expect(proef.gelezen).toEqual([]);
});
it("houdt feedbackbediening dicht bij een verlopen lezing", () => {
  proef.tijd = new Date(Date.now() - 60 * 60_000).toISOString();
  const html = scherm();
  expect(html).toContain("Laatst bekende beoordeling");
  expect(html).toContain("Verouderd · stand van");
  expect(html.match(/aria-disabled="true"/g)).toHaveLength(3);
});
it("toont alleen een lege stand wanneer een lezing bevestigt dat eigen feedback ontbreekt", () => {
  proef.data = { eigen: null, ervaring: null };
  expect(scherm()).toContain("Je hebt geen feedback bij dit incident.");
  expect(scherm()).not.toContain("Verwijder feedbackdata");
  proef.data = { eigen: { waardering: "vrije-waarde" }, ervaring: null };
  const html = scherm();
  expect(html).toContain("Eigen beoordeling onbekend.");
  expect(html).not.toMatch(/<button|vrije-waarde/);
});
