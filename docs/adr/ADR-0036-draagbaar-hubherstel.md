# ADR-0036 — Hub-identiteit bij een verhuizing

Aangenomen op 28 november 2026 voor B01-012 en EX50, op besluit van de gebruiker.

## Besluit

De draagbare bundel neemt de identiteitssleutel, de JWT-ondertekeningssleutel en de policy-ondertekeningssleutel van de Hub versleuteld mee. De beheerder geeft bij export de wachtzin op en bewaart die zelf. Na herstel toont de Hub dezelfde sleutelset-vingerafdruk als op de bron. Contract §4.5 legt dit ook vast voor diensten die de Hub vertrouwen.

Een dienst of adapter krijgt op de doelhost de status **opnieuw koppelen nodig**. Het logische app-ID verbindt de registratie met de catalogus. De beheerder voert het doeladres opnieuw in en geeft iedere koppeling afzonderlijk vrij via enrollment of de adapterinstellingen. Oude diensttokens, koppelcodes, privésessies en rechten op credentialafgifte worden niet geactiveerd.

Het herstel betreft de eigen administratie van de Hub. De brondatabase en de diensten blijven beschikbaar. De databases met kijkgeschiedenis en MediaGuard-voortgang vallen onder ADR-0020.
