# Excel-bijwerker

`update_excel.py` werkt `docs/platform-v2/08_EXCEL/TrueNAS_V2_Uitvoering_en_Afvinken.xlsx` bij. Het werkt op XML-niveau,
zodat opmaak, stijlen, tabellen, dropdowns, voorwaardelijke opmaak en de databar op 'Appoverzicht' blijven. Een onderdeel
van het werkboek dat inhoudelijk niet verandert, blijft byte voor byte gelijk.

Het hulpmiddel kan vier dingen, in één run of apart:

| Optie | Wat | Blad |
|---|---|---|
| `--werkpakketten RIJEN.json …` | rijen in het formaat van `08_EXCEL/tasks.json` toevoegen. Een **bestaand ID** wordt inhoudelijk vervangen (bijv. de uitgebreide B03-004/005/007/009/010/013); status, bewijs en de kolommen *Validatie*, *Blokkade / opmerking* en *Bijgewerkt* blijven staan. Nieuwe rijen komen op ID-volgorde binnen hun reeks (B03-014 na B03-013), een nieuwe reeks achteraan. Startstatus: `--status-werkpakketten` (standaard *Niet gestart*). | Werkpakketten |
| `--testen TESTEN.json …` + `--testmeta EXCEL_TAKEN_PER_REPO.json` + `--testdocument DOC` | testrijen in het formaat van `08_EXCEL/e2e_cases.json` (`[ID, scenario, uitvoeren, verwacht resultaat]`) toevoegen. Prioriteit en startstatus per rij komen uit `per_test.<ID>.prioriteit`/`.startstatus`. Een rij die *Geblokkeerd* start, krijgt in *Validatie* de NIET GEVALIDEERD-labels uit de eigen tekst. | Testmatrix |
| `--fasen FASEN.json` | faserijen `{"id", "beschrijving", "go_nogo", "status", "na"}` toevoegen, bijv. P4-0 met `"na": "P3"` (tussen P3 en P4). Het fasenblok op het Dashboard groeit mee, inclusief de samengevoegde cel ernaast. | Fasen |
| `--evidence …` / `--program …` | alle `docs/platform-v2/EVIDENCE.json`-bestanden samenvoegen (zoals voorheen). `JLT-…` en `EX…` gaan naar de Testmatrix, `D01`–`D18` naar Besluiten, `P0`…`P6` en `P4-0` naar Fasen, de rest naar Werkpakketten. | alle |

Bij het invoegen groeien mee, zoals Excel dat bij "rij invoegen" doet: het tabelbereik (`ref`), de dropdowns
(`dataValidations`), de voorwaardelijke opmaak, samengevoegde cellen en de formules op andere bladen (Dashboard en
Appoverzicht tellen dus ook de nieuwe rijen). Daarna worden de opgeslagen formuleresultaten opnieuw berekend
(COUNTA, COUNTIF, COUNTIFS, IFERROR, + − × ÷ en celverwijzingen), zodat de cijfers ook kloppen in een programma dat niet zelf
herberekent. Een onbekende formule blijft ongewijzigd (met een waarschuwing).

**Regels.** Het hulpmiddel zet nooit *Gereed* of *Geslaagd*. Bewijs met zo'n status wordt *Bezig* (met waarschuwing); een
nieuwe rij of faserij met zo'n (start)status wordt geweigerd: exitcode 2 en er wordt niets geschreven. Bij meerdere bronnen
voor één ID wint de voorzichtigste status. Dezelfde invoer twee keer verwerken verandert de tweede keer niets
(idempotent). Bij een wijziging in het origineel komt er een `.xlsx.bak` naast; verwijder die na controle.

De kolom *Afgevinkt* in *Appoverzicht* telt de taken die de gebruiker handmatig heeft geaccepteerd. Een letterlijke eindstatus in een vrij EVIDENCE-veld stopt de verwerking. De foutmelding noemt het ID en de veldnaam van de aan te passen bronregel.

## Afvinken door de gebruiker

