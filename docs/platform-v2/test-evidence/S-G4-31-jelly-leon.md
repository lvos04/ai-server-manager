# S-G4-31 · Jelly Leon koppelen aan de Hub

**C1.3-ASM-21 · Bezig · Sim-getest · niveau N5.** De proef gebruikte de Hub, een tijdelijke
PostgreSQL-database en een lokale HTTPS-plugin met een eigen test-CA. Alleen de naamresolutie
van de simulator was vervangen. TLS verifieerde de naam en de certificaatketen. De simulator
controleerde de handtekening, afzender, doelgroep, rol, dienst-ID en eenmalige JWT-ID.

| Proef | Gemeten uitkomst |
|---|---|
| Gebruikerstoken | De Hub weigerde een beheerder bij het koppelen. Na een latere rolverhoging eindigde de bibliotheeklezing bij de rechtencontrole. Alleen een beperkte gebruiker kreeg tellingen. |
| Geheimhouding | De exacte, tijdens de proef gegenereerde waarde ontbrak in de gecontroleerde antwoorden, logs, audit, inbox, outbox en herhaalregistraties. De kluiswaarde was versleuteld en verdween bij ontkoppelen. |
| Doelbinding | Een onbevestigde installatie, een andere bestemming, gewijzigde resolutie, verkeerde certificaatnaam of onbekende CA blokkeerde de lezing. Een redirect leidde tot één verzoek. |
| Gegevens en rechten | De plugin ontving uitsluitend GET. Onbekende velden vielen weg. Een geneste titel, pad, apparaatnaam of adres gaf een vaste fout. De rol kind kon de items niet lezen. Koppelen en ontkoppelen vergden beheerrechten. |
| Toestand | Een ontbrekende pin gaf onbekende gezondheid met reden `not_linked`. De Hub gaf de weigeringen 403 en 501 door. Een verlopen itemmeting werd onbekend. |
| Events en behoud | Twee leveringen van hetzelfde event leverden één inboxrij op. Bij een ongeldige tweede rij werden de eerste rij en de cursor samen teruggedraaid. De gevulde Hub-migratieproef vergeleek bestaande rijen vóór en na de migratie. |

Vanuit de Hub-repo, met de bronmappen uit deze kloon op `PYTHONPATH` en de lokale test-PostgreSQL.

| Commando | Exitcode | Slotregel |
|---|---:|---|
| `python -m pytest -q apps/api/tests/integration/test_jelly_leon.py apps/api/tests/integration/test_migratie_gevuld.py` | 0 | `23 passed in 72.27s (0:01:12)` |
| `python -m pytest -q apps/api/tests/unit/test_servicecalls_https.py apps/api/tests/unit/test_adapterbasis.py` | 0 | `6 passed in 0.46s` |
| `make openapi-check` | 0 | `docs/openapi/executor.openapi.json is actueel` |

**niet_gecontroleerd.** De praktijkkoppeling op een echte NAS en met een echt account en de onafhankelijke veiligheidsreview staan open.

### Kopiëren vanuit Diensten

Met de productiebuild op `6a561e7` gaf `npx playwright test e2e/36-jelly-plugin.spec.ts` in
`apps/web` exitcode 0 met als slotregel `24 passed (59.7s)`. Twintig tests richtten de lokale Hub in.
Vier browserproeven vergeleken het klembord met de echte publieke testsleutels en de gesimuleerde
installatieregistratie. De meetuitkomsten voor beide thema's staan in
[de Peil-review](../../ontwerp/PEIL_REVIEW.md#s-g4-31--jelly-leon-plugin--27-november-2026).

### Leesrecht, brontermijn en behoud bij terugzetten

Op `1c189bb` gaf
`python -m pytest -q apps/api/tests/integration/test_jelly_leon.py apps/api/tests/integration/test_migratie_gevuld.py::test_jelly_cursor_en_kijkgegevens_blijven_bij_een_terugstap_beschikbaar`
exitcode 0 met de slotregel `4 passed in 4.32s`. De Hub weigerde een uitgeschakelde gebruiker en een profiel waarvan de activatiestatus ontbrak.
De pluginproef controleerde de actieve itemtypen uit discovery en een kortere brontermijn van
90 seconden. Een onbekende of toekomstige meettijd gaf een onbekende toestand.

De migratieproef begon op een gevulde database van revisie 0030. Zij vergeleek na de upgrade
naar 0031, na terugzetten naar 0030 en na opnieuw upgraden de complete proefrijen van twee kijkers
en twee MediaGuard-taken. Gebruiker, gezien-status, hervatpunt, favoriet, beoordeling, audiokeuze,
ondertitelkeuze en taakvoortgang kwamen bij alle drie vergelijkingen overeen. Alleen de
oorspronkelijke koppelrij kreeg bij de tweede upgrade haar eventcursor terug.

### Bestaande inschrijvingen en routerechten

Op `aac8649` doorliep de lokale Hub de inschrijfproeven, de rechtenmatrix en de proef voor de
afgeschermde cataloguspreview. De gebruikte opdracht was
`python -m pytest -q --tb=short apps/api/tests/integration/test_enrollment.py apps/api/tests/integration/test_route_authz.py apps/api/tests/integration/test_acties.py::test_geheime_sleutel_direct_onder_de_waarden_van_een_catalogusapp_staat_er_als_sterretjes`.
De exitcode was 0 met als slotregel `55 passed, 3 warnings in 25.69s`.

Bij een gesimuleerde oude pluginregistratie kregen zowel een ongebruikte als een eerder gebruikte
inschrijfsleutel een 401. Ook het eerder uitgegeven diensttoken kreeg een 401 op de inkomende
dienstroute. Het aantal uitgegeven tokens bleef gelijk. De algemene proeven voor inschrijven en
rotatie gebruikten de afzonderlijke platformdienst. De rechtenmatrix omvat alle vier nieuwe Hub-routes.
