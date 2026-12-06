# S-G4-36 · Hub-kaart Mediakwaliteit met problemen-inbox en bewijs

**B03-058 (deel Hub: kaart, inbox, bewijs) · JLT-38 (deel Hub-UI) · Bezig · Sim-getest · niveau N4.** De proef gebruikte de
Hub met een tijdelijke PostgreSQL-database, een lokale plugin-simulator en voor de browser een nagebootste adapterlijst en
leesroutes. Niets tegen een echte NAS, Emby of account; geen migratie en geen schrijfroute erbij.
**Hub-uitvoering via MediaGuard: Geblokkeerd (contract) tot Δ-CONTRACT-MG.** Tegen de echte plugin is dit **NIET GEVALIDEERD (echte NAS)**.

## Wat er is

- API: de projectie kent nu `quality_summary` (`files_known`, `validation`, `open`, `coverage`) en `quality_finding`
  (type, categorie, ernst, status, dekkingsniveau, reden, tijdvensters, verificatie, `has_evidence`, eerste en laatste
  keer gezien) met vaste woorden of codes. De bewijsroute accepteert het ondoorzichtige plugin-ID (`o_` + 32 hex) en
  projecteert alleen tijdvensters, meetwaarden (getallen), detector en verificatie; een titel, bestandsnaam, pad, beeld of
  logfragment weigert de Hub (`bron_privacyveld`). `detector.name` is een detectorcode en is daarvan vrijgesteld.
- Web: kaart *Mediakwaliteit* (H1), inbox met IncidentRij-stijl en bewijspaneel (H2) en de melding
  `capability_unavailable` met een https-link naar MediaGuard (H3). Geen enkele uitvoerende knop.

## Negatieve proeven

| Rij | Proef |
|---|---|
| (a) zonder pin Onbekend, nooit groen en nooit "0 problemen" | `tests/unit/mediakwaliteit.test.tsx`, `e2e/38-mediakwaliteit.spec.ts`; Peil-review `media-mediakwaliteit-zonder-pin` |
| (b) een kind ziet niets | `test_ontbrekende_pin_kind_en_doelbinding` (403 op items en bewijs); `e2e/90-afsluiting.spec.ts` (kind-403 en 403 op de drie routes) |
| (c) geen titel, bestandsnaam, pad of beeld in het bewijs, ook niet bij een nepserver die dat meestuurt | `test_kwaliteit_samenvatting_bevinding_en_bewijs_zonder_privacyvelden`, `test_bewijs_bevat_alleen_vensters_meetwaarden_en_detector`, unit- en e2e-proef (bewijs geweigerd) |
| (d) H3 stuurt geen verzoek naar MediaGuard of een schrijvende route | `e2e/38-mediakwaliteit.spec.ts` telt de verzoeken; unit: geen knop, geen formulier, geen `javascript:` of `http:` |

## Niet gecontroleerd

Echte plugin, NAS en MediaGuard. De modulestatus uit health is niet als aparte badge opgenomen: `quality_summary` bevat
geen worker of pauzereden, de versheid van de meting is de eerlijke maat.
