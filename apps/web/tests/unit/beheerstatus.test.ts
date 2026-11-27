import { expect, it } from "vitest";
import { beheerweergave } from "@/lib/catalog";

const tijd = "2026-01-10T10:00:00Z";
const nu = Date.parse(tijd);
it.each([["managed", "Beheerd"], ["adopted", "Geïmporteerd"], ["unmanaged", "Niet beheerd"]])(
  "leest alleen een bevestigde stand voor %s", (status, label) => {
    const regel = { status, observed_at: tijd };
    expect(beheerweergave(regel, false, nu)).toEqual({ tone: "neutral", label });
    expect(beheerweergave(regel, true, nu).label).toContain("Verouderd · stand van");
    expect(beheerweergave(regel, false, nu + 16 * 60_000).tone).toBe("stale");
  });
it("behandelt herkenning, ontbrekende meting en een onbekende status als onbekend", () => {
  for (const regel of [null, { status: "gekoppeld", observed_at: tijd }, { status: "adopted", observed_at: null }]) {
    expect(beheerweergave(regel, false, nu).label).toBe("Beheerstatus onbekend");
  }
});
