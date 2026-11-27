# Koppelingen met bestaande apps

S-P3-020 levert de Hub-API en opslag voor de koppelingen uit ADR-0034. S-P3-040 voegt de openbare
MSO-probes toe. S-P3-050 voegt de leeskoppeling met my_house toe. S-P3-030 toont welke
MediaGuard-metingen ontbreken zolang de onderzochte bronnen bijwerkingen hebben.

- De beheerder maakt een koppeling onder `/api/v1/adapterkoppelingen` en bevestigt het HTTPS-basisadres
  en de bijbehorende instantie uit de Hub-catalogus. De app-ID moet overeenkomen met die registratie.
- Voor koppelingen met een credential levert de beheerder dit aan via `X-Adapter-Credential`. De JSON-body
  bevat de bestemming. Hierdoor kan de gewone idempotentieregel de JSON-body vergelijken zonder
  het credential in de verzoekhash op te nemen. Gebruik voor iedere nieuwe invoer een nieuwe
  `Idempotency-Key`. Herhaling met dezelfde sleutel en body retourneert het oorspronkelijke antwoord.
  Bewaar het credential buiten verzoeklogs. De API geeft alleen de laatste vier tekens en de
  invoerdatum als credentialmetadata terug.
- Wijzig een koppeling via `PATCH /api/v1/adapterkoppelingen/{link_id}`. Een nieuwe bestemming,
  instantie of adresbinding vereist doelbevestiging. Voor een koppeling met een credential is ook
  nieuwe credentialinvoer vereist. De Hub verwijdert dan de vorige contactmeting. Een ingelogde
  gebruiker kan de lijst en het detail lezen.
- Bij MediaGuard en MSO legt een doelbevestiging de installatie uit de inventaris en de catalogus
  vast. Bij vervanging of na een waargenomen onderbreking moet de inventaris de installatie eerst
  opnieuw zien. Ook koppelingen uit een versie die de verwerkingsvolgorde van de inventaris nog
  niet vastlegde, vereisen één nieuwe appmeting en doelbevestiging. De beheerder bevestigt het
  doel met `{"doel_bevestigd": true}` op de PATCH-route. Voer bij MediaGuard
  ook de kijkerssleutel in. Stel bij MSO na de bevestiging de actiesleutel voor deze installatie in.
  Tot die bevestiging geeft de MediaGuard-werklastroute 403 en weigert de Hub de MSO-actiesleutel.
  Had MediaGuard poolleesrecht, ken dat na de PATCH opnieuw toe en neem het nieuwe pooltoken over.
- De beheerder voert de contactproef uit via `POST /api/v1/adapterkoppelingen/{link_id}/test`. De Hub
  gebruikt de vastgelegde leesroutes voor de gekozen app. Het verbonden adres moet binnen de
  bevestigde adresbinding vallen en het TLS-certificaat moet bij de ingestelde hostnaam passen.
  Doorverwijzingen worden geweigerd. Bij uitval is de contacttoestand onbekend. Een contactmeting
  ouder dan 900 seconden wordt `unknown` met `meting_verouderd`. Een openbare probe stelt alleen
  contact vast. De appgezondheid blijft `unknown` met `capability_unavailable` tot een appmodule
  de benodigde leescontrole levert. Lees de contactmeting via `GET /api/v1/adapterkoppelingen/{link_id}`.
- De beheerder ontkoppelt via `DELETE /api/v1/adapterkoppelingen/{link_id}`. De Hub wist de
  kluiswaarde en contactmeting in dezelfde transactie. Deze route stuurt geen verzoek naar de app.

Migratie `0017` voegt de tabel `adapter_link` toe. De downgrade wist de gekoppelde kluiswaarden
en de nieuwe tabel. De bestaande Hub-gegevens blijven behouden.

## Koppelen in de Hub

Open **Instellingen → Diensten → Bestaande apps**. De kaart vermeldt de installatienaam uit
de catalogus. Als beheerder controleer je het HTTPS-adres en de poort voordat je de bestemming
bevestigt en **Opslaan** kiest. Ontbreekt de installatie, vernieuw dan eerst de inventaris en
werk de appcatalogus bij. Een kijker of operator kan de koppelstatus en de laatste contactmeting lezen.

| App | Wat je in de app doet | Wat de Hub bewaart |
| --- | --- | --- |
| MediaGuard | Open als beheerder **Instellingen → API-sleutels**. Maak een kijker-sleutel zonder extra rechten. | De sleutel in de kluis. De geldigheid en de rol blijven onbekend zolang een veilige leescontrole ontbreekt. |
| Media Source Optimizer (MSO) | Een beheerder maakt de actiesleutel in MSO onder **Instellingen → Gebruikers** met de rechten `read` en `changes:approve`. | Bevestig de bestemming voor de openbare verbindingstest. Open op de opgeslagen kaart **Wijzigingen goedkeuren via MSO** om de actiesleutel voor die installatie te bewaren. |
| my_house | Open als beheerder de API-documentatie in de app onder `/api/v1/docs`. Kies bij de koppelcodes **POST /api/v1/pairing/codes**, zet de rol op `viewer` en het doel op `hub`. Neem de eenmalige code en de server-ID samen over. | Het kijker-token uit de inwisseling. De laatste vier tekens en de datum horen bij dat token. |

