# ExecutionRequest, Approval en ActionProposal (contract 1.3 §8)

Formaat van de berichten tussen de Hub en een uitvoerder (de executor of een eigenaar-connector). De code staat in
`apps/policy/src/asm_policy` (`execreq`, `verify`, `canonical`, `etag`); de Hub en de executor gebruiken hetzelfde
pakket. Besluiten: ADR-0030.

Ontwerp voor catalogus-/plan-/doelbinding en afzonderlijke kluisdoorgifte:
[ADR-0032](adr/ADR-0032-vertrouwde-appplannen-en-kluisdoorgifte.md), besluiten 1–4 en open meldingen M1–M4.
Dit is nog geen transportcontract: het voegt geen veld aan deze envelope toe. Een geheim dat de Hub maakt
(kluisverwijzing `vault://app/<app_id>/<parameter>`) komt als waarde nooit in de ondertekende envelope,
verzoekhash, idempotentie-opslag of het journaal; het wordt niet vóór ondertekening in parameters opgelost. Dat
geldt niet voor de bestaande waarden van omgevingsvariabelen in een voorstel: die staan nu in de envelope en tellen
mee in `parameters_sha256`; preview, log en audit tonen alleen hun namen en de Hub wist ze na afloop (ADR-0030,
besluit 28). Tot het afzonderlijke transport en de binding zijn vastgesteld en gebouwd, blijft de betrokken
kluiscapability `501 capability_unavailable`.

## ActionProposal

```json
{
  "idempotency_key": "<uuid>",
  "action_id": "app.restart",
  "target": {"host_id": "nas-primary", "app_id": "<app>"},
  "parameters": {},
  "reason": "…",
  "actor": {"type": "user|ai|flow|voice|service|system", "id": "…"},
  "expected_version": "<resource_etag>",
  "risk_claim": "R0",
  "evidence_ids": [],
  "expires_in_seconds": 900
}
```

`risk_claim` wordt alleen in de audit bewaard en nooit gelezen. `expected_version` is de `resource_etag` van het doel
op het moment van de preview:

| Doel | `resource_etag` |
|---|---|
| app | `sha256:<hex>` over naam, staat, catalogusapp, trein, versie, `custom_app`, images en digests (`etag.app_etag`) |
| nieuwe app | `absent` |
| dataset | `dataset:<naam>` |
| snapshot | `snapshot:<dataset>@<naam>` |
| geen / eigenaar | `geen` / `eigenaar` |

De app-configuratie telt bewust niet mee: die kan geheimen bevatten en de Hub leest hem nooit.

Bij `app.install` toont de preview van de Hub elk gezet veld van `app_create.values` met zijn waarde (van `envs`
alleen de namen, een geheim als `***`). Een voorstel met `command` of `entrypoint` in die waarden weigert de Hub met
`501 capability_unavailable` (`details.reden` = `eigen_opdracht`) tot een installatiescherm ze veilig kan tonen
(ADR-0030 besluit 32).

## Approval

```json
{
  "approval_id": "<uuid>", "request_id": "<uuid>",
  "preview_hash": "sha256:…", "resource_etag": "…", "policy_hash": "sha256:…",
  "risk_class": "R2", "approved_by": "<gebruiker>",
  "approved_at": "2026-01-01T00:00:00Z", "expires_at": "2026-01-01T00:15:00Z",
  "one_time_nonce": "<uuid>", "backup_checkpoint_id": null,
  "action_scope": {"action_id": "…", "target": {…}, "parameters_sha256": "sha256:…"}
}
```

Hooguit 15 minuten geldig. Vervalt bij elke wijziging van een gebonden veld (`preview_hash`, `resource_etag`,
`policy_hash`, `action_scope`, een hogere risicoklasse) en na één gebruik van `one_time_nonce`.

## ExecutionRequest

```json
{
  "proposal": {…}, "approval": {…} ,
  "policy_decision": {"risk_class": "R2", "rule_ids": ["ACT:app.update"], "policy_hash": "sha256:…"},
  "issued_at": "2026-01-01T00:00:00Z", "expires_at": "2026-01-01T00:05:00Z",
  "nonce": "<uuid>", "signature": "<base64url>"
}
```

