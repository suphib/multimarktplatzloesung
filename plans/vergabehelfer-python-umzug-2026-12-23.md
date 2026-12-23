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

## Gebaut und live seit 23.12.2026
- Suphi: Entwurf passt, Test kostenlos (drei Monate, endet von selbst). Ordner `vergabehelfer/`, Betrieb siehe README dort.
- Flask und SQLite statt FastAPI und PostgreSQL: gleiches Muster wie der Formulardienst, weniger Betrieb.
- Wertgrenze an der amtlichen Übersicht des StMI bestätigt (Stand 01.01.2026).
- Prüfung über Codex: 20 Befunde, die belegten behoben (u. a. Absturz bei neuem Einkauf, gleichzeitige Änderungen,
  überholte Begründung, Sicherung). 29 Tests grün, Klickprobe bis zum erneut geöffneten Vermerk.
- Bewusst offen: gemeinsame Tagesgrenze von 40 Anmeldecodes; Fundstelle des ausgelesenen Preises wird nicht angezeigt.
- Alte Container auf 194.117.224.100 laufen als Rückweg weiter.

## Offen
- Vereinbarung zur Auftragsverarbeitung mit der Gemeinde: nötig vor dem ersten echten Einkauf, noch kein Text vorhanden.
- DNS bei All-Inkl auf 194.117.224.135 (Suphi), danach Weiterleitung und alte Container abbauen.
- dlr-demo.wp-workers.de: behalten oder abschalten (Suphi).
- Sicherung zusätzlich auf einen zweiten Server.
