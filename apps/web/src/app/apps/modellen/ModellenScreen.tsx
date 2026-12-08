"use client";

import Link from "next/link";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { SERVER_SUBNAV, Subnav } from "@/components/Subnav";
import { Button, buttonVariants } from "@/components/ui/button";
import { HubApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { hasRole, useRole } from "@/lib/session";
import type { Role } from "@/lib/types";
import { useApi } from "@/lib/use-api";

/** Vorm van `GET /api/v1/catalog/model-apps` (hub.catalog.modelapps, S-P5-63). */
export interface Modelsoort {
  sleutel: string;
  kind: string;
  titel: string;
  producent: string | null;
  status: "uit" | "actief" | "niet_beschikbaar";
  reden: string | null;
  afnemers: string[];
  terugval: string;
  installeerbaar: boolean;
}
export interface ModellenOverzicht {
  soorten: Modelsoort[];
  gpu: { keuze_beschikbaar: boolean; standaard: string; tekst: string };
  observed_at: string;
}

const STATUS: Record<Modelsoort["status"], string> = { uit: "uit", actief: "actief", niet_beschikbaar: "niet beschikbaar" };
const GPU_REDEN = "De GPU-keuze is uit: besluit D08 heeft nog geen meting. Model-apps draaien zonder GPU.";
const AFNEMER: Record<string, string> = { "jelly-leon": "Jelly Leon", "zoeken-en-persoonlijke-ai": "Zoeken en persoonlijke AI" };

export function Soort({ s, rol, gpu }: { s: Modelsoort; rol: Role | undefined; gpu: ModellenOverzicht["gpu"] }) {
  const mag = hasRole(rol, "operator");
  return (
    <section className="rounded-lg border border-border p-4" data-testid={`soort-${s.sleutel}`} aria-labelledby={`h-${s.sleutel}`}>
      <h2 id={`h-${s.sleutel}`} className="text-lg font-semibold">{s.titel}</h2>
      <dl className="mt-2 grid gap-1 sm:grid-cols-[12rem_1fr]">
        <dt>Producent</dt>
        <dd data-testid="producent">{s.producent ?? (s.sleutel === "embeddings" ? "geen (besluit BG-06)" : "geen")}</dd>
        <dt>Status</dt>
        <dd data-testid="status">{STATUS[s.status]}</dd>
        <dt>Gebruikt door</dt>
        <dd data-testid="afnemers">{s.afnemers.length ? s.afnemers.map((a) => AFNEMER[a] ?? a).join(", ") : "niemand"}</dd>
        <dt>Zonder deze app</dt>
        <dd data-testid="terugval">{s.terugval}</dd>
        <dt>GPU</dt>
        <dd data-testid="gpu">
          {gpu.tekst}{" "}
          <Button uit aria-describedby={`gpu-reden-${s.sleutel}`}>GPU gebruiken</Button>
          <span id={`gpu-reden-${s.sleutel}`} className="block text-sm">{gpu.keuze_beschikbaar ? "Kies de GPU in de installatiewizard." : GPU_REDEN}</span>
        </dd>
      </dl>
      {s.reden ? <Melding soort="nogniet" titel="Niet beschikbaar" data-testid="reden"><p>{s.reden}</p></Melding> : null}
      {s.installeerbaar && mag ? (
        <Link href="/apps/installeren" className={buttonVariants({ variant: "primair" })} data-testid="installeren">
          {s.titel} installeren
        </Link>
      ) : null}
    </section>
  );
}

export function ModellenScreen() {
  const rol = useRole();
  const api = useApi<ModellenOverzicht>("/api/v1/catalog/model-apps", 300_000);
  const err = api.error instanceof HubApiError ? api.error : null;
  return (
    <>
      <PageHeader
        title="Lokale modellen"
        kruimel={[{ label: "Server", href: "/server" }, { label: "Apps", href: "/apps" }, { label: "Modellen" }]}
        intro="Optionele model-apps staan standaard uit. Per soort is er één producent; zonder die app werkt het klassieke alternatief gewoon door. Uit betekent bewust niet geïnstalleerd en telt niet mee in de gezondheid."
        meta={api.data ? `Bijgewerkt ${formatDateTime(api.data.observed_at)}` : undefined}
      />
      <Subnav items={SERVER_SUBNAV} label="Server" />
      <div className="flex flex-col gap-4" data-testid="modellen">
        {err && !api.data ? (
          <ErrorPanel error={err} title="Modellen ophalen mislukt" onRetry={() => void api.reload()} />
        ) : !api.data ? (
          <Loading text="Modellen laden…" />
        ) : (
          api.data.soorten.map((s) => <Soort key={s.sleutel} s={s} rol={rol} gpu={api.data!.gpu} />)
        )}
      </div>
    </>
  );
}
