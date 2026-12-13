# Stand bij overdracht — definitief 2026-11-09 12:56 (Nederlandse tijd)

Controleer de echte stand altijd zelf in git (de oude sessie kan na dit moment nog commits hebben gepusht).

## Afstemming tussen de twee machines

- **Overdrachtsstatus: OVERDRACHT VOLTOOID (2026-11-09 12:56 Nederlandse tijd).** De oude sessie werkt nergens meer. Alle 11 repos waren
  op dat moment schoon en gepusht (geen lokale of ongecommitte wijzigingen). Alle repos zijn vrij voor de nieuwe machine.
- Volgende stap: OVERDRACHT_PROMPT.md sectie 4 — contract 1.2 verwerken, open besluiten vragen, dan P1 (script `workflows/p1.js`).

## Klaar en gepusht (branch `ccr-c133d7a0-kuz1cv`)

- **Alle repos:** `docs/platform-v2/` (pakketdocs per repo), `PLATFORM_CONTRACTEN.md` 1.1, `EXCEL_TAKEN.json`.
- **Forks:** jelly-leon + jelly-leon-web met volledige upstream-historie v10.11.11; jelly-leon-clients met 4 subtrees.
- **P0 delta's (klaar, met tweede controle):**
  - media-guard-ultimate: `INVENTARIS.md` (432 routes), `DELTA_MATRIX.md` (185 rijen; tweede lezing: 177 bevestigd, 8
    weerlegd, 24 nieuw), ADR-0013/0014, EVIDENCE.json. Testbaseline: core 1069 passed / 2 skipped, encoder 124 passed.
  - media-source-optimizer: 137 rijen (129 bevestigd, 8 weerlegd, 15 nieuw), 50 echte hiaten, ADR-0001…0004.
  - my_house: 125 claims (109 bevestigd, 15 weerlegd, 14 nieuw), ADR-0001…0006.
  - Elke DELTA_MATRIX.md eindigt met een geprioriteerde bouwlijst voor P3.
