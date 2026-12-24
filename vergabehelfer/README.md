# Vergabehelfer und Website procurement-ai.de

Ein Python-Programm (Flask, SQLite). `wsgi.py` verteilt nach Adresse: `app.procurement-ai.de` ist der
Helfer (`helfer.py`), `procurement-ai.de` die Website (`website.py`).

- Server: 194.117.224.135, `/opt/vergabehelfer` (`helfer.env` mit Zugängen, `data/` mit Datenbank, `release/` Quelle).
- nginx dort: `/etc/letsencrypt/vergabehelfer-nginx/site.conf` (Quelle `server/nginx-135.conf`), eingebunden in FragLokals `nginx/fraglokal.conf`.
- DNS zeigt seit 23.12.2026 direkt auf 194.117.224.135. Die Weiterleitung auf 194.117.224.100 ist seit 24.12.2026 abgebaut.
- Sicherung: täglich 02:25 (`/etc/cron.d/vergabehelfer`), 14 Stück in `data/sicherungen`, nur auf demselben Server.
- Daten einer Gemeinde herausgeben oder löschen: `gemeinde.py`, Befehle stehen am Dateianfang. Löschen nur auf Weisung der Gemeinde und mit Suphis Ja.
- Vertrag für Gemeinden: `docs/vertrag/`.
- Zugänge: Menü „Gemeinden“, sichtbar für `BETREIBER_EMAILS`. Test endet nach drei Monaten von selbst.
- Wertgrenzen: `regeln.py`, mit amtlicher Quelle. Danach entsteht ab 2030 kein Vermerk mehr, bis die Regel erneuert ist.
- Auslesen von PDFs: Azure-Bereitstellung `gpt-5-eu` (EU-Datenzone). Keine Bereitstellung vom Typ „Global“ eintragen.
- Anfragen der Website: Formulardienst (Repo wp-workers), Benachrichtigung an anfrage@procurement-ai.de.

Veröffentlichen: Ordner nach `release/` kopieren, `docker build -t vergabehelfer:<Datum-Nr> release`, Tests im Container
(`tests/` einhängen, `pytest`), `HELFER_IMAGE` in `.env` setzen, `docker compose up -d`. Rückweg: altes Image in `.env`.
Rückweg zur alten Website: DNS zurückstellen, auf 194.117.224.100 die Container `procurement-*` starten, `/opt/backups/procurement-20261223/*.conf` nach `/opt/casamanager/nginx/` und `weiterleitung-20261224/renewal/*.conf` nach `/etc/letsencrypt/renewal/` zurückkopieren, nginx neu laden (Zertifikate dort werden seit 24.12.2026 nicht mehr erneuert).
