# Hub-ontwerp voor P5

## 0. Leeswijzer

Schermontwerp voor de P5-schermen van de Hub. Elke schermstap vult hier haar eigen paragraaf aan; de bouwstap bouwt
alleen wat in die paragraaf staat. De basis is Peil (Tailwind 4, shadcn/ui, lucide) zoals in
`docs/ontwerp/HUB_PEIL_ONTWERP.md` en `docs/ontwerp/HUB_P2_ONTWERP.md`, ‘1. Schil, componenten en bediening’ en
‘2. Toestanden en zichtbaarheid op ieder scherm’. Componenten komen uit `design/ontwerptaal/COMPONENTEN.md`.
De browser praat nooit rechtstreeks met een dienst: elk scherm leest via een Hub-route
(`docs/openapi/hub-api.openapi.json`).

| Bouwstap | Scherm |
| --- | --- |
| S-P5-51 | Verwachtingen op het scherm Server |
| S-P5-55 | Exporteren en herstellen |
| S-P5-56 | Netwerk |
| S-P5-57 | Zoeken en antwoordkaart |
| S-P5-62 | Kaart Nederlandse ondertitels op het scherm Media |

## S-P5-51 · Verwachtingen

**Doel.** Een beheerder ziet op het scherm Server welke problemen de meetreeksen laten verwachten (pool vol, snelle
groei, golf van fouten, te oude back-up, afwijkend verbruik), eerlijk als schatting. Bronnen: `B02_AI_SERVER_MANAGER.md`
B02-009, `COMPONENTEN.md` ‘19. Grafiek, Meter, Sparkline, Segmentbalk (C-32)’ en ‘7. Versheid / LaatstBijgewerkt (C-06)
en Meetkwaliteit (C-07)’.

**Plaats en rol.** Kaart "Verwachtingen" onderaan `/server` (anker `#verwachtingen`, ook in "Op deze pagina"). Lezen mag
elke aangemelde rol met leesrecht; de knop **Dit klopt niet** bestaat alleen voor de rol admin en staat voor andere
rollen niet in de pagina.

**Gegevens.** `GET /api/v1/monitoring/voorspellingen` (items met soort, metriek, methode, periode, zekerheid, status,
reden, verwachte_datum, verwachte_waarde, verouderd, berekend_op) en `POST /api/v1/monitoring/voorspellingen/onterecht`
(`sleutel`). Verversen elke 5 minuten, vast; geen herhaalde aanvragen bij een fout.

**Opbouw.** Per verwachting een `article` met: soort en onderwerp; uitkomst (Verwacht · Let op · Binnen de norm, met
"rond ‹datum›" en "ongeveer ‹waarde›" alleen als de dienst die geeft); Methode in gewone woorden, altijd als "een
schatting … geen vaststaand feit"; Zekerheid (laag, middel, hoog; nooit een percentage); Periode van de meetpunten en,
bij een datum, "kijkt maximaal 30 dagen vooruit"; Versheid (C-06, "Laatst bijgewerkt") met Meetkwaliteit (C-07)
"geschat"; link "model en onderliggende meetwaarden" naar de grafiek op Metrieken (`/server/metrieken`, CPU en
opslag met anker). Alleen bestaande componenten: Freshness, Melding, ErrorPanel, Loading, Button en de bestaande
kaartstijl; geen nieuwe component.

**Toestanden.**
- *Laden*: Loading "Verwachtingen laden…".
- *Leeg*: "Er zijn nog geen verwachtingen: er zijn nog geen meetreeksen die de Hub kan beoordelen."
- *Te weinig gegevens*: "Er is nog geen voorspelling" met het aantal meetpunten, de benodigde duur (24 uur, voor een
  trend 7 dagen) en het vroegste moment waarop dat kan. **Geen voorspellingsgetal en geen voorspellingsdatum in de
  HTML**, ook niet als de dienst ze meestuurt; ook geen knop Dit klopt niet.
- *Storing*: ErrorPanel in het Nederlands met Opnieuw proberen; de rest van het scherm blijft werken. Is er een eerdere
  stand, dan blijft die staan als verouderd (gestreepte rand en melding "laatst bekende stand").
- *Offline*: ErrorPanel "Geen verbinding met de Hub".
- *Bron in storing*: de laatst bewaarde verwachting staat als verouderd.