Na opslaan is het invoerveld leeg. **Testen** haalt de contactmeting op. **Ingesteld** betekent
dat de bestemming is bewaard. **Gekoppeld** vereist bevestigd contact met een bruikbare meettijd.
Bij een verlopen meting zie je **Verouderd** en de oorspronkelijke meettijd. Bij een weigering
of storing staat er een herstelactie bij de kaart. Een openbare MSO-test toont bereikbaarheid.

Met **Ontkoppelen** kun je eerst de gevolgen lezen en annuleren. Na bevestigen wist de Hub de
koppeling en de kluiswaarde. Trek bij MediaGuard de sleutel ook in de app zelf in. Trek bij
my_house de toegang van de Hub in de lijst met gekoppelde clients in.

## MediaGuard

### Poolstatus lezen vanuit MediaGuard

Onder **Instellingen → Diensten → Bestaande apps → MediaGuard** kiest een beheerder de installatie
en vervolgens **Poolleesrecht toekennen**. Keert MediaGuard na afwezigheid terug,
dan weigert de Hub het eerdere token, ook bij dezelfde naam en poort. Controleer de installatie
en kies **Pooltoken vervangen**. Vervang langs deze weg ook tokens die vóór de installatiecontrole
zijn uitgegeven. Neem het nieuwe token bij de eenmalige afgifte over in MediaGuard.

Poolmetingen van vóór de bronveldcontrole geven voor MediaGuard `unknown` tot de volgende
volledige meting. Eén ongeldige poolrij maakt de hele meting onbekend.

### Contact en metingen vanuit de Hub

Het besluit van 20 november 2026 geldt voor de algemene contactproef en de metingen
hieronder. De sleutel blijft in de Hub-kluis. Koppelen en contact testen
vergen voor deze metingen geen bronverzoek. De incidentketen controleert de bronrol bij het uitlezen,
volgens het aanvullende besluit van 21 november.

Lijst en detail tonen onder `mediaguard` de datasets `wanted`, `status`, `downloads`, `av1`
en `incidenten`, en de metingen `mediaservers`, `noodstop`, `opslagprognose` en `backups`.
Elk veld heeft status `unknown`, zonder meettijd, met reden `geen alleen-lezen bron`
(`geen_alleen_lezen_bron`). De contactproef geeft de gebruikelijke bevestiging. De
contacttoestand en gezondheid zijn `unknown`. Een oude contactmeting uit een eerdere Hub-versie
verschijnt uitsluitend als laatst bekende status met de oude meettijd. Een weggevallen
doelbinding geeft voor het contact de reden `doelbinding`.

Broninspectie van MediaGuard-commit `e1c121d4a29bff7228f56bd6ede5f9548ac00ae5`:

| Pad | Bijwerking in de bron |
| --- | --- |
| `/api/v1/health`, `/healthz`, `/readyz` | `app.py::SchemaRecovery` roept vóór de routes `db.py::Database.check_schema` aan. `schema.py::applied_versions` kan bij een aanwezige WAL het ontbrekende SQLite-hulpbestand aanmaken. Een lokale proef op een tijdelijke database bevestigt dit. |
| `/api/v1/auth/me`, `/api/v1/wanted`, `/api/v1/encoding/jobs`, `/connector/v1/discover`, `/connector/v1/health`, `/connector/v1/items` | `auth.py::principal_from_request` gebruikt `apikeys.py::authenticate`. `_touch` werkt de gebruiktijd bij en `_reject` schrijft een auditregel bij een ongeldige of ingetrokken sleutel. |
| `/api/v1/status`, `/api/v1/attention` | `attention.py::_hidden` kan via `forget` een eerder opgeslagen meldingskeuze wissen. |
| `/api/v1/mediaserver/status` | `mediaserver/api.py::status` gebruikt `_top` en `server_entry`. Het pad via `secrets_store.py::SecretStore._cipher` kan een ontbrekend sleutelbestand aanmaken. |
| `/api/v1/downloads/health` | `downloads/failures.py::downloads_health` gebruikt `downloads/failure_lookup.py::recent_client_errors`, dat bij qBittorrent kan inloggen. |
| `/api/v1/storage/forecast` | `storage_forecast.py::storage_forecast` kan via `_measure_pool` een poolmeting starten en opslaan. |
| `/api/v1/backups` | `maintenance/api.py::list_backups` gebruikt `_backup_dir`, dat een ontbrekende map aanmaakt. |

### Overzicht voor het scherm Media (S-P3-082)

Een ingelogde kijker leest per MediaGuard-koppeling `GET /api/v1/adapterkoppelingen/{link_id}/mediaguard`
(`Cache-Control: no-store`). De lijst en het detail van de koppeling doen zelf geen bronverzoek en houden de
metingen hierboven. Het overzicht doet uitsluitend GET-verzoeken met de kijkersleutel uit de kluis:

