# Installeren als standaard TrueNAS Custom App (twee formulieren, geen YAML)

De eerste installatie van het platform bestaat uit precies **twee** gewone Custom Apps die je in de TrueNAS-web-UI
aanmaakt: de **Hub** (`ai-server-manager`, alles-in-één) en de **executor** (`ai-server-manager-executor`). Daarna
installeert het platform alles via de TrueNAS-API vanuit de Hub (contract §2). Je gebruikt **nooit** *Install via YAML*,
geen compose-bestand, geen terminal en geen `install.sh`.

> **Verificatiestatus (eerlijk):** beide images zijn in een Linux/Docker-bouwomgeving gebouwd en gestart (healthcheck,
> start als root én als 568, herstart, harde kill, onbeschrijfbare map; zie `docs/platform-v2/EVIDENCE.json`). De
> web-UI in de Hub-image is daar ook getest: lege `/appdata` → setupcode in de log → beheerder aanmaken in de browser →
> herstart zonder dataverlies, en de volledige Playwright-suite tegen de image (met een gesimuleerde TrueNAS). Het
> TrueNAS-formulier zelf is **NIET GEVALIDEERD (echte NAS)**: de veldnamen volgen de TrueNAS SCALE 24.10/25.04-UI en
> kunnen per versie iets afwijken. Waarden tussen `<…>` vul je zelf in; er staan hier bewust geen voorbeeld-IP's of
> poolnamen.

## 0. Image en tag (publiek, met digest)

