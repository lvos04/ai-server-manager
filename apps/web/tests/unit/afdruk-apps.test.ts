import { describe, expect, it } from "vitest";
import { appMetProefeigenaar } from "../../e2e/afdruk-apps";

describe("catalogusgegevens voor de P2-afdrukken", () => {
  it("gebruikt een fictieve eigenaar voor de catalogus, het image en de historie", () => {
    const bron = {
      eigenaar: { repo: "bronhouder/mediadienst", soort: "eigen" },
      image: { repository: "registry.invalid/bronhouder/mediadienst", tag: "1.0" },
      image_historie: [{ repository: "registry.invalid/bronhouder/oude-dienst", tag: "0.9" }],
    };
    const proef = appMetProefeigenaar(bron);
    expect(proef.eigenaar).toEqual({ repo: "proefteam/mediadienst", soort: "eigen" });
    expect(proef.image).toEqual({ repository: "registry.example.invalid/proefteam/mediadienst", tag: "1.0" });
    expect(proef.image_historie[0]).toEqual({ repository: "registry.example.invalid/proefteam/oude-dienst", tag: "0.9" });
    expect(bron.eigenaar.repo).toBe("bronhouder/mediadienst");
  });

  it("laat ontbrekende bronvelden en een lege historie herkenbaar", () => {
    const leeg = { eigenaar: { repo: null }, image: { repository: null }, image_historie: [] };
    expect(appMetProefeigenaar(leeg)).toEqual(leeg);
  });
});