- Voor `app.restart` en voor R2/R3 is een gebonden goedkeuring verplicht. Voor andere R0/R1-acties mag `approval` `null` zijn. De executor vergelijkt `approval.request_id` met de voorstelsleutel.
- Tijden altijd `YYYY-MM-DDTHH:MM:SSZ` (UTC, hele seconden); een verzoek is hooguit 15 minuten geldig.
- **Handtekening:** Ed25519 met de policy-sleutel van de Hub over de canonieke JSON van het verzoek zonder
  `signature`; base64url zonder opvulling. Canonieke JSON = gesorteerde sleutels, scheidingstekens `,` en `:`, UTF-8
  zonder escapes, alleen tekst/gehele getallen/booleans/`null`/lijsten/objecten (geen kommagetallen).
- De ontvanger probeert elke bij het koppelen gepinde policy-sleutel (`pins.policy`).
- **Kluisverwijzingen (contract 1.3 §8.3, S-P2-070):** het verzoek draagt alleen `vault://app/<app_id>/<parameter>`
  met revisie, nooit een waarde. Vlak vóór ondertekening controleert de Hub dat elke gebonden revisie nog als die
  verwijzing van die instantie in zijn app-opslag staat; anders `kluiswaarde_ontbreekt` (409): niets ondertekend,
  geen afgifte, de goedkeuring blijft ongebruikt. De preview toont per verwijzing `"geheim, niet getoond"`.

## Wat de uitvoerder zelf opnieuw controleert

In deze volgorde; elke weigering heeft een stabiele code en er wordt niets uitgevoerd.

| Stap | Code (HTTP) |
|---|---|
| dienst-JWT van de Hub (§4.7), `jti` eenmalig | `unauthorized` (401), `forbidden` (403) |
| vorm van het verzoek | `execution_request_ongeldig` (422) |
| handtekening | `handtekening_ongeldig` (403) |
| tijden | `verzoek_nog_niet_geldig`, `verzoek_verlopen`, `verzoek_geldigheid_ongeldig` (403) |
| policy-hash gelijk aan het eigen beleid | `policy_hash_verschilt` (409) |
| nonce van het verzoek nog niet gebruikt | `nonce_al_gebruikt` (409) |
| allowlist en uitvoerder | `actie_niet_toegestaan` (403), `capability_unavailable` (501) |
| blokkades (shell, destructief, boiler, beschermde app) | `actie_geweigerd` (403) |
| doel- en parameterschema met harde grenzen | `parameters_ongeldig` (422) |
| risicoklasse ≥ eigen herberekening | `risicoklasse_te_laag` (403) |
| goedkeuring aanwezig, geldig en gebonden | `goedkeuring_ontbreekt`, `goedkeuring_verlopen`, `goedkeuring_ongeldig` (403), `goedkeuring_past_niet` (409), `backup_checkpoint_ontbreekt` (409) |
| nonce van de goedkeuring nog niet gebruikt | `goedkeuring_al_gebruikt` (409) |
| precondities uit eigen readback (ETag van het doel, pools gezond) | `doel_gewijzigd`, `doel_bestaat_niet`, `doel_bestaat_al`, `pool_niet_gezond`, `herstelpunt_onbekend` (409) |
| pre-update-gate bij `app.update`/`app.rollback` (S-P2-050f): het gebonden checkpoint is een eigen, vastgelegde snapshot, hooguit een uur oud, van na de laatste wijziging van de app, nog met dezelfde `createtxg` per teruggelezen lid, en dekt alle opslag uit `app.config`, de schrijfbare koppelingen van de draaiende werklast, aangekoppelde kinddatasets en bij terugzetten de bestemmingen van het recept; vlak vóór de schrijfaanroep opnieuw gecontroleerd | `checkpoint_ontbreekt`, `checkpoint_verlopen`, `checkpoint_afwijkend`, `checkpoint_dekt_niet`, `doel_gewijzigd` (409) |
| EX15 bij `app.rollback` en `app.update` (ADR-0032 besluit 8, optie 3): herkomst uit het eigen journaal als hash-keten per app (elke regel bevat de hash van de vorige) met anker (hash en aantal) in de geheimenmap; een ontbrekende regel of een niet te herleiden vertrekversie geeft `herkomst_onbekend`; image-identiteit is repository plus digest, in de tag of apart; na een gemelde migratie (`parameters.upgrade`) geen terugkeer naar een image of catalogusversie van ervóór op alleen de image | `database_herstel_vereist`, `herkomst_onbekend` (409); bij `oud`/`buiten_keten` gaat het door met `herkomst` in het antwoord |

