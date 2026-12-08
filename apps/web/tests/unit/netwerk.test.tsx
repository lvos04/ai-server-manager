/** Scherm Netwerk (S-P5-56): onbekend en nog niet beschikbaar per tabblad, EX33, MAC alleen voor operator/beheerder, V-120 en alle tabbladen. */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Apparaat, Bevinding, DnsSamenvatting, Pagina, Peers, Tunnels, Verkeer } from "@/lib/netwerk";
import { DNS_NIET_AL_HET_VERKEER, bronStatus, classificatie, redenTekst } from "@/lib/netwerk";
import type { Role } from "@/lib/types";
import type { ApiState } from "@/lib/use-api";

const proef = vi.hoisted(() => ({ antwoorden: {} as Record<string, unknown>, standaard: undefined as unknown }));
vi.mock("@/lib/use-api", () => ({
  useApi: (pad: string | null): Partial<ApiState<unknown>> => ({ data: pad ? (proef.antwoorden[pad] ?? proef.standaard) : undefined, reload: vi.fn() }),
}));
vi.mock("next/navigation", () => ({ usePathname: () => "/netwerk", useRouter: () => ({ push: () => undefined }) }));

const { ApparatenTab, DnsTab, PrestatieTab, VpnTab, SignalenTab, RechtenTab } = await import("@/app/netwerk/NetwerkScreen");

const NU = "2026-12-08T12:00:00Z";
const OUD = "2026-12-08T09:00:00Z";
const MAC = "aa:bb:cc:dd:ee:0f";
const BRON = { source_id: "netalertx", status: "healthy", reason_code: "ok", observed_at: NU };
const ok = <T,>(resultaat: T) => ({ status: "ok", resultaat });
const APPARAAT: Apparaat = {
  id: "a1", mac: MAC, mac_masked: false, mac_randomized: false, display_name: "Apparaat 1", vendor: null, classification: "onbekend",
  status: "online", ip_address: "192.0.2.10", first_seen: NU, last_seen: NU, observed_at: NU, source_id: "netalertx",
};
const APPARATEN: Pagina<Apparaat> = { items: [APPARAAT], next_cursor: null, source: BRON };
const DNS: DnsSamenvatting = {
  source: { ...BRON, source_id: "adguard_home" }, resolver: { status: "actief", protection_enabled: true, version: "v0" },
  coverage: "alleen_dns_via_adguard", observed_at: NU, totals: { queries: 1200, blocked: 80 }, top_blocked_categories: { domeinen: { "tracker.voorbeeld.test": 40 } }, note_nl: null,
};
const VERKEER: Verkeer = {
  items: [{ onderwerp: { type: "apparaat", id: "a1", display_name: "Apparaat 1" }, bestemmingen: { label: "niet_beschikbaar", reden: "dns_niet_per_app_of_apparaat_bewaard" }, bandbreedte: { label: "niet_beschikbaar", reden: "geen_host_of_routerbron" } }],
  next_cursor: null,
  dns: { label: "geobserveerd", dekking: "alleen_dns_via_adguard", bestemmingen: [{ domein: "tracker.voorbeeld.test", label: "geobserveerd", geblokkeerd: 40 }] },
  toelichting_nl: DNS_NIET_AL_HET_VERKEER,
  source: DNS.source,
};
const PEERS: Peers = {
  source: { ...BRON, source_id: "tailscale" }, access_revoked: false,
  items: [{ id: "p1", display_name: "Telefoon", status: "healthy", online: true, last_seen: NU, key_expires_at: NU, tailnet_address: "100.64.0.1", address_masked: false, observed_at: NU }],
};
const TUNNELS: Tunnels = {
  source: { ...BRON, source_id: "cloudflared" },
  items: [{ id: "t1", status: "degraded", reason_code: null, cert_expires_at: NU, exposes_admin: true, public_targets: [{ doel: "hub", doel_nl: "Hub" }], findings: [{ ernst: "hoog", doel: "hub", doel_nl: "Hub", uitleg_nl: "Dit beheerdoel hoort alleen via LAN of VPN bereikbaar te zijn." }], observed_at: NU }],
};
const BEVINDING: Bevinding = {
  id: "b1", categorie: "nieuw_apparaat", regel: "nieuw_apparaat", ernst: "laag", zekerheid: 0.6, status: "open",
  uitleg_nl: "Er is een nieuw apparaat gezien dat nog niemand kent.", bewijs: [{ soort: "regeltoets", regel: "nieuw_apparaat", waarde: NU }],
  device_id: "a1", created_at: NU, updated_at: NU,
};