Besluit van de gebruiker van 2026-11-23 (zie `docs/platform-v2/OVERDRACHT/STATUS.md`, kop "Besluiten van de gebruiker
(2026-11-23)").

- **Wie mag afvinken:** alleen de gebruiker, zelf in de Excel, door in de statuscel *Gereed* (Werkpakketten, Fasen) of
  *Geslaagd* (Testmatrix) te kiezen. Een agent doet dat nooit, ook niet op verzoek, en zet het ook nooit in een
  `EVIDENCE.json`. Het hulpmiddel zet zelf nooit *Gereed* of *Geslaagd* (zie **Regels**).
- **Wat het hulpmiddel ermee doet:** staat in de statuscel van een rij al *Gereed* of *Geslaagd* uit de keuzelijst van
  dat blad als letterlijke waarde (ook met gedeeltelijke opmaak), dan laat `--evidence` die cel staan. Een formule in de
  statuscel telt nooit als keuze, ook niet als haar resultaat *Gereed* is: bewijs overschrijft haar, en de herberekening
  schrijft *Gereed*/*Geslaagd* nooit als resultaat in een statuscel (met een waarschuwing). Bewijs, *Validatie*, *Blokkade / opmerking* en *Bijgewerkt* worden wel
  bijgewerkt. De rij komt in de lijst `handmatig_afgevinkt` van de JSON-uitvoer (`id`, `blad`, `status`); het aantal
  staat in `bijgewerkt_per_blad.handmatig_afgevinkt`. Meldt het bewijs voor zo'n rij *Geblokkeerd* of *Mislukt*, dan
  volgt een waarschuwing (tegenstrijdig): het vinkje wordt niet aangepast, de gebruiker beoordeelt het zelf.
- **Niet beschermd:** een waarde buiten de keuzelijst van het blad (bijvoorbeeld *Klaar*, of *Geslaagd* op
  Werkpakketten) en elke andere status; die krijgen gewoon de status uit het bewijs. Een rij zonder handmatig vinkje
  krijgt nooit *Gereed*/*Geslaagd*, ook niet als het bewijs dat vraagt.

```bash
python3 -m venv /tmp/excel-venv && /tmp/excel-venv/bin/pip install -r tools/excel/requirements-test.txt
# B03 2.0: werkpakketten, testrijen en de faserij P4-0
/tmp/excel-venv/bin/python tools/excel/update_excel.py \
  --xlsx docs/platform-v2/08_EXCEL/TrueNAS_V2_Uitvoering_en_Afvinken.xlsx \
  --werkpakketten docs/platform-v2/08_EXCEL/b03/werkpakketten.json \
  --testen docs/platform-v2/08_EXCEL/b03/testen.json \
  --testmeta docs/platform-v2/08_EXCEL/b03/EXCEL_TAKEN_PER_REPO.json \
  --testdocument 02_BOUWPLANNEN/B03_UNIVERSELE_MEDIASERVER.md \
  --fasen docs/platform-v2/08_EXCEL/b03/fasen.json
# bewijs samenvoegen (alleen lezen in de andere repos)
/tmp/excel-venv/bin/python tools/excel/update_excel.py \
  --xlsx docs/platform-v2/08_EXCEL/TrueNAS_V2_Uitvoering_en_Afvinken.xlsx \
  --evidence ../*/docs/platform-v2/EVIDENCE.json --program docs/platform-v2/EVIDENCE_PROGRAMMA.json
```

`EVIDENCE_PROGRAMMA.json` (optioneel): `{"fasen":[{"id":"P0","status":"Bezig","validatie":"…","bewijs":"…"}],
"releases":[{"project":"my_house","gecontroleerde_stand":"0.2.0","peildatum":"…","commit":"…"}],
"instructies":[{"onderwerp":"…","instructie":"…"}]}`.

Het hulpmiddel sorteert de paden van `--evidence` onafhankelijk van de taalinstelling.
De JSON-uitvoer vermeldt onder `bewijsbronnen` het pad en de SHA-256 van ieder gelezen bewijsbestand in verwerkingsvolgorde.
Het optionele programmabewijs staat achteraan.

**Tests.** `python -m pytest -q tools/excel/tests` (CI-job `excel`): een klein, met de hand opgebouwd test-werkboek met
dezelfde onderdelen als de afvinklijst (rij-aantallen, tabel- en validatiebereiken, Dashboard-formules en fasenblok,
databar, byte-gelijke andere bladen, idempotentie, weigeren van *Gereed*/*Geslaagd*, handmatig afvinken laten staan, routering van bewijs) en een test op
de echte Excel in een tijdelijke kopie met de B03-invoer uit `docs/platform-v2/08_EXCEL/b03/`.

### Telling van de P3-dekking

De fasecontrole vergelijkt alle Excel-ID’s uit hoofdstuk 8. Sommige hebben hun bouw- of
acceptatiestap in een andere fase. Voer de volgende telling uit vanuit de repowortel
voor de slotregel van de werkboekcontrole.

```sh
python3 - <<'PY'
import re
from pathlib import Path

plan = Path("docs/platform-v2/OVERDRACHT/UITVOERINGSPLAN/STAPPEN_P3.md")
hoofdstuk = plan.read_text().split("### 8.1 Deel A", 1)[1]
patroon = r"^\| (B\d\d-\d{3}|EX\d\d|APP-\d\d|I\d\d-\d\d-\d\d) \|([^\n]*)"
rijen = re.findall(patroon, hoofdstuk, re.MULTILINE)
ids = {code for code, _ in rijen}
met_stap = {code for code, toelichting in rijen if re.search(r"\bS-P3-\d", toelichting)}
print(f"{len(ids)} Excel-ID’s, {len(met_stap)} met P3-stap.")
PY
```

### P2-fasecontrole op de peildatum

De P2-fasecommit is `0ead689eae0a1bf3ac67df1411e10e00fac69e0a`. Voor herhaling
van de fasecontrole staan de toen vastgelegde broncommits, runnummers en uitkomsten in
`tools/excel/bewijs/fase-p2-ci.tsv`. De regels komen uit tabel 1 van het dossier
S-P2-900. Een nieuwe run op dezelfde broncommit kan een ander nummer krijgen.
MediaGuard-run 55 staat in de meting. Run 56 begon na de fasecommit.

Maak de invoer van `fasecontrole.py` uit §6 van het dossier als volgt aan. Voer dit
vanuit een checkout met de tabel uit en gebruik een lege meetmap onder de ketenmap.

```sh
mkdir -p "$M/logs"
awk -F '\t' -v map="$M/logs" '
    NR > 1 {
        if (!gezien[$1]++) print $1, $2 > (map "/ophalen")
        print $3 "\t" $4 > (map "/ci-" $1)
    }
' tools/excel/bewijs/fase-p2-ci.tsv
```

Voer de oorspronkelijke fasecontrole met deze meetmap uit op de programmabewijzen en
de overdrachtsstatus uit de P2-fasecommit.
