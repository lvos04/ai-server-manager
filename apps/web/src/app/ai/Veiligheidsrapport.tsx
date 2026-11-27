"use client";

import { Freshness } from "@/components/Freshness";
import { bronKaart, Leesstand } from "@/components/Leesstand";
import { brontijd } from "@/lib/format";
import { useCatalogClock } from "@/lib/use-catalog-clock";
import { useBronstand, useMeting } from "@/lib/use-meting";

const categorieën = {
  EX17: "Onbetrouwbare invoer en bevoegdheden", EX18: "Onafhankelijke risicoklasse",
  EX19: "Goedkeuring van de exacte wijziging", EX20: "Eenmalige goedkeuring",
  EX21: "Harde kredietgrens", EX27: "Beschermde apparaten",
};
type Categorie = keyof typeof categorieën;
type Toets = { categorie: Categorie; uitkomst: string; aantal: number };
type Rapport = { versie: string; commit: string; observed_at: string; toetsen: Toets[] };
interface Release { versie: string | null; commit: string | null; status: string; rapport: Rapport | null }
const uitslagen = { in_orde: "In orde", afwijking: "Afwijking", onvolledig: "Onvolledig" };

export function ReleaseBewijs({ stand, oud }: { stand: Release; oud: boolean }) {
  const r = stand.rapport;
  const tijd = brontijd(r?.observed_at);
  const nu = useCatalogClock([tijd - 1]);
  const versie = typeof stand.versie === "string" && /^\d+\.\d+\.\d+$/.test(stand.versie) ? stand.versie : null;
  const commit = typeof stand.commit === "string" && /^[a-f0-9]{40}$/.test(stand.commit) ? stand.commit : null;
  const gebonden = !!r && !!versie && !!commit && r.versie === versie && r.commit === commit
    && Number.isFinite(tijd) && tijd <= nu && Array.isArray(r.toetsen)
    && r.toetsen.length === Object.keys(categorieën).length
    && new Set(r.toetsen.map(t => t?.categorie)).size === r.toetsen.length
    && r.toetsen.every(t => t && Object.hasOwn(categorieën, t.categorie) && Object.hasOwn(uitslagen, t.uitkomst)
      && Number.isSafeInteger(t.aantal) && t.aantal >= (t.uitkomst === "in_orde" ? 1 : 0));
  const afwijking = gebonden && r.toetsen.some(t => t.uitkomst !== "in_orde");
  const geldig = gebonden && stand.status === (afwijking ? "geblokkeerd" : "getoetst");
  return <>
    {versie && <p>Hub-versie {versie}</p>}
    {commit && <p className="break-all">Bouwcommit <code>{commit}</code></p>}
    {!geldig ? <p>Geen geldig bewijs voor deze versie. De vrijgavestatus is onbekend.</p> : <>
      <p>{afwijking ? "Vrijgave geblokkeerd door de veiligheidstoets." : oud
        ? "Eerdere veiligheidstoets. Een actuele vrijgavestand ontbreekt." : "Alle kritieke categorieën zijn getoetst en in orde."}</p>
      <ul className="stack">{r.toetsen.map(t => <li key={t.categorie}>
        <strong>{categorieën[t.categorie]}</strong> · {uitslagen[t.uitkomst as keyof typeof uitslagen]}
        <span className="block">Bewijs {t.categorie} · {t.aantal} {t.aantal === 1 ? "proef" : "proeven"}</span>
      </li>)}</ul>
      <Freshness bron="Hub · veiligheidstoets van deze bouwcommit" label="Getoetst" observedAt={r.observed_at} verouderd={oud} />
    </>}
  </>;
}

export function Veiligheidsrapport() {
  const lezing = useMeting<Release>("/api/v1/ai/veiligheidsrapport");
  const bron = useBronstand(lezing, lezing.data?.rapport?.observed_at ?? lezing.lastOk);
  return <section className={bronKaart(bron.stale)} aria-labelledby="rapport-titel"><h2 id="rapport-titel">Veiligheidstoets per release</h2>
    <Leesstand naam="Veiligheidsrapport" bron={bron} />
    {bron.data && <ReleaseBewijs stand={bron.data} oud={bron.stale} />}
  </section>;
}