Neem de **Repository** en de volledige **Tag** over uit de rij van de app die je installeert. De digest na `@`
legt de inhoud van de image vast. Beide imagemanifesten zijn zonder aanmelding opvraagbaar bij GHCR.
[Releasebijlage Hub 0.1.0](https://github.com/lvos04/ai-server-manager/releases/download/v0.1.0/digests.json) · [Releasebijlage executor 0.1.1](https://github.com/lvos04/ai-server-manager/releases/download/v0.1.1/digests.json)

| Custom App | Repository | Tag |
|---|---|---|
| Hub | `ghcr.io/lvos04/ai-server-manager` | `0.1.0@sha256:4accffc49b8d4180a302c974f4acf6e2c0d36b2a4fe458e80741b8ffc94546fa` |
| Executor | `ghcr.io/lvos04/ai-server-manager-executor` | `0.1.1@sha256:eb98c8fab8121f819582325dbd9582256e3dd9c77912b2c8a67c7d5619aee27e` |

> **NIET GEVALIDEERD (echte NAS):** of het TrueNAS-formulier een tag met `@` accepteert en of TrueNAS met zo'n tag nog
> updates detecteert, is niet op een echte NAS getest (contract 1.3 §2.2). Weigert het formulier de tag, vul dan
> alleen de exacte versie in (`0.1.0` voor de Hub, `0.1.1` voor de executor). De Hub leest na elke installatie of
> update via de executor de digest terug en stopt bij een afwijking.

**Terugval bij een privépakket.** Voor een privépakket stel je in TrueNAS een registry-login in via
**Apps → Configuration → Docker Registries → Add** (menunamen verschillen per versie), registry
`ghcr.io`, je GitHub-gebruikersnaam en een token dat **alleen pakketten mag lezen** (`read:packages`). Dat token is een
geheim van jou in TrueNAS: nooit in een formulierveld van de app, in een manifest, in Git of in een log. Gedrag van
TrueNAS met GHCR-tokens: **NIET GEVALIDEERD (account/echte NAS)**. Beheerder van de repo: pakket publiek maken gaat via
`https://github.com/lvos04?tab=packages` → pakket → *Package settings* → *Change visibility* → **Public** (pas na de
scan uit besluit 3).

## 1. Twee datasets maken

**Datasets** → kies je pool → **Add Dataset**, twee keer, met *Dataset Preset* **Apps**:

| Dataset | Voor |
|---|---|
| `<pool>/<apps-map>/ai-server-manager` | Hub: ingebouwde database, `secrets/`, `backups/`, `audit/` (anker van het auditspoor) |
| `<pool>/<apps-map>/ai-server-manager-executor` | executor: eigen identiteit en vault (gescheiden van de Hub) |

**Direct daarna, bij elke dataset: Strip ACL (recursief) met eigenaar apps:apps (568).** Dit is de voorgeschreven weg.
**Datasets** → kies de dataset → *Permissions* → **Edit** → **Strip ACL**. Zet *User* en *Group* op `apps`, vink
*Apply User*, *Apply Group* en *Apply permissions recursively* aan en kies **Save**. Doe dit vóór de eerste start, en
ook bij een bestaande dataset die nog de ACL van de preset heeft (maak eerst een snapshot; geheimen, database en
koppelingen blijven staan).

Waarom: de preset *Apps* geeft group@ en builtin_users (545) Modify, en bij aclmode restricted weigert ZFS dat de app
die ACL zelf aanscherpt (EPERM). Na *Strip ACL* maakt de app bij de eerste start gebruiker `568` (apps) eigenaar van
zijn eigen submappen en zet hij `postgres/`, `secrets/` en `backups/` op `0700` en de geheimen op `0600`.

Elke app accepteert ook een NFSv4-ACL waarin alleen owner@, gebruiker 568 (apps), root en groep
builtin_administrators (544) meer dan attributen krijgen. Elke andere regel (group@, everyone@, builtin_users 545 of
een andere gebruiker of groep) maakt dat de app weigert. Hij stopt dan niet, maar **wacht op rechtenherstel**: de
status is *unhealthy*, de log noemt pad, eigenaar, modus, de regels die weg moeten, de errno en de herstelstap
"Strip ACL (recursief) op de dataset <naam> in TrueNAS", en de app controleert elke 30 s opnieuw. Na de Strip ACL gaat
hij zelf door; opnieuw starten is niet nodig. Bestaande geheimen worden nooit overschreven of weggegooid.

## 2. Formulier 1 — Hub (`ai-server-manager`)

**Apps** → **Discover Apps** → **Custom App**:

| Sectie | Veld | Waarde |
|---|---|---|
| Application Name | | `ai-server-manager` |
| Image Configuration | Repository | `ghcr.io/lvos04/ai-server-manager` |
| | Tag | De volledige tag uit de rij **Hub** in stap 0 |
| | Pull Policy | *Pull the image if it is not already present on host* |
| Container Configuration | Entrypoint / Command | **leeg laten** |
| | Timezone | je eigen tijdzone |
| | Environment Variables | **leeg laten** (geen wachtwoorden of geheimen in het formulier) |
| | Restart Policy | *Unless Stopped* |
| | Disable Builtin Healthcheck | **uit** (de image heeft een eigen healthcheck) |
| Security Context | Privileged | **uit** |
| | Capabilities | **geen** toevoegen |
| | Custom User | **uit** (de Hub regelt de rechten zelf en draait daarna als 568) |
| Network Configuration | Host Network | **uit** |
| | Ports → Add | Container Port `30400`, Host Port `30400` (of een andere vrije poort), Protocol TCP |
| Portal Configuration | Add | Name `Hub`, Protocol HTTP, Port `30400`, Path `/` (de web-UI) |
| Storage Configuration | Add → Type | **Host Path** |
| | Mount Path | `/appdata` |
| | Host Path | `/mnt/<pool>/<apps-map>/ai-server-manager` (dataset uit stap 1) |
| | Read Only | **uit** |
| GPU Configuration | | **geen** |
| Resources Configuration | CPUs / Memory | bv. 2 CPU / 1024 MiB (in de bouwomgeving gebruikte de Hub met web-UI in rust ±250 MiB; meet zelf) |

Wat er **niet** in staat (bewust): geen Docker-socket-mount, geen extra hostpaden, geen host network, geen
privileged-modus. Of het standaardformulier *no new privileges* kan zetten verschilt per versie (niet gecontroleerd op een
echte NAS); de image zet die vlag daarom zelf voor al zijn processen, direct nadat hij als root de eigenaar van
`/appdata` heeft geregeld (geldt ook voor de executor; de rooktest controleert `NoNewPrivs: 1` per proces).

**Install.** Open daarna **Apps → ai-server-manager → Logs**. Bij de eerste start staat daar een blok:

```
SETUPCODE (eenmalig, voor het eerste beheerdersaccount): XXXX-XXXX-XXXX
```

Open daarna de Hub in je browser: **Apps → ai-server-manager → Web UI** (of `http://<NAS-adres>:30400`, met de
hostpoort die je koos). De web-UI opent op **Eerste start** en legt daar ook uit waar de code staat:

1. Vul de setupcode uit de log in (staat hij er meer dan eens, dan geldt de onderste).
2. Kies een gebruikersnaam, eventueel een weergavenaam en een wachtwoord van minstens 12 tekens.
3. **Beheerder aanmaken** → je bent ingelogd en komt in de **onboarding** (besluiten D01–D18).

Code kwijt of verlopen (24 uur)? Herstart de app: er verschijnt een nieuwe code en de oude vervalt. Na de eerste
beheerder toont de Hub nooit meer een setupcode, ook niet na een herstart.

Alles gaat via die ene poort: de web-UI zet `/api/*`, `/connector/*`, `/healthz` en `/readyz` intern door naar de API,
die alleen binnen de container (127.0.0.1) luistert. Je hoeft dus geen tweede poort open te zetten.

> **HTTPS en offline:** de Hub werkt gewoon via `http://<NAS-adres>:30400`. Browsers staan een offline-schil en
> "installeren als app" (PWA) alleen toe via HTTPS (of op `localhost`); via HTTP staat onder **Instellingen → Over de
> Hub** daarom eerlijk "Offline-schil: niet actief". HTTPS volgt met besluit D17.

## 3. Formulier 2 — executor (`ai-server-manager-executor`)

| Sectie | Veld | Waarde |
|---|---|---|
| Application Name | | `ai-server-manager-executor` |
| Image Configuration | Repository | `ghcr.io/lvos04/ai-server-manager-executor` |
| | Tag | De volledige tag uit de rij **Executor** in stap 0 |
| | Pull Policy | *Pull the image if it is not already present on host* |
| Container Configuration | Entrypoint / Command / Environment Variables | **leeg laten** |
| | Timezone | je eigen tijdzone |
| | Restart Policy | *Unless Stopped* |
| Security Context | Privileged | **uit** · Capabilities: **geen** · Custom User: **uit** |
| Network Configuration | Host Network | **uit** |
| | Ports → Add | Container Port `30410`, Host Port `30410`, Protocol TCP |
| Portal Configuration | Add | Name `Executor`, Protocol HTTP, Port `30410`, Path `/` |
| Storage Configuration | Add → Type | **Host Path** |
| | Mount Path | `/appdata` |
| | Host Path | `/mnt/<pool>/<apps-map>/ai-server-manager-executor` (eigen dataset, **niet** die van de Hub) |

**Install.** De statuspagina `http://<NAS-adres>:30410` toont **"nog niet gekoppeld"**. De executor voert **niets**
uit zolang hij niet gekoppeld is en geen TrueNAS-sleutel met schrijfrechten heeft. Er zijn geen omgevingsvariabelen
nodig: de executor koppelt nooit met een `HUB_ENROLLMENT_TOKEN`, alleen met een koppelcode op zijn eigen statuspagina
(contract 1.3 §3.9).

**Koppelen met de Hub (eenmalig):**

1. Maak in de Hub een **koppelcode voor `ai-server-manager-executor`** (30 minuten geldig) op de pagina **Executor
   installeren en koppelen** (Onboarding → *Uitleg executor*) met **Koppelcode voor de executor maken** (alleen een
   beheerder). De Hub toont daarbij de **Hub-vingerafdruk** (`XXXX-XXXX-XXXX-XXXX`).
2. Open de statuspagina van de executor en vul **Hub-adres** (`http://<NAS-adres>:<hostpoort van de Hub>`),
   **koppelcode** en **Hub-vingerafdruk** in → **Koppelen**. De executor controleert de vingerafdruk zelf; klopt die
   niet, dan slaat hij niets op.
3. Daarna toont de statuspagina "gekoppeld", het Hub-adres en dezelfde vingerafdruk. Het koppelformulier verdwijnt.

**TrueNAS-sleutel met schrijfrechten (eenmalig, op dezelfde pagina):**

1. Maak in TrueNAS een **aparte gebruiker voor de executor** met een rol die apps én snapshots mag wijzigen
   (`FULL_ADMIN`, of `APPS_WRITE` samen met `SNAPSHOT_WRITE`; rolnamen NIET GEVALIDEERD op een echte NAS), en daarvoor
   een **API-key** (Credentials → API Keys; menunamen verschillen per versie). Gebruik **niet** de alleen-lezen-key van
   de Hub: die weigert de executor (`schrijfrechten_ontbreken`). Een key die alleen apps of alleen snapshots mag
   wijzigen, weigert hij ook (`schrijfrechten_onvolledig`).
2. Open de statuspagina via het **IP-adres van de NAS** en plak de sleutel. De executor toont eerst alleen het
   **NAS-adres** en de **SHA-256-vingerafdruk van het TrueNAS-certificaat**; de sleutel is dan nog niet verstuurd.
   Vergelijk de vingerafdruk teken voor teken met wat je browser toont bij het slotje van de TrueNAS-web-UI.
3. Klopt hij, plak dan dezelfde sleutel opnieuw en bevestig (binnen 15 minuten). De executor test de sleutel live,
   bewaart hem versleuteld in `/appdata/secrets` en toont daarna alleen de laatste 4 tekens. De Hub ziet deze sleutel
   nooit.
4. Luistert de TrueNAS-API op een ander adres dan de executorpagina, zet dan bij **Environment Variables**
   `EXECUTOR_TRUENAS_HOST` (en zo nodig `EXECUTOR_TRUENAS_PORT`). Alleen dan; standaard is er geen variabele nodig.

Adres en certificaat liggen daarna vast. **Sleutel vervangen**, **Ontkoppelen van de Hub** en het **vrijgeven** van een
gestopte executor (na een afwijking) doe je op dezelfde pagina onder "Ontkoppelen of sleutel vervangen", telkens met de
huidige sleutel. Vrijgeven = de huidige sleutel invullen, "Nieuwe sleutel" leeg laten en "Sleutel vervangen" kiezen.
Alleen de sleutel die nu in de executor staat telt als bewijs; een andere key, ook een geldige, weigert hij
(`sleutel_niet_huidig`). Bewaar die key dus veilig. Trek je hem in TrueNAS in voordat je hem op deze pagina hebt
vervangen, dan kan beheer hier niet meer: volg dan **Nieuwe datamap** onder "Herstel".

Vanaf dat moment voert de executor alleen uit wat de Hub ondertekend aanlevert en wat op de vaste lijst in de image
staat (apps starten/stoppen/herstarten, installeren, bijwerken, terugzetten, verwijderen zonder data, snapshots). Hij
controleert alles zelf opnieuw en leest na elke wijziging terug of het klopt. Sim-getest tegen de echte Hub-API en een
nagebouwde TrueNAS-API in de bouwomgeving; op een echte NAS **NIET GEVALIDEERD**.

## 4. Alleen-lezen-koppeling met TrueNAS (in de Hub-web-UI)

**Onboarding → TrueNAS koppelen (alleen-lezen)**. De pagina loopt de stappen met je door:

1. **NAS-adres (besluit D03):** het adres waarmee jij de TrueNAS-web-UI opent, zonder `https://` en zonder pad, en
   alleen als het afwijkt de HTTPS-poort. De Hub neemt nooit zelf een adres aan.
2. **Alleen-lezen-gebruiker en API-key:** maak in TrueNAS een aparte gebruiker met alleen de rol **Read-only
   Administrator** (`READONLY_ADMIN`) en daarvoor een **API-key** (Credentials → API Keys; menunamen verschillen per
   versie). Plak de key in de Hub. Hij wordt versleuteld bewaard; de Hub toont daarna alleen de laatste 4 tekens.
3. **Verbinding testen.** Gebruikt TrueNAS een zelfondertekend certificaat, dan toont de Hub de **SHA-256-vingerafdruk**.
   Vergelijk die teken voor teken met wat je browser toont bij het slotje van de TrueNAS-web-UI (of Credentials →
   Certificates) en bevestig alleen als hij exact gelijk is. Pas daarna verstuurt de Hub de key.
4. Een key met schrijfrechten wordt geweigerd (`key_too_privileged`); een onbekende of ingetrokken key geeft een
   gerichte melding met advies (`auth_failed`).
5. **Inventaris ophalen en meten:** daarna haal je de inventaris op (Server) en laat je D01, D03, D06 en D07 alleen-lezen
   meten. D02 kies je zelf uit de gemeten pools en datasets.

De executor (formulier 2) koppel je met een koppelcode zoals in stap 3; daar vul je ook zijn eigen TrueNAS-sleutel
met schrijfrechten in. De Hub houdt alleen de alleen-lezen-key.

## 5. Wijzigingen laten uitvoeren (voorstel → goedkeuring → uitvoering)

Elke wijziging op de NAS loopt via één weg: een **voorstel** in de Hub, een vaste **risicoklasse** uit het beleid in de
image (R0–R3; niemand kan die klasse zelf kiezen), bij R2/R3 een **goedkeuring door een beheerder** voor precies de
getoonde wijziging (15 minuten geldig, één keer bruikbaar), en dan de **executor**. Verandert de app tussen bekijken en
uitvoeren, dan vervalt de goedkeuring en volgt een nieuwe preview.

- **Altijd geweigerd:** shell- of root-opdrachten, verwijderen van datasets, pools of media, alles met de boiler, en
  elke wijziging aan Emby. Emby wordt herkend aan de appnaam, de catalogusapp en de image. Van een gestopte Custom App
  toont TrueNAS geen image; dan is niet uit te sluiten dat het Emby, MediaGuard of de mediaserver is, en weigert het
  platform elke actie op die app (`doel_niet_herkenbaar`), ook met goedkeuring.
- **Een Custom App stoppen vraagt altijd een goedkeuring (R2)** en gebeurt nooit automatisch, ook niet op voorstel
  van de AI of via een runbook. Elke app die het platform installeert, is een Custom App, en na het stoppen kan het
  platform zo'n app niet meer starten (zie hierboven). De preview zegt dat eerlijk: weer starten kan daarna alleen in
  de TrueNAS-web-UI (Apps). Een catalogusapp stoppen en starten blijft R1.
- **Geblokkeerd tot het is opgelost:** pool niet gezond of onbekend, back-up niet groen, executor niet gekoppeld,
  noodstop aan. Zo'n blokkade is niet weg te klikken, ook niet door een beheerder.
- **Verwijderen van een app** haalt alleen de containers weg; datasets en data blijven staan.
- **Bijwerken en terugzetten** vragen een geverifieerd herstelpunt van de app: maak eerst via het platform een
  snapshot (`zfs.snapshot.create`, recursief) van de dataset met de appdata. Hub en executor gebruiken alleen hun
  eigen snapshot van het laatste uur, van na de vorige wijziging van de app, die alle opslag van de app dekt;
  anders weigeren ze (`backup_checkpoint_ontbreekt`, bij de executor `checkpoint_*`). Meldt een update een
  databasemigratie (`upgrade.migrations`), dan kan alleen de image terugzetten niet meer
  (`database_herstel_vereist`): image en database horen samen terug, via de eigenaar.
- **Noodstop:** een beheerder legt alle uitvoering in één keer stil.

De schermen hiervoor in de Hub-UI zijn nog niet gebouwd. Tot die er zijn, is dit voor een gebruiker nog niet te
bedienen: de API bestaat al, maar elke wijzigende aanroep vraagt naast de aanmelding de header `X-CSRF-Token`, en die
stuurt de API-documentatie van de Hub (`/api/docs`) niet mee.

## Updaten en terugdraaien

- **Updaten:** app → **Edit** → Tag naar de nieuwe `<versie>@sha256:<digest>` (of alleen de versie, zie stap 0) →
  **Update**. Zijn er databasewijzigingen, dan maakt de Hub bij
  de start eerst een geverifieerde back-up (`/appdata/backups`, *pre-upgrade*). Direct vóór de migratie controleert
  de Hub de export-ID uit deze opstartbeurt, de inhoudsopgave, SHA-256 en de bijbehorende herstelbestanden.
  Bij een ontbrekend of ongeldig bewijs stopt de upgrade. De automatische retentie geldt alleen voor geplande
  en handmatige exports. Pre-upgrade-exports blijven apart bewaard, ook na een volgende upgrade of een fout.
  Bewaar het vorige herstelpunt minstens tot de migratie is gelukt én er een nieuwere geverifieerde
  pre-upgrade-export beschikbaar is. Zie het platformcontract §2.2 voor terugval na een schemawijziging. Een
  mislukte migratie laat de oude database ongemoeid. Een ZFS-snapshot vooraf blijft verstandig.
  De migratie van historische actiepreviews maskeert geheime waarden in de Hub-database en behoudt de
  goedkeuringshashes. De pre-upgrade-export bevat de oorspronkelijke gegevens. Houd deze export afgeschermd zoals
  andere Hub-back-ups en gebruik het herstelpunt bij terugval.
- **Terugdraaien:** een Custom App heeft geen catalogusversies: TrueNAS' *Roll Back* werkt hier niet voor een andere
  image-tag (contract 1.3 §2.2, NIET GEVALIDEERD op een echte NAS). Terugdraaien = **Edit** → de vorige tag (met
  digest) weer invullen → **Update**, alleen naar een tag met hetzelfde databaseschema; anders eerst de
  back-up/snapshot van vóór de update terugzetten (tag-only rollback is niet veilig bij schemawijzigingen).

## Herstel

Dit deel hoort bij de **executor**. Zijn statuspagina verwijst hiernaar bij twee codes. In beide gevallen voert de
executor niets uit en zet hij het bestand nooit zelf terug (fail-closed).

| Code op de statuspagina | Bestand | Wat er onleesbaar is |
|---|---|---|
| `koppelstatus_onleesbaar` | `/appdata/secrets/hub-link.json` | de koppeling met de Hub; de executor vertrouwt de Hub dan niet |
| `sleutelopslag_onleesbaar` | `/appdata/secrets/naslink.json` | de opgeslagen TrueNAS-koppeling: NAS-adres, certificaat en schrijfsleutel |

Onleesbaar is: kapotte of onvolledige inhoud, een andere hoofdversie, een symlink, een andere eigenaar dan de executor
zelf (gebruiker 568), schrijfrechten voor iedereen, of rechten voor groep of anderen (alleen `0600` is goed). Op een
dataset met NFSv4-ACL (TrueNAS-preset *Apps*) mogen alleen owner@, gebruiker 568, root en groep builtin_administrators
meer dan attributen lezen. Een te ruime ACL (zoals builtin_users met Modify uit de preset) probeert de executor terug
te zetten naar de ACL van *Strip ACL* met `0600`; bij aclmode restricted weigert ZFS dat (EPERM). Dan is het bestand
onleesbaar en noemt de log van de executor het pad, de eigenaar, de modus, de regels die weg moeten en de herstelstap:
*Strip ACL* (recursief) op de dataset, zie stap 1. Bij `sleutelopslag_onleesbaar` ook: een
`/appdata/secrets/vault.key` die de opgeslagen sleutel niet opent (bijvoorbeeld omdat `vault.key` weg was en de executor
bij de start een nieuwe maakte).

**Eerst: stop en start de app** (Apps → `ai-server-manager-executor`). Is de eigenaar van de map `/appdata/secrets`
veranderd, dan maakt de executor bij de start die map en de bestanden erin weer van gebruiker 568 en is de melding weg.
Andere oorzaken herstelt een herstart niet; ga dan hieronder verder.

**Koppelbestand onleesbaar (`koppelstatus_onleesbaar`), met een ingestelde schrijfsleutel.** De statuspagina toont dan
het blok **Ontkoppelen of sleutel vervangen**.

1. Vul daar de huidige TrueNAS-API-sleutel met schrijfrechten in, laat **Nieuwe sleutel** leeg en kies **Ontkoppelen
   van de Hub**. De executor test de sleutel eerst live tegen het vastgelegde NAS-adres en certificaat en wist pas
   daarna de schrijfsleutel en de koppeling. Het onleesbare koppelbestand blijft bewaard als
   `/appdata/secrets/hub-link.json.onleesbaar-<UTC-tijd>`. NAS-adres, certificaat en journaal blijven bewaard.
2. Het koppelformulier komt terug. Maak in de Hub een nieuwe koppelcode op de pagina **Executor installeren en
   koppelen** (Onboarding → *Uitleg executor*) met **Koppelcode voor de executor maken** (alleen een beheerder), en
   koppel zoals in stap 3, "Koppelen met de Hub", punt 2 en 3. In de Hub hoef je vooraf niets te ontkoppelen.
3. Controleer op de statuspagina dat het adres en de vingerafdruk van de Hub die van jouw Hub zijn (zie de Hub-UI).
   Vul daarna de TrueNAS-API-sleutel met schrijfrechten opnieuw in. De executor test hem in één stap tegen het
   vastgelegde NAS-adres en certificaat. Tot dan voert hij niets uit. Staat er een andere Hub, vul de sleutel dan niet
   in en volg **Nieuwe datamap** hieronder.

Meldt de executor bij punt 1 `certificaat_gewijzigd` (het certificaat van TrueNAS is veranderd sinds het vastleggen),
dan kan het niet op de statuspagina: volg **Nieuwe datamap** hieronder.

**Koppelbestand onleesbaar, zonder schrijfsleutel** (vanaf executor 0.1.1). De statuspagina toont het blok
**Koppelbestand resetten**. Typ `RESETTEN` en kies **Koppelbestand resetten**. Het onleesbare bestand blijft bewaard
als `/appdata/secrets/hub-link.json.onleesbaar-<UTC-tijd>` en de executor is weer *nog niet gekoppeld*: er wordt geen
sleutel en geen vertrouwen van de oude koppeling overgenomen. Koppel daarna opnieuw zoals in stap 3 en controleer het
adres en de vingerafdruk van de Hub. Het blok staat er alleen zolang er geen schrijfsleutel is opgeslagen: met een
sleutel zou resetten zonder bewijs die sleutel aan een andere Hub op het netwerk geven. Bij een onleesbare
sleutelopslag ontbreekt het blok ook; volg dan **Nieuwe datamap**.

**Sleutelopslag onleesbaar (`sleutelopslag_onleesbaar`), met of zonder eerder ingestelde schrijfsleutel.** De
statuspagina toont dan geen sleutelformulier en geen blok **Ontkoppelen of sleutel vervangen**, en de executor
overschrijft de onleesbare opslag nooit. Ook met de sleutel bij de hand kan het dus niet op de statuspagina. Volg
**Nieuwe datamap**.

**Huidige sleutel in TrueNAS ingetrokken (of zonder rechten).** Beheer op de statuspagina vraagt de sleutel die nu in de
executor staat, live getest bij TrueNAS; TrueNAS weigert hem dan (`sleutel_geweigerd`, `schrijfrechten_ontbreken` of
`schrijfrechten_onvolledig`). Een andere key telt niet als bewijs. Volg **Nieuwe datamap** en stel daarna de nieuwe key
in.

**Opslag niet schrijfbaar (`sleutelopslag_niet_schrijfbaar`).** De executor kon niet schrijven in `/appdata/secrets`
(schijf vol, rechten). Los de opslag op (zie "Eerst: stop en start de app" hierboven) en laad de pagina opnieuw.

**Nieuwe datamap** (alles in de TrueNAS-web-UI, geen terminal):

1. Maak een nieuwe dataset voor de executor, zoals in stap 1 (*Dataset Preset* **Apps**).
2. **Apps → `ai-server-manager-executor` → Edit** → *Storage Configuration*: zet **Host Path** op de nieuwe dataset;
   *Mount Path* blijft `/appdata`. Kies **Update**.
3. Bij de start maakt de executor een nieuwe eigen identiteit en `vault.key`, en de statuspagina toont weer het
   koppelformulier. Koppel opnieuw met een nieuwe koppelcode (zoals hierboven) en stel daarna de TrueNAS-sleutel met
   schrijfrechten opnieuw in, met de controle van de vingerafdruk (stap 3).
4. De oude dataset gebruikt de executor niet meer; hij blijft ongewijzigd staan. De nieuwe datamap begint met een leeg
   journaal, dus ook zonder een eerdere stop na een afwijking. Stond de executor op **Gestopt**, bekijk dan eerst in de
   Hub het incident onder **Problemen**, voordat je de schrijfsleutel opnieuw instelt.

Weet je niet hoe de sleutelopslag onleesbaar werd, maak dan in TrueNAS een nieuwe API-key voor de executorgebruiker en
trek de oude in (Credentials → API Keys): de oude sleutel staat versleuteld in de oude dataset, samen met de
`vault.key` die hem ontsluit.

> **Verificatiestatus:** het herstel met de sleutel (kapot koppelbestand → **Ontkoppelen van de Hub** → het
> koppelformulier komt terug) is Sim-getest tegen een nagebouwde TrueNAS-API. Herstarten, een nieuwe dataset en het
> wijzigen van Host Path in de TrueNAS-web-UI zijn **NIET GEVALIDEERD (echte NAS)**.

## Problemen

| Melding in de app-log | Oplossing |
|---|---|
| `FOUT: /appdata bestaat niet` | De Storage-regel ontbreekt of Mount Path is niet exact `/appdata`. |
| `FOUT: geen schrijfrechten op /appdata/...` | *Custom User* staat aan met een andere gebruiker: zet het uit, of geef 568 schrijfrechten. |
| `FOUT: Rechtencontrole voor postgres, secrets of backups mislukt`, `Bestaand geheim ... kan niet veilig worden gelezen` of `De NFSv4-ACL geeft anderen toegang en aanscherpen mislukte (Operation not permitted, errno EPERM)` (Hub of executor), gevolgd door `wacht op rechtenherstel` | De ACL van de preset *Apps* staat nog op de dataset. De melding noemt het pad, de gevonden eigenaar en modus en de regels die weg moeten (`Weg moeten: ...`). Kies in TrueNAS **Strip ACL** (recursief) op de genoemde dataset met eigenaar apps:apps, zoals in stap 1. De app is intussen *unhealthy*, controleert elke 30 s opnieuw en gaat daarna zelf door; geheimen niet wijzigen of verwijderen. |
| `AI-runner niet gestart` | De container draait niet als root (Custom User aan). Geen probleem in deze versie: AI staat uit. |
| Browser toont "De Hub-API is (nog) niet bereikbaar" | De app start nog op (database/migraties); wacht tot de app *Running/healthy* is. Blijft het, kijk in de Logs. |
| Web-UI meldt "Offline-schil: niet actief" | Verwacht via `http://`: offline gebruik en installeren als app vereisen HTTPS (volgt met D17). |
| `oude postmaster.pid ... verwijderd` | Geen fout: de vorige stop was onverwacht (stroom/kill). |
| Poort bezet bij opslaan | Kies een andere vrije **Host Port**; de Container Port blijft `30400` / `30410`. |
| Image kan niet worden opgehaald | Controleer de repository, tag en digest van de gekozen app in stap 0. Controleer bij een privépakket ook de registry-login. |
| Formulier weigert de tag met `@sha256:` | Vul alleen de exacte versie in (stap 0); de digest-readback blijft de controle. |

## Niet doen

- Geen *Install via YAML*, geen `custom_compose_config`, geen compose-bestand (compose in `deploy/dev/` is alleen voor
  ontwikkeling en CI).
- Geen zwevende tags, geen privileged-modus, geen Docker-socket, geen wachtwoorden in Environment Variables.
