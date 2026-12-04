# S-G4-33 · Hub-kaart Watch Together

**B03-029 (deel Hub-kaart) · Bezig · Sim-getest · niveau N4.** De proef gebruikte de Hub met een tijdelijke
PostgreSQL-database, een lokale plugin-simulator en voor de browser een nagebootste adapterlijst en leesroute. Niets
tegen een echte NAS, Emby of account. Kijkgeschiedenis en MediaGuard-voortgang zijn niet geraakt: er is geen migratie
en geen schrijfroute bijgekomen. Tegen de echte plugin op de NAS is dit **NIET GEVALIDEERD (NAS)**.

## Wat de kaart toont

De kaart staat in de sectie Jelly Leon op Media en leest één item `watch_together_stats` per installatie: actieve
groepen, deelnemers met daarvan volgers, via VPN, van buiten, transcoderend (elk in deelnemers) en de synchronisatie
p95 over 24 uur (ms). Bron *Jelly Leon-plugin* en *Bijgewerkt* staan op de kaart. De link *Openen in Jelly Leon* gaat
naar het veilige https-adres van de koppeling; de Hub voert niets uit. De kaart verwijst naar de incidentinbox bij
Problemen voor het event `media.watchgroup.degraded`.

| Toestand | Weergave |
|---|---|
| Vers | Groepen met eenheid en aantallen; geen badge. |
| Leeg | "Nu geen Watch Together-groepen", geen getal, geen groen. |
| Onbekend, niet gekoppeld | Grijs en gestippeld, geen getal, nooit groen. Ook een plugin zonder actieve decorator, een tegenstrijdig antwoord (nul groepen met deelnemers) of een ontbrekend of onjuist veld. |
| Niet beschikbaar | Het type ontbreekt in de plugin (501). |
| Verouderd | Ouder dan vijftien minuten: laatst bekende aantallen gearceerd met de tijd en badge Verouderd. |
| Fout | Foutmelding met de reden van de Hub, geen getal. |
| Laden | Skelet. |
| Beperkt (gezondheid) | Meldt Jelly Leon Beperkt, dan staat erbij dat dit tijdens de v1-overgang te verwachten is zolang MediaGuard aan Emby gekoppeld is (controle `watch_together_mediaguard`, VERVOLGPUNTEN S-G4-11). |

Synchronisatie p95 zonder meting toont "onbekend", geen nul.

## Gevonden en hersteld

De plugin levert het item met `id: "watch_together_stats"` en `decorator_status`. De projectie van de Hub weigerde dat
id (alleen ondoorzichtige ID's en vaste namen per type) en zou elke lezing van dit item als ongeldig bronantwoord hebben
afgewezen. `VASTE_IDS` en `VASTE_WAARDEN` kennen het nu. De proeven faalden eerst zonder die wijziging.
Het veld `decorator_status` valt buiten de velden uit het bouwplan F1.6.3 maar zit wel in het pluginitem; de kaart
gebruikt het alleen om te beslissen of de aantallen betrouwbaar zijn.

## Negatieve proeven

| Rij | Proef |
|---|---|
| (a) onbekend of niet gekoppeld nooit groen | `tests/unit/watch-together.test.tsx`, `e2e/38-jelly-kaarten.spec.ts`; Peil-review `media-jelly-onbekend` |
| (b) een kind ziet de kaart niet | `isKindPath("/media")` is onwaar; e2e in `90-afsluiting.spec.ts` (kind op /media krijgt `kind-403`, geen "Watch Together"); leesroute geeft 403 (S-G4-31, `test_ontbrekende_pin_kind_en_doelbinding`) |
| (c) naam, titel of adres in een veld wordt niet getoond | `test_jelly_projectie.py` (privacyveld), `test_jelly_leon.py::test_watch_together_item_van_de_plugin_wordt_gelezen_en_weigert_een_naam` (502, waarde niet in antwoord), kaart toont fout |
| (d) verouderde meting toont verouderd met tijdstip | `tests/unit/watch-together.test.tsx`, e2e `jelly-watch-together` |

## Proeven

Zie het bouwrapport van de keten voor commando's, exitcodes en slotregels.
