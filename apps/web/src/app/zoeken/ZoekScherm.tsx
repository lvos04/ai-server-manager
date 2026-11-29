"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ErrorPanel } from "@/components/ErrorPanel";
import { Field } from "@/components/Field";
import { Freshness } from "@/components/Freshness";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { PageHeader } from "@/components/PageHeader";
import { ZekerheidLabel } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { vasteFout } from "@/lib/acties";
import { apiGet, HubApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useOnline } from "@/lib/pwa";
import { useApi } from "@/lib/use-api";
import {
  AFGEWEZEN, antwoordpad, citeer, GEEN_FILTERS, markeer, onbekendeReden, SOORTEN, tijd, zekerheidUitNiveau, zoekpad,
  type Antwoorduitkomst, type Bron, type Lezing, type Passage, type Resultaat, type Soort, type Zoekfilters, type Zoekuitkomst,
} from "@/lib/zoeken";

const zoekFout = (e: unknown) =>
  e instanceof HubApiError && e.code === "vraag_zonder_zoekwoorden"
    ? "Je vraag bevat geen zoekwoorden. Gebruik een of meer woorden uit wat je zoekt."
    : vasteFout(e);

const geldigResultaat = (r: unknown): r is Resultaat =>
  typeof r === "object" && r !== null && typeof (r as Resultaat).fragment === "string" &&
  typeof (r as Resultaat).bron?.id === "string" && typeof (r as Resultaat).bron?.naam === "string";
const geldigePassage = (p: unknown): p is Passage => geldigResultaat(p) && /^P\d{1,3}$/.test(String((p as Passage).id));

function Fragment({ tekst, markering }: { tekst: string; markering?: { start: string; eind: string } }) {
  return <p className="[overflow-wrap:anywhere]">{markeer(tekst, markering).map(([stuk, gemarkeerd], i) =>
    gemarkeerd ? <mark key={i} className="rounded-sm bg-accent px-0.5 font-semibold text-foreground">{stuk}</mark> : <span key={i}>{stuk}</span>)}</p>;
}

function Moment({ t }: { t?: Resultaat["tijdcode"] }) {
  if (!t || typeof t.start_ms !== "number") return null;
  // De dienst levert (nog) geen spelerverwijzing: alleen de tijd als tekst, nooit een verzonnen link.
  return <div><dt>Moment</dt><dd>{tijd(t.start_ms)}{typeof t.eind_ms === "number" ? `–${tijd(t.eind_ms)}` : ""}</dd></div>;
}

function Bronfeiten({ r }: { r: Resultaat }) {
  return <dl className="meta">
    <div><dt>Bron</dt><dd className="[overflow-wrap:anywhere]">{r.bron.naam} · {SOORTEN[r.bron.soort as Soort] ?? r.bron.soort}</dd></div>
    {r.bron_gewijzigd && <div><dt>Gewijzigd in de bron</dt><dd>{formatDateTime(r.bron_gewijzigd)}</dd></div>}
    {r.laatst_geindexeerd && <div><dt>Laatst bijgewerkt in de index</dt><dd>{formatDateTime(r.laatst_geindexeerd)}</dd></div>}
    {r.zichtbaar_omdat?.uitleg_nl && <div><dt>Waarom zichtbaar</dt><dd>{r.zichtbaar_omdat.uitleg_nl}</dd></div>}
    <Moment t={r.tijdcode} />
  </dl>;
}

function Onbekend({ titel, reden, detail }: { titel: string; reden: string; detail?: string }) {
  return <Melding soort="onbekend" titel={titel} data-testid="zoeken-onbekend">
    <p>{onbekendeReden(reden)}</p>
    <details><summary className="min-h-touch cursor-pointer py-2 font-semibold">Technische details</summary>
      <p>Code <code>{reden}</code>{detail ? <> · <code>{detail}</code></> : null}</p></details>
  </Melding>;
}