- **P0 nieuwe repos (op het moment van schrijven):**
  - ai-server-manager: **P0 klaar** — backend (12 commits), web-UI Next.js 16-PWA met P0-schermen en Playwright op 4 breedtes
    (6 commits), review (5 commits: setupcode echt eenmalig bij gelijktijdige verzoeken, 1 MiB ook bij chunked, rate-limit op
    wachtwoord, no-new-privileges in de image zelf, key nooit naar NAS bij onvertrouwd certificaat). GitHub Actions-run
    42608437675 groen (python, web, images). ai-server-manager blijft gereserveerd tot OVERDRACHT VOLTOOID (Excel-update).
  - appstore-en-fork: B08-001 manifeststandaard + validator gebouwd en gereviewd (review dichtte o.a. omzeiling via
    //mnt/.ix-apps; CI-run 42602759898 groen: 350 unit, 53 integratie, 2 dienst-E2E, 8 image-E2E). **P0 klaar.**
  - home-control-hub: scaffold + B13-001 gebouwd en gereviewd (fail-closed migratie bij mislukte pg_dump, 1 MiB-limiet;
    218 tests). **P0 klaar.**
  - zoeken-en-persoonlijke-ai: scaffold + B07-001 gebouwd en gereviewd (8 reparaties, o.a. geen ingetrokken bron in
    back-ups en zoekgeschiedenis). **P0 klaar.**
  - jelly-leon-platform: **P0 klaar** — lifecycle-scaffold, alles-in-één image, INSTALLATIE.md (2 Custom Apps), TRUENAS_APP_API.md
    (bronnen: middleware TS-25.04.2.6/25.10.8, apps f142a16), TrueNAS-simulator (profielen 25.04/25.10, ix-app, nepcatalogus,
    weigert compose, foutinjectie), Hub-simulator, e2e/README.md. Review repareerde een **kritieke auth-bypass** (JWKS van een
    niet-gekoppelde 'Hub' werd vertrouwd) en ongeldige ci.yml. GitHub Actions nog niet waargenomen.
  - jelly-leon: **P0 klaar** — FORK_STRATEGIE, PATCHES-register, INVENTARIS, CI + upstream-sync; build 0 fouten, tests 2544/2555
    (4 falen door omgeving: geen DNS jellyfin.org / geen IPv6), OpenAPI byte-gelijk. Review: 6 reparaties. Volledige image
    (met web) kon hier niet: npm-archief classList.js geblokkeerd door de proxy.
  - jelly-leon-web: **P0 klaar** — vitest 160/160, productiebuild, smoketest fork 30/30 / stock 24/24; GitHub Actions-runs
    42610233474 en 42611569594 groen (7/7 jobs). Review: 5 reparaties.
  - jelly-leon-clients: **P0 klaar** — subtrees byte-gelijk aan upstream (mpvqt als extra subtree voor desktop, JLC-0001), CI per
    client, desktop-build in container gelukt; Android/Android TV lokaal geblokkeerd (Android SDK/Gradle via proxy),
    Swiftfin NIET GEVALIDEERD (Mac/Xcode). Review: 6 reparaties.
- **Excel** bijgewerkt (tools/excel/update_excel.py + docs/platform-v2/EVIDENCE_PROGRAMMA.json): Werkpakketten 48 Bezig /
  16 Geblokkeerd / 241 Niet gestart; Testmatrix 6 Bezig; Besluiten 17 Open + D10 Ingevuld; Fasen P0 Bezig (NAS-gate open);
  Releases bijgewerkt (MSO v1.6.0 is getagd; my_house 0.2.0 niet gepubliceerd). Nergens Gereed/Geslaagd.

## Besluiten van de gebruiker (gevraagd via keuzemenu op de nieuwe machine, 2026-11-09)

1. **Android applicationId:** eigen ID, naast de officiële app installeerbaar (geregistreerde patch: android
   `applicationId`, androidtv daarnaast `app_id` en `app_search_suggest_authority`). iOS: eigen bundle-id (NIET GEVALIDEERD
   (Mac/Xcode)). **Gebouwde ID's** (bron: alleen de bouwopdracht van ronde 2, "het voorbeeld uit ADR-0004 dat de
   gebruiker in het keuzemenu koos"; bevestiging gevraagd, contract 1.3 §1.2): android `org.jellyfin.mobile.jellyleon`,
   androidtv `org.jellyfin.androidtv.jellyleon`, Swiftfin (voorstel) `org.jellyfin.swiftfin.jellyleon`. Regel sinds
   contract 1.3: nooit een ID, accounttype, authority, permissie, `app_search_suggest_*` of sharedpref-naam gelijk aan
   die van een officiële app.
2. **Swiftfin:** 1.6.1 blijft; de **server gaat naar de nieuwste stabiele Jellyfin 12.x (.NET 10) vóór P4**, zodat B03 direct
   op 12.x gebouwd wordt (jelly-leon + jelly-leon-web; Android-clients op 12.x-compatibiliteit controleren).
3. **Zichtbaarheid:** alle repos en GHCR-images **publiek**, pas na een scan van de volledige historie op geheimen en
   privégegevens (bevindingen eerst aan de gebruiker voorleggen).
4. **`JL_SYNC_PUSH_TOKEN`:** de gebruiker wil dat de bouwer dit regelt. Een fine-grained token kan alleen via de GitHub-web-UI;
   het alternatief (SSH-deploysleutel met schrijfrecht per fork als repo-geheim) vraagt nog uitdrukkelijke toestemming in de
   sessie — staat open.
5. **my_house 0.2.0:** release opnieuw starten (mag).
6. **Releases:** release-tags `v0.1.0` voor de nieuwe repos (images naar GHCR met digests) zodra hun CI groen is (mag).
7. **Ontwerptaal (nieuw):** één eigen ontwerptaal op Tailwind 4 + shadcn/ui + lucide, ontworpen door een aparte
   design-agent in de workflows (ontwerpstap vóór en ontwerpreview ná elke UI-bouwstap), voor de Hub-UI (P0-UI wordt omgezet),
   de statuspagina's van de nieuwe diensten en het **uiterlijk** van MediaGuard, MSO en my_house (functies/routes blijven).
   Jelly Leon web/clients vallen erbuiten. De design-agent beslist zelfstandig; resultaat wordt achteraf getoond.

## Vervolgbesluiten van de gebruiker (2026-11-09, middag)

- **Ontwerptaal Peil** (bron: `docs/platform-v2/ONTWERPTAAL.md` + `design/ontwerptaal/`, ADR-0015): productnaam in de Hub
  "TrueNAS Home Platform"; rol kind ziet Home · Kijken · Zoeken · Ik; in MediaGuard/MSO/my_house mogen een link "Terug naar de
  Hub", een themaknop (my_house) en een tabelweergave bij grafieken (MG/MSO) erbij; ook de native Android-apps van MediaGuard en
  my_house krijgen Peil; my_house fase 2 op Tailwind 4 + shadcn in de React 18-variant.
- **Openbaarheid** (na de scan van alle historie): 10 repos publiek; media-guard-ultimate niet (echte NAS-rapporten, volledige
  naam, LAN-adressen in de historie) → huidige repo wordt `media-guard-ultimate-archief` (privé), een nieuwe publieke
  `media-guard-ultimate` met schone historie volgt na de Peil-ronde. De openbare sideload-signingsleutel van MediaGuard blijft
  (bewuste keuze, risico geaccepteerd). Licentie voor de eigen repos: **GPL-3.0** (forks houden hun upstream-licenties).
- **my_house 0.2.0** is gepubliceerd (release-run opnieuw gestart, alle jobs groen).
- **B03 uitgebreid** met zes functies (Watch Together, aanbevelingen, NL-ondertitelvertaling, mediakwaliteitscontrole,
  apparaatprofielen, intro/outro/recap); plan en Excel-rijen zijn verwerkt (zie "B03 2.0 verwerkt" hieronder).
- **Sync-token** (`JL_SYNC_PUSH_TOKEN`): nog open — fine-grained token alleen via de GitHub-web-UI; deploysleutels aanmaken vraagt
  uitdrukkelijke toestemming in de sessie.

## B03 2.0 verwerkt (2026-11-09, avond)

- **Plan (goedgekeurd door de gebruiker):** `02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md` versie 2.0 (versie 1 letterlijk
  behouden; hoofdstukken 8–19 en bijlagen nieuw; 72 werkpakketten: 66 nieuw B03-014…079 en 6 uitgebreid B03-004/005/007/
  009/010/013; 74 testrijen JLT-01…74), `B03_FASERING.md` (P4-0, golven 0–4, gates, prioriteiten) en `B03_BESLUITEN.md`
  (genomen besluiten bovenaan, open besluiten per fase/golf). Overgenomen in `OVERDRACHT_PROMPT.md` §2/§4 en
  `01_ARCHITECTUUR/06_FASERING_EN_GATES.md` (fase P4-0, P4/P5 aangevuld, nieuwe gates). ADR's die platform en Hub raken:
  ADR-0016 (foutcatalogus), ADR-0017 (Hub-koppeling/privacy), ADR-0018 (MediaGuard-grens + Δ-MG-DUAL), ADR-0019
  (optionele model-apps), ADR-0020 (HARDE EIS en Emby-overname). De overige ADR-voorstellen (ADR-B03-01…04, 07, 08, 10–12)
  horen bij de forks.
- **HARDE EIS van de gebruiker (letterlijk):** alle kijkgeschiedenis (gezien-status, hervatpunten, favorieten,
  beoordelingen, onthouden spoorkeuzes, gebruikers, rechten) en de MediaGuard-voortgang blijven altijd beschikbaar.
  Geen cutover zonder vóór/na-rapport per gebruiker en uitdrukkelijk akkoord van de gebruiker op elk verschil (ook door
  upstream-migraties); de bestaande installatie blijft ongewijzigd als terugval. Elke MediaGuard-release (ook de eerste uit
  de nieuwe publieke repo) bewijst een upgrade op een gevulde database van de vorige versie zonder gegevensverlies.
  Staat in bouwplan §10.9 en B03-015 (acceptatie) en in ADR-0020.
- **Emby (gebruiker):** de huidige mediaserver is **Emby**; de kijkgeschiedenis staat daar. "Het belangrijkste is mijn
  kijkgeschiedenis; als alles werkt verwijder ik Emby." Daarom: B03-015 = "Overname vanuit de bestaande mediaserver (Emby;
  ook Jellyfin als D07 dat meet)", prioriteit P0 en al in golf 0 tegen stock 12.4 met een echte Emby-container
  (`emby/embyserver:4.10.2.0@sha256:7082c63b…65cc1`, stabiel op 2026-11-09); alleen lezen uit Emby; koppelen op
  provider-ID's en pad met een afhandellijst; doel 100 % van gezien-status en hervatpunten; eerst JellyPlex-Watched (GPL-3.0)
  beoordelen. Nieuwe testen JLT-70…74 (P0; JLT-74 echte NAS = Geblokkeerd). Δ-MG-AUTH wordt per server (Emby houdt
  `X-Emby-Token`) en nieuw Δ-MG-DUAL: MediaGuard volgt Emby én Jelly Leon; de Emby-koppeling onderbreekt nooit. Controlelijst
  "Emby verwijderen" (bouwplan §10.9.2); de gebruiker verwijdert Emby zelf. APP-02 en I26-26-02 blijven gelden.
- **Genomen BG-besluiten (2026-11-09, keuzemenu):** BG-01 MediaGuard naar `Authorization: MediaBrowser Token=…`
  (Δ-MG-AUTH), legacy-auth blijft uit, derden-apps eerst testen; BG-02 geen release meer op 10.11.11, eerste Jelly
  Leon-release op 12.x, P4-0 als eigen fase (rij op het blad Fasen); BG-32 Intro Skipper alleen als ongewijzigde
  vergelijkingsbasis in een testcontainer, externe segmentdatabases uit, bestaande segmenten eenmalig als hint met
  voorbeeld; BG-34 de gebruiker (of een aangewezen persoon) labelt de echte afleveringen, met een eenvoudig labelscherm;
  BG-37 MovieLens en Pioneer One alleen lokaal, eenmalige evaluatie op de echte kijkhistorie (na B03-039; samengevat,
  afmelden kan, kinderen nooit), TMDb in een wegwerpcontainer, geen Netflix-masters zolang de schijf vol is; BG-38
  tijdelijke meetdata opgeruimd, testsets on demand, Android-images blijven, de gebruiker van de bouwmachine in de groepen render en kvm.
- **Later te vragen (per fase/golf; tot dan geldt de veiligste stand):** P4-0 (overname): BG-22 · vóór golf 1: BG-03,
  BG-04 · na golf 1: BG-07 · golf 2: BG-16, BG-27, BG-33, BG-35, BG-36 · vóór golf 3: BG-05 · golf 3: BG-10, BG-11,
  BG-13, BG-14, BG-19, BG-21, BG-23, BG-24, BG-25, en vóór B03-027 BG-09 · vóór golf 4: BG-08 · golf 4: BG-12, BG-15,
  BG-26, BG-28, BG-29, BG-30, BG-31 · bij B03-006: BG-17 · vóór P5: BG-06, BG-18 · P5: BG-20. Zonder BG-ID: akkoord op
  elk verschil per gebruiker (bij elke overnamerun), nieuw wachtwoord of SSO per gebruiker (vóór de echte overname), Emby
  uit (na JLT-74 en de controlelijst).
- **Excel (Δ-ASM-EXCEL opgeleverd):** `tools/excel/update_excel.py` voegt werkpakketten, testrijen en faserijen toe op
  XML-niveau (tabellen, dropdowns, voorwaardelijke opmaak, databar en Dashboard-formules lopen mee; idempotent; weigert
  Gereed/Geslaagd), met pytest op een klein test-werkboek en op de echte Excel (CI-job `excel`). Invoer:
  `08_EXCEL/b03/`. Brondata: `tasks.json` (439 rijen), `e2e_cases.json` (124), `EXCEL_TAKEN.json` van deze repo (+10
  B03-rijen, +5 testrijen). Werkboek na de B03-rijen en de EVIDENCE-samenvoeging: Werkpakketten 371 (48 Bezig / 21
  Geblokkeerd / 302 Niet gestart), Testmatrix 124 (9 Bezig / 8 Geblokkeerd / 107 Niet gestart), Besluiten 18 (17 Open /
  1 Ingevuld), Fasen 8 met P4-0 tussen P3 en P4 (P0 Bezig, rest Niet gestart). Nergens Gereed of Geslaagd.

## Contract 1.3 — inventaris (2026-11-10)

- `docs/platform-v2/CONTRACT_1.3_KANDIDATEN.md`: alle 151 meldingen uit ronde 2 plus de ADR's/EVIDENCE van alle repos
  sinds 1.2, de B03-delta's, de besluiten van de gebruiker, de P1-uitbreidingen van de Hub en de Peil-reviews,
  ontdubbeld in 74 groepen: 36 contractwijziging (met tekstvoorstel en geraakte repos), 8 al opgelost, 12 repowerk,
  2 afgewezen, 16 Peil-zaken (voor Peil 1.1.1). Contract 1.2 blijft bindend tot 1.3 is vastgesteld.
- Open besluiten die de inventaris oplevert: §8 van dat document (o.a. BG-05, BG-06, 100.64.0.0/10, bevestiging van
  de Android-ID's en de Swiftfin-bundle-id, GHCR-pakket van de nieuwe MediaGuard-repo).

## Contract 1.3 — vastgesteld (2026-11-10)

- `docs/platform-v2/PLATFORM_CONTRACTEN.md` is nu **`contracts 1.3`** (wijzigingslog 1.2 → 1.3 bovenaan, 36 punten,
  één per contractgroep A01–A36 uit de inventaris, plus de keuzes K1–K9). Keuzes en motivering:
  `docs/adr/ADR-0027-contract-1-3.md`. Per repo (alle 11) de concrete wijzigingen met bestanden en moment (NU of
  P2/P3/P4-0/P4/P5): `docs/platform-v2/CONTRACT_1.3_CONFORMITEIT.md` (121 punten met ID `C1.3-<REPO>-<nn>`, na de
  review).
- Belangrijkste keuzes: `Host`-beperking tegen DNS-rebinding aangenomen; `servers[]` naast de bestaande velden van de
  MediaGuard-status; MediaGuard-acties via de Hub gereserveerd tot BG-05 en P3-02; strengste herkomstregel
  (`same-origin`, exacte `Origin`, `Sec-Fetch-Site`) voor alle statuspagina's; vingerafdruk over alle policy-sleutels
  (nieuwe testvector `HN69-2PHK-XV2D-X85W`); bounding set verplicht leeg bij start als root; Emby alleen lezen en
  HARDE EIS in §2.3; licentie GPL-3.0.
- **Nog niet** naar de andere repos gekopieerd (volgende stap van de orkestratie, C1.3-ALG-01) en nog nergens in code
  doorgevoerd; let op: media-guard-ultimate, media-source-optimizer en my_house hebben nog een kopie van **1.1**.
- Open besluiten (contract §1.2): BG-05, BG-04, BG-06/BG-18, `100.64.0.0/10` voor de noodlogin, bevestiging van de
  Android-ID's en de Swiftfin-bundle-id, GHCR-pakket van de nieuwe MediaGuard-repo, `JL_SYNC_PUSH_TOKEN`.

## Contract 1.3 — onafhankelijke review (2026-11-10)

- Blijft `contracts 1.3` (nog nergens gekopieerd); dertien correcties RV1–RV13 in het wijzigingslog, motivering in
  `docs/adr/ADR-0028-review-contract-1-3.md`. Belangrijkste: MediaGuard mag zijn bestaande Emby-koppeling houden
  (bibliotheek bijwerken na een vervanging) — de rest van het platform schrijft nooit in Emby; de HARDE EIS geldt ook
  voor upgrades met databasemigraties (10.11 → 12.x en later); geen kijkgedrag via de MediaGuard-adapter in de Hub;
  formulier-POST's van statuspagina's zijn met reden uitgezonderd van `Idempotency-Key`.
- Gemeten met de GitHub-API (alleen lezen, 2026-11-10): de nieuwe `lvos04/media-guard-ultimate` is publiek met één
  startcommit (schone historie) en `media-guard-ultimate-archief` is privé, dus alle 11 repos zijn publiek. Het
  GHCR-pakket `mediaguard-core` kon niet gelezen worden (geen leesrecht op pakketten): koppeling en zichtbaarheid
  blijven open (contract §1.2); tot dan geen nieuwe MediaGuard-release.
- Conformiteitslijst gecorrigeerd en aangevuld (121 punten). Alles alleen gelezen en met tests gecontroleerd; niets op
  een echte NAS, met echte accounts of op echte hardware.

## Contract 1.3 — toegepast in de Hub en de executor (2026-11-10)

- Alle punten die hoofdstuk 1 van `CONTRACT_1.3_CONFORMITEIT.md` als **NU** markeert, zijn gebouwd en Sim-getest
  (ADR-0029): C1.3-ASM-01…14, -16 en -23, plus de bronpin van het contract (C1.3-ALG-01) en Peil 1.1.1 (statuspagina
  van de executor, tokens en componentregels van de Hub-UI). Details per punt in `EVIDENCE.json`.
- **C1.3-ASM-17** (onafhankelijke review, 2026-11-10): nu C1.3-ASF-08 gecommit is, staan `healthcheck.monitor` (op
  `/readyz`) en `accepted_findings: digest_pending_release` in beide eigen manifesten; `--strict` geldig met de
  validator van appstore-en-fork op 7b3159d, ook als CI-job `manifest`.
- **Open:** C1.3-ASM-18…22 horen bij P2, P3, P4-0, P4 en P5. De overgangen `payload.severity` en de oude jobs-checknamen vervallen in de release na 0.1.x.
- Gevolg voor andere repos: `items`, `events` en `evidence` van de Hub-connector geven diensten nu 403
  `scope_ontbreekt` (gemeten: geen dienst leest ze); events buiten het eigen domein of met andere werkwoorden dan §7
  maken geen incident meer.
- Niets op een echte NAS, met echte accounts of op echte hardware gevalideerd.

### Onafhankelijke review van de conformiteitsronde (2026-11-10)

- Alles opnieuw gedraaid zoals de CI: lint en typecheck, pytest (830), migraties heen en terug, OpenAPI-drift,
  pip-audit, web (eslint, tsc, vitest, Playwright-E2E 180, Peil-review 0 harde bevindingen), Excel-bijwerker, beide
  images met de rooktest. Contract en Peil-kopieën byte-gelijk aan de bron.
- Gerepareerd: C1.3-ASM-17 afgerond (monitorplan op `/readyz`, `accepted_findings`, GPL-3.0, test en CI-job met de
  validator van appstore-en-fork); de executor gaf een kale 500 bij een formulier met te veel velden (nu 413 met vaste
  melding); docs verwezen nog naar contract 1.2.
- Nog open (bewust, met reden in `EVIDENCE.json`): "Geïmporteerd" voor `adopted` in de catalogus (C1.3-ASM-16) en
  Peil E15 in de Hub-UI (C1.3-ALG-05).

## Nieuwe machine (vanaf 2026-11-09 12:56)

- Ubuntu-ontwikkelmachine (geheugen is de grens voor parallelle builds), Docker 29 (systeemdaemon), PostgreSQL 16.15 +
  pgvector 0.8.7 (PGDG, alleen 127.0.0.1), python3.12 (deadsnakes), Node 22, pnpm 10, Java 21, .NET 9 via image,
  Android SDK (platform 36, build-tools 36.0.0), Playwright-Chromium, actionlint. Geen proxy of eigen CA meer.
- Workflow-scripts `workflows/p0.js` en `p1.js`: `OMGEVING:` aangepast aan deze machine, werkmap `<WERKMAP>`,
  filter per repo (`args.keys`), `git pull --rebase` vóór elke push, `flock` voor Gradle-, image- en stackbuilds, commits
  eindigen met alleen de Co-Authored-By-regel van de sessie.
- CI-stand bij overname (GitHub Actions, branch `ccr-c133d7a0-kuz1cv`): rood in jelly-leon (setup-dotnet vindt SDK 9.0.0 uit
  global.json niet), jelly-leon-platform (4 Ruff-fouten) en zoeken-en-persoonlijke-ai (rooktest alles-in-één image);
  home-control-hub werd in P1 gerepareerd. Deze P0-hiaten worden eerst afgemaakt.

## Contract 1.2 — verwerkt in `PLATFORM_CONTRACTEN.md` (`contracts 1.2`, 2026-11-09)

- Vastgesteld in `ai-server-manager` met `CONTRACT_1.2_CONFORMITEIT.md` (wat elke repo moet veranderen) en
  `docs/adr/ADR-0011-contract-1-2.md` (keuzes). **Nog niet** naar de andere repos gekopieerd (volgende stap) en
  nog nergens in code doorgevoerd. De punten hieronder waren de invoer.
- **Onafhankelijke review (2026-11-09):** `docs/adr/ADR-0012-review-contract-1-2.md`. Blijft `contracts 1.2`
  (sectie "Correcties uit de onafhankelijke review" R1–R12): `app_id` vast per image, `pending` naast `state`, strikte
  JWK-regels, rotatie zonder buitensluiten en zonder automatische rotatie (R2), 401 pas na `services/self` als
  intrekking, sleutelrotatie per doel, vaste `reason`-tabel, geen `action_id` voor koppelbeheer, TrueNAS-uitspraken
  als bronwaarneming, ook PID 1 niet als root, executor-bewijs tegen vastgelegd NAS-adres. Conformiteitslijst
  bijgewerkt naar de echte stand per repo (commits genoemd). Eigen reparaties: `deploy/smoke.sh` controleert nu ook
  `CapEff`, EVIDENCE.json D01–D18 volgens §11 + test.
- **Contract 1.2 toegepast in ai-server-manager (2026-11-09, ADR-0013):** Hub H1–H4 (enroll-schema exact, herhaling,
  `services/self`, rotatie na eerste gebruik, rotatie aanvragen 202, dienst-JWT, `key-rotations` leeg), H6-backend
  (noodlogin met TOTP), H5/H14-backend (ontkoppelen via de dienst, sleutelset kopiëren, TrueNAS-appnaam bevestigen),
  H7-deel (executor koppelt met koppelcode + vingerafdruk, pinning, inkomende JWT-controle; schrijfkey en ontkoppelen
  op de executor in P2), H8 (manifesten, gecontroleerd met de validator M1–M6 van appstore-en-fork) en H9
  (Custom App-tag met digest). Niet gedaan: UI-schermen "Diensten" en "Noodaccount" (wachten op de ontwerpstap, §13),
  H10/H11 (P2/P3), H12 (ontwerptaal nog niet in de repo), H13 (open punt). De diensten kunnen nu tegen de echte Hub
  testen; Sim-getest, niets op een echte NAS.
- **Onafhankelijke review van contract 1.2 in ai-server-manager (2026-11-09, ADR-0014).** Gerepareerd:
  - 1 MiB vóór routering en aanmelding, ook chunked: de Hub gaf eerst 401/405 en de executor had geen grens voor
    chunked verzoeken;
  - in de executor een persistente `jti`-replaycache, een verplichte `Idempotency-Key` en de rol `admin` op `unlink`;
  - de rol `kind` wint nu altijd, en een `iat` in de toekomst wordt geweigerd;
  - een CI-stap (controle na downgrade) die nooit kon falen;
  - via de webpoort werd een chunked upload > 1 MiB vaak `502` in plaats van `413`; de Node-doorgang telt nu zelf.

  Daarnaast negatieve tests toegevoegd, onder meer: koppelen na de eerste koppeling met een oude formuliercode, en een
  verlopen executor-koppelcode. Sim-getest; niets op een echte NAS.
- CI-stand na de P0-afronding (gezien in de review): groen in jelly-leon, jelly-leon-platform,
  zoeken-en-persoonlijke-ai, home-control-hub, appstore-en-fork, jelly-leon-clients en jelly-leon-web.


- **Bestaande apps** (MediaGuard, MSO, my_house, Jellyfin): eigen poorten (MG 30080 + fork-poorten, MSO 38081), eigen DB
  (MG SQLite-WAL, mounts /config,/work,/data), eigen UI, eigen foutformaat op bestaande routes; contractformaat alleen op nieuwe
  routes. Hub-adapter leeft in de Hub en gebruikt hun bestaande routes met een gescopete sleutel; geen enrollment voor v1.
  my_house krijgt een alles-in-één Custom App-image (nu nog install.sh/YAML) en herstelprocedures zonder terminal (P3).
- **Enrollment:** één vastgelegd schema voor `POST /api/v1/services/enroll` (de repos kozen elk iets in hun ADR — gelijktrekken)
  en env-naam `HUB_ENROLLMENT_TOKEN`; hoe de Hub zich bij een dienst authenticeert (per-app service-token).
- **Beveiliging:** JWKS via HTTP op het LAN (pinning van de Hub-sleutel bij enrollment / HTTPS), koppelen via de statuspagina
  alleen vóór eerste koppeling + rate-limit per bron, JWT-replay (`jti` + korte cache), max. verzoekgrootte 1 MiB → 413.
- **Custom App-realiteit:** het standaardformulier (ix-app 1.4.8) verwijdert no-new-privileges/cap_drop; root → 568 vraagt
  CHOWN/SETUID/SETGID/FOWNER/DAC_OVERRIDE → images zetten zelf `PR_SET_NO_NEW_PRIVS` na de eigenaarschapsstap. Digest in het
  tagveld als `versie@sha256:…` (update-detectie TrueNAS niet geverifieerd). `app.rollback` werkt niet voor image-tags van
  custom apps → terugzetten = `app.update` met vorige waarden. Catalogustreinen houden alleen de nieuwste versie →
  "vaste versie" kan verdwijnen; plan moet dat melden.
- Manifest: `joins_platform_network` weg; `custom_app.ports` = `network.ports`; optionele GPU-parameter (`intel_render`).
- Hub: AI-runner als eigen uid (569); noodlogin (break-glass) in de Hub (B13-001 hangt ervan af); D10 = Ingevuld.

## Omgevingsbeperkingen van de oude sandbox (hier opgelost?)

- 4 CPU's → max. 2 agents per workflow; 4 workflows parallel gebruikt.
- Proxy blokkeerde: GHCR-blobs (pkg-containers.githubusercontent.com), dl.google.com + downloads.gradle.org (Android),
  invent.kde.org (mpvqt; GitHub-spiegel gebruikt), classList.js-archief (npm ci jelly-leon-web), officiële TrueNAS-docs.
  → Op de Ubuntu-machine opnieuw proberen en EVIDENCE bijwerken.
- Excel-bijwerker: `ai-server-manager/tools/excel/update_excel.py` — sinds 2026-11-09 ook rijen toevoegen (Δ-ASM-EXCEL);
  getest op een test-werkboek en op de echte Excel (CI-job `excel`).

## Besluiten van de gebruiker na contract 1.3 (2026-11-10)

- **Noodlogin (A07):** alleen vanaf het thuisnetwerk (RFC 1918 / fc00::/7). `100.64.0.0/10` (Tailscale/CGNAT) telt niet
  als privé; een beheerder kan het later in de Hub-UI expliciet toestaan (audit + waarschuwing).
- **App-ID's (A02) bevestigd:** `org.jellyfin.mobile.jellyleon` (Android), `org.jellyfin.androidtv.jellyleon` (Android TV),
  `org.jellyfin.swiftfin.jellyleon` (iOS/tvOS; NIET GEVALIDEERD (Mac/Xcode)).
- **BG-04 — MediaGuard-sleutel van Jelly Leon: via de Hub.** De Hub beheert de (alleen-lezen, gescopete) MediaGuard-sleutel
  in de eigen vault; Jelly Leon krijgt alleen wat nodig is — bij voorkeur zonder sleuteloverdracht (Jelly Leon vraagt de
  MediaGuard-gegevens via de Hub met een dienst-JWT). Vraagt de Hub-koppeling van de Jelly Leon-plugin (JL4, golf 1); tot
  dan `mediaguard: onbekend`.
- **Extra's (C09):** de Android-app van MediaGuard krijgt ook en-US; my_house krijgt een tabelweergave + toetsenbordbediening
  bij de grafiek "Laatste 24 uur".
- Nog open: BG-05 (vóór golf 3), BG-06/BG-18 (vóór P5), GHCR-pakketrechten MediaGuard (gebruiker), `JL_SYNC_PUSH_TOKEN`.

## Uitvoeringsplan P2 tot en met P6 en de stand na ronde 3 (2026-11-11)

- Bouwronde 3 is op 2026-11-11 afgebroken op verzoek van de gebruiker. De stand per repo (wat gepusht is, wat niet is
  gereviewd, wat als half werk niet-gecommit in de werkmap staat) staat in `UITVOERINGSPLAN/STAND_RONDE3.md`.
- Voor het vervolg is een uitvoeringsplan voor een regisseur met subagents geschreven: `UITVOERINGSPLAN/` (begin bij
  `00_LEES_EERST.md`). Stand 2026-11-11 12:05: afgemaakt en gecontroleerd (per bestand een eigen controle, drie rondes
  kruismeldingen en een droogloop; zie `UITVOERINGSPLAN/LEESMIJ.md`). Besluiten van de gebruiker van 2026-11-11 (Z-04, Z-05,
  C-11, C-12, Z-17, Z-19, Z-20) staan in `UITVOERINGSPLAN/BESLUITEN_EN_BLOKKADES.md` kop 1.5; de vastlegging in de
  besluitendocumenten volgt in stap S-P2-005.
- Het werkexemplaar met de bijgehouden voortgang staat op de bouwmachine in `<WERKMAP>/.lokaal/plan/uit`.

## Besluiten van de gebruiker van 2026-11-11 (keuzemenu)

Genomen via een keuzemenu van de regisseur op 2026-11-11; vastgelegd in stap S-P2-005. Geen van deze besluiten is een
BG-besluit, dus ze staan niet in `02_BOUWPLANNEN/B03_BESLUITEN.md`. Menu's, opties en gevolgen per stap:
`UITVOERINGSPLAN/BESLUITEN_EN_BLOKKADES.md`, kop "1.5 Besluiten uit het keuzemenu van 2026-11-11" en de kop per besluit.

- **Z-04 — Afwijkende attributieregels in oude commits (10:44).** Vraag: "In de commits tot en met 10 november staat
  een attributieregel met een modelnaam erin. Dat botst met de regel 'geen modelnaam in commits'. De historie aanpassen
  kan alleen met een force-push, en die is verboden. Wat wil je?" Antwoord: "Laten staan; alleen nieuwe commits volgen
  de regel." Gevolg: de historie wordt niet herschreven en er komt geen force-push; nieuwe commits eindigen met de vaste
  attributieregel zonder modelnaam.
- **Z-05 — Testwaarde met de vorm van een echt GitHub-token (10:44; omvang 11:47).** Vraag: "In een test van
  jelly-leon-web staat een nepwaarde die de vorm van een GitHub-token heeft. Mag die worden vervangen door een neutrale
  testwaarde?" Antwoord: "Ja, vervangen in een nieuwe commit" (de historie blijft ongewijzigd, zie Z-04); omvang
  (11:47): "test + ADR-0010 samen in één commit". Uitgevoerd in jelly-leon-web, commit `b586db650`
  (`tools/jelly-leon-web/tests/test_sync_workflow.py` en `docs/adr/ADR-0010-contract-1-2.md`); CI-run 43006625770
  (Jelly Leon Web CI) op die commit: success.
- **C-11 — Anonieme toegang tot de Node-RED-editor (10:52).** Onderwerp van de vraag (de letterlijke menutekst is niet
  bewaard): jelly-leon-platform (`install/manifests/node-red.manifest.yaml`, ADR-0023 besluit 4) staat anoniem alleen
  lezen toe, terwijl home-control-hub voor B11-001 eist dat een lezer zonder aanmelding 401 krijgt (controle
  `anoniem_geweigerd`). Antwoord: "Geen anonieme toegang; de editor is alleen bruikbaar via een beheerder. Het
  manifest/ADR-0023 in jelly-leon-platform wordt aangepast; home-control-hub houdt zijn controle." Gevolg: het manifest,
  de rooktest, de repotest en ADR-0023 in jelly-leon-platform krijgen een negatieve test (anonieme aanvraag → 401);
  home-control-hub houdt `anoniem_geweigerd` op 401. Zonder beheerder is de editor dicht tot C-12 is uitgevoerd.
- **C-12 — Hoe krijgt Node-RED een beheerder en een dienstaccount? (11:25).** Vraag: "Node-RED heeft na jouw besluit
  (geen anonieme toegang) een beheerder nodig, en home-control-hub een eigen dienstaccount om mee te lezen.
  home-control-hub kan nu formulierargumenten maken met die twee accounts en een sleutel voor de versleuteling. Het
  contract verbiedt geheimen in het Custom App-formulier. Hoe regelen we de accounts?" Antwoord (optie 1, "Voorziening
  zonder geheim"): de manifeststandaard (appstore-en-fork) krijgt een voorziening voor een beheerder en een dienstaccount
  zonder geheim in het Custom App-formulier; het profiel van home-control-hub (`build_profile` / `define_arguments` /
  `credentialSecret`) vervalt of wordt daaraan gelijkgetrokken. Gevolg: geen uitzondering in contract kop "3.1
  Uitgangspunten" (dat was optie 2). Eerst een ontwerp-ADR in appstore-en-fork, daarna de bouw in P3 (appstore-en-fork,
  jelly-leon-platform en home-control-hub, elk een eigen stap). Stelt dat ontwerp-ADR een wijziging van contract kop 3.1
  of kop 9 vast, dan komt die contractronde vóór de gate van P2.
- **Z-17 — Zigbee2MQTT in of naast de image van my_house (11:25).** Vraag: "my_house wordt één standaard Custom App met
  één image. Zigbee2MQTT, het programma dat de Zigbee-USB-stick bedient, kan op twee manieren mee. Of het
  TrueNAS-formulier op jouw NAS een USB-apparaat aan een app kan doorgeven, is nog niet getest. Welke manier wil je?"
  Antwoord (optie 1, variant a): "Zigbee2MQTT IN de image van my_house, optioneel (alleen aan als in het formulier een
  USB-apparaat is opgegeven)". Gevolg: in P3 komt Zigbee2MQTT als optioneel proces in de image en de bewaker van
  my_house; zonder doorgegeven USB-apparaat start het niet en is dat geen fout. MQTT blijft alleen binnen de container
  luisteren. Hoe het manifest de optionele stick vastlegt, is nog open (Z-21); zonder dat besluit krijgt het manifest
  geen apparaat. Werken met echte Zigbee-hardware blijft NIET GEVALIDEERD (hardware).
