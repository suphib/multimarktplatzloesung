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
- Alte Container auf 194.117.224.100 sind angehalten, Rückweg siehe unten.

## Offen
- Vereinbarung zur Auftragsverarbeitung: von Suphi am 23.12.2026 freigegeben, PDF in `docs/vertrag/`. Keine anwaltliche Prüfung. Versand und Unterschrift durch Suphi.
- Sicherung zusätzlich auf einen zweiten Server: braucht einen neuen Zugangsschlüssel zwischen den Servern, dafür fehlt Suphis Ja.
- DNS-Eintrag dlr-demo.wp-workers.de bei All-Inkl entfernen (Suphi).
- Anmeldung mit echt zugestelltem Code noch nicht erprobt.

## Erledigt am 23.12.2026 abends
- DNS: @, www, app zeigen auf 194.117.224.135 (TTL 7200), Zertifikat und Seiten dort geprüft.
- dlr-demo.wp-workers.de abgeschaltet (Antwort 410), Auftrag Suphi. Die fünf Container `procurement-*` sind angehalten, nicht gelöscht; Volumes und Images bestehen.
- Datenbankauszug und alte nginx-Datei: 194.117.224.100 `/opt/backups/procurement-20261223/vor-abschaltung`. Rückweg: Container starten, `dlr-demo.conf` zurücklegen, nginx neu laden.
- Image 20261223-3 live: `gemeinde.py` gibt Daten einer Gemeinde als ZIP heraus und löscht sie vollständig (Vereinbarung Ziffer 12). Gelöschtes wird in der Datenbank überschrieben. 30/30 Tests; live nur Ausgabe und abgelehnte Löschung geprüft.

## Erledigt am 24.12.2026 nachts
- Erste nächtliche Sicherung gelaufen (02:25 UTC), Datei geöffnet und mit `integrity_check` geprüft.
- Erneuerung des Zertifikats auf 194.117.224.135 im Probelauf erfolgreich (www, app und Hauptadresse).
- Weiterleitung auf 194.117.224.100 abgebaut. Dateien, Kennwortdatei und Erneuerungsdateien liegen in `/opt/backups/procurement-20261223/weiterleitung-20261224`. CasaManager-Demo, termine, personal, fraglokal danach mit 200 geprüft.
- Image 20261224-1 live: „1 Einkauf“ statt „1 Einkäufe“, „Speichern“ bündig, kein Umbruch vor dem Eurozeichen. 30/30 Tests; Darstellung danach nicht erneut am Bild geprüft.
