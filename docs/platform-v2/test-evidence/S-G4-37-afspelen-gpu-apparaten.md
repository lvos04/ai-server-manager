# S-G4-37 · Hub-kaarten Afspelen en GPU-banen en het scherm Apparaten (Jelly Leon)

**B03-069 (deel Hub-weergave) · JLT-48 (deel Hub) · Bezig · Sim-getest · niveau N4.** De proef gebruikte de Hub met een
tijdelijke PostgreSQL-database, een lokale plugin-simulator en voor de browser een nagebootste adapterlijst en leesroutes.
Niets tegen een echte NAS, Emby of account; geen migratie en geen schrijfroute erbij.
**GPU-waarden met echte hardware NIET GEVALIDEERD (hardware)** en tegen de echte plugin **NIET GEVALIDEERD (echte NAS)**.

## Wat er is

- Contract: de adapter volgt `DeviceItem`, `PlaybackStatsItem` en `GpuLaneItem` van de plugin. `playback_stats` geeft alleen
  een venster van 24 uur per apparaatklasse en rol; `device_class`, `role`, `window`, `topologie` en `stand` zijn vaste woorden
  (strikte allowlist in API en web), de GPU-baan-ID's zijn `a310_class`, `uhd770_class`, `gpu` en `cpu`.
  Mislukte starts en momenten "GPU's vol" over 7 dagen worden niet geleverd: de kaart toont "niet aangeleverd", nooit 0.
- Web: kaart *Jelly Leon · Afspelen* (H1), kaart *GPU-banen (Jelly Leon)* (H2) en het scherm *Apparaten (Jelly Leon)* op
  `/media/apparaten` (H3, `ResponsiveList`); geen nieuw hoofdpunt in `nav.ts`. Alleen lezen.

## Negatieve proeven

| Rij | Proef |
|---|---|
| (a) niet gekoppeld of onbekend is nooit groen | `tests/unit/afspelen.test.tsx` (409, tegenstrijdig antwoord, geen enkele gemeten baan), `e2e/38-jelly-kaarten.spec.ts`; Peil-review `media-jelly-*` en `media-apparaten-onbekend` |
| (b) een kind ziet niets | `test_apparaten_afspelen_en_gpubanen_vaste_woorden_en_nooit_group_by` (403 op `device`, `playback_stats`, `gpu_lane`); `e2e/90-afsluiting.spec.ts` (kind-403 op `/media/apparaten` en 403 op de drie routes) |
| (c) nooit `group_by=device`; een 403 toont fout, niet leeg | zelfde integratietest (geen `group_by` in enig verzoek aan de plugin, ook niet als de beller het meegeeft; 403 blijft 403); `afspelen.test.tsx` en `e2e/37-afspelen-apparaten.spec.ts` (fout met `trace_id`, niet leeg) |
| (d) een ongemeten baan wordt nooit als gemeten getoond | `afspelen.test.tsx` (capaciteit of MediaGuard null, of stand ok/full zonder capaciteit: ongemeten), `e2e/37-afspelen-apparaten.spec.ts` |
| (e) een gewone gebruiker ziet geen deeplink op H3 | `afspelen.test.tsx` (viewer, operator en kind: geen link en geen adres; ook geen link bij een http-adres), `e2e/37-afspelen-apparaten.spec.ts` (beheerder: https, `noopener noreferrer`) |

## Niet gecontroleerd

Echte plugin, NAS, GPU-hardware en MediaGuard. Een e2e-proef met een viewer-sessie op `/media/apparaten` is er niet; die rij
staat alleen in de eenheidstest. Het aandeel hardware, de GPU-bezetting en de aantallen zijn alleen met nagebootste data gezien.