- **Z-19 — "Module uit": 404 of 501 (11:25).** Vraag: "Als een module van Jelly Leon uit staat, wat krijgt een
  aangemelde gebruiker dan terug op de routes van die module? De pluginlaag geeft nu 404 ('niet gevonden'). De
  werkpakketten B03-033 en B03-035 vragen 501 `capability_unavailable` ('functie niet beschikbaar'). Wie niet is
  aangemeld krijgt in beide gevallen 401." Antwoord (optie 1): "'module uit' geeft 404 zoals ADR-0030; afwijking van
  WP-JSON in het bewijs vermelden". Gevolg: geen herstelstap in jelly-leon (ADR-0030 van jelly-leon, punt 2, blijft
  gelden). In deze commit staat de acceptatie van B03-033 en B03-035 in `08_EXCEL/b03/werkpakketten.json` (en dezelfde
  rijen in `08_EXCEL/tasks.json`) op 404. Het bouwplan `02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md`, kop "F2.5.1
  Algemene regels", noemt bij "Module uit" nog 501; dit besluit gaat voor.
- **Z-20 — Zes B03-werkpakketten zonder golf (11:25).** Vraag: "Volgens het fasedocument hoort bij P4 ook scene search,
  live-tv/DVR en offline apps waar haalbaar. In de golfplanning van B03 2.0 hebben zes oudere werkpakketten geen plek:
  universele bibliotheek, beschikbaarheid van clients, metadata en anime-mapping, semantische scènezoeker, offline
  downloaden en live-tv/DVR. Wat doen we ermee? Je mag per werkpakket anders kiezen." Antwoord (optie 1, voor alle zes):
  "B03-002, -003, -006, -008, -011, -012 IN P4 BOUWEN (per werkpakket eerst A-VERKEN, dan stappen in een golf)".
  Gevolg: golf 3 krijgt B03-006 (stappen S-G3-28 en S-G3-29; BG-17 wordt vóór S-G3-28 voorgelegd), B03-002 (S-G3-30;
  S-G3-31 alleen als de verkenning van S-G3-30 een webdeel noemt) en B03-003 (S-G3-32); golf 4 krijgt B03-008 (S-G4-49
  en S-G4-50; in P4 alleen zoeken in de tekst van ondertitelcues, spraak en embeddings wachten op BG-06), B03-011
  (S-G4-51 en S-G4-52) en B03-012 (S-G4-53 en S-G4-54). Stappen: `UITVOERINGSPLAN/STAPPEN_P4_GOLF3_4.md`. Vastgelegd
  in `02_BOUWPLANNEN/B03_FASERING.md` kop "3. Golven en werkpakketten" en in `08_EXCEL/b03/werkpakketten.json` (en
  dezelfde rijen in `08_EXCEL/tasks.json`). Delen die de echte NAS of echte apparaten vragen (bijvoorbeeld een
  live-tv-tuner) blijven NIET GEVALIDEERD (echte NAS) tot P6.
