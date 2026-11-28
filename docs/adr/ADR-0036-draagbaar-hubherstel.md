# ADR-0036 — Hub-identiteit bij een verhuizing

Aangenomen op 28 november 2026 voor B01-012 en EX50, op besluit van de gebruiker.

## Besluit

De draagbare bundel neemt de identiteitssleutel, de JWT-ondertekeningssleutel en de policy-ondertekeningssleutel van de Hub versleuteld mee. De beheerder geeft bij export de wachtzin op en bewaart die zelf. Na herstel toont de Hub dezelfde sleutelset-vingerafdruk als op de bron. Contract §4.5 legt dit ook vast voor diensten die de Hub vertrouwen.

Een dienst of adapter krijgt op de doelhost de status **opnieuw koppelen nodig**. Het logische app-ID verbindt de registratie met de catalogus. De beheerder voert het doeladres opnieuw in en geeft iedere koppeling afzonderlijk vrij via enrollment of de adapterinstellingen. Oude diensttokens, koppelcodes, privésessies en rechten op credentialafgifte worden niet geactiveerd.

Het herstel betreft de eigen administratie van de Hub. De brondatabase en de diensten blijven beschikbaar. De databases met kijkgeschiedenis en MediaGuard-voortgang vallen onder ADR-0020.

## Bediening van de API

Gebruik op de bron een beheersessie van hoogstens vijf minuten oud. Stuur bij POST een nieuwe UUID in `Idempotency-Key` en bij sessieauthenticatie de bijbehorende `X-CSRF-Token`. Op de lege doelhost geldt de eerste-startcode in `X-Hub-Setupcode` als verse beheeraanmelding voor proefherstel en herstel. Die code heeft dezelfde rate-limit als de eerste setup. Zodra de Hub een gebruiker heeft, vervalt deze ingang.

| Methode en pad onder `/api/v1/backups/draagbaar` | Invoer | Resultaat |
| --- | --- | --- |
| `POST /export` | `wachtzin` van 12 tot 512 tekens | 202 met `job_id`. De normale jobroute toont de voortgang. |
| `GET /export/{job_id}` | Job-ID uit de export | Privédownload als binair `.hub`-bestand. Zolang de export loopt of als hij mislukt is, geeft deze route 409. |
| `POST /proefherstel` | `wachtzin` en `bundel` (base64) of `bestand_id` | Schemaversie, leesbaarheid, aantallen en verwachte wijziging per onderdeel, toestand van de doelhost en vingerafdruk. |
| `POST /herstel` | Dezelfde invoer en `doeladres` volgens het schema van D03 | Herstel of bevestiging dat deze bundel al op dit adres is hersteld. Meld daarna aan met een hersteld beheerdersaccount. |

Voor een upload die buiten de contractgrens van 1 MiB valt, plaatst de beheerder het gedownloade bestand in de eigen Hub-opslag onder `backups/invoer/<uuid>.hub` en geeft die UUID als `bestand_id` mee. De map vereist modus 0700 en het bestand 0600, beide van de Hub-gebruiker. De beheerder beheert de retentie van deze invoerkopie. De worker ruimt lokale exportbestanden na veertien dagen op.

## Uitvoering en herstel na onderbreking

Bundelversie 1 gebruikt scrypt met een willekeurig zout van 16 bytes, N = 65.536, r = 8 en p = 2. AES-256-GCM verifieert de bestandskop en de gecomprimeerde inhoud vóór het uitpakken. De grens voor uitgepakte gegevens is 64 MiB. De exportjob leest één consistente PostgreSQL-momentopname. Onderbreking van de API-taak vereist een nieuwe export met de wachtzin. Een achtergebleven actieve job krijgt na een uur de status `failed`.

Het auditspoor tot en met de exportaanvraag gaat integraal mee. Na die momentopname krijgt de bron een exportbevestiging en het doel een eigen herstelregel. Het doel controleert elke oorspronkelijke rij en de kettingkop met de bestaande auditcontrole, binnen dezelfde transactie als het activeren van de sleutels. Een fout draait de transactie terug. Een identieke bundel bij hetzelfde doeladres levert bij herhaling dezelfde gebruikers, apps, diensten en auditrijen op.

De oorspronkelijke Hub-kluissleutel en de drie Ed25519-sleutels zitten in de versleutelde bundel. Het doel bewaart die set versleuteld onder zijn lokale eerste-start-kluissleutel. De sleutelset en de ontvangstbevestiging komen samen met de administratie beschikbaar bij de databasecommit. API, worker en lokaal noodherstel lezen de actieve set uit dezelfde registratie. De lokale websleutel hoort bij de installatie. Het noodaccount behoudt zijn TOTP. OIDC-koppelingen van gebruikers behouden hun issuer en subject. De beheerder moet de inlogdienst, monitorbronnen, meldingskanalen en adapters op het nieuwe adres opnieuw instellen.
