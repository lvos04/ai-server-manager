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
| S-P5-57 | Zoeken en antwoordkaart |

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
