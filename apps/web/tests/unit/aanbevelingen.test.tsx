/** Kaart "Aanbevelingen · Jelly Leon" (H-1) en scherm Aanbevelingen (H-2), S-G4-34 (B03-039): toestanden en negatief a t/m d. */
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AanbevelingenBron } from "@/app/media/Aanbevelingen";
import { AanbevelingenScreen } from "@/app/media/aanbevelingen/AanbevelingenScreen";
import { aanbevelingWeergave, backupDekking, evaluatieHistorie } from "@/app/media/aanbevelingweergave";
import type { Koppeling } from "@/app/instellingen/diensten/adapterweergave";
import type { JellyItems } from "@/app/media/jellyweergave";
import { HubApiError } from "@/lib/api";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ staat: ((): Partial<ApiState<unknown>> => ({})) as (pad: string) => Partial<ApiState<unknown>>, rol: "admin" as string }));
vi.mock("@/lib/use-api", () => ({ useApi: (pad: string) => ({ reload: vi.fn(), ...proef.staat(pad) }) }));
vi.mock("@/lib/session", async () => ({ ...(await vi.importActual<Record<string, unknown>>("@/lib/session")), useRole: () => proef.rol }));

const NU = Date.parse("2026-12-07T12:00:00Z");
const VERS = "2026-12-07T11:59:00Z";
const JL: Koppeling = { id: "jl-1", app_id: "jelly-leon", catalog_app_id: "c", basis_url: "https://jelly.example", laatste4: "", ingevoerd_op: null, version: 1, verbinding: { status: "unknown", observed_at: null, reason_code: null } };
const lijst = (type: string, items: Record<string, unknown>[], tijd: string | null = VERS): JellyItems => ({
  type, items, next_cursor: null, meting: { status: "healthy", observed_at: tijd, reason_code: null },
});
const EVAL = { run_id: "eval-20261206120000-0a1b2c3d", dataset: "local_holdout", finished_at: "2026-12-06T12:00:00Z", ndcg10: 0.4123, recall10: 0.3, baseline_best_ndcg10: 0.35, users: "lt_3", claim: "niet_aangetoond" };
const STATUS = {
  id: "recommendations", observed_at: VERS, status: "healthy", reason_code: null,
  model: { trained_at: "2026-12-07T03:00:00Z", items: 120, users_warm: "lt_3", users_cold: 4, last_rebuild_ms: 800, pss_delta_mib: null },
  embeddings: { mode: "off", status: "off", model_name: null }, libraries_without_order: 2, last_evaluation: EVAL,
};
const tekst = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
const kaart = () => renderToStaticMarkup(<AanbevelingenBron koppeling={JL} oudeLijst={false} nu={NU} />);
const scherm = () => renderToStaticMarkup(<AanbevelingenScreen />);
const paginas = (pad: string): Partial<ApiState<unknown>> | null => pad.includes("adapterkoppelingen?") ? { data: { items: [JL], next_cursor: null } } : null;

beforeEach(() => { vi.useFakeTimers({ now: NU, toFake: ["Date"] }); proef.staat = () => ({}); proef.rol = "admin"; });

