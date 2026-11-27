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
