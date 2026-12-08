"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useApi } from "@/lib/use-api";
import {
  MELDING, SPRAAK, apparaatId, bevestigEnBepaal, browserDeps, geefToestemming, maakSessie, probeer, pushToTalk, spreekUit, verwerkSpraak, wisEigenSessies,
  type IntentieUitkomst, type Lezing, type SpraakDeps, type Status,
} from "@/lib/spraak";

export type Stand = "rust" | "opnemen" | "bezig";
export interface Weergave {
  stand: Stand;
  /** `null` = nog niet bekend; "uit" = spraak niet beschikbaar (dienst of browser); de reden staat in `uitReden`. */
  uitReden: string | null;
  tts: boolean;
  uitspraakAan: boolean;
  gedempt: boolean;
  melding: string | null;
  waarschuwing: boolean;
  toestemmingNodig: boolean;
  voorstel: IntentieUitkomst | null;
  transcriptKlaar: boolean;
  wisBevestiging: boolean;
}
export interface Handlers {
  druk: () => void; los: () => void; annuleer: () => void; toestemming: () => void; uitspraak: (aan: boolean) => void; demp: (aan: boolean) => void;
  bevestig: () => void; wisVraag: () => void; wis: () => void; annuleerWis: () => void;
}

/** Zuivere weergave (testbaar zonder browser). */
export function SpraakWeergave({ w, h }: { w: Weergave; h: Handlers }) {
  const kanPraten = w.uitReden === null;
  return <section className="stack" aria-labelledby="spraak-kop" data-testid="spraak">
    <h3 id="spraak-kop">Spraak</h3>
    <p id="spraak-uitleg">Houd de knop ingedrukt om te praten. De herkende tekst komt in het tekstveld; jij bevestigt en verstuurt zelf.</p>
    {kanPraten
      ? <Button type="button" variant="secundair" aria-pressed={w.stand === "opnemen"} aria-describedby="spraak-uitleg" bezig={w.stand === "bezig"}
        onPointerDown={h.druk} onPointerUp={h.los} onPointerCancel={h.annuleer} onPointerLeave={h.annuleer} onBlur={h.annuleer} onKeyDown={e => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) h.druk(); } }}
        onKeyUp={e => { if (e.key === " " || e.key === "Enter") h.los(); }}>{w.stand === "opnemen" ? "Loslaten om te stoppen" : "Houd ingedrukt om te praten"}</Button>
      : <><Button type="button" uit aria-disabled="true" aria-describedby="spraak-reden">Houd ingedrukt om te praten</Button>
        <p id="spraak-reden" role="status">{w.uitReden}</p></>}
    <p data-testid="privacy-indicator" aria-live="polite">{w.stand === "opnemen" ? "● De microfoon is open. Er wordt nu opgenomen." : "De microfoon is dicht."}</p>
    {w.toestemmingNodig && <div className="stack"><p>Voor spraak is toestemming nodig voor de microfoon en spraakverwerking op dit apparaat. Ruwe audio wordt niet bewaard.</p>
      <Button type="button" variant="primair" onClick={h.toestemming}>Toestemming geven voor dit apparaat</Button></div>}
    {w.melding && <p role="status" data-testid="spraak-melding">{w.melding}</p>}
    {w.waarschuwing && <p role="alert" data-testid="lage-zekerheid">Let op: ik ben niet zeker of ik je goed verstond. Controleer de tekst voordat je iets verstuurt.</p>}
    {w.transcriptKlaar && <Button type="button" onClick={h.bevestig}>Bevestig tekst en bepaal wat ik bedoel</Button>}
    {w.voorstel?.soort === "voorstel" && <p role="status" data-testid="voorstel">{w.voorstel.melding} <Link className="losse-link" href={w.voorstel.verwijzing}>Bekijk het voorstel bij Goedkeuringen</Link></p>}
    {w.voorstel?.soort === "antwoord" && <p role="status">{w.voorstel.tekst}</p>}
    {w.voorstel?.soort === "onbekend" && <p role="status">{w.voorstel.melding}</p>}
    {w.tts
      ? <><label><input type="checkbox" checked={w.uitspraakAan} onChange={e => h.uitspraak(e.target.checked)} /> Antwoord uitspreken (staat standaard uit)</label>
        <label><input type="checkbox" checked={w.gedempt} onChange={e => h.demp(e.target.checked)} /> Geluid dempen</label>
        {w.gedempt && <p role="status">{MELDING.gedempt}</p>}</>
      : <p>{MELDING.uitspraak_niet_beschikbaar}</p>}
    <p>Audio wordt niet opgeslagen. Transcripten blijven alleen tijdens deze sessie (max. 1 uur) en verdwijnen direct bij wissen.</p>
    {w.wisBevestiging
      ? <div role="alertdialog" aria-label="Spraaksessies wissen bevestigen" className="stack"><p>Alle eigen spraaksessies en transcripten verwijderen?</p>
        <Button type="button" variant="gevaar" onClick={h.wis}>Ja, wis mijn sessies</Button><Button type="button" onClick={h.annuleerWis}>Annuleren</Button></div>
      : <Button type="button" variant="secundair" onClick={h.wisVraag}>Eigen spraaksessies wissen</Button>}
  </section>;
}

