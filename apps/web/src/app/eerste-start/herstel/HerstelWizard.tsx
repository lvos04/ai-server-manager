"use client";

import Link from "next/link";
import { useRef, useState, type Ref } from "react";
import { Field } from "@/components/Field";
import { GeheimVeld } from "@/components/GeheimVeld";
import { Loading } from "@/components/Loading";
import { Melding } from "@/components/Melding";
import { Stappen as PeilStappen } from "@/app/apps/installeren/Installatiewizard";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  foutTekst, herstel, herstelReden, naarBase64, ONDERDEELNAAM, onderdeelStand, OPNIEUW_KOPPELEN, proefherstel,
  type Herstelresultaat, type Invoer, type Proefplan,
} from "@/lib/draagbaar";
import { useSession } from "@/lib/session";
import { uuidv4 } from "@/lib/uuid";

export const STAPPEN = ["Bundel kiezen", "Proefherstel", "Nieuw NAS-adres", "Herstellen"] as const;

export function HerstelBlokkade() {
  return (
    <section className="card auth-card stack" aria-labelledby="blok-titel" data-testid="herstel-blokkade">
      <Melding soort="gate" titel="Herstellen kan hier niet" role="status">
        <p id="blok-titel">Herstellen uit een bundel kan alleen op een lege Hub, bij de eerste start. Deze Hub is al in gebruik, dus er is geen herstelformulier.</p>
      </Melding>
      <p><Link className={buttonVariants({ variant: "secundair" })} href="/">Naar het overzicht</Link></p>
    </section>
  );
}

function Stappen({ huidig }: { huidig: number }) {
  return (
    <>
      <p className="font-bold" data-testid="stap-kop">Stap {huidig + 1} van {STAPPEN.length}: {STAPPEN[huidig]}</p>
      <PeilStappen huidig={huidig} titels={STAPPEN} label="Stappen van het herstel" />
    </>
  );
}

export function ProefOverzicht({ plan }: { plan: Proefplan }) {
  return (
    <ul className="plain-list" aria-label="Onderdelen van de bundel" data-testid="proefherstel">
      {Object.entries(plan.onderdelen).map(([n, o]) => {
        const stand = onderdeelStand(o, plan.schema_version);
        return <li key={n} data-onderdeel={n} data-stand={stand}><strong>{ONDERDEELNAAM[n] ?? n}</strong> · {stand}{stand === "aanwezig" ? ` (${o.aantal})` : ""}<br /><span className="meta">{o.wijziging}</span></li>;
      })}
    </ul>
  );
}

export function Resultaat({ r, plan }: { r: Herstelresultaat; plan: Proefplan | null }) {
  return (
    <section aria-labelledby="res-titel" className="stack" data-testid="herstel-resultaat">
      <h2 id="res-titel">{r.status === "al_hersteld" ? "Deze bundel was al hersteld" : "Hersteld"}</h2>
      <h3>Opnieuw koppelen nodig</h3>
      <p>Geheimen komen niet uit de bundel. Koppel de volgende onderdelen na het inloggen opnieuw in de Hub.</p>
      <ul className="plain-list" data-testid="opnieuw-koppelen">
        {OPNIEUW_KOPPELEN.map((n) => <li key={n}>{ONDERDEELNAAM[n]}{plan?.onderdelen[n] ? ` (${plan.onderdelen[n]!.aantal})` : ""} · opnieuw koppelen nodig</li>)}
      </ul>
      <p><Link className={buttonVariants({ variant: "primair" })} href="/inloggen">Naar inloggen</Link></p>
    </section>
  );
}

export function HerstelActie({ reden, bezig, onClick }: { reden: string | null; bezig?: boolean; onClick: () => void }) {
  return <>
    <Button variant="primair" uit={reden !== null} bezig={bezig} aria-describedby={reden ? "herstel-reden" : undefined} onClick={onClick} data-testid="herstellen">Herstellen</Button>
    {reden ? <p id="herstel-reden" className="meta" data-testid="herstel-reden">{reden}</p> : null}
  </>;
}

export function AdresStap({ aantal, reden, bezig, inputRef, onAdres, onSubmit }: { aantal: number; reden: string | null; bezig?: boolean; inputRef?: Ref<HTMLInputElement>; onAdres?: (v: string) => void; onSubmit: () => void }) {
  return (
    <form className="form stack" onSubmit={(e) => { e.preventDefault(); onSubmit(); }} noValidate>
      <h2>Nieuw NAS-adres en bevestigen</h2>
      <Field id="nas-adres" label="Nieuw NAS-adres" help="Het adres van de nieuwe NAS (LAN-adres of hostnaam, zonder http:// of poort). Het staat niet in de bundel en wordt hier opnieuw gevraagd.">
        {(a) => <input {...a} ref={inputRef} type="text" name="nas_adres" autoComplete="off" spellCheck={false} autoCapitalize="none" onChange={(e) => onAdres?.(e.target.value)} />}
      </Field>
      <p>Je herstelt {aantal} onderdelen op deze lege Hub. Dit kan maar één keer.</p>
      <div className="row"><HerstelActie reden={reden} bezig={bezig} onClick={onSubmit} /></div>
    </form>
  );
}