describe("H-1 kaart Aanbevelingen · Jelly Leon", () => {
  it("vers: items, herberekening, bibliotheken zonder volgorde, embeddings Uit met bron en evaluatie met Validatielabel", () => {
    proef.staat = () => ({ data: lijst("recommender_status", [STATUS]) });
    const h = kaart();
    const t = tekst(h);
    expect(t).toContain("Aanbevelingen · Jelly Leon");
    expect(t).toContain("120 items in het model · gemeten");
    expect(t).toMatch(/Laatste herberekening .*0,8 s/);
    expect(t).toMatch(/Bibliotheken zonder volgorde 2/);
    expect(t).toMatch(/Embeddings Uit · bron: geen model/);
    expect(t).toContain("NDCG@10 0,41 tegenover beste standaardmethode 0,35");
    expect(h).toContain('href="/media/aanbevelingen"');
  });
  it("(d) de evaluatiewaarde draagt altijd het Validatielabel, nooit een kale waarde", () => {
    proef.staat = () => ({ data: lijst("recommender_status", [STATUS]) });
    const blok = /data-testid="aa-evaluatie"[\s\S]*?<\/div>/.exec(kaart())![0];
    expect(tekst(blok)).toMatch(/NDCG@10 0,41 .*Validatie: NIET GEVALIDEERD \(echte NAS\)/);
  });
  it("(a) geen evaluatie beschikbaar: onbekend, geen nul en niet groen", () => {
    proef.staat = () => ({ data: lijst("recommender_status", [{ ...STATUS, last_evaluation: null }]) });
    const h = kaart();
    const t = tekst(h);
    expect(t).toMatch(/Laatste offline-evaluatie onbekend · nog geen evaluatie gedraaid/);
    expect(t).not.toMatch(/NDCG@10 0,00|NDCG@10 \d/);
    expect(h).not.toContain("healthy");
  });
  it("(a) kapotte evaluatie (geen getal in 0..1) maakt het antwoord onbekend, geen verzonnen waarde", () => {
    for (const slecht of [{ ndcg10: 7 }, { ndcg10: "0,4" }, { claim: "top" }, { users: "Leon" }, { run_id: "eval-Leon" }]) {
      const w = aanbevelingWeergave(lijst("recommender_status", [{ ...STATUS, last_evaluation: { ...EVAL, ...slecht } }]), undefined, false, NU, false);
      expect(w).toMatchObject({ staat: "onbekend", waarde: null, aa: null });
    }
  });
  it("401 not_linked (409 van de Hub): Niet gekoppeld, nooit groen, met uitleg dat de sleutelset niet is gepind", () => {
    proef.staat = () => ({ error: new HubApiError(409, "not_linked", "x") });
    const h = kaart();
    expect(h).toContain('data-staat="niet_gekoppeld"');
    expect(tekst(h)).toContain("Niet gekoppeld");
    expect(tekst(h)).toContain("sleutelset is niet gepind");
    expect(h).toContain('data-testid="aa-capability"');
    expect(tekst(h)).not.toMatch(/items in het model|· gemeten/);
  });
  it("niet-gepinde sleutel en module uit: CapabilityUnavailable met code, nooit een getal", () => {
    proef.staat = () => ({ error: new HubApiError(501, "capability_unavailable", "x") });
    const h = kaart();
    expect(h).toContain('data-staat="niet_beschikbaar"');
    expect(tekst(h)).toContain("capability_unavailable");
    expect(tekst(h)).toContain("module uit");
  });
  it("(c) bibliotheeknaam, titel of gebruiker in het antwoord wordt niet getoond", () => {
    proef.staat = () => ({ data: lijst("recommender_status", [{ ...STATUS, bibliotheken: ["Films van Leon"], library_name: "Films van Leon", user_name: "Gebruiker Piet", titles: ["De Matrix"] }]) });
    const h = kaart();
    expect(h).not.toMatch(/Films van Leon|Gebruiker Piet|De Matrix/);
  });
  it("verouderd en fout: laatst bekende waarde gearceerd; 403 is fout met trace_id, niet leeg", () => {
    proef.staat = () => ({ data: lijst("recommender_status", [STATUS], "2026-12-07T11:00:00Z") });
    expect(kaart()).toContain('data-staat="verouderd"');
    proef.staat = () => ({ error: new HubApiError(403, "forbidden", "De plugin weigert deze leestoegang.", {}, "tr-aa-1") });
    const h = kaart();
    expect(h).toContain('data-staat="fout"');
    expect(tekst(h)).toContain("tr-aa-1");
  });
  it.each(["the.matrix.1999.1080p.mkv", "breaking_bad.s01e01", "leon"])("model_name %s uit het antwoord is nooit zichtbaar", (naam) => {
    proef.staat = () => ({ data: lijst("recommender_status", [{ ...STATUS, embeddings: { mode: "on", status: "healthy", model_name: naam } }]) });
    const t = tekst(kaart());
    expect(t).toMatch(/Embeddings Aan · bron: onbekend/);
    expect(t).not.toContain(naam);
  });
  it("afwijking toont stand en redencode in gewone taal; model nog niet berekend is leeg, geen '0 items'", () => {
    proef.staat = () => ({ data: lijst("recommender_status", [{ ...STATUS, status: "degraded", reason_code: "provider_order_not_first" }]) });
    expect(tekst(kaart())).toMatch(/Stand van het model Beperkt.*aanbieders van vergelijkbare titels/);
    expect(aanbevelingWeergave(lijst("recommender_status", [{ ...STATUS, model: { ...STATUS.model, items: 0, trained_at: null }, last_evaluation: null }]), undefined, false, NU, false)).toMatchObject({ staat: "leeg", waarde: null });
  });
  it("zonder meettijd: onbekend, ook met een getal in het antwoord", () => {
    expect(aanbevelingWeergave(lijst("recommender_status", [STATUS], null), undefined, false, NU, false)).toMatchObject({ staat: "onbekend", waarde: null });
  });
});

