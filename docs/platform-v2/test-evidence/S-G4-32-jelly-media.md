# S-G4-32 · Kaartbasis voor Jelly Leon op het scherm Media

**C1.3-ASM-21 · Bezig · Sim-getest · niveau N4.** De proef gebruikte de Hub met een tijdelijke PostgreSQL-database,
een lokale HTTPS-plugin met een eigen test-CA (S-G4-31) en voor de browser een nagebootste adapterlijst en leesroute.
Niets tegen een echte NAS, Emby of account. Kijkgeschiedenis en MediaGuard-voortgang zijn niet geraakt: er is geen
migratie en geen schrijfroute bijgekomen.

| Proef | Gemeten uitkomst |
|---|---|
| Onbekend of niet gekoppeld | De sectie toont vijf grijze kaarten met Onbekend of Niet gekoppeld, zonder getal en zonder groene status. |
| Rechten | Een kind heeft geen pad naar het scherm en de leesroute geeft 403 (bestaande proef van S-G4-31). |
| Eventtypes | Tien typen uit BOUWPLAN 10.10 maken een incident of herstel; veertig zijn bekend zonder incident. Een onbekend type, ook met het werkwoord `failed`, blijft in de inbox en maakt geen incident. |
| Veld buiten het schema | Een event met een extra veld weigerde de hele pagina; de cursor bleef staan. |
| Verouderd | Een meting ouder dan vijftien minuten is verouderd met de laatst bekende waarde, ook tussen twee peilingen. |

Ernst: alleen `media.storage.read_failed` heeft in het bouwplan een ernst (hoog). Voor de overige incidenttypen
geeft het bouwplan geen ernst; de Hub gebruikt de waarde uit `payload.ernst` en anders de standaard van contract
7 (Middel). Dit is geen keuze van de bouwer maar een open punt voor het bouwplan.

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