/** Spraakbediening naast het tekstveld van de chat. `onTekst` zet de herkende tekst in dat veld; er wordt nooit verzonden. */
export function SpraakBediening({ onTekst, antwoord, deps: gegeven }: { onTekst: (t: string) => void; antwoord: string | null; deps?: SpraakDeps }) {
  const status = useApi<Lezing<Status>>(`${SPRAAK}/status`);
  const [stand, zetStand] = useState<Stand>("rust");
  const [melding, zetMelding] = useState<string | null>(null);
  const [waarschuwing, zetWaarschuwing] = useState(false);
  const [toestemmingNodig, zetToestemming] = useState(false);
  const [harduit, zetHarduit] = useState<string | null>(null);
  const [uitspraakAan, zetUitspraak] = useState(false);
  const [gedempt, zetGedempt] = useState(false);
  const [voorstel, zetVoorstel] = useState<IntentieUitkomst | null>(null);
  const [transcript, zetTranscript] = useState<string | null>(null);
  const [wisBevestiging, zetWis] = useState(false);
  const demp = useRef(false);
  const sessie = useRef<string | null>(null);
  const apparaat = useRef(apparaatId());
  const d = useMemo(() => gegeven ?? browserDeps(() => demp.current), [gegeven]);
  const pt = useMemo(() => pushToTalk(d), [d]);
  useEffect(() => () => { pt.annuleer(); }, [pt]); // microfoon dicht bij het verlaten van de pagina
  const dienst = status.data?.status === "ok" ? status.data.resultaat : null;
  const uitReden = harduit ?? (status.data && !dienst ? MELDING.niet_beschikbaar : null);
  const tts = dienst?.capabilities?.tts === "available";

  async function sessieId(): Promise<string | null> {
    sessie.current ??= await maakSessie(d, apparaat.current);
    return sessie.current;
  }
  async function druk() {
    if (stand !== "rust") return;
    zetMelding(null); zetWaarschuwing(false); zetVoorstel(null);
    const s = await pt.druk();
    if (s.soort === "afgebroken") return;
    if (s.soort !== "opname") { zetHarduit(MELDING[s.soort]); return; }
    zetStand("opnemen");
  }
  function annuleer() { if (pt.annuleer()) zetStand("rust"); }
  async function los() {
    const o = pt.los();
    if (!o) return;
    zetStand("bezig");
    try {
      const id = await sessieId();
      if (!id) { o.annuleer(); zetHarduit(MELDING.niet_beschikbaar); return; }
      const u = await verwerkSpraak(d, id, o);
      if (u.soort === "niet_beschikbaar") zetHarduit(u.melding);
      else if (u.soort === "transcript") { onTekst(u.tekst); zetWaarschuwing(u.laag); zetTranscript(u.id); }
      else zetMelding("Ik heb niets gehoord. Probeer het opnieuw of typ je vraag.");
    } catch (e) {
      const nodig = e instanceof Error && "code" in e && (e as { code: string }).code === "toestemming_ontbreekt";
      if (nodig) zetToestemming(true); else zetMelding("Spraak werkte nu niet. Typ je vraag; dat werkt altijd.");
    } finally { zetStand("rust"); }
  }
  const h: Handlers = {
    druk: () => { void druk(); }, annuleer, los: () => { void los(); },
    toestemming: () => { void probeer(async () => {
      const ok = await geefToestemming(d, apparaat.current, dienst?.consent_text_version ?? "b15-2026-12");
      zetToestemming(!ok); zetMelding(ok ? "Toestemming gegeven. Je kunt nu spreken." : "Toestemming geven lukte niet. Typen werkt gewoon.");
    }, zetMelding); },
    uitspraak: aan => { zetUitspraak(aan); if (aan && antwoord) void probeer(() => leesVoor(antwoord), zetMelding); },
    demp: aan => { demp.current = aan; zetGedempt(aan); },
    bevestig: () => { void probeer(async () => {
      const id = sessie.current;
      if (!id || !transcript) return;
      zetVoorstel(await bevestigEnBepaal(d, id, transcript));
      zetTranscript(null);
    }, zetMelding); },
    wisVraag: () => zetWis(true), annuleerWis: () => zetWis(false),
    wis: () => { void probeer(async () => {
      const n = await wisEigenSessies(d);
      sessie.current = null; zetTranscript(null); zetWis(false);
      zetMelding(`${n} spraaksessie${n === 1 ? "" : "s"} gewist.`);
    }, zetMelding); },
  };
  async function leesVoor(tekst: string) {
    const id = await sessieId();
    if (!id) return;
    const u = await spreekUit(d, id, tekst);
    if (u.soort === "niet_beschikbaar") zetMelding(MELDING.uitspraak_niet_beschikbaar);
  }
  const vorig = useRef<string | null>(null);
  useEffect(() => {
    if (!antwoord || antwoord === vorig.current) return;
    vorig.current = antwoord;
    if (uitspraakAan) void probeer(() => leesVoor(antwoord), zetMelding);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- leesVoor is elke render nieuw; `vorig` bewaakt dubbel voorlezen
  }, [antwoord, uitspraakAan]);
  return <SpraakWeergave h={h} w={{ stand, uitReden, tts, uitspraakAan, gedempt, melding, waarschuwing, toestemmingNodig, voorstel, transcriptKlaar: transcript !== null, wisBevestiging }} />;
}