- **Vault-verwijzingen ook voor Custom Apps (12:00, bij stap S-P2-500 in appstore-en-fork).** Vraag (uit de verkenning
  van die stap): krijgt ook een Custom App de vault-verwijzing (`custom_app.env[].value_from` naar een geheim dat de Hub
  maakt), of alleen de `values` van een catalogusapp? Antwoord: "vault-verwijzingen ook voor Custom Apps (env), niet
  alleen catalogusapps". Gevolg: dit botst met contract kop "3.1 Uitgangspunten" ("Nooit geheimen in het Custom
  App-formulier"; punt (a) noemt alleen catalogusapps). Daarvoor is een uitzondering in het contract nodig, in een eigen
  contractronde in deze repo met de kopieën in alle repos; het contract is bij dit vastleggen niet gewijzigd. De
  executor vult zulke verwijzingen nog niet in (ADR-0030 besluit 28: eerlijk `501 capability_unavailable`).

## Start van P3 terwijl Gate P2 nog open is (2026-11-16)

Vastgelegd door de regisseur op 2026-11-16, zoals `UITVOERINGSPLAN/STAPPEN_P3.md` kop "2.1 Gate ervoor (P2 naar P3)"
vraagt ("mogen wel starten zodra de regisseur dat vastlegt in STATUS.md").

- **Gate P2: NOG NIET gehaald.** Stap S-P2-910 (de gate-controle van A-GATE, `UITVOERINGSPLAN/STAPPEN_P2.md`) staat
  open. Deze kop is dus geen afvinking van Gate P2; die komt pas met S-P2-910.
- **Wat wel start (vanaf 2026-11-16):** alleen de P3-stappen die alleen lezen of alleen de eigen app raken (geen
  schrijven via de Hub, geen executor), volgens de lijst onder kop 2.1 van `STAPPEN_P3.md`.
- **Wat niet start:**
  - S-P3-110, S-P3-120 en S-P3-130 (schrijven via de Hub): pas na Gate P2, met "Risk policy + privileged executor
    tested" in de simulator aangetoond.
  - S-P3-010 (ai-server-manager) en S-P3-300 (home-control-hub; wacht op het ADR van S-P3-010): niet zolang de baan
    `ai-server-manager` van P2 loopt. In één repo werken nooit twee schrijvers tegelijk.
- **Nulmeting S-P3-000:** afgevinkt op 2026-11-16. Het dossier staat lokaal op de bouwmachine en hoort niet in de repo.
- **Contract:** blijft 1.3 tijdens P3 (V-018), met één uitzondering: de geplande contractronde van C-12. Die komt vóór
  de P3-schrijvers in appstore-en-fork. Een contractwijziging is nooit een losse stap van A-BOUW.

## Besluiten van de gebruiker (2026-11-23)

- **Afvinken door de gebruiker blijft staan (keuzemenu van de regisseur, stap S-P6-52).** Vraag: wat doet het
  Excel-gereedschap (`tools/excel/update_excel.py`) met een "Gereed" of "Geslaagd" die de gebruiker zelf in de Excel
  heeft gezet, als een volgende run voor die rij bewijs uit een `EVIDENCE.json` verwerkt? Antwoord: optie 1 "Laten
  staan". Het gereedschap laat een handmatige "Gereed"/"Geslaagd" in de statuscel staan, meldt die rijen in zijn
  uitvoer (lijst `handmatig_afgevinkt`) en waarschuwt als het bewijs voor zo'n rij "Geblokkeerd" of "Mislukt" meldt
  (tegenstrijdig bewijs). Het gereedschap en geen enkele agent zet zelf ooit "Gereed" of "Geslaagd"; dat blijft alleen
  de gebruiker. Niet gekozen: optie 2 (geen wijziging; de gebruiker vinkt pas af na de allerlaatste run) en optie 3
  (iets anders). Geen BG-besluit; het contract (§1.1, §1.2) wordt niet geraakt.

## P2 — veilig automatiseren: gebouwd en in de simulator getest (2026-11-24)

### Wat er per repo staat

| Repo | Stappen | Resultaat op de werkbranch |
|---|---|---|
| ai-server-manager | S-P2-005 t/m S-P2-220 | De Hub toont voorstel, diff en goedkeuring. De executor toetst het verzoek opnieuw en leest de uitvoering terug. De simulator dekt onder meer appbeheer, back-upgates en flowverzoeken. Het monitorplan en de P2-schermen zijn vastgelegd. S-P2-110, S-P2-120, S-P2-130 en het resterende deel van S-P2-200 staan op versie 2. |
| home-control-hub | S-P2-290 t/m S-P2-340 | De connector verwerkt events en flowverzoeken, bewaakt de isolatie van Node-RED en ondersteunt momentopnamen, herstel en Authentik-acties. De proef tegen de Hub-code gebruikte testdiensten. |
| jelly-leon-platform | S-P2-395 t/m S-P2-420 | De lifecycle-planner controleert catalogusbeschikbaarheid. Een losse installatie- of updatepreview geeft geen uitvoerbare stap. Het Node-RED-manifest sluit anonieme toegang tot de editor. |
| appstore-en-fork | S-P2-500 t/m S-P2-520 | De catalogus verwijst naar de kluis. Het ontwerp voor beheerder en dienstaccount en de validatie van manifestvelden houden geheime waarden uit het formulier. |
| media-guard-ultimate | S-P2-590 t/m S-P2-620 | Simulatorproeven dekken aanmelden per mediaserver en het gelijktijdig volgen van Emby en Jelly Leon. Het upgrade- en terugzetbewijs gebruikt een gevulde 1.2.2-testdatabase. Het mediaserver-tabblad en de Engelse Android-weergave zijn beoordeeld. |
| my_house | S-P2-700 en S-P2-710 | De grafiek ‘Laatste 24 uur’ heeft een tabel en toetsenbordbediening. De bewijsregels benoemen de resterende apparaat- en meterproeven. |
| jelly-leon | S-P2-800 en S-P2-810 | De review van contract 1.3 en de controle van het risicobeleid zijn vastgelegd bij de serverfork. |
| jelly-leon-web | S-P2-850 en S-P2-860 | Een neutrale testwaarde vervangt de oude fixture. Het webproject heeft het risicobeleid en de bewijsaantekeningen overgenomen. |
| jelly-leon-clients | S-P2-870 | Het risicobeleid en het clientbewijs zijn gecontroleerd. Op dezelfde commit is de forkcontrole groen en de upstream-sync rood. Run 42 is het door de regisseur aanvaarde signaal. |
| zoeken-en-persoonlijke-ai | S-P2-880 | Het risicobeleid is gelijk aan de bron. Vier zoekscenario’s vermelden het simulatorresultaat, het resterende integratiewerk en de NAS-proef. |
| media-source-optimizer | S-P2-890 | Het risicobeleid is gelijk aan de bron. Bij B05-004 resteert de groeimeting van dertig UTC-dagen op de installatie. |

### NIET GEVALIDEERD op de echte omgeving

