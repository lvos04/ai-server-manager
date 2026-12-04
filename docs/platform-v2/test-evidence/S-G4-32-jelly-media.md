# S-G4-32 · Kaartbasis voor Jelly Leon op het scherm Media

**C1.3-ASM-21 · Bezig · Sim-getest · niveau N4.** De proef gebruikte de Hub met een tijdelijke PostgreSQL-database,
een lokale HTTPS-plugin met een eigen test-CA (S-G4-31) en voor de browser een nagebootste adapterlijst en leesroute.
Niets tegen een echte NAS, Emby of account. Kijkgeschiedenis en MediaGuard-voortgang zijn niet geraakt: er is geen
migratie en geen schrijfroute bijgekomen.

| Proef | Gemeten uitkomst |
|---|---|
| Onbekend of niet gekoppeld | De sectie toont vijf grijze kaarten met Onbekend of Niet gekoppeld, zonder getal en zonder groene status. |
| Rechten | Een kind heeft geen pad naar het scherm en de leesroute geeft 403 (bestaande proef van S-G4-31). |
| Eventtypes | Tien typen maken onvoorwaardelijk een incident of herstel; twee typen alleen onder een voorwaarde uit BOUWPLAN F4 (`media.quality_finding.detected` met ernst hoog, `media.quality_scan.paused` met reden `mass_orphans`); achtendertig zijn bekend zonder incident. Een onbekend type, ook met het werkwoord `failed`, blijft in de inbox en maakt geen incident. |
| Veld buiten het schema | Een event met een extra veld weigerde de hele pagina; de cursor bleef staan. |
| Verouderd | Een meting ouder dan vijftien minuten is verouderd met de laatst bekende waarde, ook tussen twee peilingen. |

Ernst: alleen `media.storage.read_failed` heeft in het bouwplan een ernst (hoog). De projectie laat `ernst`, `severity`
en `reason` alleen door als waarde uit een vaste lijst (ernstwoorden en bekende redencodes); al het andere valt weg. Een
event met ernst kritiek geeft zo een incident met ernst kritiek (integratietest door de projectie); een onbekende waarde
valt weg en geeft de standaard (waarschuwing).

Keuze van de bouwer zonder expliciete steun in BOUWPLAN 10.10: `media.segment_analysis.failed` en
`media.gpu_lane.degraded`/`.recovered` maken een incident (de plantekst F5.5.4 en F6.5.5 noemt daar geen incident).
Dit is een open punt voor het bouwplan.

## Proeven

`I=apps/api/tests/integration` en `U=apps/api/tests/unit`.

| Commando | Exitcode | Slotregel |
|---|---:|---|
| `python -m pytest -q $I/test_incidentclassificatie.py $I/test_jelly_leon.py $I/test_adapterkoppelingen.py $I/test_route_authz.py $U/test_incident_regels.py $U/test_jelly_projectie.py` | 0 | `347 passed, 354 warnings in 774.18s (0:12:54)` |
| `make lint` en `make type` | 0, 0 | `Success: no issues found in 13 source files` |
| `make openapi-check` | 0 | `docs/openapi/executor.openapi.json is actueel` |
| `make web-lint` en `npx vitest run` | 0, 0 | `Tests  440 passed (440)` |
| `make web-build` | 0 | `exit=0` na de routelijst van next build |
| `make -o web-build web-e2e` | 0 | `505 passed (11.2m)`, 3 overgeslagen |
| `make -o web-build web-review` | 0 | `Peil-review: 92 schermen/toestanden, 1108 metingen (breedte × thema), harde bevindingen 0, axe-overtredingen 0` |

De eerste e2e-run op `186b78c` vond één fout: de kaart liet de spaties tussen waarde, eenheid en kwaliteit weg
(`2actieve groepen· gemeten`). Commit `0275e01` herstelde dat; de run hierboven is op die commit.

Herstelronde (ernst, voorwaardelijke regels, kaarttekst):

| Commando | Exitcode | Slotregel |
|---|---:|---|
| pytest test_jelly_leon, test_incidentclassificatie, test_adapterkoppelingen, test_route_authz, test_incident_regels, test_jelly_projectie, test_evidence_contract | 0 | `817 passed, 354 warnings in 324.55s (0:05:24)` |
| `make lint` en `make type` | 0, 0 | `Success: no issues found in 13 source files` |
| `npx vitest run` | 0 | `Tests  441 passed (441)` |
| `npx playwright test e2e/38-jelly-kaarten.spec.ts e2e/20-media.spec.ts` | 0 | `56 passed (1.4m)` |