1. `GET /api/v1/auth/me` met dezelfde controle als de downloadketen: `apikey:hub`, rol `viewer`, geen scopes.
2. `GET /connector/v1/discover`: `app_id` `media-guard-ultimate`, `schema_version` `1.0`, `capabilities` als lijst
   van uitsluitend tekenreeksen met `read`, de itemtypen als lijst van tekenreeksen en, indien aanwezig, `limits` als
   object met `max_age_s` als object van gehele getallen van minstens 0. Elke andere vorm (ook `["read", false]`,
   `limits: null` of `max_age_s: 60`) geeft alle cijfers `onbekend` en geen itemverzoek.
3. `GET /connector/v1/items` voor `wanted`, `status`, `av1_lanes` en `incidents`.

| Cijfer | Bron | Waarde |
| --- | --- | --- |
| Wanted · open | `wanted` | `total` |
| Status · mislukte jobs | `status` | `jobs_failed` van het ene statusitem |
| Downloads · in de wachtrij | geen (zie hieronder) | altijd `onbekend` |
| AV1 · lopende encodes | `av1_lanes` | som van `running` over precies de banen `cpu` en `gpu` |
| Incidenten · open | `incidents` | `total` |

De noodstop komt uit hetzelfde statusitem (`emergency_stop_active`, `emergency_stop_since`). Een cijfer is alleen
`gemeten` bij een bronpagina van het gevraagde type met `status: ok`, zonder `reason_code`, met een geheel `total`
van minstens 0 en een meettijd met tijdzone die niet in de toekomst ligt en niet ouder is dan de strengste termijn:
900 seconden of de kortere `limits.max_age_s` van dat itemtype uit discover (contract §6.2). Het hele antwoord
wordt op één plek tegen een strikt schema getoetst (`hub/adapters/mediaguard_lezen.py`, vorm van `ItemPage`,
`SystemItem` en `LaneItem`): exacte typen, een booleaan is geen getal of cursor en een ontbrekend verplicht veld
(zoals `next_cursor`) is geen `null`; zo'n pagina is `onbekend` ("ongeldig bronantwoord") zonder meettijd. Totaal, aantal items en vervolgcursor moeten kloppen: zonder cursor precies `total` items, met cursor
minder; anders is het cijfer `onbekend` ("tegenstrijdige bronpagina"). Status en AV1 vragen bovendien één volledige
pagina; het statusitem moet een eigen verse meettijd hebben, anders zijn mislukte jobs en noodstop `onbekend` met
die meettijd (nooit "noodstop uit"). Anders is het cijfer `onbekend` met een vaste reden en, waar bekend,
de bronmeettijd. Een 401, 403, time-out, andere rol, vervallen doelbinding of onbevestigde connector maakt alle
cijfers en de noodstop `onbekend`. Een storing bij één type laat de andere cijfers staan. Alle verzoeken van één
overzicht delen één `X-Correlation-Id`. De Hub bouwt elk veld zelf op en geeft geen ander bronveld door.
Het antwoord bevat `max_age_s` met de gehanteerde termijn per gevraagd cijfer (`wanted`, `status`, `av1`,
`incidenten`; de noodstop volgt `status`). Het scherm rekent de ouderdom daartegen zelf mee, zodat een meting die
tussen twee peilingen verloopt in de browser direct als verouderd staat en nooit als "noodstop uit" blijft staan.

Downloads blijven `onbekend` met de reden "MediaGuard heeft nog geen bijwerkingsvrije downloadbron". Het
connectoritem `downloads` werkt in MediaGuard `9d2b1cf` een index van download-ID's bij en kan bij een lege cache
de downloadclient aanmelden (`connector/download_ids.py`, `downloads/live.py`); de Hub vraagt het daarom niet op.

Mediaservers blijven `onbekend` met de reden "MediaGuard heeft nog geen bijwerkingsvrije mediaserverbron".
De enige bron, `/api/v1/mediaserver/status`, staat onder de uitgesloten routes van ADR-0034. In MediaGuard
`e1c121d` en de huidige `9d2b1cf` leest die route geheimen buiten `observation_read`. Daarbij kan een ontbrekend
sleutelbestand worden aangemaakt. Zo'n bron moet MediaGuard eerst leveren, bijvoorbeeld als connectoritem.

## MSO

Bevestig bij aanmaken of herbevestigen de catalogusinstantie en laat `X-Adapter-Credential` weg.
Credentialinvoer, gebruikersgegevens en een opgegeven scope worden geweigerd. Een oudere koppeling kan
de openbare contactproef gebruiken. Herbevestigen of ontkoppelen wist een eventueel oud kluisrecord.
Voor een openbare koppeling toont het detail een lege `laatste4` en `ingevoerd_op: null`.

