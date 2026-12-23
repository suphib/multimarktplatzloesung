# Vergabehelfer: Python und Umzug auf den FragLokal-Server

Auftrag Suphi 23.12.2026: Website und Produkt auf den FragLokal-Server, beides mit Python.
Entwurf: https://claude.ai/artifact/6NHe6PFHWJteBKZ2PQ1DgS (Bau erst nach Suphis Blick darauf)

## Erledigt 23.12.2026
- Verwaltung, Verwaltungs-API und API-Beschreibung auf app.procurement-ai.de und dlr-demo.wp-workers.de
  mit Kennwort gesperrt (Server 194.117.224.100, `/opt/casamanager/nginx`, Sicherung
  `/opt/backups/procurement-20261223`). Zugang lokal: `~/.config/procurement-ai/vorfuehrung-admin.txt`.
- Website ohne unbelegte Angaben live (35198fa). Rückweg: Image `procurement-website:vor-20261223`.
  Alte Seiten in `apps/website/archiv/`, ihre Adressen leiten mit 302 zur Startseite.
- Anfrageformular entfernt: Es speicherte nur und meldete niemandem. E-Mail und Telefon stehen da;
  anfrage@, info@, support@ nehmen Mails an (geprüft, nichts versandt).

## Bau
1. Ein Python-Programm (FastAPI, Vorlagen, PostgreSQL) für Website und Vergabehelfer, eigener Ordner
   und eigenes Netz auf 194.117.224.135. Vorhandenes dort (FragLokal, Schlaublatt, Vorschau) unberührt.
2. Anmeldung, getrennte Daten je Gemeinde, Einkäufe, Angebote, Begründung, Vermerk als PDF, tägliche Sicherung.
3. Anfrageformular über den zentralen Formulardienst. Schriften selbst ausliefern statt über Google.
4. Über der Wertgrenze darf es nicht zum Vermerk weitergehen (im Entwurf noch möglich).
   „Angebot hinzufügen“ ist im Entwurf ohne Funktion.
5. Wertgrenzen je Bundesland einstellbar mit Quelle und Gültigkeit; Start mit Bayern. Bayerische Regel
   vor dem Bau an der amtlichen Quelle prüfen (bisher nur cosinex-Blog, Stand 16.12.2026).
6. Datenschutzerklärung und AGB neu zum tatsächlichen Produkt.

## Umzug
Neue Fassung auf 135 prüfen, Zertifikate einrichten, dann die Domain-Einträge (bei All-Inkl) von
194.117.224.100 auf 194.117.224.135 ändern. Alte Container bleiben bis zur Abnahme als Rückweg.
dlr-demo.wp-workers.de gehört zur alten Vorführung und wird gesondert entschieden.

## Offen bei Suphi
- Entwurf ansehen, Preis für den Pilottest (Platzhalter auf der Startseite).