export function HerstelWizard() {
  const { state } = useSession();
  const zin = useRef<HTMLInputElement>(null);
  const code = useRef<HTMLInputElement>(null);
  const bestand = useRef<HTMLInputElement>(null);
  const adres = useRef<HTMLInputElement>(null);
  const invoer = useRef<Invoer | null>(null);
  const sleutel = useRef(uuidv4());
  const [stap, setStap] = useState(0);
  const [plan, setPlan] = useState<Proefplan | null>(null);
  const [adresTekst, setAdresTekst] = useState("");
  const [res, setRes] = useState<Herstelresultaat | null>(null);
  const [fout, setFout] = useState<string>();
  const [bezig, setBezig] = useState(false);

  if (state.status === "loading") return <Loading text="Status van de Hub controleren…" />;
  // Alleen een lege Hub in de eerste-starttoestand mag herstellen; ook de rechtstreekse URL komt hier langs.
  if (state.status === "error" && !res) return <Melding soort="fout" titel="Status van de Hub onbekend" role="alert"><p>De status van de Hub is nu niet te lezen. Herlaad de pagina en probeer het opnieuw.</p></Melding>;
  if (state.status !== "setup" && !res) return <HerstelBlokkade />;

  const proef = async () => {
    const f = bestand.current?.files?.[0];
    const w = zin.current?.value ?? "";
    const c = code.current?.value.trim().toUpperCase() ?? "";
    if (!f || !w || !c) return setFout("Kies een bundel en vul de wachtzin en de setupcode in.");
    setBezig(true); setFout(undefined);
    try {
      const i = { bundel: naarBase64(await f.arrayBuffer()), wachtzin: w, setupcode: c };
      setPlan(await proefherstel(i));
      invoer.current = i;
      if (zin.current) zin.current.value = "";
      setStap(1);
    } catch (e) { setFout(foutTekst(e)); } finally { setBezig(false); }
  };

  const reden = herstelReden(plan, adresTekst, true);
  const verderReden = plan ? herstelReden(plan, "x", true) : null;
  const doe = async () => {
    if (reden || !invoer.current || bezig) return;
    setBezig(true); setFout(undefined);
    try {
      setRes(await herstel(invoer.current, adresTekst, sleutel.current));
      invoer.current = null;
      setStap(3);
    } catch (e) { sleutel.current = uuidv4(); setFout(foutTekst(e)); } finally { setBezig(false); }
  };

  return (
    <div className="center-screen">
      <section className="card auth-card stack" aria-labelledby="titel">
        <h1 id="titel">Herstellen uit een bundel</h1>
        <Stappen huidig={stap} />
        {fout ? <Melding soort="fout" titel="Dat lukte niet" role="alert" data-testid="herstel-fout"><p>{fout}</p></Melding> : null}
        {res ? <Resultaat r={res} plan={plan} /> : stap === 0 ? (
          <form className="form" onSubmit={(e) => { e.preventDefault(); void proef(); }} noValidate>
            <Field id="bundel" label="Bundel (.hub-bestand)">{(a) => <input {...a} ref={bestand} type="file" accept=".hub" />}</Field>
            <GeheimVeld id="herstel-wachtzin" label="Wachtzin van de bundel" help="De wachtzin wordt niet bewaard en niet getoond." inputRef={zin} autoComplete="new-password" />
            <GeheimVeld id="herstel-setupcode" label="Setupcode" help="Staat in de log van de app, zoals bij de eerste start." inputRef={code} autoComplete="one-time-code" />
            <div className="row"><Button type="submit" variant="primair" bezig={bezig}>{bezig ? "Bezig…" : "Proefherstel"}</Button></div>
          </form>
        ) : stap === 1 && plan ? (
          <div className="stack">
            <h2>Proefherstel</h2>
            <ProefOverzicht plan={plan} />
            <div className="row"><Button variant="primair" uit={verderReden !== null} aria-describedby={verderReden ? "verder-reden" : undefined} onClick={() => setStap(2)}>Verder</Button>
              <Button variant="stil" onClick={() => { invoer.current = null; setPlan(null); setStap(0); }}>Andere bundel</Button></div>
            {verderReden ? <p id="verder-reden" className="meta" data-testid="verder-reden">{verderReden}</p> : null}
          </div>
        ) : plan ? (
          <AdresStap aantal={Object.keys(plan.onderdelen).length} reden={reden} bezig={bezig} inputRef={adres} onAdres={setAdresTekst} onSubmit={() => void doe()} />
        ) : null}
      </section>
    </div>
  );
}