De contactproef vraagt `GET /healthz` en `GET /api/v1/setup/status` aan zonder sleutel.
De bevestiging van `/test` bevat onder `probes`
`healthz` met `status` en `version`, en `setup` met `setup_required`, `completed` en `version`.
Een mislukte probe geeft voor dat onderdeel `null` en maakt de contactmeting `unknown`. Het incident
bevat een vaste Hub-redencode en, bij een bekende bronfoutcode, de vormgecontroleerde broncorrelatie.
De beschermde datasets blijven `capability_unavailable` en hun metingen `unknown`. Hiervoor is een
afzonderlijke stap nodig met de verifieerbare rechtenverklaring uit ADR-0034.

### Een wijziging via de Hub goedkeuren

Sla de actiesleutel op bij de bevestigde installatie en kies **Open wijzigingen ophalen**.
De Hub toont de wijzigingen voor de prioriteit of optionele status van een SABnzbd-nieuwsserver
en voor de globale of per-torrent snelheidslimieten van qBittorrent. Kies een wijziging en open
het voorstel. Vergelijk **Was** en **Wordt**. Beide acties vallen onder R2 en vragen een
afzonderlijke menselijke goedkeuring. Sla in MSO vooraf de publieke beleidssleutel van deze Hub
en de verwachte beleidshash op als `MSO_HUB_POLICY_PUBLIC_KEY` en `MSO_HUB_POLICY_HASH`.
Neem beide over uit een vertrouwde beheerbron.

Na **Uitvoeren** bevestigt de Hub de preview via de native MSO-goedkeuringsroute met de actiesleutel.
Vervolgens stuurt hij het ondertekende verzoek naar `POST /connector/v1/apply`. MSO controleert de
handtekening, het beleid en de gebonden goedkeuring vóór het de bron wijzigt. De Hub leest de
wijziging opnieuw uit en vergelijkt de gemeten overgang en de resultaatgegevens met het antwoord van MSO.
Weigert MSO de handtekening, dan kan de wijziging in MSO nog op `approved` staan. De bron is dan
ongemoeid en de Hub meldt de uitvoering als mislukt.

De goedkeuring hoort bij de getoonde wijziging, de installatie en de sleutelversie. Bij een
gewijzigde preview vervalt de goedkeuring. Haal de wijzigingen opnieuw op en beoordeel het nieuwe
voorstel. Bij een onzekere teruglezing toont de Hub **Uitkomst onbekend**. Via **Open wijziging
in MSO** kan een beheerder in MSO de stand controleren en desgewenst terugdraaien.
Herbevestigen en ontkoppelen wissen de actiesleutel uit de Hub-kluis.

## Waarom ontbreekt een aflevering?

Een ingelogde kijker kan de vijf schakels opvragen via
`GET /api/v1/incidents/downloadketen/{wanted_id}`. Bij meerdere koppelingen van dezelfde app
kiest de aanroeper de instantie met `mediaguard_link_id` of `mso_link_id`. Een optionele
`mso_change_id` is een meegegeven verwijzing. De route legt geen verband tussen die wijziging
en de oorzaak. Dezelfde lees-URL kan opnieuw worden geopend.

Elke schakel vermeldt de eigenaar, de oorzaakcode en meettijd voor zover bekend, de reden
bij `onbekend` en een schermlink. De link gaat naar de bevestigde eigenaar. Bij een ontbrekende
of vervallen koppeling verwijst hij naar **Instellingen → Diensten**. Een storing bij de ene
eigenaar laat de beschikbare schakels van de andere eigenaar zichtbaar. De respons heeft
`Cache-Control: no-store`. De aanroeper kan een UUID meegeven in `X-Correlation-Id`. Zonder
die kop geeft de Hub een nieuwe UUID uit. De UUID staat ook in het antwoord.

