# Vergabehelfer und Website procurement-ai.de

Ein Python-Programm (Flask, SQLite). `wsgi.py` verteilt nach Adresse: `app.procurement-ai.de` ist der
Helfer (`helfer.py`), `procurement-ai.de` die Website (`website.py`).

- Server: 194.117.224.135, `/opt/vergabehelfer` (`helfer.env` mit Zugängen, `data/` mit Datenbank, `release/` Quelle).
- nginx dort: `/etc/letsencrypt/vergabehelfer-nginx/site.conf` (Quelle `server/nginx-135.conf`), eingebunden in FragLokals `nginx/fraglokal.conf`.
- DNS zeigt seit 23.12.2026 direkt auf 194.117.224.135. Die Weiterleitung auf 194.117.224.100 ist seit 24.12.2026 abgebaut.
- Sicherung: täglich 02:25 (`/etc/cron.d/vergabehelfer`), 14 Stück in `data/sicherungen`. Um 02:40 geht eine Kopie auf 194.117.224.100 nach `/opt/backups/vergabehelfer`, dort 14 Tage (`server/zweitkopie/`).
  Der Zugang dafür (`vergabesicherung`) kann nur eine Sicherung ablegen. Ergebnis beider Läufe: `/var/log/vergabehelfer-sicherung.log`, Zeilen mit „FEHLER“ ansehen. Es kommt keine Meldung von selbst.
- Daten einer Gemeinde herausgeben oder löschen: `gemeinde.py`, Befehle stehen am Dateianfang. Löschen nur auf Weisung der Gemeinde und mit Suphis Ja.
- Vertrag für Gemeinden: `docs/vertrag/`.
- Zugänge: Menü „Gemeinden“, sichtbar für `BETREIBER_EMAILS`. Test endet nach drei Monaten von selbst.
- Wertgrenzen: `regeln.py`, mit amtlicher Quelle. Danach entsteht ab 2030 kein Vermerk mehr, bis die Regel erneuert ist.
- KI für Gemeinden: Azure-Bereitstellung `gpt-6.1-terra-eu` (Datenzonenstandard EUR), `AZURE_OPENAI_DEPLOYMENT_CHAT` in `helfer.env`. Keine Bereitstellung vom Typ „Global“ eintragen.
  Wird sie bei Azure ersetzt, fällt die KI aus (so geschehen mit `gpt-5-eu`). Dann Namen eintragen und Assistent, Auslesen und Anfrage mit erfundenen Daten über Azure durchklicken.
- KI-Weg (`ki.py`): Solange nur Betreiber-Adressen einen Zugang haben, das ChatGPT-Abo über den Container `vergabehelfer-abo` (`server/abo/`, `KI_ABO` in `helfer.env`).
  Mit der ersten echten Gemeinde automatisch Azure in der EU. Ohne Anmeldung der Brücke gibt es im Testbetrieb keine KI, nie still Azure.
  Einmalige Anmeldung durch Suphi: `docker exec -it vergabehelfer-abo codex login --device-auth`. Keine Anmeldedatei von woanders kopieren.
- Assistent: je Gemeinde unter „Einstellungen“ einschalten, Voreinstellung aus. Texte dazu auf der Website mit `WEB_ASSISTENT=1` in `helfer.env` (seit 25.12.2026 an).
- Nach dem Vermerk: Anfrage und Bestellung (`bestellung.py`, `briefe.py`) hat jede Gemeinde. Rechnungen (`rechnungen.py`, `erechnung.py`), Kasse und
  Kontoauszug (`kasse.py`) und Verträge (`vertraege.py`) sind gesperrt, bis der Betreiber sie unter „Gemeinden“ freischaltet. Voraussetzung ist die ergänzte
  Vereinbarung zur Auftragsverarbeitung. In der Spielwiese sind sie immer offen.
- Der Vergabehelfer verschickt keine Schreiben, überweist nichts und hat keinen Bankzugang. Kontoauszüge kommen als Datei (CAMT.053), gespeichert werden nur Buchungen zu offenen Rechnungen.
- Was eine KI einträgt (Bedarf, Art, Wert, Angebote), gilt erst nach Bestätigung durch einen Menschen. Freigeben, abschließen und löschen kann sie nicht.
- Eigene KI-Programme (MCP): `https://app.procurement-ai.de/mcp`, Voreinstellung gesperrt.
- Anfragen der Website: Formulardienst (Repo wp-workers), Benachrichtigung an anfrage@procurement-ai.de.

Veröffentlichen: Ordner nach `release/` kopieren, `docker build -t vergabehelfer:<Datum-Nr> release`, Tests im Container
(`tests/` einhängen, `pytest`), `HELFER_IMAGE` in `.env` setzen, `docker compose up -d`. Rückweg: `.env.vorher`, `compose.yaml.vorher` und `helfer.env.vorher` zurückkopieren, `docker compose up -d`.
Stufe 2 läuft seit 24.12.2026 mit `20261224-4`; `20261224-3` verträgt die erweiterte Datenbank.
Stufe 3 läuft seit 24.12.2026, aktuell mit `20261225-1`; `20261224-6` verträgt die erweiterte Datenbank (geprobt).
Vor den Ausbau vom 24.12.2026 nur mit `vergabehelfer:20261224-2r` zurück: `-2` kann mit der erweiterten Datenbank niemanden anmelden.
Rückweg zur alten Website: DNS zurückstellen, auf 194.117.224.100 die Container `procurement-*` starten, `/opt/backups/procurement-20261223/*.conf` nach `/opt/casamanager/nginx/` und `weiterleitung-20261224/renewal/*.conf` nach `/etc/letsencrypt/renewal/` zurückkopieren, nginx neu laden (Zertifikate dort werden seit 24.12.2026 nicht mehr erneuert).
