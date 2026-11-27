"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Field } from "@/components/Field";
import { Melding } from "@/components/Melding";
import { Button } from "@/components/ui/button";
import { apiRequest, HubApiError } from "@/lib/api";
import { isUuid, uuidv4 } from "@/lib/uuid";
import { ADAPTERS, type Koppeling } from "./adapterweergave";

interface Wijziging { change_id: number; action_id: string; preview_hash: string }
type Keuze = Wijziging & { aanvraag: string };

const FOUTEN: Record<string, string> = {
  precondition_failed: "De koppeling is gewijzigd. Vernieuw de kaart en controleer de bestemming.",
  validation_error: "Controleer of de volledige MSO-machinesleutel is ingevoerd.",
  mso_recht_geweigerd: "MSO weigert de sleutel of de vereiste rechten.",
  mso_sleutel_ontbreekt: "Sla eerst een actiesleutel voor deze koppeling op.",
  mso_doelbinding_vervallen: "Bevestig eerst de actuele MSO-installatie.",
  preview_changed: "De wijziging is veranderd. Haal de actuele wijzigingen op.",
};

export function MsoActies({ koppeling, vernieuw }: { koppeling: Koppeling; vernieuw: () => Promise<void> }) {
  const invoer = useRef<HTMLInputElement>(null);
  const [bezig, zetBezig] = useState(false);
  const [fout, zetFout] = useState("");
  const [melding, zetMelding] = useState("");
  const [items, zetItems] = useState<Keuze[] | null>(null);
  const [voorstelId, zetVoorstelId] = useState("");
  const pad = `${ADAPTERS}/${koppeling.id}`;
  async function handeling(werk: () => Promise<void>) {
    zetBezig(true); zetFout(""); zetMelding(""); zetVoorstelId("");
    try { await werk(); }
    catch (e) {
      zetItems(null);
      zetFout((e instanceof HubApiError && FOUTEN[e.code]) || "De Hub kon de handeling bij MSO niet bevestigen.");
    } finally { zetBezig(false); }
  }
  async function bewaar() {
    const sleutel = invoer.current?.value;
    if (invoer.current) invoer.current.value = "";
    if (!sleutel) return;
    await apiRequest(pad + "/mso-actiesleutel", {
      method: "PUT", adapterCredential: sleutel, ifMatch: `"${koppeling.version}"`,
    });
    zetItems(null); zetMelding("Actiesleutel opgeslagen.");
    await vernieuw();
  }
  async function ophalen() {
    const { data } = await apiRequest<{ items: Wijziging[] }>(pad + "/mso-wijzigingen");
    zetItems(data.items.map((item) => ({ ...item, aanvraag: uuidv4() })));
  }
  async function voorstellen(w: Keuze) {
    const { data } = await apiRequest<{ request_id: string }>("/api/v1/actions", {
      method: "POST", idempotencyKey: w.aanvraag, body: {
        action_id: w.action_id, adapter_link_id: koppeling.id, target: { app_id: koppeling.app_id, change_id: w.change_id },
        parameters: { expected_preview_hash: w.preview_hash }, reason: "MSO-wijziging ter beoordeling.",
      },
    });
    if (isUuid(data.request_id)) zetVoorstelId(data.request_id);
  }
  return (
    <details className="flex flex-col gap-2">
      <summary className="min-h-touch cursor-pointer font-semibold">Wijzigingen goedkeuren via MSO</summary>
      <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); void handeling(bewaar); }}>
        <Field id={`mso-actiesleutel-${koppeling.id}`} label="Actiesleutel"
          help="Gebruik voor deze installatie een MSO-machinesleutel met de rechten read en changes:approve.">
          {(a) => <input {...a} ref={invoer} type="password" required maxLength={128} autoComplete="new-password" spellCheck={false} />}
        </Field>
        <div><Button type="submit" uit={bezig}>Actiesleutel opslaan</Button></div>
      </form>
      <Button uit={bezig} onClick={() => void handeling(ophalen)}>Open wijzigingen ophalen</Button>
      {items && (items.length ? <ul className="flex flex-col gap-2">{items.map((w) =>
        <li key={w.change_id}><Button uit={bezig} onClick={() => void handeling(() => voorstellen(w))}>
          Stel wijziging {w.change_id} voor · {w.action_id === "mso.sabnzbd.server_limits" ? "Nieuwsserverinstellingen" : "Snelheidslimieten"}
        </Button></li>)}</ul> : <p>MSO heeft geen open wijzigingen voor deze twee acties.</p>)}
      <div role="status">{bezig ? "Bezig…" : melding}
        {voorstelId && <Link className="losse-link" href={`/goedkeuringen/${voorstelId}`}>Bekijk het voorstel en de goedkeuring</Link>}
      </div>
      {fout && <Melding soort="fout" role="alert">{fout}</Melding>}
    </details>
  );
}
