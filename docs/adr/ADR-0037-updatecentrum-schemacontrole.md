# ADR-0037 — Updatecentrum: versiebewaking en schemacontrole bij terugzetten

Aangenomen voor S-P5-52 (B01-010, EX15, EX48).

## Besluit

Het overzicht en de controles zitten in de dienstlaag `hub.updatecentrum`; de routes onder `/api/v1/updatecentrum` roepen die alleen aan. Een plan voert niets uit: een voorstel loopt daarna via de gewone actieweg (voorstel, goedkeuring, executor van P2). Het risicobeleid (`policy/acties.yaml`, `policy/apps.yaml`) en de pre-update-gate blijven de bron; dit besluit voegt geen tweede beleid toe.

- **Bron.** De catalogus van `appstore-en-fork` zoals de Hub die al synchroniseert (`CatalogApp.appstore`). De Hub haalt niets van internet. Is de catalogus niet gelezen, dan is de stand `onbekend`, nooit `geen_updates`.
- **Afgekeurd (EX48).** Een versie met een ongeldig manifest, een entry die niet `valid` is of een versie die de catalogus als afgekeurd markeert, wordt niet aangeboden.
- **Per update.** Versieverschil, samenvatting, `schema_change` (`ja`, `nee`, `onbekend`), verwachte onderbreking en herkomst (image, digest, bron-commit, manifesthash). Alleen een expliciete boolean in het `upgrade`-blok van het manifest telt; al het andere is `onbekend`.
- **Terugzetten (EX15, harde eis).** Alleen de vorige tag is toegestaan als het manifest van de nu geïnstalleerde versie `migrations=false` én `tag_only_rollback_safe=true` meldt. Bij een nieuwer of onbekend schema weigert de dienst met 409 `terugzetten_alleen_tag_geweigerd` en staat het volledige herstelplan in het antwoord: dataset-snapshot, database-export en de beschikbare herstelpunten.
- **Herstelpunt en proefuitrol.** Een update zonder geverifieerd herstelpunt (status `geverifieerd`, geen reden, jonger dan het checkpointvenster) wordt geblokkeerd. Het plan noemt de proefuitrol en een gezondheidsvenster van 900 seconden; uitval daarbinnen levert een terugzetvoorstel met `automatisch_uitvoeren: false`.
- **Beschermde apps.** Elke plan-route toetst `policy/apps.yaml` (herkenning op naam, catalogusapp en image) in de dienst; Emby en de andere beschermde apps krijgen 403 met de beleidsreden, ook bij een directe aanroep.
- **Versies.** Vergelijking is numeriek op genormaliseerde versies (voorvoegsel `v`, `@digest` en hoofdletters weg). Alleen een aantoonbaar nieuwere catalogusversie is `update_beschikbaar`; gelijk of ouder is `geen_updates`, niet-vergelijkbaar is `onbekend`.
- **Beschermd of niet herkenbaar.** Ook een blokkade van de engine (`doel_niet_herkenbaar`) geeft 403 en `toegestaan: false`. Terugzetten toetst naast het manifest ook de eigen P2-migratieregistratie (EX15).
- **Vervolg (A3).** `_afgekeurd` toetst nu alleen `laatste_versie`. Komt er een versiekeuze, dan moet de toets per gekozen versie draaien.

## Gevolg en open punten

- De echte appstore levert het `upgrade`-blok en de wijzigingssamenvatting per versie nog niet in de entrylijst. Tot dat zo is blijft het schema `onbekend` en wordt alleen-tag-terugzetten geweigerd (de veilige kant). De Hub neemt de gegevens over zodra `latest_version.details` ze bevat.
- Het uitvalvoorstel is een beschrijving; het maakt zelf geen `ActionRequest`. Dat volgt met het scherm (S-P5-53).
- Niet gevalideerd: een echte update en een echt terugzetten op de NAS.