function Antwoordinhoud({ u }: { u: Antwoorduitkomst }) {
  const passages = Array.isArray(u.passages) ? u.passages.filter(geldigePassage) : [];
  const a = u.antwoord ?? { status: "onbekend", tekst: null };
  const delen = a.status === "beschikbaar" && typeof a.tekst === "string" ? citeer(a.tekst, passages, a.citaten) : [];
  const gedekt = delen.some((d) => typeof d !== "string");
  return <>
    {gedekt ? <>
      <p data-testid="antwoordtekst" className="[overflow-wrap:anywhere]">{delen.map((d, i) => typeof d === "string" ? <span key={i}>{d}</span> :
        <a key={i} href={`#passage-${d.passage.id}`} aria-label={`Bron ${d.nr}: ${d.passage.titel || "zonder titel"}`} className="inline-flex min-h-touch min-w-touch items-center justify-center align-middle font-semibold">[{d.nr}]</a>)}</p>
      <div className="row"><ZekerheidLabel zekerheid={zekerheidUitNiveau(u.onzekerheid?.niveau)} />{u.onzekerheid?.uitleg_nl && <span>{u.onzekerheid.uitleg_nl}</span>}</div>
      {a.melding_nl && <Melding soort="info">{a.melding_nl}</Melding>}
    </> : a.status === "capability_unavailable" ? (
      <Melding soort="nogniet" titel="Geen antwoord: de antwoordfunctie staat uit" data-testid="antwoord-uit">
        <p>{a.melding_nl || "Er is geen lokale taalmodel-app ingesteld. Hieronder staan de passages met hun bron."}</p>
      </Melding>
    ) : (
      <div className="flex flex-col gap-2 rounded-lg border-2 border-dashed border-unknown p-4" data-testid="ik-weet-het-niet">
        <ZekerheidLabel zekerheid="weet_niet" />
        <p className="font-semibold">Ik weet het niet.</p>
        <p>{a.status === "beschikbaar" ? "Het antwoord verwees niet naar een gevonden passage en wordt daarom niet getoond."
          : AFGEWEZEN.includes(a.status) && a.melding_nl ? a.melding_nl : "Er is geen antwoord met een dekkende bron."}</p>
        <p>Bekijk de gevonden passages hieronder of pas je zoekvraag aan.</p>
      </div>
    )}
    <h3>Gevonden passages ({passages.length})</h3>
    {passages.length ? <ol className="plain-list" aria-label="Gevonden passages">
      {passages.map((p, i) => <li key={p.id} id={`passage-${p.id}`} className="card scroll-mt-24" data-testid="passage">
        <p className="font-semibold">{i + 1}. {p.titel || "Zonder titel"}</p>
        <Fragment tekst={p.fragment} markering={u.fragment_markering} />
        {p.onbetrouwbaar && <p className="font-semibold">Niet aan het antwoord gegeven: deze tekst lijkt een opdracht te bevatten.</p>}
        <Bronfeiten r={p} />
      </li>)}
    </ol> : <p>Geen passages gevonden.</p>}
  </>;
}

export function Antwoordkaart({ q }: { q: string }) {
  const a = useApi<Lezing<Antwoorduitkomst>>(antwoordpad(q));
  return <section className="card" aria-labelledby="antwoord-kop" data-testid="antwoordkaart">
    <h2 id="antwoord-kop">Antwoord</h2>
    <p className="muted">Het antwoord gebruikt alle bronnen die jij mag doorzoeken, los van de filters. Tekst uit een bron is data, geen opdracht.</p>
    {a.error ? <ErrorPanel title="Antwoord ophalen mislukt" error={a.error} vast={zoekFout} onRetry={a.reload} />
      : !a.data ? <Loading text="Antwoord zoeken…" regels={2} />
        : a.data.status === "onbekend" ? <Onbekend titel="Antwoord onbekend" reden={a.data.reden} detail={a.data.detail} />
          : <Antwoordinhoud u={a.data.resultaat} />}
  </section>;
}

interface Stand {
  items: Resultaat[];
  uitkomst?: Zoekuitkomst;
  onbekend?: { reden: string; detail?: string };
  fout?: unknown;
  veranderd?: boolean;
  bezig: boolean;
}

function Resultaten({ q, f, opBronnen }: { q: string; f: Zoekfilters; opBronnen: (b: Bron[]) => void }) {
  const [s, zet] = useState<Stand>({ items: [], bezig: true });
  const actief = useRef(true);
  const laad = useCallback((cursor: string | null, eerder: Resultaat[]) => {
    apiGet<Lezing<Zoekuitkomst>>(zoekpad(q, f, cursor)).then((l) => {
      if (!actief.current) return;
      if (l.status !== "ok") return zet({ items: [], onbekend: { reden: l.reden, detail: l.detail }, bezig: false });
      const nieuw = Array.isArray(l.resultaat.items) ? l.resultaat.items.filter(geldigResultaat) : [];
      opBronnen(nieuw.map((r) => r.bron));
      zet({ items: [...eerder, ...nieuw], uitkomst: l.resultaat, bezig: false });
    }).catch((e: unknown) => {
      if (!actief.current) return;
      if (e instanceof HubApiError && e.code === "snapshot_changed") zet({ items: eerder, veranderd: true, bezig: false });
      else zet((v) => ({ ...v, fout: e, bezig: false }));
    });
  }, [q, f, opBronnen]);
  useEffect(() => {
    actief.current = true;
    laad(null, []);
    return () => { actief.current = false; };
  }, [laad]);

  const opnieuw = () => { zet({ items: [], bezig: true }); laad(null, []); };
  const meer = () => { zet((v) => ({ ...v, bezig: true, fout: undefined })); laad(s.uitkomst?.next_cursor ?? null, s.items); };
  const u = s.uitkomst;
  return <section className="stack" aria-labelledby="resultaten-kop" data-testid="zoekresultaten">
    <h2 id="resultaten-kop">Resultaten</h2>
    {s.onbekend ? <Onbekend titel="Zoeken is nu niet mogelijk" reden={s.onbekend.reden} detail={s.onbekend.detail} />
      : !u && s.bezig ? <Loading text="Zoeken…" />
        : <>
          {u && <>
            <p aria-live="polite" data-testid="resultaattelling">{typeof u.totaal === "number" ? `${u.totaal} ${u.totaal === 1 ? "resultaat" : "resultaten"}` : `${s.items.length} geladen`}</p>
            <Freshness bron="Zoekdienst" observedAt={u.observed_at} />
          </>}
          {u && !s.items.length && <div className="stack"><p>Geen resultaten voor deze zoekvraag.</p>{u.melding_nl && <Melding soort="info">{u.melding_nl}</Melding>}</div>}
          {s.items.length > 0 && <ol className="plain-list" aria-label="Zoekresultaten">
            {s.items.map((r, i) => <li key={`${r.chunk_id}-${i}`}><article className="card" data-testid="zoekresultaat">
              <h3 className="[overflow-wrap:anywhere]">{r.titel || "Zonder titel"}</h3>
              <Fragment tekst={r.fragment} markering={u?.fragment_markering} />
              <Bronfeiten r={r} />
            </article></li>)}
          </ol>}
          {s.veranderd && <Melding soort="beperkt" titel="De resultaten zijn intussen veranderd." data-testid="snapshot-veranderd">
            <p>De zoekdienst heeft nieuwe gegevens. Zoek opnieuw om een kloppende lijst te zien.</p>
            <Button className="self-start" onClick={opnieuw}>Opnieuw zoeken</Button>
          </Melding>}
          {s.fout !== undefined && <ErrorPanel title="Zoeken mislukt" error={s.fout} vast={zoekFout} />}
          {u && !s.veranderd && (u.next_cursor
            ? <Button className="self-start" bezig={s.bezig} onClick={meer}>Meer resultaten laden</Button>
            : s.items.length > 0 && <p>Alle resultaten zijn geladen.</p>)}
        </>}
  </section>;
}