| Onderdeel | Open praktijkproef | Vervolg |
|---|---|---|
| Hub en executor | Beide installeren als standaard Custom App. De koppeling, schrijfrechten en methoden per TrueNAS-versie toetsen. Een goedgekeurde R1-herstart op een toegestane app uitvoeren en de toestand teruglezen. | N-P6-03, S-P6-18 |
| Appbeheer | Installeren op een gepinde releasedigest, bijwerken, terugzetten en verwijderen met behoud van gegevens. Het gedrag van het Custom App-formulier controleren. | N-P6-03, S-P6-02 t/m S-P6-06, S-P6-20 |
| Opslag en boiler | De blokkade bij een ongezonde pool toetsen met echte pool- en schijfmetingen. Met een aangesloten meter de leesstand en de weigering van een schakelverzoek controleren. | N-P6-01, N-P6-06, S-P6-20 en S-P6-21 |
| Back-up en herstel | OneDrive-aanmelding en upload bevestigen, een foto en database-export teruglezen en ZFS-momentopnamen op de pool toetsen. De rampenoefening vraagt herstel op andere hardware. | N-P6-02 en N-P6-14 |
| AI-aanbieder | Na de bouw van versie 2 het werkelijke tegoed, de harde stop en de monitor voor betaalde overschrijding toetsen. | D09, N-P6-08 |
| Node-RED | De Custom App installeren, beheerder en dienstaccount inrichten, flows en diensttoegang plaatsen en de flows uitvoeren. Herstel naar een verse instantie toetsen. | N-P6-04, S-P6-19 |
| Monitoring en SSO | De monitors in Uptime Kuma bevestigen. Bij een echte Authentik de catalogusgeheimen via de executor invullen, de OIDC-client registreren, sessies intrekken en de upgradegate toetsen. | T-18, D17, N-P6-04 |
| MediaGuard en mediaservers | Emby en een geïnstalleerde Jelly Leon tegelijk volgen. De contracttest met de Jelly Leon-image en de upgrade van de productiedatabase staan open. Kijkgeschiedenis en MediaGuard-voortgang moeten beschikbaar blijven, met voor/na-rapport, getest terugvalpad en akkoord van de gebruiker. Emby blijft de terugval. | S-P6-32, S-P6-33, N-P6-05 en N-P6-11 |
| MediaGuard-release en Android | De gebruiker koppelt de GHCR-pakketten aan de nieuwe repo en bevestigt de zichtbaarheid. De Engelse Android-app moet op een echte telefoon worden bediend met schermlezer en in fel licht. | T-01, N-P6-05 |
| my_house | De tabel en grafiek toetsen met echte airco en sensor, afwijkende apparaatklok, schermlezer, telefoon in fel licht, Firefox, Safari en 200% zoom. | N-P6-06 |
| Fase als geheel | De open praktijkproeven uit het NAS-acceptatiedraaiboek uitvoeren en hun resultaat aan de faseregel koppelen. | S-P6-50 |

### Open besluiten en gegevens

- D01, D02, D04, D05, D06 en D16 vragen de werkelijke TrueNAS-versie, pools en datasets, back-upmethode, herstelbewijs, poolgezondheid en hersteldoelen. D17 vraagt domein, HTTPS, herstelaccount en rollen. Deze gegevens worden bij de praktijkproeven ingevuld.
- Bij D09 ontbreken het bevestigde inbegrepen tegoed en het productieaccount. AI staat standaard uit. De AI-chat, kennisgereedschappen, kostenbewaking en afzonderlijke veiligheidssuite zijn uitgesteld naar versie 2. Ook de resterende catalogusweergave ‘Geïmporteerd’ en E15 voor verouderde storingen of beperkingen staan open.
- Voor BG-05 geldt de vastgelegde stand ‘niet’ voor zoeken of herstellen via de Hub. De noodstop in MediaGuard zelf blijft beschikbaar. De Hub-actie uit S-P3-110 is uitgesteld naar versie 2 tot er een actienaam in contract en beleid staat.
- T-01 houdt de nieuwe MediaGuard-release tegen. Onder Z-06 blijft het werk op de werkbranch tot de gebruiker beslist over opname in de standaardbranch. Z-03 is op 16 november beslist. Elke databasemigratie van een mediaserver vraagt een voor/na-rapport. Z-04 en Z-05 zijn op 11 november beslist.
- De grenzen uit hoofdstuk 8 blijven gelden. De installatie wacht op een vooraf beschikbare dataset (C-2). Bij Node-RED blijven de inrichtingsproeven uit C-5 open. De flow voor een verouderde my_house-sensor wacht op de contractroute (C-6). C-11 en C-12 leggen toegang via een beheerder en inrichting zonder geheim in het formulier vast.

### Uitkomst van de gate

volgt — S-P2-910. De faseregel P2 staat op `Bezig` met `Sim-getest; NIET GEVALIDEERD (echte NAS)`.

## P3 — eigen apps koppelen: gebouwd en in de simulator getest (2026-11-24)

Versie 1 volgt variant B. De Hub beheert de bestaande apps en Emby blijft de mediaserver. De tabel noemt de gepushte broncommits waarop het fasebewijs rust. De cijfers tussen haakjes zijn de bijbehorende Forgejo-runs.

