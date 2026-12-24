"""Tägliche Sicherung der Datenbank mit Leseprobe; behält 14 Stück."""
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

daten = Path(os.environ.get("DATEN", "/data"))
ordner = daten / "sicherungen"
ordner.mkdir(mode=0o700, exist_ok=True)
neu = ordner / f"helfer-{date.today().isoformat()}.db"
vorlaeufig = ordner / "neu.tmp"
vorlaeufig.unlink(missing_ok=True)
# Was zwei Monate lang niemand zugeordnet hat, wird gelöscht, auch ohne neuen Kontoauszug und vor der Sicherung.
grenze = (datetime.now() - timedelta(days=60)).isoformat()
with sqlite3.connect(f"file:{daten / 'helfer.db'}?mode=rw", uri=True, timeout=30) as con:
    con.execute("PRAGMA secure_delete=ON")
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='buchungen'").fetchone():
        con.execute("DELETE FROM buchungen WHERE auszug_id IN (SELECT id FROM auszuege WHERE erstellt<?)", (grenze,))
        con.execute("DELETE FROM auszuege WHERE erstellt<?", (grenze,))
con.close()
# mode=ro: Eine fehlende Datenbank ist ein Fehler und wird nicht leer angelegt.
quelle, ziel = sqlite3.connect(f"file:{daten / 'helfer.db'}?mode=ro", uri=True), sqlite3.connect(vorlaeufig)
quelle.backup(ziel)
if ziel.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or not ziel.execute("SELECT count(*) FROM nutzer").fetchone()[0]:
    raise SystemExit("Sicherung ist fehlerhaft oder leer, ältere Sicherungen bleiben")
ziel.close()
quelle.close()
vorlaeufig.chmod(0o600)
vorlaeufig.replace(neu)
for alt in sorted(ordner.glob("helfer-*.db"))[:-14]:
    alt.unlink()
print("gesichert", neu.name)