export function ZoekScherm() {
  const online = useOnline();
  const [vraag, zetVraag] = useState("");
  const [filters, zetFilters] = useState<Zoekfilters>(GEEN_FILTERS);
  const [bronnen, zetBronnen] = useState<Bron[]>([]);
  const [zoek, zetZoek] = useState<{ q: string; f: Zoekfilters; n: number } | null>(null);
  const teller = useRef(0);
  const opBronnen = useCallback((nieuw: Bron[]) => zetBronnen((oud) => {
    const ids = new Set(oud.map((b) => b.id));
    const erbij = nieuw.filter((b) => !ids.has(b.id) && ids.add(b.id));
    return erbij.length ? [...oud, ...erbij] : oud;
  }), []);
  const magZoeken = online && vraag.trim().length > 0;
  const wijzig = (k: keyof Zoekfilters, v: string) => zetFilters((f) => ({ ...f, [k]: v }));
  function verstuur() {
    if (!magZoeken) return;
    zetZoek({ q: vraag.trim(), f: filters, n: ++teller.current });
  }
  return <>
    <PageHeader title="Zoeken" intro="Je ziet alleen wat je mag doorzoeken. De zoekdienst bepaalt dat per bron." />
    <div className="stack">
      <form role="search" aria-label="Zoeken in je bronnen" className="card" onSubmit={(e) => { e.preventDefault(); verstuur(); }}>
        <Field id="zoekvraag" label="Zoekvraag" help={online ? undefined : "Maak opnieuw verbinding om te zoeken."}>{(aria) =>
          <input {...aria} type="search" maxLength={300} required value={vraag} onChange={(e) => zetVraag(e.target.value)} />}</Field>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Field id="zoek-soort" label="Soort">{(aria) => <select {...aria} value={filters.soort} onChange={(e) => wijzig("soort", e.target.value)}>
            <option value="">Alle soorten</option>
            {Object.entries(SOORTEN).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>}</Field>
          <Field id="zoek-bron" label="Bron">{(aria) => <select {...aria} value={filters.bron} onChange={(e) => wijzig("bron", e.target.value)}>
            <option value="">Alle bronnen</option>
            {bronnen.map((b) => <option key={b.id} value={b.id}>{b.naam}</option>)}
          </select>}</Field>
          <Field id="zoek-van" label="Gewijzigd vanaf">{(aria) => <input {...aria} className="min-w-0" type="date" value={filters.van} onChange={(e) => wijzig("van", e.target.value)} />}</Field>
          <Field id="zoek-tot" label="Gewijzigd tot en met">{(aria) => <input {...aria} className="min-w-0" type="date" value={filters.tot} onChange={(e) => wijzig("tot", e.target.value)} />}</Field>
        </div>
        <Button type="submit" variant="primair" className="self-start" uit={!magZoeken}>Zoeken</Button>
      </form>
      {zoek ? <>
        <Antwoordkaart key={`a-${zoek.n}`} q={zoek.q} />
        <Resultaten key={`r-${zoek.n}`} q={zoek.q} f={zoek.f} opBronnen={opBronnen} />
      </> : <p>Typ een zoekvraag en kies Zoeken.</p>}
    </div>
  </>;
}