**Herstelpunt per app bij de Hub (B12-006, S-P2-090).** Vóór de Hub een `app.update`, `app.rollback` of andere
actie met `requires_backup` ondertekent, legt hij bij het nieuwste passende checkpoint een herstelpunt vast
(`GET /api/v1/backups/herstelpunten`): app, tijdstip, snapshot (de uitgevoerde `zfs.snapshot.create` en de
teruggelezen datasets), database-export en status. Het telt alleen als het `geverifieerd` is én jonger dan de RPO van
die app uit D16 (de strengste RPO over appnaam, catalogusapp en herkenning). Anders blijft de blokkade
`backup_checkpoint_ontbreekt` staan, met als reden `herstelpunt_ouder_dan_rpo`, `rpo_onbekend` of
`database_export_ontbreekt`. HARDE EIS: voor Emby, de mediaserver (Jellyfin, Jelly Leon) en MediaGuard is een
herstelpunt zonder geverifieerde database-export (kijkgeschiedenis, hervatpunten, voortgang) nooit `geverifieerd`.
Zo'n export van een andere app levert pas haar connector; tot dan blijft het herstelpunt daar
`niet_geverifieerd`. De beheerder kan dit niet wegklikken. In `Approval.backup_checkpoint_id` staat het checkpoint dat
de executor zelf opnieuw controleert (tabel hierboven).

**Hersteltest-robot (B12-005, S-P2-100).** `POST /api/v1/backups/herstelpunten/{id}/hersteltest` (beheerder) toetst
een herstelpunt zonder productie aan te raken. Eerst klont de beheerder per dataset van het herstelpunt de snapshot
naar `<pool>/asm-sandbox/<naam>`, met het gewone voorstel `zfs.snapshot.clone_to_sandbox` (R1, via de executor). De
robot krijgt de ID's van die uitgevoerde voorstellen (`klonen`) en kijkt alleen naar het eigen journaal: precies één
teruggelezen kloon per snapshot van het herstelpunt, gemaakt na die snapshot. Daarna zet hij de database-export (alleen
met dezelfde SHA-256 als vastgelegd) met `pg_restore` in een eigen proefdatabase `hersteltest_<id>` en telt hij per
tabel de rijen in de export en in de kopie. De proefdatabase gaat daarna altijd weg. Een vingerafdruk van de
productiedatabase vóór en na moet gelijk zijn. Uitkomst: `geslaagd` alleen bij alles positief; een kapotte checksum,
afwijkende aantallen of een gewijzigde productie is `mislukt` en maakt het herstelpunt `ongezond` (de pre-update-gate
geeft dan `backup_checkpoint_ontbreekt` met reden `herstelpunt_ongezond`; een latere beoordeling zet dat niet terug).
Wat niet te meten is, is `onbekend` en laat de status ongemoeid. HARDE EIS: bij Emby, de mediaserver en MediaGuard
zonder database-export is de uitkomst `onbekend` (`database_export_ontbreekt`). Elke uitkomst komt in
`GET /api/v1/backups/restore-tests` en in het auditspoor (`backup.hersteltest`). De robot vraagt geen enkele actie
buiten de vaste lijst: een snapshot terugzetten op productie bestaat niet.

**Rampenscenario (B12-007).** `GET /api/v1/backups/rampenscenario` geeft per scenario (poolverlies, uitgelekte sleutel,
foutieve appmigratie, MediaGuard terugzetten, verhuizing) de stappen en de natest, met de RPO/RTO uit D16 en de laatste
hersteltests. Alle stappen lopen via de Hub en de TrueNAS-web-UI, nooit via een terminal op de NAS.

Tussen deze stappen kan de executor ook weigeren om een reden die niet in het verzoek zit. Ook dan is er niets
uitgevoerd:

| Reden | Code (HTTP) |
|---|---|
| beleid niet geladen of niet alleen-lezen in de image | `policy_niet_beschikbaar`, `policy_niet_read_only` (503) |
| er loopt al een uitvoering (de nonce is dan nog niet verbruikt) | `executor_bezet` (409) |
| gestopt na een eerdere afwijking | `executor_gestopt` (409) |
| journaal (eigen SQLite) niet beschikbaar | `journaal_niet_beschikbaar` (503) |
| schrijfsleutel niet ingesteld, vault-verwijzing in de waarden zonder `catalog_binding`, of TrueNAS kent geen van de methoden | `capability_unavailable` (501; `details.reden` = `schrijfsleutel_ontbreekt` of `vault_verwijzingen`, of `details.methoden` met de gezochte methoden) |
| schrijfsleutel of sleutelopslag onleesbaar | `schrijfsleutel_onleesbaar` (503) |
| kluisplekken (contract 1.3 §8.3): de afgifte bij de Hub mislukt, een waarde past niet bij het type van haar plek, of de Hub-koppeling in het plan is niet die van deze executor | `kluis_afgifte_mislukt` (503), `kluis_vorm_ongeldig` (422), `koppeling_past_niet` (409) |
| `app.update` met `image` of `app.rollback` met `herstel_van` op een instantie met ingevulde kluisplekken, of de lijst daarvan is onleesbaar of onvolledig hersteld (journaal ontbreekt of is leeg terwijl de geheimenmap een eerdere markering aangeeft) | `kluisplekken_recept_ontbreekt` (409) |
| TrueNAS onbereikbaar, te traag, ander certificaat, sleutel geweigerd of zonder rechten | `truenas_onbereikbaar`, `truenas_timeout`, `certificaat_gewijzigd`, `sleutel_geweigerd`, `truenas_geen_toegang` (503) |
| TrueNAS geeft een fout bij het lezen | `truenas_fout` (502) |