| Repo en bronstand | Stappen | Wat is gebouwd en beproefd |
|---|---|---|
| ai-server-manager · `a6cc363` (#77) | S-P3-010 t/m S-P3-100, S-P3-170 | Media toont beschikbare MediaGuard-cijfers en de openbare MSO-gezondheid. Zonder aantoonbaar leesrecht blijft de diagnose onbekend. Huis toont gegevens van de bevestigde my_house-koppeling. Ontbrekende back-upmetingen sluiten de poort. De rooktest controleert de Hub- en executor-images. Kosten toont een plaatshouder. |
| media-guard-ultimate · `1e05ba5` (#55, #56) | S-P3-600 t/m S-P3-680 | Sleutels hebben begrensde rechten. De connector levert leesgegevens, events met cursor en een herstelrapport. De schemacontrole, de healthcheck en het Custom App-manifest zijn gebouwd. Het upgrade- en terugzetbewijs vergelijkt de voortgang in een gevulde 1.2.2-testdatabase. |
| media-source-optimizer · `dca9ccf` (#31) | S-P3-200 t/m S-P3-290 | De machinesleutel begrenst lezen en wijzigen. De connector koppelt een wijziging aan de goedgekeurde voorvertoning. De testdatabase doorloopt de upgrade. De image heeft een healthcheck als gebruiker 568 en een Custom App-manifest. |
| my_house · `517cd5b` (#82) | S-P3-700 t/m S-P3-755 | De alles-in-één-image bevat Zigbee2MQTT als optioneel proces. Het bedieningspad toetst de sleutel, het doel en de inbedrijfstelling. De boiler blijft alleen leesbaar. De webapp herstelde een versleutelde export van testinstantie A op B. |
| home-control-hub · `f2dd141` (#19) | S-P3-300, S-P3-310, S-P3-360 | De energietijdreeks houdt bron, meetkwaliteit, reset, meterwisseling en tijdvak bij. Bij Node-RED is het oude beveiligingsprofiel vervallen. Zonder dienstaanmelding krijgt de meting de stand onbekend. |
| jelly-leon-platform · `3677179` (#30) | S-P3-400 t/m S-P3-450 | De controlelijsten I03, I04, I05 en I15 t/m I20, en de manifestkopieën van de drie bestaande apps zijn vastgelegd. Het Node-RED-manifest blijft in de afgesproken wachtstand. De editor weigert anonieme toegang. |
| appstore-en-fork · `936b2da` (#10) | S-P3-490 | De manifestvalidator ondersteunt de voorziening voor beheerder en dienstaccount en weigert geheimen in het installatieformulier. |

### Wat versie 2 nog moet leveren

De noodstop AAN vanuit de Hub (S-P3-110) wacht op een actienaam, risicoklasse en goedkeuringsregel in contract en beleid. De noodstop is in MediaGuard zelf beschikbaar. De Hub-goedkeuring van MSO-wijzigingen (S-P3-120), het bewaakte schrijfpad naar my_house (S-P3-130), de module voor energie en kosten en het bijbehorende scherm (S-P3-150, S-P3-160) zijn uitgesteld. B01-011 heeft daarom de status `Niet gestart`.

De versieplanning stelt ook de bijwerking van de appdocumenten en het register (S-P3-180, S-P3-500), energieplanning, kostenadvies, meldingen en statusweergave (S-P3-320 t/m S-P3-350), de Android-schermronde en de extra poolbron van MediaGuard (S-P3-685, S-P3-690) en de schermronde van my_house (S-P3-765) uit.

### NIET GEVALIDEERD op de echte omgeving

| Wat nog getoetst moet worden | Proef |
|---|---|
| MediaGuard, MSO en my_house als standaard Custom App installeren. De Hub koppelen aan de geïnstalleerde apps en de echte bronrechten, foutredenen en versheid meten. Bij MediaGuard de upgrade en de terugval controleren met behoud van kijkgeschiedenis en voortgang. T-01 houdt een nieuwe MediaGuard-release tegen zolang de pakketkoppeling openstaat. | N-P6-05, N-P6-06 |
| Lampen, airco en meters koppelen en hun teruggelezen toestand vergelijken met de fysieke toestand. De boiler mag uitsluitend meetwaarden leveren. De Zigbee-stick via het formulier doorgeven, vaststellen of gebruiker 568 hem kan openen en de werking na een herstart toetsen. | D01, D12, D13, D14 en N-P6-06 |
| Op de echte pool een momentopname en database-export maken. De kopie herstellen en met de bron vergelijken. Ook de installatie en rechten van de Hub en de executor en de aanmelding met de benodigde accounts staan open. | N-P6-02, N-P6-03, N-P6-04 |
| De volledige scenario’s voor MSO, Hub-goedkeuring, Node-RED, opslag, huis en energie doorlopen. Voor EX50 moeten Hub, my_house en aanmelding na herstel op een tweede omgeving met een ander adres samen blijven werken. | S-P6-16, S-P6-18 t/m S-P6-21 en N-P6-14 |

De Testmatrix gebruikt voor deze integrale scenario’s de status `Geblokkeerd` (§8.2). Het bewijsveld vermeldt welke deelproef al in een repo is uitgevoerd.

### Besluiten die bij P3 gelden

- **Z-02, Z-03, Z-08 en Z-10.** Op 16 november koos de gebruiker telkens optie 1. De hostbeperking voor het koppelen via een statuspagina geldt. Elke databasemigratie van een mediaserver vraagt een voor/na-rapport. Het ingestelde Hub-adres in my_house is zonder inloggen leesbaar. MSO draait CI bij een push op de werkbranch.
- **BG-05.** Voor zoeken en herstellen via de Hub geldt ‘niet’. MediaGuard houdt de bediening. De afzonderlijke Hub-noodstop valt onder het uitstel van S-P3-110.
- **Z-18.** Op 21 november koos de gebruiker optie 2. S-P3-438 en S-P3-440 gebruiken voor I05-05-02 ‘Formulier standaard Custom App zonder Zigbee/tunnel’ en voor I05-05-03 ‘TrueNAS Install via formulier standaard Custom App’.
- **Z-17 en Z-21.** Op 11 november koos de gebruiker Zigbee2MQTT in de image van my_house, alleen actief wanneer een USB-apparaat is opgegeven. Voor Z-21 koos de gebruiker optie 2. S-P3-755 laat de apparatenlijst in het manifest leeg en beschrijft de optionele stick in het veld Devices van het formulier. De doorgifte en toegang op de NAS zijn nog te meten (D01, D13).
- **C-12.** Op 11 november koos de gebruiker voor inrichting van beheerder en dienstaccount via de manifeststandaard, zonder geheim in het formulier (S-P3-490, S-P3-445, S-P3-360). Voor de officiële Node-RED-image geldt de keuze ‘Wachten’. Het manifest bevat nog geen accounts en de editor blijft dicht tot een ondersteunde inrichting beschikbaar is.

### Uitkomst van de gate

volgt — S-P3-910. De faseregel P3 staat op `Bezig` met `Sim-getest; NIET GEVALIDEERD (echte NAS)`.

## CI bij de draaiboekversie van 27 november 2026

Forgejo-run 102 op `1c610a6` en run 103 op `a8db16f` zijn geannuleerd. Forgejo-run 128 op
`49b7149` eindigde met `success`. Het draaiboek in `NAS_ACCEPTATIE.md` heeft op de
oorspronkelijke en de groen geteste commit dezelfde Git-blob
`bcf2bd674c7e4f94a5c1c5837ae5c63fc606ecc0`. De praktijkacceptatie op de NAS blijft open.

### CI-slotregel bij de inventaris van bestaande apps

Het bouwdossier S-P3-180 geeft voor broncommit `ee9c7bc` de verkorte regel
`Forgejo-run 106 cancelled`. Het wachtcommando gaf vier tabgescheiden velden. Vanuit
de Hub-kloon levert dit filter dezelfde verkorte regel op. Met `pipefail` blijft de
exitcode van de geannuleerde run 1.

```bash
set -o pipefail
ci.sh wacht ai-server-manager ee9c7bc9a6f5b5d1befcf42d4603ca53bf0c1ecf | awk -F '\t' 'NF == 4 {print "Forgejo-run", $1, $2}'
```

## B03 golf 1: besluit BG-07 (gebruiker, keuzemenu, 2026-11-29)

- **Batchmodules op de NAS uit** tot er een NAS-meting is. De gebruiker koos optie (b): strikt na elkaar binnen 4 CPU's
  en 4 GiB (manifest `resources`: 4 CPU's, 4096 MiB). In de code staan de batchmodules (Quality, Segments) standaard uit.
- Aan pas na JLT-66 op de NAS (P6) en een herhaling van S-G2-50 met 2 gelijktijdige transcodes.
- Lokaal gemeten piek (JLT-66, S-G1-40, ontwikkelmachine met iGPU): 1,07 GB geheugen en 1,59 kernen. De ontwikkelmachine is
  geen NAS: op de NAS NIET GEVALIDEERD.
- Bron: `docs/platform-v2/02_BOUWPLANNEN/B03_BESLUITEN.md`, BG-07; in jelly-leon `deploy/manifest/jelly-leon.manifest.yaml`
  en `deploy/truenas/CUSTOM_APP.md`.

## P4 — universele mediaserver, golf 3 en golf 4: gebouwd en in de simulator getest (2026-12-09)

Golf 3 en golf 4 van B03 zijn op de ontwikkelmachine gebouwd en tegen simulators, proefcontainers en emulators
getest. De tabel noemt de laatste gepushte commit per repo bij de samenvoeging (S-G4-90). De cijfers tussen haakjes
zijn de bijbehorende Forgejo-runs. De stand per ID staat in de `EVIDENCE.json` van elke repo.

| Repo en bronstand | Stappen | Wat is gebouwd en beproefd |
|---|---|---|
| jelly-leon · `f4f3b3602d` (#1401, #1402, #1403) | golf 3: S-G3-01 t/m S-G3-22, S-G3-27, S-G3-28 t/m S-G3-30; golf 4: S-G4-01 t/m S-G4-09, S-G4-11 t/m S-G4-19, S-G4-39, S-G4-40, S-G4-42, S-G4-44, S-G4-47 t/m S-G4-49, S-G4-51, S-G4-53 | Watch Together (kijkgroepen, haperbeleid, volgmodus, diagnose en capaciteitsadvies), ondertitelsync en publicatie zonder vertaling, kwaliteitscontrole met MediaGuard alleen lezend, apparaten en GPU-banen met lanewrapper, segmenten met correctie en leren, de connector voor de Hub, metadata en anime-mapping, de scènezoeker op tekst uit ondertitelsporen, downloadrechten en live-tv met DVR. De eindrun van de compat-regressie (S-G4-39) gaf geen verschillen buiten de vaste uitzonderingen; de negatieve proef faalde zoals bedoeld. De winstmeting van S-G4-47 (JLT-40) staat eerlijk op `Sim-mislukt`. |
| jelly-leon-web · `90ad53beb1` (#70, #71) | golf 3: S-G3-24, S-G3-25, S-G3-31; golf 4: S-G4-20 t/m S-G4-23, S-G4-41, S-G4-43, S-G4-45, S-G4-46, S-G4-50, S-G4-54 | Webplugins en geregistreerde haken voor Watch Together, kwaliteitslabel, rij "Aanbevolen voor jou" met dialogen, afspeelprofiel en uitleg, skipknoppen en correctiepaneel, capaciteitsadvies, scènezoeker en de opname-editor met overlapwaarschuwing. |
| jelly-leon-clients · `a1830eefb2` (#194 t/m #200) | golf 3: S-G3-32; golf 4: S-G4-25 t/m S-G4-30, S-G4-52 | De marker, de Android TV-patches (capabilityrapport, overlaytekst per segmenttype), knopteksten in Android en desktop, de emulatormatrix, offline downloaden zonder terugschrijven van voortgang en de beschikbaarheid van clients. |
| ai-server-manager · `773a806` (#341, #342) | golf 4: S-G4-31 t/m S-G4-38 | De Jelly Leon-adapter in de Hub en de vijf Jelly Leon-kaarten op het scherm Media, alleen getest tegen een nagebootste plugin. |

Vervallen door een besluit: S-G3-23 (BG-09: alleen thuis), S-G3-26 (BG-10: geen clientpatch), S-G4-10 en S-G4-24
(BG-12: chat en reacties uit).

### NIET GEVALIDEERD op de echte omgeving

| Wat nog getoetst moet worden | Proef |
|---|---|
| Jelly Leon als standaard Custom App op de NAS installeren en tegen de echte bibliotheek draaien, met behoud van kijkgeschiedenis, spoorkeuzes en gebruikers bij upgrade en terugval. | N-P6-09, JLT-06, JLT-39 |
| De twee-GPU-opstelling met de A310 en de UHD 770: lanewrapper, live voor batch en het gedrag bij volle of uitgevallen GPU's. | JLT-49, STAPPEN_P6.md |
| Echte apparaten: tv's, telefoons en tablets met de officiële apps en de eigen clients, Swiftfin, Safari en tvOS (vragen een Mac met Xcode), offline downloaden op een echte telefoon. | N-P6-09, S-P6-13 |
| MediaGuard met viewerrol en de Hub-koppeling: Jelly Leon leest MediaGuard via de Hub en de Hub leest de Jelly Leon-plugin; beide zijn alleen als simulator of nagebootste plugin gebruikt. | N-P6-05, JLT-59 |
| Aanbevelingen en segmenten op echte kijkgeschiedenis en echte series, en een echte tuner voor live-tv en DVR. | JLT-15, JLT-26, S-P6-15, S-P6-17 |
| De NAS-rijen JLT-69 en JLT-74 uit hoofdstuk 1 van het stappenplan. | STAPPEN_P6.md |

### Besluiten

Alle besluiten uit hoofdstuk 3 van het stappenplan voor golf 3 en golf 4 zijn genomen (keuzemenu van 2026-11-27,
"gebruik vanaf nu alle aanbevelingen", en eerder Z-19 en Z-20 op 2026-11-11). De stand die het bouwwerk bepaalde:
BG-09 nee (alleen thuis), BG-10 volgmodus zonder clientpatch, BG-12 chat en reacties uit, BG-06 geen tweede
spraakproducent en geen embeddings (zoeken op omschrijving en spraak in de scènezoeker wachten op P5), BG-08 Swiftfin
in volgmodus zonder skipknoppen, BG-31 vaste knopteksten en altijd vragen. Er staat geen besluit uit hoofdstuk 3 open.
Open punten uit de controle van S-G4-90 (ontbrekende of onvolledige bewijsregels in jelly-leon en jelly-leon-web)
gaan als herstelketen naar die repo; deze stap wijzigt daar niets.

### Uitkomst van de gate

`gate golf 4 gehaald` (S-G4-95, 2026-12-09). Rapporten: `RAPPORT-A-GATE.md` (ronde 1) en `RAPPORT-A-GATE-2.md`
(ronde 2), onder `.lokaal/ketens/GATE-P4/`. Ronde 1 vond twee administratieve punten (2 en 10); geen technische poort
was rood en er was geen no-go. Na het herstel in jelly-leon (`41c0cd0820`), jelly-leon-web (`6ebda869c0`) en deze repo
(`6fb3799`, met de Excel-herhaling) zijn beide punten in ronde 2 DICHT. De faseregel P4 blijft `Bezig` met
`Sim-getest; NIET GEVALIDEERD (echte NAS)`.

| Punt van de afvinklijst | Oordeel |
|---|---|
| 1. Geen verboden statuswoord als status in EVIDENCE | ja |
| 2. Elke gate-rij met eerlijke bewijsregel en rapportpad onder `test-evidence/` | ja (DICHT na ronde 2) |
| 3. JLT-63/64/65: S-G4-39-run na de laatste codewijziging | ja |
| 4. Subfase-gates en no-go-lijst (niets naar MediaGuard, mediamap of Emby geschreven) | ja |
| 5. NAS-rijen `Geblokkeerd` met NIET GEVALIDEERD; vervallen stappen met besluit | ja |
| 6. Patchregisters | ja |
| 7. Hub: P-PEIL, geen groen bij onbekend, kind ziet niets | ja |
| 8. CI groen in de vier repos, met de job `excel` | ja (run 344 op `6fb3799`) |
| 9. P-VEILIG: geen modelnaam, geheim of adres | ja |
| 10. Winstmetingen JLT-40 en JLT-50 eerlijk gelabeld (JLT-50 en JLT-54 nu `Sim-mislukt`) | ja (DICHT na ronde 2) |
| 11. Excel, EVIDENCE_PROGRAMMA en STATUS bijgewerkt | ja |

Open vervolgpunten (klein, geen blokkade): de volledige CI-set op de exacte eindcommits van jelly-leon, jelly-leon-web
en ai-server-manager (V2; het verschil sinds de laatste volledige set is alleen documentatie), en V3 t/m V11 uit de
rapporten.

Alleen op de echte NAS of hardware te bewijzen (onderdelen van DEEL B in `STAPPEN_P6.md`):

| Wat | Rijen | Onderdeel |
|---|---|---|
| Installatie naast Emby, clients, twee GPU's en apparaatprofielen (meting per kaart, D08) | JLT-49, JLT-63, JLT-64, JLT-69 | N-P6-09 |
| Modules op de NAS: Watch Together, aanbevelingen, ondertitels, kwaliteitscontrole, segmenten, belastingtest | JLT-06, JLT-15, JLT-26, JLT-39, JLT-59, JLT-66 | N-P6-10 (JLT-15 met echte kijkhistorie pas na N-P6-11) |
| MediaGuard met viewerrol en de Hub-koppeling met de echte plugin | JLT-73 (MediaGuard-deel) | N-P6-05 |
| Echte overname vanuit Emby, laatste delta en controlelijst | JLT-70 t/m JLT-74 | N-P6-11, N-P6-12, N-P6-13 |
| Upgrade, terugzetten en gegevensbescherming op de eindstand | JLT-60, JLT-61, JLT-65 | N-P6-12 |

## P5 — netwerk, persoonlijke AI, forkbeheer en optionele lokale modellen: gebouwd en in de simulator getest (2026-12-10)

P5 is op de ontwikkelmachine gebouwd en tegen simulators, proefcontainers en emulators getest. De tabel noemt de
laatste gepushte commit per baan na het herstel van gate P5 (S-P5-900 en het Gate-P5-herstel van 2026-12-10). De cijfers tussen haakjes zijn de bijbehorende
Forgejo-runs, alle met uitkomst `success`. De stand per ID staat in de `EVIDENCE.json` van elke repo; geen enkele rij
staat hoger dan `Bezig`.

| Repo en bronstand | Stappen | Wat is gebouwd en beproefd |
|---|---|---|
| zoeken-en-persoonlijke-ai · `e5148d0` (#75) | S-P5-10 t/m S-P5-13, S-P5-15, S-P5-16, S-P5-18 t/m S-P5-24, S-P5-103, S-P5-900 | Ingest met adapters voor bestanden, Immich, logbestanden en de mediaserver (met kinderfilter), zoeken met paginering over een momentopname, rijbeveiliging met een aparte querierol, vraag-en-antwoord met citaten en afweer tegen ingesloten opdrachten zonder taalmodel, portabiliteit en privacyrapport, chat- en spraaksessies (spraakherkenning geeft 501), uitspraak van antwoorden, intentrouter, discover en statuspagina, image en rooktest, en de image van de vertaalmotor `mt` (alleen CPU, standaard uit). Dekkingsregels I14-14-05 en I25-25-04 (`Geblokkeerd`, BG-06) en EX21. Gate-P5-herstel: contract 1.4, validatorpin `6a2a22a`, NIET GEVALIDEERD in de blokkade van I14-14-01. |
| home-control-hub · `30cdbec` (#91) | S-P5-30 t/m S-P5-35, S-P5-37 | Simulators voor NetAlertX en AdGuard Home, apparaten en adreshistorie, DNS-samenvatting met uitzonderingen als voorstel en fail-safe, verkeersdiagnose met eerlijke labels, VPN- en tunnelbewaking, beveiligingsbevindingen met goedkeuringsstroom (geen directe schrijfacties), connector, events, OpenAPI, image en rooktest. Gate-P5-herstel: contract 1.4, NIET GEVALIDEERD in de blokkade van B10-004, B10-005, B10-006, I21-21-05, EX34 en EX15. |
| ai-server-manager · `01304f9` (#349, #350) | S-P5-02, S-P5-50 t/m S-P5-64 | Contractdelta voor de model-apps, voorspellend onderhoud, update- en rollbackcentrum, draagbare export en herstelwizard, de schermen Netwerk, Zoeken met antwoordkaart, Bronnen en rechten, Spraak in de chat, Fork-dashboard, Verwijderen en verhuizen, de Hub-kaart "Nederlandse ondertitels" en de optionele model-apps; images, rooktest en volledige ontwerpreview. Gate-P5-herstel: NIET GEVALIDEERD (account) en (echte NAS) vooraan in de blokkade van EX15, EX48, EX50 en B08-006. |
| appstore-en-fork · `7c28df3` (#47) | S-P5-70 t/m S-P5-73 | Forkregister en upstream volgen, samenvoegvoorstellen met de poort vóór productie, catalogus- en validatorregels voor de model-apps, image en rooktest. Gate-P5-herstel: contract 1.4 en de echte NAS in het label van de blokkade van C1.3-ASM-22. |
| jelly-leon-platform · `34eb5c9` (#144) | S-P5-80, S-P5-81, S-P5-83 t/m S-P5-86, S-P5-900 | Verwijderplan zonder dataverlies, verhuisplan via export, de controlelijsten I12, I14, I21, I25 en I26 en de manifesten van de optionele model-apps. NIET GEVALIDEERD met blokkade in de regels EX15, EX47 en EX48. Gate-P5-herstel: contract 1.4. |
| jelly-leon · `8a912f7594` (#1438, #1439) | S-P5-100, S-P5-102, S-P5-104 t/m S-P5-107, S-P5-111, S-P5-115, S-P5-900 | Imagebewaking en één adrescontrole voor model-apps, koppeling met de vertaalmotor met het geheim buiten de configuratie, vertaalpijplijn in de werker, kwaliteitsscore en publicatiedrempel (automatisch publiceren uit), correctieroutes en vertaalgeheugen, events en Hub-toegang, pluginpagina "Ondertitels" en het meetslot JLT-28 met de eindimage. Dekkingsregels JLT-18 (`Bezig`, alleen adresregels) en B03-059 en B03-079 (`Geblokkeerd`, BG-06); NIET GEVALIDEERD (account) bij EX48. Gate-P5-herstel: contract 1.4, het NIET GEVALIDEERD-label vooraan in de blokkade van EX48 en de echte meting van JLT-21 (M2, M4 en M7 met de vertaalmotor uit `dbd3f32`; de ondergrens van M7 is niet gehaald, automatisch publiceren blijft uit; rapport `docs/platform-v2/test-evidence/jlt-21-kalibratie.md`). |
| jelly-leon-web · `7f16017e6c` (#78) | S-P5-120, S-P5-121 | Dialoog "Ondertitels (Jelly Leon)" op de itempagina en de correctie-editor in de webfork. Gate-P5-herstel: contract 1.4, regel JLT-27 (webdeel) en NIET GEVALIDEERD (account) bij EX48. |
| jelly-leon-clients · `532b91e19f` (#207) | S-P5-130 | Clientmatrix van de machinevertaling in de emulators en de desktopclient, zonder wijziging aan clientcode. Gate-P5-herstel: contract 1.4 en NIET GEVALIDEERD (account) bij EX48. |

Daarnaast in het Gate-P5-herstel: media-source-optimizer (f967d2c) nam CONTRACT_1.4_CONFORMITEIT.md bytegelijk over van ai-server-manager 59e30bf en my_house (fcf722c) zet NIET GEVALIDEERD vooraan in de blokkade van EX15; daarmee hebben alle 10 afnemende repos beide 1.4-documenten bytegelijk op 59e30bf overgenomen en gepind (C1.4-ALG-01).

Vervallen door besluit BG-06 (embeddings en spraakherkenning uit): S-P5-14, S-P5-17, S-P5-101, S-P5-108 en S-P5-109.
VERSIE 2 en geblokkeerd: S-P5-82 (het gepinde NetAlertX-image vraagt NET_RAW en NET_ADMIN en het Hub-beleid weigert
dat; de rijen I11-11-01 t/m I11-11-06 blijven `Geblokkeerd`). S-P5-01 is niet als aparte stap gedraaid; de besluiten
voor P5 zijn genomen in het keuzemenu van 2026-11-27.

### NIET GEVALIDEERD op de echte omgeving

| Nr | Wat in P5 niet bewezen kan worden | Soort | ID's | Waar het wordt opgepakt |
|---|---|---|---|---|
| 1 | NetAlertX op de NAS: installatie, scannen van het echte netwerk, meldingstest, koppeling met de Hub | echte NAS, account | I11-11-01 t/m I11-11-06; B10-001, B10-002; EX33 | N-P6-07; S-P6-22; T-22; D03 |
| 2 | AdGuard Home: proef op één apparaat, omschakeling van de router-DNS, terugval bij uitval | echte NAS, router | I12-12-01 t/m I12-12-06; B10-003; EX31, EX32 | N-P6-07; D11; T-22 |
| 3 | Tailscale en Cloudflared: echte tunnel, intrekken van toegang, echte uitval | echte NAS, account | I21-21-01 t/m I21-21-06; B10-005; EX34 | N-P6-07; T-22; daarna BG-09 opnieuw (BLOK-10) |
| 4 | Verkeersdiagnose en beveiligingsbevindingen op echte gegevens; uitvoering van een voorstel via de executor | echte NAS | B10-004, B10-006 | N-P6-07; N-P6-03 |
| 5 | Bestaande apps op de NAS: inventaris, behouden, uitschakelen door de gebruiker | echte NAS | I26-26-01, I26-26-03, I26-26-04, I26-26-05 | N-P6-05 |
| 6 | Emby: de gebruiker verwijdert Emby zelf, na de overstap | echte NAS, gebruiker | I26-26-02, I26-26-06 | N-P6-13; nooit door het platform |
| 7 | Zoeken op de NAS: installatie, echte bronnen (bestanden, Immich, media, logs), prestatie, herindexeren na herstel | echte NAS, account | I14-14-01 t/m I14-14-05; I25-25-01 t/m I25-25-06; B07-001 t/m B07-006; EX36, EX43, EX44; C1.3-ZPA-14 | N-P6-08; S-P6-06; S-P6-17; T-22 |
| 8 | Spraak: echte microfoon en luidspreker op telefoon en PWA, echte spraakherkenning en uitspraak in het Nederlands | hardware, echte NAS | B15-001 t/m B15-007; EX49 | N-P6-08; S-P6-12; S-P6-17; BLOK-02; BLOK-09 |
| 9 | Vraag-en-antwoord met een echt lokaal taalmodel; bewaking "geen betaalde overschrijding" in productie | echte NAS, account | B07-005; EX17, EX21 | N-P6-03; N-P6-08; S-P6-18; D09 |
| 10 | Voorspellend onderhoud op echte meetreeksen over weken | echte NAS | B02-009 | N-P6-03 |
| 11 | Echte update en echt terugzetten van een app | echte NAS | B01-010; EX15 | N-P6-03; S-P6-20 |
| 12 | Herstel van de Hub op een echte tweede host | echte NAS, tweede host | B01-012; EX50 | N-P6-14; S-P6-20 |
| 13 | Echt forkbeheer: de echte upstream-repos, een synchronisatiebranch pushen, echte controle-uitkomsten | account | B08-005; EX48 | Z-01, T-03, BLOK-05; N-P6-09; voorbereiding S-P6-20 |
| 14 | Echt verwijderen en verhuizen van een app | echte NAS, tweede host | B08-006; EX50 (deel) | B08-006: N-P6-03; EX50: N-P6-14 |
| 15 | Model-apps installeren op de NAS; geheugen- en CPU-gebruik; de meting D08 voor de GPU | echte NAS | C1.3-ASM-22; B03-044 (deel image) | N-P6-03; N-P6-10; D08; BLOK-09 |
| 16 | De P5-modules van B03 aan op de NAS: vertaling, embeddings, audiotaalcontrole, segmentdetectie; rekentijd en pauzegedrag | echte NAS | B03-038, B03-044, B03-045, B03-046, B03-048, B03-049, B03-059, B03-079; JLT-18, JLT-21, JLT-27, JLT-28, JLT-29, JLT-32 | N-P6-10; BLOK-18 |
| 17 | Clientmatrix op echte apparaten: televisies, telefoons, Swiftfin, Kodi | hardware, Mac met Xcode | JLT-25, JLT-26 | N-P6-10; BLOK-02 |
| 18 | Hub-kaart en Hub-toegang van B03 tegen de echte Hub en de echte Jelly Leon | echte NAS | B03-049 (Hub-deel); JLT-27 (Hub-deel) | N-P6-10; BLOK-07 |
| 19 | De imagebewaking en de adrescontrole op de NAS-installatie | echte NAS | C1.3-JL-09 | N-P6-10 |
| 20 | De Hub-schermen van P5 met een echte schermlezer, in fel licht en op echte telefoons | hardware | de ID's van S-P5-51, S-P5-53 en S-P5-55 t/m S-P5-63 | BLOK-02; N-P6-03 |
| 21 | De fase als geheel op de echte omgeving | echte NAS, hardware, account | faseregel `P5` in `EVIDENCE_PROGRAMMA.json` | S-P6-50; S-P6-60; DEEL B van `STAPPEN_P6.md` |

### Open besluiten en taken

| ID | Wat | Stand |
|---|---|---|
| BG-06 | Optionele lokale modellen: welke apps, en wie maakt wat? | Genomen (keuzemenu 2026-11-27): een aparte optionele app `mt`, voorlopig geen embeddings, geen tweede spraakproducent. Gevolg: S-P5-14, S-P5-17, S-P5-101, S-P5-108 en S-P5-109 vervallen; spraakherkenning en zoeken op omschrijving geven 501. |
| BG-18 | Vertaalmotor en licentie van het vertaalmodel | Genomen (2026-11-27): app `mt`, standaard uit, model in de image onder een vrije licentie; alleen modellen met een ruime licentie en pas na een gemeten budget. Gebouwd in S-P5-103. |
| BG-20 | Automatisch vertalen en automatisch publiceren | Genomen (2026-11-27): beide uit, per bibliotheek aan te zetten, publiceren pas na kalibratie, wachttijd 72 uur. |
| BG-09 | Mogen mensen van buiten jullie huis meekijken? | Genomen: nee, alleen thuis (BLOK-10). Komt pas terug na een gevalideerde Tailscale op de NAS. |
| Z-01 | Hoe pusht de upstream-sync van de forks zijn resultaat? | Genomen (2026-11-27): de gebruiker maakt zelf een fijnmazig token en zet het als repo-geheim in beide forks; tot dan blijft de sync-push uit (BLOK-05). |
| D03 | NAS-adres en domeinen | Open; wordt ingevuld bij de NAS-uitvoering (N-P6-01, N-P6-07). De controlelijsten houden een invulveld. |
| D08 | Intel-GPU-rendernodes | Open; meting op de NAS (N-P6-03, N-P6-10). Tot dan draaien model-apps alleen op CPU en staan ze standaard uit. |
| D11 | Router en DNS-terugval | Open; wordt ingevuld bij N-P6-07. Tot dan alleen voorstellen; de router wordt niet aangeraakt. |
| T-03 | Geheim voor de sync-push van de forks (taak gebruiker) | Open; de rijen blijven `Geblokkeerd` met NIET GEVALIDEERD (account). |
| T-22 | Accounts en sleutels voor de onderdelen van P5 (taak gebruiker) | Open; Tailscale, Cloudflare en de API-sleutels van de bronnen ontbreken bewust; NIET GEVALIDEERD (account). |

Uit de dekkingscontrole van S-P5-900 (hoofdstuk 8, delen A t/m E; 95 ID's) zijn de ontbrekende bewijsregels en de
ontbrekende labels NIET GEVALIDEERD in zoeken-en-persoonlijke-ai, jelly-leon-platform en jelly-leon hersteld (zie de
tabel hierboven). In het Gate-P5-herstel (G-36) staat het label NIET GEVALIDEERD ook in het veld `blokkade` van de
regels die de NAS of een account vragen, waaronder B01-010 en B08-005 in ai-server-manager en EX48 in jelly-leon-web
en jelly-leon-clients; geen status is gewijzigd.

### Uitkomst van de gate

`gate P5 gehaald` (GATE GEHAALD, `RAPPORT-A-GATE-3.md`: 24 VOLDAAN · 23 ALLEEN OP DE ECHTE NAS TE BEWIJZEN · 0 NIET
VOLDAAN). S-P5-910, 2026-12-10, volgens paragraaf 7.4 van het stappenplan; rapporten onder `.lokaal/ketens/GATE-P5/`.
De faseregel P5 blijft
`Bezig` met `Sim-getest; NIET GEVALIDEERD (echte NAS); NIET GEVALIDEERD (hardware); NIET GEVALIDEERD (account)`.

## P6 — eindreleases en NAS-acceptatie: klaargezet voor de gebruiker (2026-12-10)

S-P6-50 en S-P6-60. Alle eindreleases van platform V2 zijn uitgebracht. De digests zijn op 10 december 2026 anoniem
uit GHCR teruggelezen en gelijk aan de onderstaande pins. Ze staan in de releasetabel van
[`NAS_ACCEPTATIE.md`](NAS_ACCEPTATIE.md) (dertien pins) en onder `releases` in `EVIDENCE_PROGRAMMA.json`.

| App | Image en tag | Digest | Releasecommit |
|---|---|---|---|
| Hub | `ghcr.io/lvos04/ai-server-manager:0.2.0` | `sha256:b5db88d94bcdce68f42bc775b7980c1b186d6f7bd6f221db0521415500e369c3` | ai-server-manager `a5efe28` |
| Executor | `ghcr.io/lvos04/ai-server-manager-executor:0.2.0` | `sha256:439d3bbdc7cc70e05881ab60d367db8ff09805bc6d9941536ed630da4c428cfc` | ai-server-manager `a5efe28` |
| home-control-hub | `ghcr.io/lvos04/home-control-hub:0.2.0` | `sha256:ae44d3577e987a645a491ccdbfd24eedf984267e05bbb04ce9dab4de5751fba9` | `3c6acb9` |
| appstore-en-fork | `ghcr.io/lvos04/appstore-en-fork:0.2.0` | `sha256:af2b3bca9998e901b9f3c0fc97bd0dc703735f8e65cec53af289e826e64bf84f` | `f8170a0` |
| Zoeken en persoonlijke AI | `ghcr.io/lvos04/zoeken-en-persoonlijke-ai:0.2.0` | `sha256:a70734c25f2a1198e7aca117c030ebf84c92f2d0569aae5502e694c1583d4ab4` | `a5b6441` |
| Vertaalapp mt (alleen CPU, standaard uit) | `ghcr.io/lvos04/mt:0.2.0` | `sha256:8f46bbc24e25928d41d6f997de93c55e08c454824338016b18229fb5d587212a` | zoeken-en-persoonlijke-ai `a5b6441` |
| jelly-leon-platform | `ghcr.io/lvos04/jelly-leon-platform:0.2.1` | `sha256:cccf35b749c099d708af138e5d790c26852a90520922ca7585eae8047e5a852c` | `e6ddcab` (pin `08cbaae`) |
| Jelly Leon met webclient 12.4.0-jl.2 | `ghcr.io/lvos04/jelly-leon:12.4.0-jl.3` | `sha256:15bc1fc32bbe668caa5e59a2547efb654eaa67bc9c89861d1974bd48016e6a36` | `851115b` (web `7f16017`) |
| Jelly Leon apparaatclients | release `v0.2.0` (geen image) | n.v.t. | jelly-leon-clients `532b91e` |
| MediaGuard | `ghcr.io/lvos04/mediaguard-core:1.4.10-aio` | `sha256:96ea19563afd5e92ed489accba213fd3809888b1499cb13141c483cda1fa234e` | `264aead` |
| Media Source Optimizer | `ghcr.io/lvos04/media-source-optimizer:1.7.2` | `sha256:c816d33bab85eae8527890cb2b6abe387b0b74e00664923af9128b01a6f43665` | `e1c9a9a` |
| my_house | `ghcr.io/lvos04/my_house:0.3.4` | `sha256:29a252be5107e89caf2ab1874e3f1060eff25db8f6ba1408d1e84eda72c5211b` | `94c9665` |
| Gateway (nieuw, releasekandidaat) | `ghcr.io/lvos04/gateway-truenas:1.0.0-rc1-aio` | `sha256:f93a0128aa1de1405854a8ee7abd09c63b54aafab3350e850a2ef546ed42bb8f` | `22f0180` |
| TV-bronarchitect (nieuw) | `ghcr.io/lvos04/tv-source-architect:0.1.0` | `sha256:a546d31160e297441169f41d150cd8376a101cc6e3bb5a772831621e46af81fc` | `22564d2` |

Het draaiboek noemt bij MSO nu doelschema 770 (uit `BIJWERKEN.md` van 1.7.0) en verwijst voor MediaGuard en MSO naar
de beslisboom van release 1.4.7 en 1.7.0. Gateway en TV-bronarchitect hebben geen eigen draaiboekonderdeel; de
gebruiker installeert ze alleen na een eigen besluit volgens hun formulier.

**Hotfixes na de eerste NAS-uitrol (11 december 2026).** jelly-leon-platform 0.2.1 en MSO 1.7.1 vervangen 0.2.0 en
1.7.0 in de tabel hierboven, in het draaiboek en in `EVIDENCE_PROGRAMMA.json`. Beide digests zijn op 11 december 2026
anoniem uit GHCR teruggelezen. jelly-leon-platform leest nu de bestandsmetadata op TrueNAS Apps-datasets met een
triviale NFSv4-ACL en zet bij het opstarten de eigen mappen en bestanden veilig terug naar `0700`/`0600`, zonder
symlinks of hardlinks te volgen; een bestaande Hub-koppeling blijft behouden. MSO doet hetzelfde voor `/appdata/web` en
geeft een duidelijke melding als de websleutelrechten niet te zetten zijn. Het doelschema van MSO blijft 770.

**MSO 1.7.2 (11 december 2026).** MSO 1.7.2 vervangt 1.7.1 in de tabel hierboven, in het draaiboek en in
`EVIDENCE_PROGRAMMA.json`; de digest is op 11 december 2026 anoniem uit GHCR teruggelezen en gelijk aan `digests.json`
van de release. Torrent-indexers werken nu zelfstandig zonder Prowlarr: vijf eigen definities (Nyaa, SubsPlease,
EZTV, Torrents-CSV en YTS), zes open torrentbronnen in de catalogus (ook AnimeTosho via Torznab), RSS-definities met
automatische magnetlink uit een infohash, de indexerdialoog voor alle adapters en het inlezen van een eigen
YAML-definitie, Prowlarr-migratie voor catalogusbronnen zonder Torznab, en activeren vanuit de catalogus overschrijft
nooit een eigen indexer of sleutel. Het doelschema blijft 770 en de bijwerkprocedure is ongewijzigd; `BIJWERKEN.md`
van release 1.7.2 noemt nog de 1.7.1-pin, het draaiboek neemt de 1.7.2-pin uit de eigen tabel.

**MediaGuard 1.4.8 (12 december 2026).** MediaGuard 1.4.8-aio (tag `v1.4.8`, `e3e61bf`) vervangt 1.4.7-aio in de
tabel hierboven, in het draaiboek en in `EVIDENCE_PROGRAMMA.json`; de digest is op 12 december 2026 anoniem uit GHCR
teruggelezen (`HTTP/2 200`). GitHub-releaserun `48966700690` eindigde met `success` en de volledige Forgejo-CI (run `669`) met
16/16 `success`, inclusief PostgreSQL 18 en het upgradebewijs 1.4.7 → 1.4.8. De onafhankelijke review keurde ronde 1
af en na herstel ronde 2 goed (geen KRITIEK of HOOG); twee MIDDEL-punten staan als VERSIE 2 in de vervolgpunten.
Inhoud: de AV1-omzetting wacht niet meer op downloads (eigen baan per plan), de downloadgrens is instelbaar ook bij
continu optimaliseren, de downloadteller en schijfruimte volgen de live wachtrijen van Sonarr/Radarr en
SABnzbd/qBittorrent, vastgelopen of als verkeerde aflevering geweigerde imports worden her-koppeld of op de blocklist
gezet en één keer opnieuw gezocht, dode torrents zonder seeders worden na de wachttijd vervangen, en de
identiteitscontrole telt een exact overeenkomende afleveringstitel met kloppend nummer als sterk bewijs. Dit is alleen
met mocks, CI en het upgradebewijs geverifieerd; op de echte NAS en tegen de echte Emby is niets gemeten.
`BIJWERKEN.md` van release 1.4.8 noemt nog de 1.4.7-pin; het draaiboek neemt de 1.4.8-pin uit de eigen tabel.

**MediaGuard 1.4.9 (12 december 2026).** MediaGuard 1.4.9-aio (tag `v1.4.9`, `85851c4`) vervangt 1.4.8-aio in de
tabel hierboven, in het draaiboek en in `EVIDENCE_PROGRAMMA.json`; de digest is op 12 december 2026 anoniem uit GHCR
teruggelezen (`HTTP/2 200`). GitHub-releaserun `48992355252` eindigde met `success` en de volledige Forgejo-CI (run `677`) met
16/16 `success`, inclusief PostgreSQL 18 en het upgradebewijs 1.4.8 → 1.4.9. De onafhankelijke review keurde ronde 1
af (twee HOOG, drie MIDDEL, vijf LAAG) en na herstel ronde 2 goed (0 KRITIEK, 0 HOOG, 0 MIDDEL; 78/78 tests op PostgreSQL 18).
Inhoud: na een ZFS-herstart of stroomstoring meldt MediaGuard geen vals SQLite-conflict meer (een gewijzigd `st_dev`
wordt genegeerd en stil bijgewerkt); op de probleempagina staat een veilige, geauthenticeerde keuze (alleen vanaf het LAN,
veilig met 2FA, met CSRF-bescherming en rate-limit; de herstelcode staat direct in het log en de app wordt onmiddellijk
wakker); en de logmelding noemt het exacte commando. Dit is alleen met mocks, de PostgreSQL 18-tests, CI en het
upgradebewijs geverifieerd; op de echte NAS en via de tunnel is niets gemeten. `BIJWERKEN.md` van release 1.4.9 noemt
nog de 1.4.8-pin; het draaiboek neemt de 1.4.9-pin uit de eigen tabel.

**MediaGuard 1.4.10 (13 december 2026).** MediaGuard 1.4.10-aio (tag `v1.4.10`, `264aead`) vervangt 1.4.9-aio in de
tabel hierboven, in het draaiboek en in `EVIDENCE_PROGRAMMA.json`; de digest is op 13 december 2026 anoniem uit GHCR
teruggelezen (`HTTP/2 200`). GitHub-releaserun `49039726670` eindigde met `success` en de volledige Forgejo-CI (run `687`) met
16/16 `success`, inclusief PostgreSQL 18 en het upgradebewijs 1.4.9 → 1.4.10. De onafhankelijke review keurde ronde 1
af (twee HOOG, drie MIDDEL, zeven LAAG) en na herstel ronde 2 goed (0 KRITIEK, 0 HOOG, 0 MIDDEL; 2.708/2.708 tests groen,
waarvan 21/21 nieuwe). Inhoud: padscans blokkeren de app niet meer; ze lopen in begrensde daemon-werkdraden met een
timeout van 5 seconden per pad, een mount-cooldown (hoogstens één hangende draad per mount) en harde maxima per ronde.
EACCES, ESTALE en EIO worden veilig afgehandeld zonder een item onterecht als `not_recoverable` te markeren; het sluiten
van een client vanuit een andere event-loop werkt weer; `/healthz` doet geen I/O meer en `/readyz` heeft één eigen budget
van 2 seconden, los van de achtergrondtaken. Dit is alleen met mocks, een blokkeerproef van 60 seconden, CI en het
upgradebewijs geverifieerd; op een echte NFS- of SMB-mount en op de echte NAS is niets gemeten. `BIJWERKEN.md` van
release 1.4.10 noemt nog de 1.4.9-pin; het draaiboek neemt de 1.4.10-pin uit de eigen tabel.

### NIET GEVALIDEERD op de echte omgeving

Geen enkele release is als Custom App op de NAS geïnstalleerd. De onderdelen N-P6-01 t/m N-P6-14 (E2E, herstel,
Emby-proefstop en overname, 72 uur doorlopend) zijn niet uitgevoerd. Echte apparaten, GPU's en accounts zijn niet
getoetst. De faseregel P6 staat op `Bezig` met
`Sim-getest; NIET GEVALIDEERD (echte NAS); NIET GEVALIDEERD (hardware); NIET GEVALIDEERD (account)`. Alleen de
gebruiker voert het draaiboek uit en vinkt af in Excel.
