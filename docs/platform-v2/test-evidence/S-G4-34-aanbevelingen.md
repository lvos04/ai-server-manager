# S-G4-34 · Hub-kaart "Aanbevelingen · Jelly Leon" en scherm Aanbevelingen

**B03-039 (deel Hub-kaart H-1 en detail H-2) · Bezig · Sim-getest · niveau N4.** De proef gebruikte de Hub met een tijdelijke
PostgreSQL-database, een lokale plugin-simulator en voor de browser een nagebootste adapterlijst en leesroutes. Niets tegen een
echte NAS, Emby of account; geen migratie en geen schrijfroute erbij. **Kaart met nagebootste plugin; de evaluatie op echte
kijkgeschiedenis valt onder BG-37 en JLT-15 en is NIET GEVALIDEERD.**

## Wat er is

- Projectie: `recommender_status` en `recommender_evaluation` volgen de echte vorm van de plugin (`RecommendationsModule`):
  vast id `recommendations`, `eval-<stempel>-<8 hex>` als run-ID, `lt_3` voor kleine gebruikersaantallen, `embeddings`,
  `libraries_without_order` en `last_evaluation` met `baseline_best`. Alles komt uit een strikte allowlist; `provider_order`
  (bibliotheek-ID's), onbekende sleutels en vrije tekst vallen weg of maken het antwoord ongeldig. `model_name` en
  `baseline_best.name` zijn technische codes en staan als enige sleutels met "name" op de uitzonderingslijst.
- Web: kaart *Aanbevelingen · Jelly Leon* (H-1) op `/media` en scherm *Aanbevelingen (Jelly Leon)* op `/media/aanbevelingen`
  (H-2: Lijngrafiek, redencodes, DekkingsMatrix, deeplink alleen voor beheerders). Alleen lezen; geen nieuw hoofdpunt.

## Negatieve proeven

| Rij | Proef |
|---|---|
| (a) geen evaluatie is onbekend, geen nul en niet groen | `tests/unit/aanbevelingen.test.tsx`; `e2e/39-aanbevelingen.spec.ts`; `test_aanbevelingen_zonder_evaluatie_blijft_null` en de integratietest (last_evaluation null) |
| (b) een kind ziet niets (403) | integratietest `test_aanbevelingen_status_en_evaluatie_echte_vorm_zonder_titels_en_bibliotheeknamen`; `e2e/90-afsluiting.spec.ts` (kind-403 op `/media/aanbevelingen`, 403 op beide routes) |
| (c) bibliotheeknaam, titel of gebruikersdata uit een nepserver | `test_jelly_projectie.py` (onbekende sleutels weg, naam/titel-sleutels geweigerd), integratietest (`library_name` geeft 502 `bron_privacyveld`, `bibliotheken` valt weg), `aanbevelingen.test.tsx` |
| (d) evaluatiewaarde altijd met Validatielabel | `aanbevelingen.test.tsx` (label binnen hetzelfde blok), `e2e/39-aanbevelingen.spec.ts` |
| 401 `not_linked` en niet-gepinde sleutel | integratietest (409 `not_linked`, 501), `aanbevelingen.test.tsx` en e2e: badge Niet gekoppeld en CapabilityUnavailable met `capability_unavailable` |

## Niet gecontroleerd

Echte plugin, NAS en echte kijkgeschiedenis (BG-37, JLT-15). De prestatiemeting, de upstream-syncproef en de lokale evaluatie
op echte huishoudhistorie van B03-039 vallen buiten dit deel. Back-updekking via de Hub (B12) blijft "Onbekend" zolang de Hub die
dekking niet kent. Een e2e-proef met een viewer-sessie op het scherm is er niet; de regel staat in de eenheidstest.
