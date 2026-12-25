#!/usr/bin/python3 -I
"""Läuft auf 194.117.224.100 als Zwangsbefehl des Zugangs „vergabesicherung“: nimmt genau eine Sicherung an, sonst nichts.

Name und Datum vergibt diese Seite. Wer nur den Zugang hat, kann ältere Tage also weder lesen noch überschreiben.
Nach 14 Tagen wird gelöscht, wie in der Vereinbarung zur Auftragsverarbeitung zugesagt.
"""
import os
import signal
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

ORDNER, GRENZE, TAGE = Path("/opt/backups/vergabehelfer"), 2 * 1024 ** 3, 14
os.umask(0o077)
signal.alarm(600)  # Eine hängende Übertragung endet von selbst.
neu = ORDNER / "neu.tmp"
neu.unlink(missing_ok=True)
try:
    menge = 0
    with neu.open("xb") as ziel:
        while teil := sys.stdin.buffer.read(1 << 20):
            menge += len(teil)
            if menge > GRENZE:
                raise SystemExit("Sicherung ist zu groß")
            ziel.write(teil)
        os.fsync(ziel.fileno())
    con = sqlite3.connect(f"file:{neu}?mode=ro&immutable=1", uri=True)
    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or not con.execute("SELECT count(*) FROM nutzer").fetchone()[0]:
        raise SystemExit("Sicherung ist fehlerhaft oder leer")
    con.close()
    neu.replace(ORDNER / f"helfer-{date.today().isoformat()}.db")
except sqlite3.Error as grund:
    raise SystemExit(f"Sicherung ist nicht lesbar: {grund}")
finally:
    neu.unlink(missing_ok=True)
grenze = f"helfer-{(date.today() - timedelta(days=TAGE)).isoformat()}.db"
for alt in ORDNER.glob("helfer-*.db"):
    if alt.name <= grenze:
        alt.unlink()
print("angenommen", menge)
