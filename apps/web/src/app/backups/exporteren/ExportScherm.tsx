"use client";

import { useRef, useState } from "react";
import { GeheimVeld } from "@/components/GeheimVeld";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { RolMelding } from "@/components/RolMelding";
import { Button } from "@/components/ui/button";
import { foutTekst, haalBundel, MIN_WACHTZIN, startExport } from "@/lib/draagbaar";
import { hasRole, useRole } from "@/lib/session";
import { BackupNav } from "../BackupNav";

export type ExportStand = "invullen" | "bezig" | "klaar" | "fout";

export function ExportWeergave({ stand, fout, veldfout, onSubmit, wachtzinRef, herhaalRef, onOpnieuw }: {
  stand: ExportStand; fout?: string; veldfout?: string; onSubmit: () => void;
  wachtzinRef?: React.Ref<HTMLInputElement>; herhaalRef?: React.Ref<HTMLInputElement>; onOpnieuw?: () => void;
}) {
  const bezig = stand === "bezig";
  return (
    <section className="card stack" aria-labelledby="export-titel" data-testid="export">
      <h2 id="export-titel">Hub exporteren</h2>
      <p>Maak een versleutelde bundel van de Hub. Daarmee herstel je later op een lege Hub, bijvoorbeeld na een verhuizing.</p>
      <Melding soort="beperkt" titel="De wachtzin wordt nergens bewaard" data-testid="wachtzin-waarschuwing">
        <p>Kies een wachtzin van minstens {MIN_WACHTZIN} tekens en bewaar die zelf. Zonder de wachtzin is de bundel onbruikbaar en kan niemand hem terughalen.</p>
      </Melding>
      {stand === "klaar" ? (
        <Melding soort="info" titel="Export klaar" role="status"><p>De bundel is gedownload. Bewaar het bestand en de wachtzin apart van elkaar.</p>
          {onOpnieuw ? <Button onClick={onOpnieuw}>Nog een export maken</Button> : null}</Melding>
      ) : (
        <form className="form" onSubmit={(e) => { e.preventDefault(); onSubmit(); }} noValidate aria-busy={bezig}>
          <GeheimVeld id="export-wachtzin" label="Wachtzin" help={`Minstens ${MIN_WACHTZIN} tekens.`} error={veldfout} inputRef={wachtzinRef ?? null} autoComplete="new-password" />
          <GeheimVeld id="export-wachtzin2" label="Wachtzin herhalen" inputRef={herhaalRef ?? null} autoComplete="new-password" />
          {bezig ? <p role="status">De bundel wordt gemaakt…</p> : null}
          {stand === "fout" && fout ? <Melding soort="fout" titel="Exporteren mislukt" role="alert" data-testid="export-fout"><p>{fout}</p></Melding> : null}
          <div className="row"><Button type="submit" variant="primair" bezig={bezig}>{bezig ? "Bezig…" : "Exporteren en downloaden"}</Button></div>
        </form>
      )}
    </section>
  );
}

export function ExportScherm() {
  const rol = useRole();
  const w1 = useRef<HTMLInputElement>(null);
  const w2 = useRef<HTMLInputElement>(null);
  const [stand, setStand] = useState<ExportStand>("invullen");
  const [fout, setFout] = useState<string>();
  const [veldfout, setVeldfout] = useState<string>();
  const lopend = useRef(false);

  const submit = async () => {
    if (lopend.current || !w1.current || !w2.current) return;
    const z = w1.current.value;
    const herhaal = w2.current.value;
    if (z.length < MIN_WACHTZIN) return setVeldfout(`Minstens ${MIN_WACHTZIN} tekens.`);
    if (z !== herhaal) return setVeldfout("De wachtzinnen zijn niet gelijk.");
    setVeldfout(undefined);
    lopend.current = true;
    setStand("bezig");
    try {
      const blob = await haalBundel(await startExport(z));
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "hub-export.hub";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStand("klaar");
    } catch (e) {
      setFout(foutTekst(e));
      setStand("fout");
    } finally {
      lopend.current = false;
      if (w1.current) w1.current.value = "";
      if (w2.current) w2.current.value = "";
    }
  };

  return <>
    <PageHeader title="Exporteren" intro="Een versleutelde bundel van de Hub om elders te herstellen." />
    <BackupNav />
    {hasRole(rol, "admin")
      ? <ExportWeergave stand={stand} fout={fout} veldfout={veldfout} wachtzinRef={w1} herhaalRef={w2} onSubmit={() => void submit()} onOpnieuw={() => setStand("invullen")} />
      : <RolMelding>Alleen een beheerder kan de Hub exporteren.</RolMelding>}
  </>;
}