const zet = () => {
  proef.antwoorden = {
    "/api/v1/netwerk/apparaten?limit=50": ok(APPARATEN),
    "/api/v1/netwerk/dns": ok(DNS),
    "/api/v1/netwerk/verkeer?limit=50": ok(VERKEER),
    "/api/v1/netwerk/vpn": ok(PEERS),
    "/api/v1/netwerk/tunnels": ok(TUNNELS),
    "/api/v1/netwerk/bevindingen?limit=50&status=open": ok({ items: [BEVINDING], next_cursor: null }),
  };
};
const tabs = (rol: Role) => [
  renderToStaticMarkup(<ApparatenTab rol={rol} />),
  renderToStaticMarkup(<DnsTab rol={rol} />),
  renderToStaticMarkup(<PrestatieTab />),
  renderToStaticMarkup(<VpnTab />),
  renderToStaticMarkup(<SignalenTab rol={rol} />),
];

beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(NU)); proef.standaard = undefined; zet(); });
afterEach(() => { vi.useRealTimers(); });

describe("negatief", () => {
  it("home-control-hub onbereikbaar → Onbekend met reden op elk tabblad, geen lege lijst", () => {
    proef.antwoorden = {};
    proef.standaard = { status: "onbekend", reden: "bron_niet_bereikbaar" };
    for (const html of tabs("admin")) {
      expect(html).toContain('data-testid="onbekend"');
      expect(html).toContain("home-control-hub is niet bereikbaar.");
      expect(html).not.toContain("<table");
      expect(html).not.toContain("Geen apparaten");
      expect(html).not.toContain("Geen signalen");
    }
  });

  it("ongeldig_antwoord heeft een eigen Nederlandse zin", () => {
    expect(redenTekst("ongeldig_antwoord")).toBe("home-control-hub gaf een onverwacht antwoord.");
  });

  it("EX33: een nieuw of onbekend apparaat heet Onbekend en nergens malware of verdacht", () => {
    const html = renderToStaticMarkup(<ApparatenTab rol="admin" />);
    expect(html).toContain("Onbekend");
    expect(html.toLowerCase()).not.toContain("malware");
    expect(html.toLowerCase()).not.toContain("verdacht");
    for (const c of ["malware", "verdacht", undefined, ""]) expect(classificatie(c)).toBe("Onbekend");
    const bev = renderToStaticMarkup(<SignalenTab rol="admin" />);
    expect(bev).toContain("Nieuw apparaat (onbekend)");
    expect(bev.toLowerCase()).not.toContain("malware");
  });

  it("viewer ziet geen MAC-adres en geen knop Uitzondering of maatregel", () => {
    const html = tabs("viewer").join("");
    expect(html).not.toContain(MAC);
    expect(html).not.toContain("MAC-adres");
    expect(html).not.toContain("Uitzondering aanvragen");
    expect(html).not.toContain("Maatregel voorstellen");
    expect(html).not.toContain("Markeer als");
    const admin = tabs("admin").join("");
    expect(admin).toContain(MAC);
    expect(admin).toContain("Uitzondering aanvragen");
  });

  it("501 bron niet ingesteld → Nog niet beschikbaar met de reden uit het antwoord", () => {
    const reden = "Tailscale is nog niet als bron ingesteld of staat uit; stel het adres van de bron in (zie ADR-0019).";
    proef.antwoorden["/api/v1/netwerk/vpn"] = { status: "niet_beschikbaar", reden, capability: "network.vpn.status.read" };
    const html = renderToStaticMarkup(<VpnTab />);
    expect(html).toContain("Nog niet beschikbaar");
    expect(html).toContain(reden);
    expect(html).toContain('data-testid="tunnels"');
  });

  it("V-120: een verouderde meting houdt Beperkt of Storing met de tijd van de laatste meting", () => {
    const nu = Date.parse(NU);
    for (const [status, woord] of [["degraded", "Beperkt"], ["down", "Storing"]] as const) {
      const { view, verouderd } = bronStatus({ source_id: "x", status, reason_code: null, observed_at: OUD }, nu);
      expect(verouderd).toBe(true);
      expect(view.tone).toBe(status);
      expect(view.label).toContain(woord);
      expect(view.label).toContain("stand van");
      expect(view.label).not.toContain("Verouderd");
    }
    expect(bronStatus({ source_id: "x", status: "healthy", reason_code: null, observed_at: OUD }, nu).view.label).toContain("Verouderd");
    proef.antwoorden["/api/v1/netwerk/dns"] = ok({ ...DNS, source: { ...DNS.source, status: "degraded", observed_at: OUD } });
    const html = renderToStaticMarkup(<DnsTab rol="admin" />);
    expect(html).toContain("Beperkt · stand van");
    expect(html).toContain("verouderd");
  });
});

