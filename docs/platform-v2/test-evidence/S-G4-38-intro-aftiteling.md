# S-G4-38 · Hub-kaart Intro en aftiteling (Jelly Leon)

**B03-078 (deel Hub-kaart) · JLT-58 (deel Hub) · Bezig · Sim-getest · niveau N4.** De proef gebruikte de Hub met een
tijdelijke PostgreSQL-database, een lokale plugin-simulator en voor de browser een nagebootste adapterlijst en
leesroute. Niets tegen een echte NAS, Emby of account; er is geen migratie en geen schrijfroute bijgekomen. Tegen de
echte plugin is dit **NIET GEVALIDEERD (NAS)**.

## Wat de kaart toont

De kaart leest `segment_coverage` (per bibliotheek) en telt samen: dekking intro (naar beneden afgerond), dekking
aftiteling, open reviewitems, achterstand, de schatting daarvan (altijd "≈ x dagen · geschat"), laatste analyse en
status. Bron *Jelly Leon connector*. Alleen aantallen. *Beoordelen in Jelly Leon* is een link; de Hub schrijft niets.
Levert de plugin geen schatting (`backlog_estimate_days` leeg), dan vervalt dat veld. De Hub verzint er geen.

## Gevonden en hersteld

- De projectie van de Hub kende het schattingssoort niet; `backlog_estimate_kind` is nu een vast woord (`schatting`),
  elk ander woord weigert het antwoord.
- De arcering rond de schatting haalde het tekstcontrast niet in de Peil-review; verwijderd.
- `watch-together.test.tsx` rekende op de klok van de dag van schrijven (tijd of datum van "Laatst bekend"); nu geldt
  beide notaties.

## Negatieve proeven

| Rij | Proef |
|---|---|
| (a) module uit is "leeg (module uit)", nooit "0 % dekking" | `tests/unit/intro-aftiteling.test.tsx`, `e2e/38-jelly-kaarten.spec.ts`; Peil-review `media-jelly-leeg` |
| (b) zonder pin onbekend, nooit groen | idem (409 `not_linked`) |
| (c) een kind ziet de kaart niet | `e2e/90-afsluiting.spec.ts` (kind op /media: `kind-403`, geen "Intro en aftiteling"); leesroute 403 (`test_ontbrekende_pin_kind_en_doelbinding`) |
| (d) de schatting wordt nooit als gemeten getoond | unit- en e2e-proeven; `test_jelly_projectie.py`, `test_jelly_leon.py` (soort `gemeten` wordt geweigerd) |
