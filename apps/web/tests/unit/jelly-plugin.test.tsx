import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { JellyPlugin } from "@/app/instellingen/diensten/DienstenScreen";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const ks = { jwks: { keys: [] }, policy_public_key: {}, keyset_fingerprint: "ABCD-EFGH" };
const rij = { installatie: "Proefinstallatie", service_id: "dienst-uit-register" };
const vers = new Date(Date.now() + 600_000).toISOString();
type Reg = { geldig_tot: string | null; items: { installatie: string; service_id: string | null }[] };

function toon(data: Reg, opties: Partial<ApiState<Reg>> = {}) {
  return renderToStaticMarkup(<JellyPlugin ks={ks} register={{
    data, error: undefined, loading: false, etag: null, stale: false, lastOk: null, reload: vi.fn(), ...opties,
  }} />);
}

describe("Jelly Leon-plugin", () => {
  it("toont de publieke set, de vergelijkingswaarde en de dienst-ID van iedere bevestigde instantie", () => {
    const html = toon({ geldig_tot: vers, items: [rij, { installatie: "Tweede installatie", service_id: "tweede-id" }] });
    for (const text of ["Hub-sleutelset voor de plugin", "Dienst-ID voor de plugin", ks.keyset_fingerprint,
      "jwks", "policy_public_key", "service_id", rij.service_id, "tweede-id"]) expect(html).toContain(text);
  });
  it("houdt kopieervelden weg bij laden, leesfouten en verlopen of onbevestigde registraties", () => {
    const actueel = { geldig_tot: vers, items: [rij] };
    for (const html of [
      toon(actueel, { loading: true }),
      toon(actueel, { error: new HubApiError(503, "onbereikbaar", "Niet bereikbaar."), stale: true }),
      toon({ ...actueel, geldig_tot: new Date(0).toISOString() }),
      toon({ ...actueel, items: [{ ...rij, service_id: null }] }),
    ]) {
      expect(html).not.toContain(rij.service_id);
      expect(html).not.toContain("Hub-sleutelset voor de plugin");
    }
    expect(toon({ geldig_tot: vers, items: [] })).toContain("Koppel eerst de Jelly Leon-installatie");
  });
});