## Uitvoeren en teruglezen

Daarna voert de uitvoerder uit, leest terug en vergelijkt met de verwachte toestand.

| Uitkomst | Antwoord |
|---|---|
| toestand is zoals verwacht | `200` met `status: "uitgevoerd"`, `methode`, `before_hash`, `after_hash`, `resource_etag`, `readback`, `waarschuwingen`, `policy_hash`; bij `app.rollback` met `herstel_van` en bewaarde waarden buiten het huidige beleid ook de waarschuwing `herstelwaarden_buiten_beleid` en `hercontrole` (`overtredingen`, `codes`; alleen gemeld, het terugzetten gaat door; KLEIN-85) |
| TrueNAS weigert de aanroep zelf (foutantwoord op de aanroep, geen job) of meldt de job als `FAILED`/`ABORTED`, en het doel is onveranderd | `502 uitvoering_mislukt` (`details.reden`); de executor blijft werken |
| toestand wijkt af, of de uitkomst is onbekend: time-out, verbroken verbinding, de jobstatus is niet op te vragen nadat TrueNAS de aanroep aannam (`job_status_onbekend`; de job kan nog slagen), een onverwachte fout of een onverwacht antwoord ná de aanroep, journaal weg na de aanroep | `409 afwijking` (`details.reden`, `details.afwijkingen`, `details.gestopt`); de executor stopt |

Na een afwijking weigert de executor alles met `executor_gestopt` tot een beheerder hem op de executorpagina
vrijgeeft met de TrueNAS-schrijfsleutel. De Hub legt een incident vast; er is geen automatische herhaling.

De stop is duurzaam (S-P2-030, herstel R-VEILIG-1 en R-VEILIG-2):

- de stop en het einde van de journaalrij (`afwijking`) worden in één transactie vastgelegd, de stop eerst;
- lukt dat vastleggen niet (bv. een volle schijf), dan houdt de executor de stop in het geheugen en legt hem vast
  zodra het journaal weer werkt; tot dan voert hij niets uit;
- bij het starten en vóór elke uitvoering telt een journaalrij `gestart` zonder einde (het proces viel weg ná de
  aanroep) als onbekende uitkomst: de rij krijgt `afwijking` met `uitkomst_onbekend` en de executor stopt. Ook een
  `afwijking` van na de laatste vrijgave zonder vastgelegde stop geeft alsnog de stop. Een uitvoering die op dat
  moment in dit proces loopt, telt nooit als weggevallen (de lopende uitvoeringen worden binnen dezelfde
  schrijftransactie gelezen);
- de statusopvragen (`GET /api/v1/status`, de executorpagina `GET /` en `GET /api/v1/executions/{request_id}`) lezen
  alleen: ze tonen de vastgelegde stop of de stop in het geheugen en leggen zelf nooit een stop vast;
- valt het journaal weg vóór de schrijfaanroep (er is aantoonbaar niets naar TrueNAS gestuurd; antwoord `503
  journaal_niet_beschikbaar`), dan krijgt de rij het einde `mislukt` zodra het journaal weer werkt; dat geeft geen
  stop;
