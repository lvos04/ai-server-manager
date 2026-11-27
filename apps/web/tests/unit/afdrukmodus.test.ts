import { afterEach, expect, it, vi } from "vitest";
import type { Page } from "@playwright/test";
import { metAfdrukmodus } from "../../e2e/afdrukmodus";

afterEach(() => vi.unstubAllGlobals());

it.each([false, true])("behoudt de oorspronkelijke afdrukstand bij een opnamefout, eerder actief: %s", async (aan) => {
  const attributen = new Map<string, string>(aan ? [["data-afdruk", ""]] : []);
  const documentElement = {
    hasAttribute: (naam: string) => attributen.has(naam),
    setAttribute: (naam: string, waarde: string) => attributen.set(naam, waarde),
    removeAttribute: (naam: string) => attributen.delete(naam),
  };
  vi.stubGlobal("document", { documentElement });
  const page = { evaluate: async (fn: () => unknown) => fn() } as Pick<Page, "evaluate">;
  let actiefTijdensOpname = false;
  await expect(metAfdrukmodus(page, async () => {
    actiefTijdensOpname = attributen.has("data-afdruk");
    throw new Error("Opname afgebroken");
  })).rejects.toThrow("Opname afgebroken");
  expect(actiefTijdensOpname).toBe(true);
  expect(attributen.has("data-afdruk")).toBe(aan);
});