describe("positief: alle tabbladen", () => {
  it("Apparaten: zoeken, filter, nieuw sinds en historie", () => {
    const html = renderToStaticMarkup(<ApparatenTab rol="operator" />);
    expect(html).toContain("Zoeken op naam of adres");
    expect(html).toContain("Nieuw sinds");
    expect(html).toContain("Historie Apparaat 1");
    expect(html).toContain("1 apparaten op deze pagina");
  });

  it("DNS: samenvatting met dekking en de vaste zin", () => {
    const html = renderToStaticMarkup(<DnsTab rol="operator" />);
    expect(html).toContain("Alleen DNS-vragen via AdGuard Home");
    expect(html).toContain(DNS_NIET_AL_HET_VERKEER);
    expect(html).toContain("tracker.voorbeeld.test");
  });

  it("Netwerkprestatie: geobserveerd, geschat en niet beschikbaar zichtbaar bij de gegevens", () => {
    const html = renderToStaticMarkup(<PrestatieTab />);
    for (const w of ["geobserveerd", "geschat", "niet beschikbaar"]) expect(html).toContain(`>${w}<`);
    expect(html).toContain('data-meetlabel="niet_beschikbaar"');
    expect(html).toContain(DNS_NIET_AL_HET_VERKEER);
  });

  it("VPN en tunnels: peers met versheid en waarschuwing voor een publiek beheerdoel", () => {
    const html = renderToStaticMarkup(<VpnTab />);
    expect(html).toContain("Telefoon");
    expect(html).toContain("Laatste meting");
    expect(html).toContain("Beheerdoel publiek bereikbaar: Hub");
  });

  it("Signalen: bewijs, ernst, zekerheid, markeren en maatregel als voorstel", () => {
    const html = renderToStaticMarkup(<SignalenTab rol="admin" />);
    expect(html).toContain("Bewijs (1)");
    expect(html).toContain('data-ernst="laag"');
    expect(html).toContain('data-zekerheid="waarschijnlijk"');
    expect(html).toContain("Markeer als onterecht");
    expect(html).toContain("Maatregel voorstellen");
  });

  it("Rechten: overzicht per rol en niemand voert direct uit", () => {
    const html = renderToStaticMarkup(<RechtenTab rol="viewer" />);
    expect(html).toContain("Iets direct uitvoeren op router, DNS of firewall");
    expect(html).toContain("kijker");
  });
});