MediaGuard levert de laatst opgeslagen diagnose. Een oude diagnose houdt haar oorspronkelijke
meettijd en krijgt de reden `meting verouderd`. Downloadgroepen en MSO-woordenlijsten
bevatten geen vastgestelde oorzaak voor een individuele aflevering. MSO heeft voor de
categorieën een eigen scherm. De bronrechten en de bekende sleutelboekhouding staan in
[ADR-0034, Incident- en downloadketen](adr/ADR-0034-adapters-bestaande-apps.md#incident--en-downloadketen-s-p3-075-versie-1).

## my_house

1. Maak als beheerder in my_house een koppelcode met rol `viewer` en doel `hub`. De huidige
   my_house-versie geeft deze code uit via de beheer-API `POST /api/v1/pairing/codes`. Gebruik de
   `server_id` uit het uitgifteantwoord om de instantie in de Hub te bevestigen.
2. Voeg in de Hub bij het aanmaken `server_id` toe aan de gebruikelijke JSON-body en stuur de
   code via `X-Adapter-Credential`. De Hub controleert de server-ID via de openbare identiteitsroute.
   Na inwisseling controleert de Hub opnieuw de server-ID, de rol, het doel en de eindige
   vervaltijd. De kluis bewaart alleen het uitgegeven token. De bevestiging bevat het
   koppelings-ID en de versie.
3. Test de koppeling via `POST /api/v1/adapterkoppelingen/{link_id}/test`. De Hub toetst de
   doelbinding vóór elk uitgaand verzoek en gebruikt het serverbewijs van my_house vóór
   tokengebruik. Het veld `my_house` bevat de databaseprobe, systeemchecks, instellingen
   en per woning de zones, verlichting, open meldingen en apparaten. Het overzicht wordt
   samengesteld uit deze leesroutes. Het aantal meldingen is begrensd zodra de bronlimiet
   van honderd is bereikt. Sensorwaarden zonder verse meting zijn leeg. De gebruikerslink
   verschijnt alleen als een LAN- of extern adres uit de instellingen overeenkomt met het
   bevestigde HTTPS-basisadres. Een herhaalde idempotente bevestiging behoudt de oorspronkelijke
   meettijd en doet geen nieuw bronverzoek. De detailroute beoordeelt de versheid per check op
   basis van de bronmeettijd en de geldigheidsgrens. Bij een verlopen check geeft de Hub
   `unknown` met `meting_verouderd` als die check de gezondheid bepaalt. Het afzonderlijk gemeten
   contact kan dan nog vers zijn.
4. De worker controleert elk uur of een token binnen dertig dagen verloopt. Een mislukte
   vernieuwing of geweigerd token maakt de status `unknown` en opent een incident. Een
   geslaagde leesproef bevestigt het herstel en sluit het incident. Bij een verlopen of ingetrokken
   koppeling of een aanhoudend mislukte vernieuwing maak je in my_house een nieuwe koppelcode met
   rol `viewer` en doel `hub`. Voer die via `PATCH` in en test de koppeling daarna opnieuw. Gebruik
   deze route ook als de bron het token heeft vernieuwd en het antwoord de Hub niet heeft bereikt.
   Bij een gewijzigde instantie bevestig je ook de nieuwe `server_id` en bestemming. Intrekken van
   de koppeling in my_house gebeurt vanuit my_house.

De adapter beperkt de woninggegevens tot de leeslijst van ADR-0034. De boiler wordt uitsluitend
gemeten en het energiedomein blijft bij home-control-hub. Ontkoppelen wist de kluiswaarde en alle
meetinhoud van de koppeling. Migratie `0020` scheidt de metingen van de bevestigingen en wist de
meetinhoud uit eerder opgeslagen bevestigingen. Terugrollen van `0020` wist de metingen. Terugrollen
van `0019` verwijdert ook de daarmee gemaakte my_house-koppelingen en kluiswaarden. Na ontkoppelen of
terugrollen levert een herhaalde testbevestiging `my_house: null`.

## Gezondheid van de binnenkant in de catalogus (S-P3-060)

De lijst en het detail lezen de opgeslagen adaptermeting voor de gekoppelde catalogusinstantie.
Ze gebruiken de bronmeettijd, de toestand en de redencode. Ze sturen hiervoor geen verzoek naar
de app. Zonder koppeling is de binnenkant onbekend. De toelichting verwijst naar Instellingen →
Diensten. MediaGuard heeft nog geen bewezen alleen-lezen gezondheidsbron. De openbare
MSO-probes meten bereikbaarheid. Voor beide adapters blijft de binnenkant onbekend.

De catalogus gebruikt de slechtste toestand in de volgorde `down`, `degraded`, `unknown`,
`healthy`. Een ontbrekende buitenkantmonitor telt niet mee. Een gekoppelde monitor met een
onbekende meting telt wel mee. Een gemeten stop of crash bepaalt de totaalstatus. Bij
andere gelijke toestanden krijgt de adapterreden voorrang. Bij
`healthy` geeft het totaal de oudste gebruikte meettijd. Anders geeft het de tijd van de
component die de toestand bepaalt. Bij een inventaris die niet beschikbaar is, blijft de laatst
bekende inventaristijd zichtbaar als de bepalende component zelf geen meettijd heeft.

| Buitenkant | Binnenkantmeting | Totaal bij draaiende app | Geval in `test_samenstelling_adapterprofiel` |
| --- | --- | --- | --- |
| Geen monitor | `healthy` | `healthy` | `None-healthy-healthy` |
| `healthy` | `healthy` | `healthy` | `healthy-healthy-healthy` |
| `healthy` | `unknown` | `unknown` | `healthy-unknown-unknown` |
| `unknown` | `healthy` | `unknown` | `unknown-healthy-unknown` |
| `degraded` | `unknown` | `degraded` | `degraded-unknown-degraded` |
| `down` | `degraded` | `down` | `down-degraded-down` |

Een ontbrekende, ongeldige of toekomstige meettijd geeft `unknown`. Een meting ouder dan haar
`max_age` geeft `unknown` met `meting_verouderd` en behoudt haar meettijd. Appdetail gebruikt de
bestaande statusrij en vermeldt een laatst bekende storing of beperking in de toelichting.

De catalogus leest de runtime-toestand en de meettijd uit dezelfde opgeslagen inventarismeting.
De instantie moet op dezelfde NAS precies één keer voorkomen met hetzelfde runtime-ID en
hetzelfde app-profiel. Bij een gewijzigde bestemming moeten de controles opnieuw meten.
De bron met de kortste resterende geldigheid bepaalt wanneer een gezonde status verloopt.
Lijstfilters, tellingen en detail gebruiken die grens ook tussen twee ophaalacties.

De API beslist in `hub.monitoring.health.evaluate` over de catalogusstatus. De tabel hieronder
geldt voor een draaiende app met gezonde meetwaarden. De drie voorwaarden gelden voor elke
gekoppelde bron. Alle rijen worden op lijst en detail getoetst door `test_groen_vereist_drie_bewijzen`.

| Laatste poging gelukt | Bronvervalgrens geldig | Instantie bevestigd | Catalogusstatus |
| --- | --- | --- | --- |
| Nee | Nee | Nee | Onbekend |
| Nee | Nee | Ja | Onbekend |
| Nee | Ja | Nee | Onbekend |
| Nee | Ja | Ja | Onbekend |
| Ja | Nee | Nee | Onbekend |
| Ja | Nee | Ja | Onbekend |
| Ja | Ja | Nee | Onbekend |
| Ja | Ja | Ja | Gezond |

De inventaris legt een onderbreking vast in dezelfde transactie als de momentopname.
Na afwezigheid of een bestemmingswijziging is een nieuwe broncontrole nodig. Bij my_house
bevestigt de adapter de identiteit van de gekoppelde server. Ook bij een verse bereikbaarheidsmeting
blijft een crash onbekend totdat de adapter de server kan bevestigen. Oudere catalogusrijen krijgen
bij de eerstvolgende inventaris een nieuwe grens voor die bevestiging. Een monitorfout na
gedeeltelijke opslag laat de oude bronmeettijd intact. Het scherm neemt de status uit het
API-antwoord over en trekt groen in bij een ophaalfout of een ontbrekende of verlopen `geldig_tot`.

| Laatste meting of ophaalpoging | Lijst, detail en onderdelen | Vaste regressieproef |
| --- | --- | --- |
| Dezelfde draaiende instantie, vereiste controles vers en gezond | Gezond met de oudste gebruikte bronmeettijd | `test_catalogus_toestandstabel[vers-emby]`, `test_samenstelling_adapterprofiel` |
| De bronvervalgrens is verstreken | Onbekend of Laatst bekend met de oorspronkelijke meettijd, ook op een open scherm | `test_catalogus_toestandstabel[verlopen-emby]`, `10-catalogus-gezondheid.spec.ts` |
| De laatste inventaris- of monitorpoging is mislukt | Onbekend, de vorige meting houdt haar tijd | `test_catalogus_toestandstabel[verversing_mislukt-emby]`, `test_uptime_kuma_koppelt_monitors_en_wordt_onbekend_bij_veroudering_of_ingetrokken_key` |
| Testkluis onbeschikbaar of fout na gedeeltelijke monitoropslag | Onbekend tot een geslaagde nieuwe poging | `test_mislukte_laatste_monitorpoging`, `test_kluisfout_na_gezonde_adapter_of_inventaris` |
| Instantie terug op hetzelfde adres na onderbreking, met of zonder catalogusupdate | Onbekend tot de bron de instantie opnieuw bevestigt | `test_terugkeer_andere_instantie` |
| Een oudere inventarismeting komt binnen na een vastgelegde afwezigheid | De oude meting kan een eerdere bevestiging niet herstellen | `test_vertraagde_inventaris_herstelt_geen_oude_bevestiging` |
| Gewijzigde gevulde poort of portal bij een draaiende of gecrashte app | Onbekend wanneer de bestemming strijdig is met de catalogus | `test_gewijzigde_bestemming_voor_catalogusupdate` |
| Een vereiste bron levert geen geldigheidsgrens, of een oud API-antwoord mist deze grens | Vanaf ontvangst Onbekend of Laatst bekend | `test_ontbrekende_of_ongeldige_bronvervalgrens`, `catalogus-gezondheid.test.tsx` |
| De schermverversing is mislukt, met gegevens in het geheugen | Laatst bekend vanaf de bronmeettijd. De apps tellen als onbekend | `catalogus-gezondheid.test.tsx` (503 bij een verse en een verlopen meting) |
| De eerste schermophaling loopt of mislukt | Laadtoestand of fout met een knop om opnieuw te proberen | `catalogus-gezondheid.test.tsx` (laden en initiële fout) |
| De nieuwste inventaris bevat een crash | Storing vanaf de crashmeting, ook vóór catalogusvernieuwing. Eerdere broncontroles zijn historisch | `test_crash_gaat_meteen_voor_op_eerdere_meting` |
| De instantie ontbreekt, heeft een dubbel runtime-ID of hoort bij een ander doel | Onbekend. De meting van de andere instantie telt nergens mee | `test_catalogus_toestandstabel` (verdwenen, dubbel, ander profiel en andere instantie) |
| De bronmeettijd ontbreekt, is ongeldig of ligt in de toekomst | Onbekend | `test_versheid_van_opgeslagen_adaptermeting`, `test_ongeldige_brontijd_geeft_geen_actuele_meting` |
| Een storing is verlopen | De laatst bekende storing en haar meettijd blijven zichtbaar | `test_verlopen_storing_behoudt_bronmeettijd_zonder_bronverkeer`, `catalogus-gezondheid.test.tsx` |

Een my_house-contactproef telt één nieuwe gezondheidsmeting. Drie opeenvolgende metingen met
`unknown` of `down` openen één incident. Een gezonde meting sluit het. Een beperkte meting
onderbreekt een reeks vóór opening. Cataloguslezingen en idempotente herhalingen tellen niet mee.
Migratie `0021` bewaart de reeks per koppeling. Bestaande koppelingen beginnen op nul. Terugrollen
van `0021` verwijdert alleen de teller.
Na herkoppeling zoekt de Hub het open probleem voor dezelfde catalogusinstantie op.
Dat omvat ook een storing die de incidentenworker nog moet verwerken. De eerste verse
gezonde meting sluit dat incident. De regressieproef is
`test_eerste_gezonde_meting_na_herkoppeling_sluit_incident`.

## Back-upmeldingen van bestaande apps (S-P3-100)

Op **Backups** staat per bron de uitkomst, met de meettijd en waar beschikbaar de leeftijd van de back-up.
De worker meet elke inventarisronde, uiterlijk om de vijf minuten. De Hub toetst bij het openen van het
scherm en bij een actie opnieuw de koppeling, de meettijd en de maximale back-upleeftijd.
Een ontbrekende meting, dubbele instantie of verlopen koppeling geeft **Onbekend**.

| Onderdeel | Wat als bewijs telt |
| --- | --- |
| MediaGuard-voortgang | De bevestigde kijkersleutel leest het afzonderlijke herstelrapport via `GET /connector/v1/items?type=backups`. Kern- en encoder-database, versleutelde bundel met sleutelmatch, externe kopie en alle forkback-ups moeten geverifieerd zijn. De Hub rekent de SHA-256 van de volledige connectorpagina na volgens de bronberekening voor `snapshot_id`. Hij controleert de vier standaard-fork-ID’s, aanvullende gerapporteerde forks en het rollbackbeleid. Een ontbrekende fork geeft **Niet gedekt**. De oudste vereiste back-up mag maximaal 48 uur oud zijn. |
| Media Source Optimizer | **Onbekend**. De machinelezer heeft geen toegestane onderhoudsroute met leesrecht. Een openbare gezondheidsprobe bewijst geen back-up. |
| my_house | De bevestigde adapter leest de check `backup` uit `GET /api/v1/system/status`. Alleen een actuele `ok` met geldige leeftijd en zonder automatische back-upfouten telt. De bron rondt op tienden van een uur af. De Hub houdt rekening met die afronding bij de grens van 36 uur. |
| Emby-exportarchief | De Hub controleert het blijvende JSON-exportarchief, zijn inhoudshash en de SHA-256-bestandscontrole. Een afzonderlijke kopie in de back-up moet bytegelijk zijn en een eigen geldige bestandscontrole hebben. Het scherm vermeldt de plaats van die kopie en de leeftijd sinds de export. |

P4-0 levert de export aan. De twee vaste leesplaatsen onder de Hub-datamap zijn
`overname/emby-export.json` en `backups/emby-export.json`, elk met `emby-export.json.sha256` ernaast.
De Hub leest gewone bestanden tot 32 MiB. Gedeelde bestandsidentiteit, een symbolische link, een onvolledige
export of een afwijkende controlesom sluit de gate. Zonder archief verschijnt **nog niet gemaakt (overname, P4-0)**.
Voor de toegestane archiefleeftijd geldt de kortste RPO uit D16 voor `emby` en `emby_exportarchief`.
De vormcontrole gebruikt het schema `tools/emby-overname/schemas/emby-kijkgegevens-export.schema.json`
van `jelly-leon` op commit `5536a068ef0499180a0d8357eaeb2577c846a857`. De Hub neemt geen server-ID of kijkgegevens over in de meetopslag of de API.
De lokale bronreferentie `HUB_EMBY_INVENTARIS_SHA256` bevat de vooraf bevestigde bestands-SHA-256 van
`inventaris.json` uit het overnamecommando `inventaris`. De worker leest dat bestand uit `overnamebron/`
en vergelijkt de server-ID en alle gebruikersnamen uit die inventaris met het archief. Bij een nieuwe gebruiker of een
andere server vraagt de overname een nieuwe bronbevestiging.

Stel bij elke nieuwe export ook `HUB_EMBY_EXPORT_SHA256` in op de waarde van `sha256` die het voltooide
exportcommando bij de bron heeft getoond. De Hub vergelijkt die waarde met de bytes van het archief.
Als een van beide referenties ontbreekt of wijzigt, vervalt ook de eerder opgeslagen positieve meting.
Oudere installaties tonen **Onbekend** totdat de export is bevestigd en de worker opnieuw heeft gemeten.

P4-0 levert in deze afzonderlijke, voor de Hub alleen-lezen map ook `exportbewijs.json` en
`emby-export.log.jsonl` uit dezelfde voltooide bronrun. Het bewijs bevat de standaard JSON-uitvoer van
het overnamecommando `export`, aangevuld met `leeslog_sha256` van het bijbehorende leeslog bij de bron.
De velden `sha256`, `inhoud_sha256`, `gebruikers` en `items_met_kijkgegevens` binden de tellingen aan het
exacte archief. De worker controleert in het log de geslaagde bronlezingen voor de inventaris, kijkgegevens,
benoemde favorieten en de vereiste spoorkeuzes per gebruiker en item. Elke lezing moet binnen de 24 uur vóór
de exporttijd vallen. Per gebruiker moeten er voldoende itempagina's zijn voor het aantal zichtbare items,
bij de paginagrootte van 500. Het bronlog bevat alleen queryveldnamen. Voor controle van de afzonderlijke
startposities is aanvullend bewijs van het exportcommando nodig. Een expliciet leeg standaardspoor in
een uitgelezen afspeelantwoord is geldig. Ontbrekend leesbewijs geeft **Onbekend**. Beide archiefmappen
kunnen worden vervangen zonder de afzonderlijk bevestigde inventaris of dit leesbewijs te wijzigen.

Bij gekoppelde apps telt ook een kortere RPO onder de appnaam, het runtime-ID of de catalogusnaam.
De Hub geeft alleen status, vaste redenen, tijden en de vaste kopielocatie door.

De bestaande back-upgate vereist altijd bewijs voor Emby en MediaGuard, naast de geverifieerde Hub-export,
de externe back-up en de besluiten. MSO en my_house tellen mee zolang een verse inventaris hun afwezigheid
niet bevestigt. Daarbij tellen de catalogusnaam, de naam van de app, het runtime-ID en de image-identiteit.
Een onbekende of tegenstrijdige identiteit houdt de gate dicht. Alleen de opgeslagen uitkomst van de
laatste succesvolle meetpoging telt. Een lopende of mislukte meetpoging trekt de voorgaande uitkomst in.
Na terugkeer van een adapter moet de meettijd van het bronrapport voorbij de inventarisgrens
`identiteit_sinds` liggen. De strengste meettermijn is die van de bron of vijftien minuten. Na een storing kan alleen
een nieuwere bronmeting de dekking herstellen. De controle van het eigen herstelpunt vóór een update
en de afzonderlijke hersteltest blijven vereist waar het actiebeleid dat voorschrijft.

## Energie en kosten

Een kijker opent bijvoorbeeld `GET /api/v1/kosten?datum=2026-03-29&periode=dag`.
De kalender van de woning bepaalt de dag, week of maand. B14 levert de afgesloten
UTC-uren van één meterrol en richting. Bij een dag bevat `reeks` de uren, bij een
week of maand de dagen. Het gevraagde tijdvak staat in `gevraagd`. Elk cijfer bevat
ook zijn eigen tijdvak, bron, eenheid, meetkwaliteit en bij een schatting de aanname.
Een bekende waarde is een decimale tekenreeks. Een onbekende waarde is `null`.
`meetdekking` telt de gemeten, geschatte en verwachte intervallen over de verstreken uren. Een gat maakt het totaal onbekend. `observed_at` is het einde
van het laatste bruikbare broninterval. Ligt dat meer dan één uur terug in een lopend
tijdvak, dan houdt het onbekende cijfer die meettijd en de reden `meting_verouderd`.

De netmeter ondersteunt afname en teruglevering. De boilermeter en de gedeelde
buitenunit hebben elk een eigen afnamereeks. Voor exacte cijfers moet D14 de meterrol bevestigen.
Een door de bron geschatte uurwaarde houdt haar kwaliteitslabel en aanname.
De NAS-post blijft onbekend zolang B14 geen afzonderlijke reeks voor die rol aanbiedt.
MSO-kosten blijven onbekend zolang de kostenroute buiten het machineleesrecht valt.
Bij ingeschakelde kredietbewaking levert een getest D09-besluit het toegewezen
plafond voor de huidige UTC-maand in kredieteenheden. Oudere besluiten kunnen
een deze maand bevestigd valutabedrag leveren. Een verlopen of onvolledige
krediettoewijzing geeft `unknown`. Het maandplafond staat afzonderlijk van de uitgaven.

Een beheerder stelt via `PUT /api/v1/kosten/budget` een periode, valuta en grens in.
`grens: null` schakelt de waarschuwing uit. Het overzicht vergelijkt bij uitlezing de
lopende netafname met deze grens, ook wanneer het scherm een andere meetreeks toont.
Bij overschrijding ontvangt de bestaande meldingenwachtrij één bericht per tijdvak,
grens en meldingskanaal. De worker verzorgt de verzending. B14 verleent toegang tot de
uurreeks aan een aangemelde kijker. Zonder uitlezing ontstaat er geen nieuwe budgetwaarneming.