- een stop raakt nooit een app: alleen de executor weigert verdere acties. Vrijgeven blijft de bestaande weg ("Sleutel
  vervangen" met de huidige sleutel en een leeg veld "Nieuwe sleutel"); daarmee tellen de rijen tot dat moment niet
  meer als stop.

Te diep geneste JSON in de body geeft `422 validation_error`, net als andere ongeldige JSON.

Wat de Hub van dit antwoord overneemt (ADR-0030 besluit 32): `uitgevoerd` alleen met `methode`, `before_hash`,
`after_hash`, `uitgevoerd_op` en een `policy_hash` gelijk aan die van de Hub, in de juiste vorm; anders is de uitkomst
voor de Hub onbekend (`502 uitkomst_onbekend`, `reden` `executor_bewijs_onvolledig`). Verder alleen velden uit een vaste
lijst, elk met een vaste vorm en grootte; `details.reden` alleen als code (`[A-Za-z][A-Za-z0-9_]*`, eventueel met
` [FOUTNAAM]`), anders `onbekende_reden`; `details.gestopt` alleen als ja/nee. Een weigering met een code buiten
`[a-z][a-z0-9_]*` telt als een onbruikbaar antwoord.

`GET /api/v1/executions/{request_id}` (dienst-JWT van de Hub) geeft `{request_id, uitvoeringen, gestopt}` uit het
journaal. Elke uitvoering heeft `action_id`, `target`, `methode`, `status` (`gestart`, `uitgevoerd`, `mislukt` of
`afwijking`), `before_hash`, `after_hash` en `detail`. `detail` bevat alleen een stabiele code met de foutnaam van
TrueNAS of de jobstatus (bv. `truenas_geen_toegang [EACCES]`, `job_mislukt [FAILED]`, `uitkomst_onbekend`), nooit de
vrije fouttekst van TrueNAS: die kan waarden uit de aanroep bevatten. Een onbekend verzoek geeft een lege lijst.

## Acties via de eigenaar-connector (S-P2-080)

`sso.oidc.hub.register` en `sso.sessions.revoke` (contract 1.3 §8, tweede tabel) voert de eigenaar uit
(home-control-hub), niet de executor. De Hub volgt dezelfde stroom, met twee verschillen:

- **Voorstel.** De Hub vraagt `POST /connector/v1/propose` bij de eigenaar (dienst-JWT, `action_id`, `target`,
  `parameters`, `reason`). Hij neemt alleen `proposal_id` (UUID), `action_id` (gelijk aan het eigen voorstel),
  `preview_hash` en `resource_etag` (SHA-256, met of zonder `sha256:`), `requires_backup` (ja/nee) en `diff` (JSON,
  hooguit 8 KiB, geen stuurtekens) over. De preview toont de `diff` en de `preview_hash` van de eigenaar
  (`wijziging.preview_hash_eigenaar`), niet het vluchtige `proposal_id`. Net als bij elke actie is de `preview_hash`
  die de goedkeuring bindt de SHA-256 over die hele getoonde preview: een andere diff onder dezelfde hash van de
  eigenaar geeft bij goedkeuren `409 preview_gewijzigd` en bij uitvoeren `409 goedkeuring_vervallen`. In het
  ondertekende verzoek staat in `approval.preview_hash` de hash van de eigenaar; `expected_version` is
  `sha256:<resource_etag>`. De eigenaar controleert bij `apply` dat de goedkeuring bij zijn eigen voorstel hoort. `requires_backup` geldt als het beleid of de eigenaar het vraagt. De `diff` gaat in de
  preview door dezelfde maskeerregel als elke andere wijziging.
- Bij alle eigenaarsacties vergelijkt de Hub het doel en de parameters uit
  het eigenaarsvoorstel met de eigen aanvraag. Een weggelaten `host_id` staat voor de standaardhost. Een andere
  host, extra of ontbrekende velden en verschillen in JSON-type geven `409 doel_onbekend` vóór de preview.
- **Uitvoeren.** Het ondertekende verzoek gaat naar `POST /connector/v1/apply` van de eigenaar. De Hub controleert
  het vooraf zelf met `uitvoerder` `eigenaar:<app_id>`. Bij elke goedkeuring en elke uitvoering vraagt de Hub
  opnieuw een voorstel; een andere `resource_etag` of `preview_hash` laat de goedkeuring vervallen (EX19).

| Situatie | Antwoord van de Hub |
|---|---|
| eigenaar niet gekoppeld of adres onbekend | `409 eigenaar_niet_gekoppeld` of `409 eigenaar_adres_onbekend` |
| `propose` of `apply` bestaat niet bij de eigenaar (404, 405 of 501) | `501 capability_unavailable` |
| eigenaar weigert het voorstel met een foutcode (4xx) | `409 eigenaar_weigerde_voorstel` |
| onbruikbaar voorstel, 5xx of onbereikbaar | `409 doel_onbekend` |
| `requires_backup` zonder B12-bewijs van de data van de eigenaar | blokkade `backup_checkpoint_ontbreekt` (`backupbewijs_eigenaar_ontbreekt`) |
| eigenaar weigert `apply` expliciet (4xx met foutcode) | `409 uitvoering_geweigerd` met `details.eigenaar` |
| `200 uitgevoerd` zonder volledig bewijs: `methode`, before/after-hash, `policy_hash`, `uitgevoerd_op`, `readback` als object, en `request_id` en `action_id` van dit verzoek | `502 uitkomst_onbekend`, geen succesevent |
| elke andere 5xx (ook met foutcode, bv. time-out van een gateway) | `502 uitkomst_onbekend`; de goedkeuring blijft verbruikt |
| geen of onbruikbaar antwoord op `apply` | `502 uitkomst_onbekend`; de eigenaar heeft geen journaal voor de Hub, dus ophelderen geeft `409 uitkomst_onbekend` (`journaal` `geen_journaal_eigenaar`) |

Readback, afwijkingen en foutdetails van de eigenaar en de executor neemt de Hub alleen over in de vaste velden
hierboven; geneste waarden onder een geheim-achtige naam (`client_secret`, `token`, …) worden `***` vóór opslag
(`hub.redact.redact`). Dezelfde maskering geldt bij teruglezen en bij een herhaling met dezelfde `Idempotency-Key`.

Voor `sso.sessions.revoke` bevat de teruglezing het gehele, niet-negatieve aantal `ingetrokken_sessies`. De eigenaar bevestigt de uitgevoerde controle met `gelezen: true`. Nul is geldig als de eigenaar heeft vastgesteld dat er geen sessie meer hoefde te worden ingetrokken. Een onbevestigde teruglezing of een 502 met
`uitvoering_mislukt` van de eigenaar laat de uitkomst onbekend. De goedkeuring blijft verbruikt.

## Woningacties via my_house (S-P3-130)

De Hub gebruikt de bevestigde my_house-koppeling. Kies bij meerdere installaties de `link_id` en geef
het eigen doel van my_house op met `group_id`, `scene_id` of `zone_id`. De Hub leest het parameterschema
en de doelcontrole met `GET /connector/v1/discover?action_id=…&target_id=…`. Beide apps begrenzen de
parameters op 16.384 canonieke UTF-8-bytes. Licht heeft klasse R1 en klimaat R2. Voor `zone.command`
en `zone.resume` moet de fysieke klimaatbediening onder D12 bevestigd zijn.

Bij invoer van D12 zijn `gree_type`, `firmware` en `lokaal_udp` verplicht. Een onvolledig verzoek
krijgt HTTP 422. Bij herlezing van een opgeslagen besluit controleert de klimaatpoort de status
`Getest` en de waarde `ondersteund` voor `lokaal_udp`. Bij een oudere rij die alleen die positieve
UDP-waarde bevat, opent de poort dus ook als type en firmware ontbreken.

De Hub ondertekent zowel `propose` als `apply` met de policy-sleutel. De goedkeuring bindt doel,
parameters, toestand en het voorstel van dezelfde installatie. Een ontbrekende pin geeft 501.
Kopieer dan de publieke sleutelset bij **Instellingen → Diensten** en bevestig haar in my_house.

`zone.schedule.propose` blijft een concept. Bij een herstelbare wijziging van de insteltemperatuur
betekent 202 dat my_house de opdracht heeft ingepland. **Journaal lezen** haalt het bewijs op via
`GET /connector/v1/evidence/{id}`. De Hub toont de uitvoering als bevestigd zodra de voor- en
nameting met de goedgekeurde wijziging overeenkomen. De voormeting bevat de goedgekeurde vorige
insteltemperatuur en haar meettijd. Vond bevestigd herstel al voor de eerste journaallezing plaats,
dan verwerkt de Hub zowel de oorspronkelijke uitvoering als de herstelmeting. Een lichtgroep, scène of schemahervatting
zonder herstelpad geeft 501. De Hub houdt sleutelrotatie tegen zolang een gekoppelde installatie
de oude sleutelset kan vertrouwen, ook wanneer die installatie offline is.

De Hub meet nog geen B12-back-up van de Authentik-database. Daarom blijft `sso.oidc.hub.register` geblokkeerd. De
AI kan geen van beide acties voorstellen: de route laat alleen de aangemelde gebruiker als actor toe en het beleid
weigert een AI-actor (`ai_mag_voorstellen: false`). `mediaguard.*` blijft gereserveerd tot BG-05 en P3-02
(`501 capability_unavailable`). Getest met de fake eigenaar `tests/fakes/fake_eigenaar.py` (Sim-getest); de echte
proef met home-control-hub volgt in S-P2-340.

### Flows terugzetten: `automation.flows.restore` (S-P2-140b, B11-005)

Contractbesluit van ai-server-manager als eigenaar van het beleid (2026-11-23). Deze actie volgt de stroom hierboven,
net als `sso.sessions.revoke`:

| Veld | Waarde |
|---|---|
| uitvoerder | `eigenaar:home-control-hub` (`POST /connector/v1/propose` en `/apply`; niet de executor) |
| klasse | R2: altijd goedkeuring door een beheerder, gebonden aan de preview van de eigenaar |
| doel (`target`) | het Hub-doel `{host_id?, app_id: "home-control-hub", resource}`; `resource` is verplicht en noemt de flowbron bij home-control-hub; nu alleen `node_red` (afgestemd met home-control-hub S-P2-340, dat precies `{app_id: home-control-hub, resource: node_red}` met optioneel `host_id` accepteert). Elk ander veld, een andere `app_id` of de eigen vorm van de eigenaar (`{type, id}`) → `422 parameters_ongeldig`. home-control-hub leest dit doel (S-P2-340). |
| `parameters` | precies `{snapshot_id}` met een UUID in kleine letters (schema `flow_restore`); een extra of ontbrekend veld → `422 parameters_ongeldig` |
| `requires_backup` | `false` in het beleid. De eigenaar legt zelf vóór en na het herstel een versleutelde momentopname vast (`voor_herstel`, `na_herstel`); terugdraaien is een nieuw voorstel naar die momentopname. De Hub meet geen B12-back-up van de Node-RED-data, dus `true` zou het herstel altijd blokkeren zonder extra bescherming. Vraagt de eigenaar in zijn voorstel toch een back-up, dan geldt die (zie hierboven). |
| wie stelt voor | alleen een mens (`ai_mag_voorstellen: false`): de AI krijgt `422 actor_past_niet`; een flow (`flow.action.requested`) of spraak wordt een geweigerd voorstel met `alleen_beheerder`. Een flow kan zo nooit zijn eigen herstel starten. |

Bij `200 uitgevoerd` moeten `readback.gelezen` en `readback.gelijk_aan_momentopname` beide `true` zijn.
`readback.snapshot_id` moet de UUID uit de goedgekeurde aanvraag zijn. De Hub vergelijkt
`readback.checksum_sha256` met de 64 hextekens van `after_hash`. Ontbrekend of tegenstrijdig bewijs geeft
`502 uitkomst_onbekend` en nul succesevents. Getest met de fake eigenaar
(Sim-getest): `tests/e2e/test_eigenaar_acties.py` (koppen `test_flowherstel_*`, `test_de_ai_kan_flowherstel_*`),
`apps/api/tests/integration/test_flow_voorstellen.py::test_flow_kan_zijn_eigen_herstel_niet_voorstellen` en
`apps/policy/tests/test_policy.py` (`test_flowherstel_*`).

De procesproef voor flowherstel staat in de werkmap van `home-control-hub`. Een reproduceerbare
combinatie voor deze proef bestaat uit Hub-bron `e22c194380533cbf42b6c99290e5eb323279de78` en
dienstbron `da00f411cd18a5fe333e8707ee80554e7b18b2ac`. Gebruik voor elke bron haar eigen
Python-omgeving. Laat `HCH_TEST_ADMIN_URL` naar een eigen, tijdelijke PostgreSQL-instantie wijzen.
De proef maakt daarin twee testdatabases en start de Hub, de dienst en de Node-RED-simulator lokaal.

```sh
cd "$HCH_BRON"
HCH_REAL_HUB_PYTHON="$HUB_PYTHON" "$HCH_PYTHON" -m pytest -q --tb=line -p no:cacheprovider tests/interop/test_real_hub.py
```

De pakketcontrole in `apps/web/tests/unit/webmanifesten.test.mjs` telt de oorspronkelijke
buildwaarden en de verwijzingen na het verpakken. `apps/api/tests/unit/test_eigenaar_eenmaligheid.py`
toetst lengtes 0, 1, 128 en 129 en een tweede gebruik van dezelfde eenmaligheids-ID.

## Voorstellen van een flow (S-P2-140, B01-008)

De Hub bouwt geen eigen flow-editor: flows leven in Node-RED achter home-control-hub (B11). Vraagt een flow daar een
actie aan, dan stuurt home-control-hub het event `flow.action.requested` (contract 1.3 §7) naar
`POST /api/v1/events/inbox`. De Hub maakt er een gewoon ActionProposal van met actor `flow`
(`hub/actions/flows.py`): dezelfde classificatie, gates, preview, goedkeuring en ondertekende uitvoering als hierboven,
met de regels voor een niet-menselijke actor (`ai_mag_voorstellen: false` → geweigerd). Een flow claimt geen
risicoklasse. Uitvoeren blijft `POST /api/v1/actions/{id}/execute` door een gebruiker; R2/R3 vraagt een beheerder.

| Geval | Uitkomst |
|---|---|
| bron is niet `home-control-hub` (eigenaar van het domein `flow`, §7) | event bewaard als informatie, geen voorstel |
| `schema_version` onbekend of envelope ongeldig | `422` aan de bron, niets bewaard |
| payload buiten de witte lijst (onbekend veld, verkeerd type, geen echte boolean) | event bewaard, geen voorstel, audit `action.flow_request.refused` met `payload_ongeldig` en alleen bekende veldnamen |
| actor of entity van envelope en payload noemen niet dezelfde flow | idem, `actor_past_niet` of `flow_past_niet` |
| vervaltijd vanaf `timestamp_utc` verstreken (te laat afgeleverd) | idem, `verzoek_verlopen` |
| schemafout, doel onleesbaar, enz. | idem, met de foutcode van het voorstel (bv. `parameters_ongeldig`, `doel_onbekend`) |
| onverwachte fout | idem, `uitkomst_onbekend`; er is niets voorgesteld |
| beleid weigert (shell, boiler, destructief, buiten de allowlist, alleen een mens) | voorstel `geweigerd` met actor `flow` en audit `action.proposal.refused` (EX45) |
| hetzelfde verzoek opnieuw afgeleverd (zelfde `event_id`, of nieuw `event_id` met dezelfde `action_request_id`) | één voorstel: `request_id` = uuid5 van bron en `action_request_id` (EX46); ook bij gelijktijdige levering |
| bekende `event_id` of bron-id (`source_app`, `source_event_id`) met andere inhoud | `409 bron_id_conflict` aan de bron, niets bewaard, audit `event.inbox.conflict` (nooit stil `duplicate`) |
| bekende `action_request_id` met een andere actor, actie, doel, parameters of reden | geen tweede voorstel, het bestaande blijft gelijk, audit `action.flow_request.refused` met `idempotentie_conflict` |
| onderbreking tussen ontvangst en verwerking | ontvangst en voorstel zitten in één transactie: niets is vastgelegd, herlevering geeft precies één voorstel |

De audit bevat alleen codes en ID's, nooit de reden, het doel of de parameters van de flow. Vóór de actorcontrole is de
actor van een weigering de geverifieerde bron (`service:home-control-hub`), nooit de vrije actor-ID uit het event. De
inbox bewaart en toont van een flowverzoek alleen een positieve witte lijst met vaste vorm (`action_request_id`,
`action_id`, `trigger_event_id`, `expires_in_seconds` en `inhoud_sha256`, de hash van de volledige aanvraag); bestaande
regels worden bij het lezen gefilterd. Bewijs-ID's van een flow zijn event-ID's (UUID), de reden gaat door de redactor
en een geweigerd voorstel bewaart en toont alleen bekende doelvelden met vaste vorm. Getest met een nagebootste
home-control-hub (Sim-getest): `apps/api/tests/integration/test_flow_voorstellen.py` en
`tests/e2e/test_flow_acties.py`. Het terugmelden van de uitkomst aan home-control-hub
(`/integrations/v1/automation/action-requests/{id}/result`) en het scherm Automatisering met een link naar de
Node-RED-editor volgen later; de echte proef met home-control-hub volgt in S-P2-340.

### Bevestiging van doel en herstelbewijs

Bij R3 stuurt de beheerder de exact getypte doelnaam mee in `bevestig_naam`. De Hub vergelijkt deze met het doel van de getoonde preview voordat hij een goedkeuring opslaat. Voor flowherstel bindt de preview de doelchecksum aan de momentopname. De Hub vergelijkt de teruggelezen checksum met dit vooraf vastgelegde bewijs.

Bij een ontbrekend of opnieuw aangemaakt executorjournaal kunnen de bestaande kluismarkeringen wijzen op eerder ingevulde appwaarden. Herstel in dat geval `executor.sqlite3` en de bijbehorende geheimenmap uit dezelfde consistente executorback-up. Bewaar de huidige bestanden voor vergelijking. Zonder bijpassend herstelpunt blijft de waardewijziging geblokkeerd.