describe("H-2 scherm Aanbevelingen", () => {
  const status = lijst("recommender_status", [{ ...STATUS, status: "degraded", reason_code: "rebuild_failed" }]);
  const historie = lijst("recommender_evaluation", [
    { ...EVAL, id: EVAL.run_id }, { ...EVAL, run_id: "eval-20261201120000-aaaaaaaa", id: "eval-20261201120000-aaaaaaaa", finished_at: "2026-12-01T12:00:00Z", ndcg10: 0.3 },
  ]);
  const backups = lijst("backups", [{ id: "recommendations", observed_at: VERS, opslag_bytes: 2048, migratiekopieen: 1, dekking: "onbekend" }]);
  const vol = (pad: string) => paginas(pad) ?? { data: pad.includes("recommender_status") ? status : pad.includes("recommender_evaluation") ? historie : backups };

  it("grafiek, redencodes en dekkingsmatrix; geen enkele actie; deeplink alleen voor een beheerder", () => {
    proef.staat = vol;
    const h = scherm();
    expect(h).toContain('data-testid="aa-grafiek"');
    expect(tekst(h)).toContain("Validatie: NIET GEVALIDEERD (echte NAS)");
    expect(h).toMatch(/data-testid="aa-code-rebuild_failed" data-actief="true"/);
    expect(h).toMatch(/data-testid="aa-code-orphan_surge" data-actief="false"/);
    expect(h).toContain('data-testid="aa-dekkingsmatrix"');
    expect(tekst(h)).toMatch(/Back-up via de Hub \(B12\).*Onbekend/);
    expect(h).toContain('data-testid="aa-deeplink"');
    expect(h).not.toMatch(/<button|<form|type="submit"/);
    proef.rol = "viewer";
    expect(scherm()).not.toContain("aa-deeplink");
  });
  it("(a) geen evaluaties: 'onbekend, geen waarde', geen lege grafiek; fout toont trace_id", () => {
    proef.staat = (pad) => paginas(pad) ?? (pad.includes("recommender_evaluation") ? { data: lijst("recommender_evaluation", []) } : vol(pad));
    const h = scherm();
    expect(h).toContain('data-testid="aa-historie-leeg"');
    expect(h).not.toContain("aa-grafiek");
    proef.staat = (pad) => paginas(pad) ?? (pad.includes("recommender_evaluation") ? { error: new HubApiError(502, "source_unavailable", "x", {}, "tr-aa-2") } : vol(pad));
    expect(tekst(scherm())).toContain("tr-aa-2");
  });
  it("(c) een evaluatie met een vreemd veld of verkeerd run-ID maakt de historie onvolledig, niet getoond", () => {
    expect(evaluatieHistorie(lijst("recommender_evaluation", [{ ...EVAL, id: "o_" + "a".repeat(32) }]))).toBeNull();
    expect(evaluatieHistorie(lijst("recommender_evaluation", [{ ...EVAL, id: EVAL.run_id, dataset: "d_ml" }]))).toBeNull();
  });
  it("dekking blijft onbekend zonder backups-item; zonder koppeling en zonder pin eerlijk", () => {
    expect(backupDekking(null)).toMatchObject({ migratiekopie: "onbekend", hub: "onbekend" });
    expect(backupDekking(lijst("backups", [{ id: "recommendations", migratiekopieen: 0, opslag_bytes: 0 }]))).toMatchObject({ migratiekopie: "nee" });
    proef.staat = (pad) => paginas(pad) ?? { error: new HubApiError(409, "not_linked", "x") };
    const h = scherm();
    expect(h).toContain('data-staat="niet_gekoppeld"');
    expect(tekst(h)).toContain("Niet gekoppeld");
  });
});