**Dit klopt niet.** Knop (≥ 44 px) → POST; bevestiging in `role="status"` ("Bedankt … de drempel van deze reeks wordt
iets ruimer"); bij een fout het ErrorPanel, nooit een kale 500. De terugkoppeling raakt het risicobeleid nooit.

**Toegankelijkheid.** Kaarten zijn `article` met kop h3 onder h2 Verwachtingen; de link heeft een verborgen toevoeging
met de soort; status staat in woorden, niet alleen met kleur; geen horizontaal scrollen op 360–1440 px.

## S-P5-57 · Zoeken en antwoordkaart

**Doel.** Een volwassene doorzoekt de bronnen die hij mag doorzoeken en krijgt een antwoord met citaten, of eerlijk
"ik weet het niet". Bronnen: `B07_PERSOONLIJKE_ZOEKMACHINE.md`, ‘1. Concrete schermen en gebruikersreizen’, B07-003,
B07-004 en B07-005; `COMPONENTEN.md` ‘18. BewijsPaneel (C-28), HypotheseKaart en IkWeetHetNiet (C-29)’ en
‘24. Kinderschil’.

**Plaats en rol.** Pad `/zoeken`. De pagina kiest op rol: rol `kind` houdt `KindZoeken` uit de kinderschil
ongewijzigd; admin, operator en viewer krijgen het scherm hieronder. Bereikbaar via de kopbalk (desktop, naast AI)
en via **Meer** (mobiel). Er is geen beheerhandeling: alles is lezen (R0).

**Gegevens.** `GET /api/v1/zoeken` (q, soort, bron, gewijzigd_na, gewijzigd_voor, cursor, limit) en
`GET /api/v1/zoeken/antwoord` (q, limit). De Hub stuurt per aanroep een JWT met de gebruikerscontext (contract §4.2)
naar `zoeken-en-persoonlijke-ai`; de dienst beslist wat iemand ziet, de Hub en het scherm filteren niet zelf na.
Antwoord: `{status: "ok", resultaat}` of `{status: "onbekend", reden, detail?}`.

**Opbouw (één kolom op 320–768 px; op 1440 px blijft de leesbreedte van de inhoud).**

1. PageHeader "Zoeken" met de zin "Je ziet alleen wat je mag doorzoeken. De zoekdienst bepaalt dat per bron."
2. Zoekformulier (`role="search"`, kaart): veld **Zoekvraag** (`type="search"`, max. 300 tekens, verplicht),
   **Soort** (Alle soorten · Bestanden · Foto’s · Media · Logboeken), **Bron** (Alle bronnen + de bronnen uit de
   geladen resultaten), **Gewijzigd vanaf** en **Gewijzigd tot** (datum; tot = tot en met die dag). Knop **Zoeken**
   (primair). Op 320–390 px staan de velden onder elkaar; vanaf 768 px de filters in een raster van twee, op 1440 px
   vier naast elkaar. Filters gelden pas na **Zoeken**.
3. **Antwoordkaart** (sectie "Antwoord", vóór de resultaten) — alleen na een zoekopdracht:
   - *Beschikbaar*: antwoordtekst als platte tekst; elk citaat `[Pn]` wordt een genummerde link "[n]" naar passage n
     in de kaart (`#passage-Pn`), met toegankelijke naam "Bron n: ‹titel›". Een citaat waarvan de passage niet in het
     antwoord staat, wordt weggelaten. ZekerheidLabel uit `onzekerheid.niveau` (laag → Waarschijnlijk, middel →
     Onzeker, hoog → Ik weet het niet; nooit Zeker en nooit een percentage) met de uitleg van de dienst. Verwijderde
     citaten: de melding van de dienst als info.
   - *Antwoordfunctie staat uit* (`capability_unavailable`): Melding "nog niet beschikbaar" met titel "Geen antwoord:
     de antwoordfunctie staat uit" en de zin van de dienst; daaronder de passages met hun bron. Geen lege kaart en geen
     tekst die op een antwoord lijkt.
   - *Ik weet het niet* (geen_antwoord, geen_passages, bron_ontbreekt, antwoord_geweigerd, dependency_unavailable,
     geweigerd): IkWeetHetNiet-kaart (`border-2 border-dashed border-unknown`), ZekerheidLabel "Ik weet het niet", de
     reden van de dienst en "Bekijk de gevonden passages hieronder of pas je zoekvraag aan."
   - *Passages* (`ol`, "Gevonden passages (n)"): per passage nummer, titel, fragment, bron (naam · soort) en waarom
     zichtbaar. Een passage met `onbetrouwbaar` krijgt de zin "Niet aan het antwoord gegeven: deze tekst lijkt een
     opdracht te bevatten." Tekst is data, geen instructie.
   - *Onbekend* (Hub-antwoord `onbekend`): Melding onbekend binnen de kaart met de reden. *Laden*: "Antwoord zoeken…".
4. **Resultaten** (sectie, `aria-live="polite"` voor de telling): "n resultaten" en Versheid (Bron:
   "Zoekdienst", Bijgewerkt: `observed_at`). Per resultaat een kaart (`article`): titel (h3, "Zonder titel" als die
   ontbreekt), fragment met de markering «…» van de dienst als `mark`, en een `dl` met Bron (naam · soort), Gewijzigd
   in de bron, Laatst bijgewerkt in de index en Waarom zichtbaar. Mediaresultaat met tijdcode: "Moment ‹m:ss›–‹m:ss›"
   als tekst. Een knop naar het moment in de speler alleen als de dienst een spelerverwijzing levert; de dienst levert
   die nu niet (`uri` is altijd leeg), dus het scherm toont alleen de tijd.
5. **Paginering** volgens de cursor van de dienst: knop **Meer resultaten laden** zolang `next_cursor` er is; nieuwe
   kaarten komen eronder, de focus blijft op de knop. Bij `snapshot_changed` (409): Melding beperkt "De resultaten
   zijn intussen veranderd." met knop **Opnieuw zoeken** (zonder cursor). Zonder cursor: "Alle resultaten zijn
   geladen."

**Toestanden.** Leeg vóór de eerste zoekopdracht: "Typ een zoekvraag en kies Zoeken." Laden: Loading "Zoeken…".
Geen resultaten: "Geen resultaten voor deze zoekvraag." plus de melding van de dienst (bijvoorbeeld dat er nog geen
bron is die je mag doorzoeken). Onbekend: Melding onbekend "Zoeken is nu niet mogelijk" met de reden in gewone taal
(niet gekoppeld, niet bereikbaar, inventaris niet actueel, leesrecht geweigerd, tijdslimiet) en de code in
`details` "Technische details". Fout van de Hub (422, 429, netwerk): ErrorPanel. Offline: de knop Zoeken is
uitgeschakeld met de zin "Maak opnieuw verbinding om te zoeken."

**Veiligheid en tekst.** Alle tekst uit de dienst (titel, fragment, antwoord, meldingen) wordt als tekst gerenderd,
nooit als HTML. Er zijn geen links naar bronbestanden. Een kind ziet nooit dit scherm; ook via de API ziet een kind
alleen wat de dienst voor zijn context teruggeeft (EX36).

**Toegankelijkheid.** h1 → h2 Antwoord → h2 Resultaten; velden met zichtbaar label; citaatlinks en knoppen ≥ 44 px;
focusring zichtbaar boven kop en ondernavigatie; status nooit alleen met kleur (woord + icoon).

## S-P5-53 · Updates

**Doel.** Een operator of beheerder ziet per app welke update er ligt, wat het risico is en of er een herstelpunt is, en kan
bijwerken of terugzetten via een voorstel. Bronnen: `B01_HOME_CONTROL_HUB.md` B01-010, `COMPONENTEN.md` ‘15. ActiePreview
(C-19) en DiffWeergave (C-20)’ en ‘11. GateBlokkade (C-11) en BeleidsSlot (C-13)’, `08_UI_EN_INTERACTIES.md` Appbeheer.

**Plaats en rol.** Scherm `/apps/updates`, in de subnavigatie onder Apps ("Updates", naast Apps). Lezen mag elke
aangemelde rol; de knoppen **Bijwerken** en **Vorige versie** bestaan alleen voor operator en beheerder. Viewer en kind
zien een RolMelding en geen knop.

**Gegevens.** `GET /api/v1/updatecentrum/apps` (per app `versie`, `acties`, `beschermd`), `GET /api/v1/updatecentrum/apps/{app}`
(plus `herstelpunten` en `beleid` per actie met `risk_class` en `blokkades`) en `POST /api/v1/updatecentrum/apps/{app}/terugzetplan`
(200 = alleen de vorige tag mag; 409 `terugzetten_alleen_tag_geweigerd` met `schema_change` en `herstelplan`). Het voorstel zelf
is `POST /api/v1/actions` (`app.update` met `catalog_version`, `app.rollback`) en toont daarna de bestaande ActiePreview.

**Opbouw.** Per app een `article`: huidige versie, nieuwe versie, RisicoBadge (risicoklasse), verwachte onderbreking
("ongeveer N seconden" of "onbekend"), herkomst (image en bronversie) en herstelpuntstatus. Daaronder DiffWeergave
(Versie: was → wordt), de samenvatting uit de catalogus en de schemaverandering. Alleen bestaande componenten:
Melding (soort gate voor de GateBlokkade), DiffWeergave, RisicoBadge, ActiePreview, ErrorPanel, Loading, RolMelding, Button.

**Bijwerken.** Opent het voorstel en toont de ActiePreview. De knop is uit (`aria-disabled`, klik doet niets, V-065) met de
reden(en) in een lijst erbij als: er geen update is aangeboden, er geen geverifieerd recent herstelpunt is, of het beleid
(bijvoorbeeld een rode fork-poort) blokkeert. De server toetst daarna nogmaals.

**Vorige versie (harde eis).** De knop staat alleen in de HTML als het terugzetplan 200 geeft (verenigbaar schema bewezen),
de rol operator is, de app niet beschermd is en het beleid niet blokkeert. Bij een onverenigbaar of onbekend schema toont
het scherm de blokkade (GateBlokkade) met het volledige herstelplan (stappen, dataset-snapshot, database-export) en
bestaat de knop niet. Tijdens laden of bij een fout van het plan staat de knop er ook niet.

**Beschermde apps (harde eis).** Emby en apps met kijkgeschiedenis tonen "Beschermde app" met de reden van het beleid en
hebben geen enkele knop in de HTML.

**Toestanden.**
- *Laden*: Loading "Updates laden…" (per app "Updatestand van … laden…").
- *Leeg*: "Geen apps in de catalogus".
- *Storing*: ErrorPanel met Opnieuw proberen; nooit een stille lege lijst. *Offline*: ErrorPanel "Geen verbinding met de Hub".
- *Catalogus onbekend*: "Updatestand onbekend" met de Nederlandse reden; nooit "geen updates".
- *Gate-geblokkeerd*: Bijwerken uit met reden. *Beschermde app*: uitleg, geen knop.
- *Terugzetten met onverenigbaar schema*: GateBlokkade met herstelplan, geen Vorige versie.

**Toegankelijkheid.** Redenen zijn gekoppeld met `aria-describedby`; status in woorden; geen horizontaal scrollen op 360–1440 px.

## S-P5-55 · Exporteren en herstellen

**Doel.** Een beheerder exporteert de Hub als versleutelde bundel en herstelt die later op een lege Hub (B01-012). Nooit een
terminal-, SSH- of CLI-stap (V-096). Bronnen: `B01_HOME_CONTROL_HUB.md` B01-012, `COMPONENTEN.md` ‘20. Wizard / Wizardstap
(C-36), SchemaFormulier (C-37), DatasetKiezer (C-38), GeheimVeld (C-39)’. Geen nieuwe componenten: Wizard-stappenbalk (C-36),
GeheimVeld (C-39), Melding, RolMelding, Loading, Button, Field.

**Gegevens (echte routes S-P5-54, `/api/v1/backups/draagbaar`).** `POST /export` (202, `job_id`; recente beheeraanmelding),
`GET /export/{job_id}` (200 bestand; 409 `bundel_niet_beschikbaar` met `details.status` zolang de export loopt),
`POST /proefherstel` (plan met `onderdelen`, `uitkomst`: toepasbaar, ongeldig, doel_niet_leeg, al_hersteld), `POST /herstel`
(`doeladres.nas_adres`; `hersteld` of `al_hersteld`). Op een lege Hub authenticeert de wizard met de eerste-startcode in
`X-Hub-Setupcode`. Fouten volgen het contractformaat; de UI toont alleen Nederlandse vaste teksten.

**Export onder Backups** (`/backups/exporteren`, subnavigatie "Exporteren"). Alleen `admin`; anderen zien een RolMelding en geen
formulier of knop. Stappen: wachtzin kiezen en herhalen (GeheimVeld, minstens 12 tekens) → "Exporteren en downloaden" → voortgang
"De bundel wordt gemaakt…" → download → "Export klaar". Vaste waarschuwing: "De wachtzin wordt nergens bewaard." Toestanden:
invullen, bezig (knop `aria-busy`, geen dubbele start), klaar, fout (Melding "Exporteren mislukt", bij 403
`recente_aanmelding_nodig` de vraag opnieuw aan te melden; bij 5xx "De Hub kon dit niet afronden. Probeer het later opnieuw.").
De wachtzin staat alleen in het invoerveld, wordt na afloop gewist en komt nooit in state, opslag of log.

**Herstelwizard** (`/eerste-start/herstel`, publiek pad). **Alleen op een lege Hub**: de sessiestatus moet "setup" zijn. Anders
(ook rechtstreekse URL) staat er alleen de blokkade "Herstellen uit een bundel kan alleen op een lege Hub, bij de eerste start",
zonder formulier of herstelknop. Tijdens het laden van de sessie start niets (V-059). Vier stappen in een stappenbalk
(`aria-current="step"`):
1. *Bundel kiezen*: bestand, wachtzin en setupcode (GeheimVeld, nooit teruggetoond) → "Proefherstel".
2. *Proefherstel*: per onderdeel "aanwezig", "ontbreekt" of "nieuwere versie" met de wijziging in woorden. "Verder" is uit
   (`aria-disabled`, klik doet niets, V-065) met reden als een onderdeel ontbreekt of te nieuw is, de wachtzin onjuist is, de
   Hub niet leeg is of de bundel al is verwerkt.
3. *Nieuw NAS-adres*: leeg veld; er staat nooit een adres uit de bundel in (altijd opnieuw invoeren).
4. *Bevestigen en herstellen*: "Herstellen" is uit met zichtbare reden zolang het adres leeg is of het plan niet toepasbaar is.
   Resultaat: "Hersteld" met de lijst "Opnieuw koppelen nodig" (instellingen, diensten, koppelingen met bestaande apps) en
   "Naar inloggen". Geen vooringevulde geheimen, geen terminalstappen.

**Toestanden en teksten.** Laden: Loading "Status van de Hub controleren…". Fout: Melding "Dat lukte niet" met de
Nederlandse reden, nooit een kale 500 (V-041). Herhaling na fout gebruikt een nieuwe Idempotency-Key.

**Beveiliging (R-VEILIG).** Wachtzin, setupcode en testgeheimen staan alleen in uncontrolled `type=password`-velden en
in het geheugen van de wizard tot het herstel; nooit in HTML, `console`, `localStorage` of een URL.

**Toegankelijkheid.** Redenen gekoppeld met `aria-describedby`; status in woorden; geen horizontaal scrollen op 360–1440 px.

## S-P5-60 · Forks

**Doel.** Per fork van appstore-en-fork zien hoe ver die van zijn upstream af staat en wat samenvoegen zou betekenen (B08-005,
EX48 schermdeel). Bronnen: `B08_APPSTORE_LIFECYCLE.md#B08-005`, `COMPONENTEN.md` ‘15. ActiePreview (C-19) en DiffWeergave (C-20)’.
Geen nieuwe componenten: PageHeader, Subnav, KopieerVeld (C-15), Freshness (C-06), Melding, RolMelding, Loading, ErrorPanel, Button.

**Plaats in de navigatie.** `/apps/forks`, onder Apps (desktop: Server), als link "Forks" in de Server-subnavigatie naast "Updates".
Zichtbaar voor viewer, operator en admin; de Hub weigert kind (403) en anoniem (401).

**Gegevens (Hub-leesroutes, alleen GET; dienst-JWT met gebruikerscontext, geen redirects, antwoord hooguit 1 MiB).**
`/api/v1/forks` (lijst), `/api/v1/forks/{sleutel}` (detail) en `/api/v1/forks/{sleutel}/voorstel` (samenvoegvoorstel). Antwoord
`{status: "ok", resultaat, observed_at}` of `{status: "onbekend", reden, detail?}` (niet gekoppeld, niet bereikbaar, nog niet
gemeten, leesrecht geweigerd). Onbekende fork geeft 404. Nooit een lege lijst bij een storing.

**Overzicht.** Per fork een kaart: stand ten opzichte van upstream in woorden, eigen commit en upstream-commit als volledige
40-tekens SHA in KopieerVeld, commits voor en achter, licentiepunten (aantal), controlestatus (groen, rood of onbekend) en de laatste
meting met versheid. "Details en voorstel" toont de detailsectie onder de kaart.

**Detail en samenvoegvoorstel.** Risico met reden, van- en naar-commit, samenvatting van de upstream-wijzigingen als platte tekst,
afwijkingen van de fork (bestanden uit PATCHES.md die ook upstream wijzigen) en de licentiesignalen. Daaronder de controlestatus en,
alleen voor operator en admin, de knop "Samenvoegen".

**Harde eis (EX48, V-065).** "Samenvoegen" is uitsluitend een voorstel met goedkeuring en schrijft nooit naar een repository. Is
de controle rood, onbekend of loopt ze nog (of is het voorstel niet te lezen), dan staat "niet naar productie" in beeld en is de knop
uit: `aria-disabled="true"`, `aria-describedby` naar de zichtbare Nederlandse reden, klik doet niets. Viewer en kind krijgen geen
knop in de HTML. Is de knop bruikbaar, dan meldt een klik alleen dat het voorstel eerst goedgekeurd moet worden; er is nog geen
Hub-actie die het voorstel uitvoert (open punt).

**Toestanden.**
- *Laden*: Loading "Forks laden…" en "Voorstel laden…". *Leeg*: "Er staan nog geen forks in het register."
- *Storing van de Hub*: ErrorPanel met Opnieuw proberen. *appstore-en-fork niet gekoppeld of onbereikbaar*: Melding "Forks onbekend"
  met Nederlandse reden en code.
- *Upstream niet bereikbaar of nooit gemeten*: "Upstream onbekend: laatste meting 2 uur geleden" (of "nog nooit gemeten"), nooit "bij".
  "Bij met upstream" staat alleen bij een gelukte meting met uitkomst "bij".
- *Afwijkend* (upstream wijkt af, aantal onbekend): "Achter op upstream: aantal onbekend", nooit "0 commits achter".
- *Geschiedenis herschreven*: de kaart toont de `status_nl` van de dienst (risico hoog), niet "Upstream onbekend".
- *Nooit gemeten*: "Upstream onbekend: laatste meting nog nooit gemeten", nooit "bij".
- *Controle rood of onbekend*: "niet naar productie" en Samenvoegen uit met reden. *Viewer*: RolMelding en geen knop.

**Toegankelijkheid.** Status in woorden, nooit alleen kleur; redenen gekoppeld met `aria-describedby`; SHA's breken af (`break-all`)
en blijven kopieerbaar; geen horizontaal scrollen op 360–1440 px.

## S-P5-61 · Verwijderen en verhuizen

**Doel.** Een app verwijderen zonder data te verliezen en een app verhuizen met een plan dat de gebruiker zelf uitvoert (B08-006
schermdeel). Bronnen: `B08_APPSTORE_LIFECYCLE.md#B08-006`, `COMPONENTEN.md` ‘16. GoedkeuringsPagina (C-21), Aftellen (C-22),
UitvoeringsTijdlijn (C-23)’. Geen nieuwe componenten: Melding, KopieerVeld-stijl `code`, Loading, ErrorPanel, Button (`uit`, `variant="gevaar"`).

**Plaats.** Op het app-detail onder Apps, tab "Acties", als sectie "Verwijderen en verhuizen" onder de actietabel. De bestaande
rij "Verwijderen" in de actietabel blijft het pad naar het voorstel; deze sectie is het plan en de tweestapsbevestiging.

**Gegevens (Hub-leesroutes, alleen GET).** `/api/v1/verwijderen/{naam}/verwijderplan` en `/verhuisplan` vragen een preview bij
jelly-leon-platform (`/lifecycle/v1/plans/uninstall/preview` en `/move/preview`, dienst-JWT van de Hub). Een preview voert niets
uit. Antwoord `{status: "ok", plan, observed_at}` of `{status: "onbekend", reden, detail?}` (planner niet gekoppeld, niet bereikbaar).
Beschermde apps uit `policy/apps.yaml` krijgen 403 met de eigen code en reden vóór de planner wordt gevraagd; kind 403, anoniem 401.
De Hub toont een schone projectie: een dataset staat alleen onder "Blijft bewaard", alleen bij de laatste padnaam (geen pool of
hostpad), geen waarden of manifest, geen IP-adres. De Hub levert nog geen herstelpunt aan de planner: zonder herstelpunt is het
plan "geblokkeerd" (open punt).

**Verwijderen, stap 1 van 2.** Plan met twee lijsten: "Wordt verwijderd" (alleen de app, de container) en "Blijft bewaard" (de
configuratie en alle datasets bij naam). Vaste zin: data verwijderen is een aparte actie met het hoogste risico en zit niet in deze
stroom. Knop "Verwijderen…" alleen voor operator en admin en alleen bij een plan zonder blokkades. De knop doet niets behalve stap 2 openen.

**Verwijderen, stap 2 van 2.** Invoerveld voor de exacte appnaam (geen trim, hoofdlettergevoelig). De knop "Verwijder de app
(voorstel maken)" is uit (`aria-disabled="true"`, `aria-describedby`) tot de naam klopt (V-065). Daarna `POST /api/v1/actions` met
`action_id: app.uninstall`, lege `parameters` (het beleid kent geen parameters en geen vlag voor data) en doorverwijzing naar de
goedkeuring; verwijderd wordt er pas na die goedkeuring. Na stap 1 gebeurt er niets: 0 POSTs.

**Herstelkaart.** Waar de data staat (datasets bij naam), welk herstelpunt (moment en RPO) en hoe de app terugkomt: opnieuw
installeren met dezelfde datasets via de Hub of de TrueNAS-web-UI. Nooit terminalstappen.

**Verhuisplan.** Leesbare genummerde stappen die de gebruiker zelf doet, datasets per rol met grootte, geheimen alleen bij naam,
wat opnieuw gekozen wordt op de doelhost en de terugweg (de bron-app blijft in gebruik: de omkeerbare tussenstap). Geen uitvoering op
de andere host vanuit dit scherm. Zonder herstelpunt is het plan "geblokkeerd": reden zichtbaar, geen stappen.

**Toestanden.**
- *Laden*: Loading "Plan laden…". *Planner niet gekoppeld of onbereikbaar*: Melding "Plan onbekend" met Nederlandse reden; geen
  knop "Verwijderen". *Storing van de Hub*: ErrorPanel met Opnieuw proberen.
- *Beschermde app (Emby, MediaGuard, enz.)*: Melding "Beschermde app" met de reden uit het beleid (Emby: "Emby blijft beschikbaar.
  Alleen jij kunt Emby verwijderen."); geen knop in de HTML.
- *Verwijderplan geblokkeerd* (bijvoorbeeld geen herstelpunt): de blokkades in woorden, geen knop. *Verhuisplan geblokkeerd of laten staan*: melding zonder stappen.
- *Viewer*: ziet plan en herstelkaart, geen knop, korte rolmelding. *Kind*: sectie ontbreekt (de Hub weigert 403).

**Toegankelijkheid.** Koppen per kaart, label bij het invoerveld, reden van de uitgeschakelde knop met `aria-describedby`, status in
woorden; geen horizontaal scrollen op 360–1440 px.

## S-P5-63 · Lokale modellen

**Plaats.** `/apps/modellen`, onder Apps; link "Modellen" in de subnavigatie van Server (naast Updates en Forks). Bron:
`GET /api/v1/catalog/model-apps` (viewer+). Peil-componenten: PageHeader, Subnav, Melding, Button (met `uit`), ErrorPanel, Loading.

**Eén kaart per modelsoort**, in vaste volgorde: spraakherkenning (`stt`), uitspraak (`tts`), taalmodel (`llm`, app `ollama`),
vertaling (`mt`), embeddings. Per kaart: producent, status in woorden, welke diensten de app gebruiken (Jelly Leon voor
spraakherkenning; Zoeken en persoonlijke AI voor uitspraak en taalmodel), wat er zonder de app gebeurt (de klassieke terugval) en
de GPU-regel. Er is nooit een tweede producent: bij een soort met een producent staat die vast.

**Toestanden.**
- *Uit* (standaard): de app is bewust niet geïnstalleerd. Tekst "uit", nooit "storing"; telt niet mee in de gezondheid van het platform.
  Operator en admin zien "… installeren" (link naar de installatiewizard uit P2); viewer en kind zien geen knop.
- *Actief*: de app staat; geen installatieknop meer (geen tweede producent). De gezondheid van de app volgt de gewone catalogus.
- *Niet beschikbaar door besluit*: vertaling (wacht op S-P5-103, besluit BG-18) en embeddings (besluit BG-06). Melding "Niet beschikbaar"
  met de reden, producent "geen", geen knop.
- *GPU-keuze uit zonder D08*: tekst "uit (geen GPU; meting D08 ontbreekt)" en een knop "GPU gebruiken" met `aria-disabled="true"` en
  `aria-describedby` naar de reden (V-065). De Hub weigert een GPU-verzoek zonder D08-meting ook zelf (422 `gpu_zonder_meting`).
- *Tweede producent geweigerd*: de Hub antwoordt 409 `tweede_producent` met de reden; het scherm biedt die weg niet aan.
- *Storing van de Hub*: ErrorPanel met Opnieuw proberen. *Laden*: Loading "Modellen laden…".

**Toegankelijkheid.** Een kop per kaart, status en reden in woorden, reden van de uitgeschakelde knop via `aria-describedby`; geen
horizontaal scrollen op 360–1440 px.

## S-P5-58 · Zoekbronnen

**Plaats.** `/instellingen/bronnen`, onder Instellingen; link "Zoekbronnen en privacy" in de subnavigatie en op de Instellingen-index.
Bronnen: `GET /api/v1/zoeken/bronnen` (+ `/toestemmingstekst`, `/bronnen/{bron}/runs`, `/privacy`) voor elke rol; schrijven via
`POST …/bronnen/{bron}/toestemming`, `…/intrekken` en `…/herindexeren` (operator of beheerder, met `Idempotency-Key`; de Hub weigert viewer en
kind met 403). De Hub roept `zoeken-en-persoonlijke-ai` aan met een gebruikers-JWT; de dienst beslist wat iemand ziet en of de aanroeper de eigenaar is.
Peil-componenten: PageHeader, Subnav (layout), Melding, RolMelding, Button (met `uit` en `bezig`), Freshness, ErrorPanel, Loading.

**Eén kaart per bron.** Kop met naam en status in woorden (*Uit (nog geen toestemming)*, *Aan*, *Gepauzeerd*, *Ingetrokken*). Daaronder: soort,
wie mag doorzoeken (de leesrechten van de bron), wat wordt gelezen (onderdelen in gewone woorden en de toegestane mappen), toestemming sinds.
Elke bron staat standaard uit; er is nergens een knop die een bron aanzet zonder de toestemmingsstap.

**Toestanden.**
- *Uit (concept)*: knop "Toestemming geven" opent een paneel met de toestemmingstekst van de dienst en een keuze per onderdeel. De bevestigknop is
  `aria-disabled` met reden tot minstens één onderdeel is gekozen én "Ik heb de tekst gelezen" is aangevinkt. **Geen knop "Opnieuw indexeren" (EX43).**
- *Aan*: sectie Indexstatus: laatste run (bezig, voltooid of mislukt), aantallen, fout in woorden en Freshness ("Laatste run"). Knop "Opnieuw
  indexeren" (alleen operator of beheerder); tijdens een lopende run staat er "Indexeren loopt…" met `aria-busy`, het scherm ververst elke 10 s.
- *Toestemming intrekken*: bevestigingspaneel met wat verwijderd wordt (documenten, tekstdelen, embeddings, transcripten uit de dienst zelf).
  Na bevestigen toont de kaart **alleen** op basis van de teruggelezen aantallen van de dienst: *Verwijderd* bij 0 resterende documenten en een
  gecontroleerde opschoonrun (EX44); anders *Niet gelukt* met de reden (fout van de dienst, resterend > 0, ontbrekend aantal of geen controle).
  Het scherm neemt nooit zelf aan dat het gelukt is.
- *Ingetrokken*: geen knoppen behalve uitleg; de bron leest niets meer.
- *Dienst onbereikbaar of niet gekoppeld*: Melding "Onbekend" met de reden in woorden (nooit een lege lijst of kale fout); de Hub geeft `status: "onbekend"`.
- *Viewer en kind*: kaarten en indexstatus zonder één knop, korte RolMelding. Kind ziet alleen wat de dienst voor kind teruggeeft.
- *Storing van de Hub*: ErrorPanel met Opnieuw proberen. *Laden*: Loading.

**Toegankelijkheid.** Een kop per kaart, status en reden in woorden, bevestigingen als losse paneel met kop, reden van de uitgeschakelde knop via
`aria-describedby`, `role="alert"` bij Niet gelukt; geen horizontaal scrollen op 360–1440 px.

## S-P5-56 · Netwerk

**Plaats.** `/netwerk` in de hoofdnavigatie (niet meer in `PLANNED`); op Home een rij "Netwerk · Bekijk in Netwerk". Eén pagina met
één tabrij (Peil-tabs, COMPONENTEN §21): **Apparaten**, **DNS en trackers** (DNS + Trackerblokkade), **Netwerkprestatie**, **VPN en
tunnels**, **Verdachte signalen** (Verdachte signalen + Firewall-voorstel) en **Rechten**. Bovenaan PageHeader met de zin dat dit scherm
niets wijzigt; voor viewer een RolMelding. Alle gegevens komen uit `home-control-hub` via Hub-routes onder `/api/v1/netwerk`
(gebruikers-JWT per aanroep, geen redirects, korte timeouts, ids als UUID gevalideerd):

| Hub-route | home-control-hub | Rol |
| --- | --- | --- |
| `GET /apparaten?status&nieuw_sinds&cursor&limit` | `/integrations/v1/network/devices` | viewer+ |
| `GET /apparaten/{apparaat}/historie` | `…/devices/{id}/history` | viewer+ |
| `GET /dns` | `…/dns/summary` | viewer+ |
| `GET /verkeer?app&device_id&cursor&limit` | `…/traffic` | viewer+ |
| `GET /vpn`, `GET /tunnels` | `…/vpn/peers`, `…/tunnels` | viewer+ |
| `GET /bevindingen?status&ernst&categorie&cursor&limit` | `…/findings` | viewer+ |
| `POST /dns/voorstellen` | `…/dns/proposals` | operator+, `Idempotency-Key`, audit |
| `POST /bevindingen/{bevinding}/markering` | `…/findings/{id}/review` | operator+, `Idempotency-Key`, audit |
| `POST /bevindingen/{bevinding}/voorstellen` | `…/findings/{id}/proposals` | operator+, `Idempotency-Key`, audit |

Antwoordvorm: `{status: "ok", resultaat}`; 501 `capability_unavailable` → `{status: "niet_beschikbaar", reden}` met de `message` uit het
antwoord; niet gekoppeld, onbereikbaar, redirect of 5xx → `{status: "onbekend", reden}` (nooit een kale 500). Kind krijgt 403 op elke
netwerkroute, anoniem 401. home-control-hub maskeert MAC- en tailnet-adressen voor een viewer en laat tunnelhostnamen weg; de Hub doet
dat voor elke rol onder operator nog een keer (ook MAC-patronen in bewijs), zodat een viewer nooit een volledig adres ziet.

**Toestanden die op elk tabblad gelijk zijn.**
- *Laden*: Loading. *Storing van de Hub zelf*: ErrorPanel met Opnieuw proberen.
- *Dienst onbereikbaar of niet gekoppeld*: Melding "Onbekend" met de reden in woorden. Nooit een lege lijst of "Geen apparaten".
- *Bron niet ingesteld (501)*: Melding "Nog niet beschikbaar" (C-12 inline) met de reden letterlijk uit het antwoord.
- *Versheid (V-120)*: StatusBadge + Freshness ("Laatste meting", bron). Ouder dan 15 min is verouderd: *Beperkt* en *Storing* blijven
  staan met "· stand van <tijd>"; alleen een gezonde meting wordt *Verouderd*. Wat home-control-hub zelf al als `unknown` doorgeeft, blijft Onbekend.
- *Leeg* (alleen bij een echt antwoord van de dienst): Melding info ("Geen apparaten die aan dit filter voldoen", "Geen signalen").
- *Rollen*: admin en operator zien alles en de knoppen; viewer ziet alles behalve volledige MAC- en tailnet-adressen en heeft geen
  enkele knop die iets aanvraagt; kind komt niet op dit scherm (403 van de Hub; geen kindnavigatie).

**Apparaten.** FilterBalk (C-35): zoekveld (naam, fabrikant, adres op de geladen pagina), status (alle/online/offline) en "Nieuw sinds"
(datum → `nieuw_sinds`), resultaatteller `aria-live=polite`. ResponsieveLijst (C-34): naam, soort, online/offline, adres, eerst en
laatst gezien, knop "Historie <naam>"; kolom MAC-adres alleen voor admin/operator. Cursor-paginering: "Volgende pagina" en "Terug naar de
eerste pagina". Historie: adressen met periode en signalen in woorden (Voor het eerst gezien, Ander adres, Weer online, Offline).
**EX33:** de soort is een vaste woordenlijst; een nieuw of onbekend apparaat heet "Onbekend". Elke andere waarde valt terug op
"Onbekend"; de woorden "verdacht" en "malware" komen op dit tabblad niet voor.

**DNS en trackerblokkade.** Bronstatus van AdGuard Home, resolverstatus, **dekking** in woorden, aantal DNS-vragen en geblokkeerde
vragen (bij geen meting "Onbekend (geen meting)", nooit 0), meest geblokkeerde domeinen en `note_nl` als Melding beperkt. Vaste zin:
"DNS-gegevens zijn niet al het netwerkverkeer: …". Knop **"Uitzondering aanvragen"** (alleen admin/operator) opent een paneel (ActiePreview-
stijl): domeinnaam, reden en terugdraaiplan; de knop "Voorstel indienen" is `aria-disabled` met reden tot alles is ingevuld. Uitkomst:
"Voorstel ingediend, wacht op goedkeuring" met `message_nl`, goedkeuring nodig ja, uitgevoerd nee. Er is geen route die AdGuard wijzigt.

**Netwerkprestatie.** Legenda met de drie labels en hun betekenis; bij elk gegeven het label **geobserveerd**, **geschat** of
**niet beschikbaar** (gestippeld, mono, C-09-stijl). DNS-bestemmingen van de hele resolver; per apparaat of app bestemmingen en
bandbreedte, nu altijd "niet beschikbaar" met de reden voor schermlezers. Onderaan de vaste toelichting van home-control-hub (S-P5-33).

**VPN en tunnels.** Twee secties, elk met eigen toestand: Tailscale-peers (ResponsieveLijst: naam, status met versheid, adres, sleutel
verloopt, gemeten) en Cloudflared-tunnels (status, certificaatverloop, gemeten). Een publiek bereikbaar beheerdoel is een Melding fout
"Beheerdoel publiek bereikbaar: <doel>" met uitleg. Ingetrokken toegang: Melding fout. Bron niet ingesteld: "Nog niet beschikbaar" met reden.

**Verdachte signalen en firewall-voorstel.** Filter op markering (standaard Open). Per signaal een kaart: categorie in woorden
("Nieuw apparaat (onbekend)", …), ErnstLabel, ZekerheidLabel (woord, nooit percentage), markering, uitleg, inklapbaar bewijs
(BewijsPaneel-stijl) en tijden. Admin/operator: "Markeer als bevestigd/onterecht/opgelost" (huidige markering uit met reden) en
"Maatregel voorstellen": paneel met soort (firewallregel, DNS-regel, apparaat blokkeren), reden en terugdraaiplan. Uitkomst altijd
een voorstel met goedkeuring; zonder uitvoerbare bron "Tekstadvies (niet uitvoerbaar)". Nooit directe uitvoering.

**Rechten.** DekkingsMatrix-achtige lijst (Ja/Nee in woorden) van handelingen × rollen (beheerder, operator, kijker, kinderprofiel),
met jouw rol bovenaan en de regel dat niemand vanuit dit scherm direct iets uitvoert op router, DNS of firewall.

**Toegankelijkheid.** Eén h1, per tabblad een h2; tabs met toetsenbord (Radix); status en reden in woorden; uitgeschakelde knoppen
`aria-disabled` met reden via `aria-describedby`; geen horizontaal scrollen op 360–1440 px (ResponsieveLijst wordt onder 1024 px kaarten).
Schermafdrukken en e2e gebruiken alleen fictieve namen en documentatie-adressen (V-063).

## S-P5-59 · Spraak

Onder het tekstveld van de AI-chat (`/ai/chat`), bij B15-001..B15-007 en EX49. Spraak is een aanvulling: typen werkt altijd, ook als
de microfoon, de browser of de spraakdienst ontbreekt. De browser praat alleen met de Hub (`/api/v1/spraak/…`), nooit rechtstreeks met
de dienst; de 1 MiB-grens van contract §5 blijft gelden (audio daarboven krijgt `413`).

**Microfoonknop.** "Houd ingedrukt om te praten" (push-to-talk, ook met spatie of Enter vast). De microfoon is alleen open tussen
indrukken en loslaten; er is geen achtergrondluisteren. Loslaten, annuleren (`pointercancel`, de aanwijzer die de knop verlaat, focusverlies) of de pagina verlaten sluit de microfoon direct en verstuurt niets, ook als de browser nog om toestemming vraagt. Toestemming per browser via de browser zelf; daarnaast opt-in per apparaat bij
de dienst (microfoon en spraakverwerking) met knop "Toestemming geven voor dit apparaat". Ruwe audio blijft in het geheugen van de
opname en gaat alleen via de Hub; nooit naar `localStorage`, `sessionStorage` of IndexedDB. Alleen het willekeurige apparaat-ID (`browser-xxxxxxxx`, geen audio en geen tekst) staat in `localStorage`, zodat toestemming per apparaat een herlaadbeurt overleeft (zonder `localStorage`: in het geheugen).

**Transcript ter bevestiging (EX49).** De herkende tekst komt in het tekstveld; er wordt nooit stil verstuurd. Bij lage zekerheid
(zekerheid onbekend of onder 0,7, of de dienst vraagt zelf om bevestiging) staat er een zichtbare waarschuwing ("Let op: ik ben niet
zeker of ik je goed verstond …", `role="alert"`). Knop "Bevestig tekst en bepaal wat ik bedoel": een leesvraag krijgt een antwoord met
bron; een actie of gevaarlijke opdracht wordt hoogstens een **voorstel** met link naar Goedkeuringen ("Er is niets uitgevoerd").

**Privacy-indicator.** Zichtbaar en `aria-live="polite"`: "● De microfoon is open. Er wordt nu opgenomen." zolang er wordt opgenomen,
anders "De microfoon is dicht." Audio wordt niet opgeslagen. Transcripten blijven alleen tijdens de sessie (max. 1 uur) en verdwijnen direct bij wissen; de Hub bewaart nooit transcript- of antwoordtekst in het idempotentie-antwoord (een herhaling met dezelfde sleutel geeft alleen de niet-gevoelige velden terug). Knop "Eigen spraaksessies
wissen" vraagt eerst een bevestiging en verwijdert dan alle eigen sessies (`DELETE`).

**Uitspraak (B15-004).** Schakelaar "Antwoord uitspreken", standaard uit, per gebruiker. Naast de schakelaar "Geluid dempen": bij
gedempt geluid wordt niets afgespeeld, gaat er geen uitspraakverzoek naar de Hub of dienst en blijft het tekstantwoord volledig staan.
Een browser geeft geen systeemdemping door; "gedempt" is dus deze schakelaar.

**Bekende grenzen.**
- A-1: het antwoord van de dienst is bij uitspraak beperkt tot 1 MiB en 15 s (servicecalls); langere antwoorden geven "Uitspraak niet beschikbaar".
- A-6: voorlezen gaat nu via `/turns` en wordt dus een getypte beurt; een eigen route voor losse tekst is een vervolgpunt voor de dienst.
- K-5: dempen tijdens een lopend `/uitspraak`-verzoek speelt niets af, maar het verzoek zelf is dan al verstuurd.

**Toestanden.** rust · opnemen (privacy-indicator open) · bezig met verwerken · transcript klaar · lage zekerheid ·
**"microfoon geweigerd"** (Nederlandse melding, knop uit met reden, tekstveld werkt, geen `console.error`) · geen `mediaDevices`
(zelfde) · **"spraak niet beschikbaar"** (dienst niet gekoppeld of `501 capability_unavailable`, BG-06: knop uit met reden uit het
antwoord) · toestemming nodig · **"uitspraak niet beschikbaar"** (geen TTS-app of 501: schakelaar weg, reden zichtbaar) · gedempt.
Hub-API: `status`, `sessies` (lijst, start, beëindigen, verwijderen, transcripten wissen), `beurten`, `spraakbeurten`
(audio), `transcripten/{id}/bevestigen|intentie|uitspraak`, `toestemmingen`; vanaf viewer, kind nooit.

## S-P5-62 · Nederlandse ondertitels

**Doel.** Een beheerder ziet op het scherm Media hoeveel van de bibliotheek Nederlandse ondertitels heeft, hoeveel
machinevertalingen op een beoordeling wachten en in welke stand de vertaalmotor van Jelly Leon staat. De Hub leest
alleen; beoordelen, publiceren en de motor instellen gebeuren in Jelly Leon (beheerpagina Ondertitels). Bronnen:
B03 F3.5.5/F3.5.6 (events en connector-itemtypen), ADR-0017 (geen titels naar de Hub), `COMPONENTEN.md` ‘6. StatKaart
(C-05)’, ‘7. Versheid (C-06)’ en ‘Validatielabel (C-09)’.

**Plaats en rol.** Zevende kaart in de sectie Jelly Leon op `/media`, na GPU-banen; geen nieuw navigatiepunt. Lezen
vanaf viewer; de kindrol heeft geen pad naar Media en de Hub weigert haar op de leesroute (403) zonder de plugin te
vragen.

**Gegevens.** `GET /api/v1/adapterkoppelingen/{id}/jelly-leon/ondertitels`: de Hub leest alle pagina's van
`subtitle_coverage` en `subtitle_translation` (hooguit 25 × 200 rijen; meer is "onbekend") en telt op. Antwoord:
`dekking` (`total`, `with_nl`, `without_nl`, `unknown`, oudste `measured_at`, aantal bibliotheken; `null` zonder
inventaris), `beoordeling` (`wacht` = vertalingen met status `te_beoordelen`, `vertalingen`), `motor` (laatst gemelde
stand uit het event `media.subtitle_engine.changed` in de inbox: `uit`, `beschikbaar`, `onbereikbaar`, `geweigerd` of
`onbekend`, met `gemeld_op`) en `meting` (versheid van de lezing). Geen ID's, titels of tekst in het antwoord.

**Opbouw (StatKaart C-05 via JellyKaart).** Titel "Nederlandse ondertitels"; waarde = afgerond-naar-beneden percentage
met Nederlands, eenheid "% met Nederlandse ondertitels", "· gemeten". Daaronder een `dl`: Met Nederlands (x van y
items), Zonder Nederlands, Taal onbekend, Wacht op beoordeling (n vertalingen), Vertaalmotor (stand in woorden met
"gemeld ‹tijd›"), Inventaris gemeten. Versheid "Bijgewerkt" met bron "Jelly Leon · ondertitels" en het Validatielabel.
Vervolg: secundaire knop **Beheren in Jelly Leon** (nieuw tabblad) naar `/web/#/configurationpage?name=JellyLeonSubtitles`
op het adres van de koppeling, alleen als dat een veilig https-adres is; anders de tekst "Geen veilig adres bekend;
stel de koppeling in bij Diensten." (geen dode link).

**Vertaalmotor in woorden.** `uit` → "Uit" (geen badge: bewust uit is geen storing en telt niet mee als probleem);
`beschikbaar` → "Aan (beschikbaar)" (geen badge, nooit groen zonder meting van de Hub); `onbereikbaar` → "Niet
bereikbaar" (badge Beperkt); `geweigerd` → "Geweigerd door Jelly Leon; zie de beheerpagina" (badge Beperkt); `onbekend` →
"Onbekend" met de reden ("nog geen stand gemeld"; grijs badge Onbekend).

**Toestanden.**
- *Niet gekoppeld* (geen koppeling): grijze kaart "Niet gekoppeld" met reden, zoals de andere zes; geen verzoek.
- *Niet gepind* (409 `not_linked`): Onbekend (grijs), reden "Jelly Leon kent de Hub nog niet: de Hub-sleutelset is
  niet gepind." Nooit groen, nooit een getal.
- *Module uit* (501): Niet beschikbaar, reden "Ondertitels staan uit in Jelly Leon (module uit)."
- *Leeg*: verse lezing zonder inventaris of met 0 items: "Nog geen ondertitelinventaris"; motor en wachtrij blijven zichtbaar.
- *Onbekend*: tegenstrijdige aantallen (som klopt niet, wachtend > totaal) of een meting die niet gezond is.
- *Verouderd*: meting ouder dan 15 minuten of een lijst die niet ververst: gearceerd met "Laatst bekend".
- *Fout* (502/onbereikbaar): Melding "Onbekend: ophalen mislukt." met de reden; geen getal.
- *Laden*: skelet.

**Events (Hub-kant).** De Hub pollt de outbox van Jelly Leon en bewaart ondertitelevents in de bestaande inbox
(ontdubbeld op `event_id` en `source_event_id`). Per type staat een witte lijst van velden vast (`translation_id`,
`score`, `status`, `revision`, `reason_code`, `blockers`, `scope`, `count`, `failed`, `state`, `engine`, …).
*Geweigerd* (de hele pagina; de cursor blijft staan, niets in de inbox): een onbekend type in het ondertiteldomein, een
veld buiten de witte lijst, een privacysleutel (titel, gebruikersnaam, item-ID, pad) of een niet-ondoorzichtig
`translation_id`. *Geschoond* (veld weg, event blijft): een waarde buiten de vaste woorden, bijvoorbeeld een titel als
`status`, en `model_ids`. Alleen `media.subtitle_store.frozen` maakt een incident; een afgewezen vertaling of een motor
die uit of onbereikbaar is niet (ADR-0051).

**Toegankelijkheid.** `article` met h3 onder h2 Jelly Leon; status in woorden, niet alleen kleur; tijd in `<time>`;
de knop heeft een verborgen "(opent in een nieuw tabblad)"; geen horizontaal scrollen op 360–1440 px.
