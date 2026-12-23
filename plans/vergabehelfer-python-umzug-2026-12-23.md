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
- Vereinbarung zur Auftragsverarbeitung: Entwurf liegt vor, https://claude.ai/artifact/1SANQSrNheGDSBGbKMLGAZ (Suphi liest und gibt frei). Grundlage CasaManager-AVV 2026-12, Maßnahmen am laufenden Server abgeglichen; keine anwaltliche Prüfung.
- Rückgabe nach Ziffer 12 (Daten maschinenlesbar plus PDFs) und Löschung einer ganzen Gemeinde gehen nur von Hand auf dem Server, dafür gibt es keinen Knopf.
- Sicherung zusätzlich auf einen zweiten Server.
- Weiterleitung und Zertifikate für procurement-ai.de auf 194.117.224.100 abbauen (frühestens 24.12.2026, bis dahin für zwischengespeicherte DNS-Antworten). Danach DNS-Eintrag dlr-demo.wp-workers.de entfernen (Suphi).

## Erledigt am 23.12.2026 abends
- DNS: @, www, app zeigen auf 194.117.224.135 (TTL 7200), Zertifikat und Seiten dort geprüft.
- dlr-demo.wp-workers.de abgeschaltet (Antwort 410), Auftrag Suphi. Die fünf Container `procurement-*` sind angehalten, nicht gelöscht; Volumes und Images bestehen.
- Datenbankauszug und alte nginx-Datei: 194.117.224.100 `/opt/backups/procurement-20261223/vor-abschaltung`. Rückweg: Container starten, `dlr-demo.conf` zurücklegen, nginx neu laden.
