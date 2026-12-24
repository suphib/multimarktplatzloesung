"""Vergabehelfer: Bedarf, Angebote, Begründung und Vermerk für Direktaufträge.

Jede Abfrage ist an die Gemeinde der angemeldeten Person gebunden. Anmeldung mit Einmalcode per E-Mail.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.request
from base64 import b64encode
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import wraps
from io import BytesIO
from pathlib import Path

from flask import Flask, abort, g, redirect, render_template, request, send_file, url_for
from werkzeug.exceptions import NotFound

import auslesen
import ki
import vermerk
from regeln import ARTEN, STAND, grenze
from warengruppen import GRUPPEN, name as gruppenname

DATEN = Path(os.environ.get("DATEN", "/data"))
BETREIBER = {e.strip().lower() for e in os.environ.get("BETREIBER_EMAILS", "").split(",") if e.strip()}
VERSAND = os.environ.get("VERSAND", "1") == "1"
ABSENDER = os.environ.get("ABSENDER", "suphi@wp-workers.de")
HERKUNFT = os.environ.get("HERKUNFT", "https://app.procurement-ai.de")
CODE_MINUTEN, VERSUCHE, SITZUNG_TAGE = 10, 5, 14
MAILS_JE_TAG = int(os.environ.get("MAILS_JE_TAG", "40"))
COOKIE, COOKIE_CODE, COOKIE_WEITER = "__Host-helfer", "__Host-helfer-code", "__Host-helfer-weiter"
OFFEN = "Ausschlaggebend war:"
EMAIL = re.compile(r"[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS gemeinden (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, test_bis TEXT NOT NULL, erstellt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nutzer (id INTEGER PRIMARY KEY AUTOINCREMENT, gemeinde_id INTEGER NOT NULL REFERENCES gemeinden(id),
  email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, aktiv INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS codes (schluessel TEXT PRIMARY KEY, email TEXT NOT NULL, code TEXT NOT NULL, erstellt INTEGER NOT NULL, versuche INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sitzungen (schluessel TEXT PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id), erstellt INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS zugriffe (art TEXT NOT NULL, wer TEXT NOT NULL, zeit INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS einkaeufe (id INTEGER PRIMARY KEY AUTOINCREMENT, gemeinde_id INTEGER NOT NULL REFERENCES gemeinden(id), bedarf TEXT NOT NULL,
  art TEXT NOT NULL, wert INTEGER NOT NULL, auswahl INTEGER, begruendung TEXT NOT NULL DEFAULT '', wechsel INTEGER NOT NULL DEFAULT 0,
  ausland INTEGER NOT NULL DEFAULT 0, von INTEGER NOT NULL REFERENCES nutzer(id), erstellt TEXT NOT NULL,
  fertig TEXT, vermerk BLOB, pruefsumme TEXT, fassung INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS angebote (id INTEGER PRIMARY KEY AUTOINCREMENT, einkauf_id INTEGER NOT NULL REFERENCES einkaeufe(id) ON DELETE CASCADE,
  anbieter TEXT NOT NULL, preis INTEGER, lieferzeit TEXT NOT NULL DEFAULT '', geprueft INTEGER NOT NULL DEFAULT 0, dateiname TEXT, datei BLOB);
CREATE TABLE IF NOT EXISTS protokoll (id INTEGER PRIMARY KEY AUTOINCREMENT, gemeinde_id INTEGER NOT NULL REFERENCES gemeinden(id), nutzer_id INTEGER NOT NULL REFERENCES nutzer(id),
  einkauf_id INTEGER, weg TEXT NOT NULL DEFAULT '', was TEXT NOT NULL, zeit TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS zugaenge (id INTEGER PRIMARY KEY AUTOINCREMENT, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id), programm TEXT NOT NULL, client TEXT NOT NULL,
  erstellt TEXT NOT NULL, zuletzt TEXT, was TEXT, zugriff TEXT UNIQUE, zugriff_bis INTEGER, erneuern TEXT UNIQUE, erneuern_bis INTEGER, alt TEXT);
CREATE TABLE IF NOT EXISTS freischaltungen (code TEXT PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id), client TEXT NOT NULL, programm TEXT NOT NULL,
  ziel TEXT NOT NULL, pruefwert TEXT NOT NULL, erstellt INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ki_nutzung (gemeinde_id INTEGER NOT NULL REFERENCES gemeinden(id), tag TEXT NOT NULL, anfragen INTEGER NOT NULL DEFAULT 0, tokens INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (gemeinde_id, tag));
CREATE INDEX IF NOT EXISTS protokoll_einkauf ON protokoll(gemeinde_id, einkauf_id);
CREATE INDEX IF NOT EXISTS zugriffe_zeit ON zugriffe(art, zeit);
"""

# Spalten, die nach dem ersten Betrieb dazukamen. Voreinstellung ist immer das bisherige Verhalten.
SPALTEN = {
    "gemeinden": {"freigabe_ab": "INTEGER", "mindest_angebote": "INTEGER NOT NULL DEFAULT 0", "ki_extern": "INTEGER NOT NULL DEFAULT 0",
                  "spiel_von": "INTEGER REFERENCES nutzer(id)"},
    "sitzungen": {"als": "INTEGER REFERENCES nutzer(id)"},
    "nutzer": {"rolle": "TEXT NOT NULL DEFAULT 'bearbeiten'"},
    "einkaeufe": {"warengruppe": "TEXT NOT NULL DEFAULT ''", "eingereicht": "TEXT", "eingereicht_von": "INTEGER REFERENCES nutzer(id)", "freigegeben_von": "INTEGER REFERENCES nutzer(id)",
                  "hinweis": "TEXT NOT NULL DEFAULT ''", "nachgetragen": "INTEGER NOT NULL DEFAULT 0", "auftrag_am": "TEXT", "uebung": "TEXT NOT NULL DEFAULT ''"},
}
ROLLEN = {"bearbeiten": "Einkäufe bearbeiten", "freigeben": "Bearbeiten und freigeben", "leiten": "Freigeben, Regeln und Personen verwalten", "pruefen": "Nur lesen, für die Prüfung"}

SPIEL_PERSONEN = {"anna": ("Anna Beispiel", "bearbeiten", "Anna, Bauamt"), "karl": ("Karl Muster", "leiten", "Karl, gibt frei"), "petra": ("Petra Probe", "pruefen", "Petra, prüft")}

app = Flask(__name__, template_folder="vorlagen")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024 + 65536


@contextmanager
def db():
    con = sqlite3.connect(DATEN / "helfer.db", timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    # Gelöschtes wird überschrieben, sonst käme es über freie Seiten in jede neue Sicherung.
    con.execute("PRAGMA secure_delete=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def start():
    DATEN.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        for tabelle, spalten in SPALTEN.items():
            vorhanden = {z["name"] for z in con.execute(f"PRAGMA table_info({tabelle})")}
            for spalte, typ in spalten.items():
                if spalte not in vorhanden:
                    con.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} {typ}")
                    if spalte == "rolle":
                        con.execute("UPDATE nutzer SET rolle='leiten' WHERE id IN (SELECT min(id) FROM nutzer GROUP BY gemeinde_id)")
    # Läuft durch --preload nur einmal vor den Prozessen.
    datei = DATEN / "geheim"
    if not datei.exists():
        datei.touch(0o600)
        datei.write_bytes(secrets.token_bytes(32))
    return datei.read_bytes()


GEHEIM = start()
VERSION = hashlib.sha256(b"".join((Path(__file__).parent / "static" / n).read_bytes() for n in ("stil.css", "bedarf.js", "anfrage.js"))).hexdigest()[:10]


def digest(wert):
    return hashlib.sha256(wert.encode()).hexdigest()


def code_digest(schluessel, code):
    return hmac.new(GEHEIM, f"{schluessel}:{code}".encode(), hashlib.sha256).hexdigest()


def text(name, laenge, mehrzeilig=False):
    return sauber(request.form.get(name, ""), laenge, mehrzeilig)


def sauber(wert, laenge, mehrzeilig=False):
    wert = wert.replace("\r\n", "\n")
    wert = "".join(z for z in wert if z.isprintable() or (mehrzeilig and z == "\n")).strip()
    return wert[:laenge]


def cent(roh):
    """„7.800“, „7800,50“ und „7800.50“ in Cent; None bei allem, was nicht eindeutig ist."""
    roh = re.sub(r"[\s€\u00a0\u202f]|EUR", "", str(roh or "")[:40])
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", roh) or re.fullmatch(r"\d+(,\d{1,2})?", roh):
        roh = roh.replace(".", "").replace(",", ".")
    elif not re.fullmatch(r"\d+\.\d{1,2}", roh):
        return None
    ganz, _, rest = roh.partition(".")
    wert = int(ganz) * 100 + int((rest + "00")[:2])
    return wert if 0 < wert <= 10 ** 11 else None


@app.template_filter("euro")
def euro(wert):
    if not isinstance(wert, int):
        return ""
    ganz = f"{wert // 100:,}".replace(",", ".")
    return f"{ganz} €" if wert % 100 == 0 else f"{ganz},{wert % 100:02d} €"


@app.template_filter("eingabe")
def eingabe(wert):
    return euro(wert).removesuffix(" €")


@app.template_filter("datum")
def datum(wert):
    return f"{wert[8:10]}.{wert[5:7]}.{wert[:4]}" if wert else ""


app.template_filter("warengruppe")(gruppenname)


def zu_viele(con, art, wer, grenzwert, sekunden=3600):
    jetzt = int(time.time())
    con.execute("DELETE FROM zugriffe WHERE zeit<?", (jetzt - 86400,))
    if con.execute("SELECT count(*) FROM zugriffe WHERE art=? AND wer=? AND zeit>?", (art, wer, jetzt - sekunden)).fetchone()[0] >= grenzwert:
        return True
    con.execute("INSERT INTO zugriffe VALUES (?,?,?)", (art, wer, jetzt))
    return False


def absender_kennung():
    return code_digest("ip", request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip())


def mail_senden(an, code):
    if not VERSAND:
        app.logger.warning("VERSAND=0, Code %s", code)
        return
    inhalt = (f"Guten Tag,\n\nIhr Code für die Anmeldung beim Vergabehelfer:\n\n    {code}\n\nEr gilt {CODE_MINUTEN} Minuten und nur in dem Browser, "
              "in dem Sie ihn angefordert haben.\n\nFalls Sie keinen Code angefordert haben, können Sie diese E-Mail ignorieren.\n\n"
              "WP Workers GmbH\nhttps://procurement-ai.de\n")
    daten = {"Messages": [{"From": {"Email": ABSENDER, "Name": "Vergabehelfer"}, "To": [{"Email": an}],
                           "Subject": "Ihr Code für den Vergabehelfer", "TextPart": inhalt,
                           "TrackOpens": "disabled", "TrackClicks": "disabled"}]}
    zugang = b64encode(f"{os.environ['MAILJET_KEY']}:{os.environ['MAILJET_SECRET']}".encode()).decode()
    anfrage = urllib.request.Request("https://api.mailjet.com/v3.1/send", data=json.dumps(daten).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Basic " + zugang})
    with urllib.request.urlopen(anfrage, timeout=15) as antwort:
        if json.load(antwort)["Messages"][0]["Status"] != "success":
            raise RuntimeError("Mailjet hat die Nachricht nicht angenommen")


def mail_versuchen(an, code):
    try:
        mail_senden(an, code)
    except Exception as ausnahme:
        app.logger.error("Anmeldecode nicht verschickt: %s", type(ausnahme).__name__)


NUTZER = ("SELECT n.*, m.name AS gemeinde, m.test_bis, m.freigabe_ab, m.mindest_angebote, m.ki_extern, m.spiel_von FROM {} "
          "JOIN nutzer n ON n.id=x.nutzer_id JOIN gemeinden m ON m.id=n.gemeinde_id WHERE n.aktiv=1 AND ")
# Diese Wege nutzen Programme ohne Browser. Sie lesen kein Cookie und haben eine eigene Prüfung.
OHNE_BROWSER = {"mcp_eingang", "oauth_token", "oauth_anmelden"}


def rechte(nutzer, weg=""):
    g.nutzer, g.weg, g.echt, g.spiel = nutzer, weg, nutzer, False
    rolle = nutzer["rolle"] if nutzer else ""
    g.betreiber = bool(nutzer) and nutzer["email"] in BETREIBER
    g.offen = bool(nutzer) and nutzer["test_bis"] >= date.today().isoformat()
    g.schreiben = g.offen and rolle != "pruefen"
    g.freigeben = g.offen and rolle in ("freigeben", "leiten")
    g.leiten = rolle == "leiten"


def protokoll(con, was, nr=None):
    con.execute("INSERT INTO protokoll (gemeinde_id,nutzer_id,einkauf_id,weg,was,zeit) VALUES (?,?,?,?,?,?)",
                (g.nutzer["gemeinde_id"], g.nutzer["id"], nr, g.weg, was, datetime.now().isoformat(timespec="seconds")))


def verlauf(con, nr):
    return con.execute("SELECT p.*, n.name FROM protokoll p JOIN nutzer n ON n.id=p.nutzer_id WHERE p.gemeinde_id=? AND p.einkauf_id=? ORDER BY p.id", (g.nutzer["gemeinde_id"], nr)).fetchall()


@app.before_request
def vorher():
    rechte(None)
    g.formziel = ""
    if request.endpoint in OHNE_BROWSER:
        return
    if request.method == "POST" and request.headers.get("Origin") != HERKUNFT:
        abort(403)
    wert = request.cookies.get(COOKIE, "")
    if wert:
        with db() as con:
            echt = con.execute(NUTZER.format("sitzungen x") + "x.schluessel=? AND x.erstellt>?", (digest(wert), int(time.time()) - SITZUNG_TAGE * 86400)).fetchone()
            rechte(echt)
            if g.offen and request.endpoint not in ("oauth_authorize", "abmelden"):
                # In der Spielwiese handelt eine erfundene Person. Sie muss zur Spielwiese genau dieser angemeldeten Person gehören.
                rolle = con.execute(NUTZER.format("sitzungen s JOIN (SELECT id AS nutzer_id FROM nutzer) x ON x.nutzer_id=s.als") + "s.schluessel=? AND m.spiel_von=?", (digest(wert), echt["id"])).fetchone()
                if rolle:
                    rechte(rolle)
                    g.echt, g.spiel = echt, True


@app.after_request
def nachher(antwort):
    antwort.headers.update({
        "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; font-src 'self'; img-src 'self'; form-action 'self'" + g.get("formziel", "") + "; base-uri 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Robots-Tag": "noindex, nofollow"})
    if request.endpoint != "static":
        antwort.headers["Cache-Control"] = "no-store"
    return antwort


def angemeldet(f):
    @wraps(f)
    def huelle(**werte):
        return f(**werte) if g.nutzer else redirect(url_for("anmelden"))
    return huelle


def bearbeiten(f):
    """Nur in der Testzeit, nur mit Schreibrecht und nur, solange der Einkauf weder fertig noch zur Freigabe eingereicht ist.

    Prüfung und Änderung laufen in einer Transaktion; Schreibzugriffe sperren vor dem Lesen.
    """
    @wraps(f)
    @angemeldet
    def huelle(nr, **werte):
        with db() as con:
            if request.method == "POST":
                con.execute("BEGIN IMMEDIATE")
            e = einkauf_lesen(con, nr)
            if e["fertig"] or e["eingereicht"] or not g.schreiben:
                return redirect(url_for("lesen" if not (e["fertig"] or e["eingereicht"]) else seite_von(e), nr=nr))
            return f(con=con, e=e, **werte)
    return huelle


def geaendert(con, nr):
    """Begründung und Bestätigungen beziehen sich auf den alten Stand und gelten nicht mehr."""
    con.execute("UPDATE einkaeufe SET begruendung='',wechsel=0,ausland=0,fassung=fassung+1 WHERE id=?", (nr,))


def seite_von(e):
    return "schritt_vermerk" if e["fertig"] else "schritt_freigabe" if e["eingereicht"] else "schritt_angebote"


def stand_von(e):
    return "Nachgetragen" if e["nachgetragen"] else "Vermerk fertig" if e["fertig"] else "Wartet auf Freigabe" if e["eingereicht"] else "Zurückgegeben" if e["hinweis"] else "In Arbeit"


def einkauf_lesen(con, nr):
    return con.execute("SELECT * FROM einkaeufe WHERE id=? AND gemeinde_id=?", (nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)


def angebote_lesen(con, nr):
    return con.execute("SELECT id,einkauf_id,anbieter,preis,lieferzeit,geprueft,dateiname FROM angebote WHERE einkauf_id=? ORDER BY id", (nr,)).fetchall()


def ueber_grenze(e, preis=None):
    return max(e["wert"], preis or 0) > grenze(e["art"])


@app.context_processor
def allgemein():
    return {"version": VERSION, "seite_von": seite_von, "stand_von": stand_von, "gruppen": GRUPPEN, "rollen": ROLLEN, "spiel_personen": SPIEL_PERSONEN}


@app.get("/status")
def status():
    with db() as con:
        con.execute("SELECT 1 FROM gemeinden LIMIT 1")
    return "ok"


# --- Anmeldung ---------------------------------------------------------------

@app.route("/anmelden", methods=["GET", "POST"])
def anmelden():
    if g.nutzer:
        return redirect(url_for("uebersicht"))
    if request.method != "POST":
        return render_template("anmelden.html")
    email = text("email", 200).lower()
    if not EMAIL.fullmatch(email):
        return render_template("anmelden.html", fehler="Bitte prüfen Sie Ihre E-Mail-Adresse."), 400
    wert, code = secrets.token_urlsafe(32), f"{secrets.randbelow(10 ** 6):06d}"
    kennung = code_digest("mail", email)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if zu_viele(con, "code-ip", absender_kennung(), 20) or zu_viele(con, "code", kennung, 5) or zu_viele(con, "code-tag", kennung, 12, 86400):
            return render_template("anmelden.html", fehler="Zu viele Codes angefordert. Bitte versuchen Sie es später erneut."), 429
        senden = bool(con.execute("SELECT 1 FROM nutzer n JOIN gemeinden m ON m.id=n.gemeinde_id WHERE n.email=? AND n.aktiv=1 AND m.spiel_von IS NULL", (email,)).fetchone())
        if senden and zu_viele(con, "mail", "alle", MAILS_JE_TAG, 86400):
            app.logger.error("Tagesgrenze für Anmeldecodes erreicht")
            senden = False
        if senden:
            con.execute("DELETE FROM codes WHERE erstellt<?", (int(time.time()) - 3600,))
            con.execute("INSERT INTO codes (schluessel,email,code,erstellt) VALUES (?,?,?,?)", (digest(wert), email, code_digest(digest(wert), code), int(time.time())))
    if senden:
        # Im Hintergrund, sonst verriete die Wartezeit, wer einen Zugang hat.
        threading.Thread(target=mail_versuchen, args=(email, code)).start()
    antwort = app.make_response(render_template("code.html"))
    antwort.set_cookie(COOKIE_CODE, wert, max_age=CODE_MINUTEN * 60, secure=True, httponly=True, samesite="Strict")
    return antwort


@app.post("/code")
def code_pruefen():
    code, schluessel, jetzt = re.sub(r"\D", "", request.form.get("code", "")), digest(request.cookies.get(COOKIE_CODE, "")), int(time.time())
    with db() as con:
        # Erst zählen, dann vergleichen: gleichzeitige Versuche umgehen die Grenze nicht.
        zaehlt = con.execute("UPDATE codes SET versuche=versuche+1 WHERE schluessel=? AND erstellt>? AND versuche<?", (schluessel, jetzt - CODE_MINUTEN * 60, VERSUCHE)).rowcount
        r = con.execute("SELECT * FROM codes WHERE schluessel=?", (schluessel,)).fetchone() if zaehlt else None
        n = r and hmac.compare_digest(r["code"], code_digest(schluessel, code)) and con.execute("SELECT id FROM nutzer WHERE email=? AND aktiv=1", (r["email"],)).fetchone()
        if n:
            wert = secrets.token_urlsafe(32)
            con.execute("DELETE FROM codes WHERE schluessel=?", (schluessel,))
            con.execute("DELETE FROM sitzungen WHERE erstellt<?", (jetzt - SITZUNG_TAGE * 86400,))
            con.execute("INSERT INTO sitzungen (schluessel,nutzer_id,erstellt) VALUES (?,?,?)", (digest(wert), n["id"], jetzt))
    if not n:
        return render_template("code.html", fehler="Der Code stimmt nicht oder ist abgelaufen."), 400
    weiter = request.cookies.get(COOKIE_WEITER, "")
    antwort = redirect(weiter if weiter.startswith("/oauth/authorize?") else url_for("uebersicht"))
    antwort.delete_cookie(COOKIE_WEITER, secure=True, httponly=True, samesite="Lax")
    antwort.set_cookie(COOKIE, wert, max_age=SITZUNG_TAGE * 86400, secure=True, httponly=True, samesite="Lax")
    antwort.delete_cookie(COOKIE_CODE, secure=True, httponly=True, samesite="Strict")
    return antwort


@app.post("/abmelden")
def abmelden():
    with db() as con:
        con.execute("DELETE FROM sitzungen WHERE schluessel=?", (digest(request.cookies.get(COOKIE, "")),))
    antwort = redirect(url_for("anmelden"))
    antwort.delete_cookie(COOKIE, secure=True, httponly=True, samesite="Lax")
    return antwort


# --- Einkäufe ----------------------------------------------------------------

@app.get("/")
@angemeldet
def uebersicht():
    with db() as con:
        liste = einkaeufe_liste(con)
        rest = ki_rest(con) if g.schreiben and ki.weg(con) else None
    wartet = [e for e in liste if e["eingereicht"] and not e["fertig"] and darf_freigeben(e)]
    return render_template("uebersicht.html", liste=liste, wartet=wartet, rest=rest)


def einkaeufe_liste(con):
    return con.execute("SELECT e.id,e.bedarf,e.art,e.wert,e.erstellt,e.fertig,e.eingereicht,e.eingereicht_von,e.von,e.hinweis,e.nachgetragen,e.auftrag_am,e.warengruppe,e.uebung,a.anbieter,a.preis "
                       "FROM einkaeufe e LEFT JOIN angebote a ON a.id=e.auswahl WHERE e.gemeinde_id=? ORDER BY e.id DESC", (g.nutzer["gemeinde_id"],)).fetchall()


# --- Kontingent für den eingebauten Assistenten ----------------------------------

KI_JE_MONAT = int(os.environ.get("KI_JE_MONAT", "200"))
KI_JE_TAG_GESAMT = int(os.environ.get("KI_JE_TAG_GESAMT", "60"))


def ki_rest(con):
    monat = date.today().isoformat()[:7]
    genutzt = con.execute("SELECT coalesce(sum(anfragen),0) FROM ki_nutzung WHERE gemeinde_id=? AND tag LIKE ?", (g.echt["gemeinde_id"], monat + "%")).fetchone()[0]
    return max(0, KI_JE_MONAT - genutzt)


def ki_an():
    with db() as con:
        return ki.weg(con)


def ki_nehmen():
    """Eine Anfrage aus dem Kontingent nehmen, vor dem Aufruf. Liefert einen Grund, wenn nichts mehr frei ist."""
    tag = date.today().isoformat()
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if not ki_rest(con):
            return "Das KI-Kontingent Ihrer Gemeinde ist für diesen Monat aufgebraucht. Ohne KI geht es wie gewohnt weiter."
        if con.execute("SELECT coalesce(sum(anfragen),0) FROM ki_nutzung WHERE tag=?", (tag,)).fetchone()[0] >= KI_JE_TAG_GESAMT:
            app.logger.error("Tagesgrenze für KI-Anfragen erreicht")
            return "Die KI ist heute ausgelastet. Bitte versuchen Sie es morgen wieder oder arbeiten Sie ohne KI weiter."
        con.execute("INSERT INTO ki_nutzung VALUES (?,?,1,0) ON CONFLICT (gemeinde_id,tag) DO UPDATE SET anfragen=anfragen+1", (g.echt["gemeinde_id"], tag))
    return ""


def ki_tokens(zahl):
    with db() as con:
        con.execute("UPDATE ki_nutzung SET tokens=tokens+? WHERE gemeinde_id=? AND tag=?", (zahl, g.echt["gemeinde_id"], date.today().isoformat()))


def einkauf_anlegen(con, werte):
    nr = con.execute("INSERT INTO einkaeufe (gemeinde_id,bedarf,art,wert,warengruppe,von,erstellt) VALUES (?,?,?,?,?,?,?)",
                     (g.nutzer["gemeinde_id"], werte["bedarf"], werte["art"], werte["wert"], werte["warengruppe"], g.nutzer["id"], datetime.now().isoformat(timespec="seconds"))).lastrowid
    protokoll(con, "Einkauf angelegt", nr)
    return nr


def einkauf_aendern(con, e, werte):
    if any(werte[k] != e[k] for k in werte):
        con.execute("UPDATE einkaeufe SET bedarf=?,art=?,wert=?,warengruppe=? WHERE id=?", (werte["bedarf"], werte["art"], werte["wert"], werte["warengruppe"], e["id"]))
        geaendert(con, e["id"])
        protokoll(con, "Bedarf geändert", e["id"])


def bedarf_formular(e):
    werte = {"bedarf": text("bedarf", 1000, True), "art": request.form.get("art", ""), "wert": cent(request.form.get("wert")),
             "warengruppe": request.form.get("warengruppe", "") if request.form.get("warengruppe") in GRUPPEN else ""}
    if len(werte["bedarf"]) < 5 or werte["art"] not in ARTEN or not werte["wert"]:
        return werte, render_template("bedarf.html", e=e, werte={**werte, "roh": text("wert", 30)}, arten=ARTEN, stand=STAND, schritt=1,
                                      fehler="Bitte beschreiben Sie den Bedarf und geben Sie einen Betrag wie 7.800 an."), 400
    return werte, None, 200


@app.route("/einkauf/neu", methods=["GET", "POST"])
@angemeldet
def neu():
    if not g.schreiben:
        return redirect(url_for("uebersicht"))
    if request.method != "POST":
        return render_template("bedarf.html", e=None, werte={}, arten=ARTEN, stand=STAND, schritt=1)
    werte, seite, stand = bedarf_formular(None)
    if seite:
        return seite, stand
    with db() as con:
        nr = einkauf_anlegen(con, werte)
    return redirect(url_for("schritt_bedarf" if werte["wert"] > grenze(werte["art"]) else "schritt_angebote", nr=nr))


@app.route("/einkauf/<int:nr>/bedarf", methods=["GET", "POST"])
@bearbeiten
def schritt_bedarf(con, e):
    if request.method != "POST":
        return render_template("bedarf.html", e=e, werte=e, arten=ARTEN, stand=STAND, schritt=1, ueber=ueber_grenze(e))
    werte, seite, stand = bedarf_formular(e)
    if seite:
        return seite, stand
    einkauf_aendern(con, e, werte)
    return redirect(url_for("schritt_bedarf" if werte["wert"] > grenze(werte["art"]) else "schritt_angebote", nr=e["id"]))


@app.post("/einkauf/<int:nr>/loeschen")
@bearbeiten
def loeschen(con, e):
    con.execute("DELETE FROM einkaeufe WHERE id=?", (e["id"],))
    protokoll(con, "Einkauf gelöscht", e["id"])
    return redirect(url_for("uebersicht"))


@app.route("/einkauf/nachtragen", methods=["GET", "POST"])
@angemeldet
def nachtragen():
    """Schon erteilte Aufträge für die Auswertung erfassen. Einen Vermerk gibt es dafür nicht."""
    if not g.schreiben:
        return redirect(url_for("uebersicht"))
    if request.method != "POST":
        return render_template("nachtragen.html", werte={}, arten=ARTEN)
    werte, seite, stand = bedarf_formular(None)
    anbieter, tag = text("anbieter", 150), request.form.get("auftrag_am", "")
    try:
        tag_gut = "2000-01-01" <= date.fromisoformat(tag).isoformat() <= date.today().isoformat()
    except ValueError:
        tag_gut = False
    if seite or not anbieter or not tag_gut:
        return render_template("nachtragen.html", werte={**werte, "roh": text("wert", 30), "anbieter": anbieter, "auftrag_am": tag}, arten=ARTEN,
                               fehler="Bitte füllen Sie alle Felder aus. Das Datum darf nicht in der Zukunft liegen."), 400
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        nr = einkauf_anlegen(con, werte)
        a = con.execute("INSERT INTO angebote (einkauf_id,anbieter,preis,geprueft) VALUES (?,?,?,1)", (nr, anbieter, werte["wert"])).lastrowid
        con.execute("UPDATE einkaeufe SET auswahl=?,nachgetragen=1,auftrag_am=?,fertig=? WHERE id=?", (a, tag, datetime.now().isoformat(timespec="seconds"), nr))
        protokoll(con, "Erteilten Auftrag nachgetragen", nr)
    return redirect(url_for("schritt_vermerk", nr=nr))


@app.post("/einkauf/<int:nr>/nachtrag-loeschen")
@angemeldet
def nachtrag_loeschen(nr):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        e = einkauf_lesen(con, nr)
        if not (e["nachgetragen"] and g.schreiben and (g.leiten or e["von"] == g.nutzer["id"])):
            abort(403)
        con.execute("DELETE FROM einkaeufe WHERE id=?", (nr,))
        protokoll(con, "Nachgetragenen Auftrag gelöscht", nr)
    return redirect(url_for("uebersicht"))


@app.get("/einkauf/<int:nr>/lesen")
@angemeldet
def lesen(nr):
    with db() as con:
        e = einkauf_lesen(con, nr)
        if e["fertig"] or e["eingereicht"] or g.schreiben:
            return redirect(url_for(seite_von(e), nr=nr))
        return render_template("lesen.html", e=e, liste=angebote_lesen(con, nr), historie=verlauf(con, nr))


def angebote_seite(con, e, fehler="", stand=200):
    liste = angebote_lesen(con, e["id"])
    preise = [a["preis"] for a in liste if a["geprueft"]]
    return render_template("angebote.html", e=e, liste=liste, min=min(preise, default=None), ki_weg=ki.weg(con) if g.schreiben else "", schritt=2, fehler=fehler), stand


@app.get("/einkauf/<int:nr>/angebote")
@bearbeiten
def schritt_angebote(con, e):
    return redirect(url_for("schritt_bedarf", nr=e["id"])) if ueber_grenze(e) else angebote_seite(con, e)


@app.post("/einkauf/<int:nr>/angebote")
@angemeldet
def angebot_neu(nr):
    """Datei lesen und auswerten vor der Transaktion, damit niemand auf den KI-Dienst wartet."""
    with db() as con:
        einkauf_lesen(con, nr)
    datei, werte, name, inhalt, fehler = request.files.get("datei"), {}, None, None, ""
    if datei and datei.filename:
        inhalt = datei.read()
        name = re.sub(r"[^\w. ()-]", "_", re.sub(r"\.pdf$", "", datei.filename, flags=re.I))[-100:] + ".pdf"
        if len(inhalt) > 10 * 1024 * 1024 or not inhalt.startswith(b"%PDF-"):
            fehler = "Bitte laden Sie eine PDF-Datei mit höchstens 10 MB hoch."
        elif g.schreiben and request.form.get("auslesen") == "1" and ki_an() and not ki_nehmen():
            try:
                werte = auslesen.angebot(inhalt, ki_an())
            except Exception as ausnahme:
                app.logger.warning("Angebot nicht ausgelesen: %s", type(ausnahme).__name__)
    return angebot_speichern(nr=nr, werte=werte, name=name, inhalt=inhalt, fehler=fehler)


def angebot_anlegen(con, e, anbieter, preis, lieferzeit, name=None, inhalt=None):
    nr = con.execute("INSERT INTO angebote (einkauf_id,anbieter,preis,lieferzeit,dateiname,datei) VALUES (?,?,?,?,?,?)", (e["id"], anbieter, preis, lieferzeit, name, inhalt)).lastrowid
    geaendert(con, e["id"])
    protokoll(con, "Angebot hinzugefügt", e["id"])
    return nr


@bearbeiten
def angebot_speichern(con, e, werte, name, inhalt, fehler):
    if not fehler and len(angebote_lesen(con, e["id"])) >= 20:
        fehler = "Mehr als 20 Angebote sind nicht möglich."
    if fehler:
        return angebote_seite(con, e, fehler, 400)
    nr = angebot_anlegen(con, e, werte.get("anbieter", ""), cent(werte.get("preis")), werte.get("lieferzeit", ""), name, inhalt)
    return redirect(url_for("angebot", nr=e["id"], a_nr=nr))


@app.route("/einkauf/<int:nr>/angebote/<int:a_nr>", methods=["GET", "POST"])
@bearbeiten
def angebot(con, e, a_nr):
    a = next((x for x in angebote_lesen(con, e["id"]) if x["id"] == a_nr), None) or abort(404)
    if request.method != "POST":
        return render_template("angebot.html", e=e, a=a, schritt=2)
    if request.form.get("entfernen"):
        con.execute("UPDATE einkaeufe SET auswahl=NULL WHERE id=? AND auswahl=?", (e["id"], a_nr))
        con.execute("DELETE FROM angebote WHERE id=?", (a_nr,))
        protokoll(con, "Angebot entfernt", e["id"])
    else:
        werte = {"id": a_nr, "anbieter": text("anbieter", 150), "preis": cent(request.form.get("preis")), "lieferzeit": text("lieferzeit", 80), "dateiname": a["dateiname"]}
        if not werte["anbieter"] or not werte["preis"]:
            return render_template("angebot.html", e=e, a=werte, roh=text("preis", 30), schritt=2, fehler="Bitte geben Sie Anbieter und Preis an, zum Beispiel 7.560,50."), 400
        con.execute("UPDATE angebote SET anbieter=?,preis=?,lieferzeit=?,geprueft=1 WHERE id=?", (werte["anbieter"], werte["preis"], werte["lieferzeit"], a_nr))
        protokoll(con, f"Angebot von {werte['anbieter']} geprüft", e["id"])
    geaendert(con, e["id"])
    return redirect(url_for("schritt_angebote", nr=e["id"]))


@app.get("/einkauf/<int:nr>/angebote/<int:a_nr>/datei")
@angemeldet
def angebot_datei(nr, a_nr):
    with db() as con:
        a = con.execute("SELECT a.dateiname,a.datei FROM angebote a JOIN einkaeufe e ON e.id=a.einkauf_id WHERE a.id=? AND e.id=? AND e.gemeinde_id=? AND a.datei IS NOT NULL",
                        (a_nr, nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)
    return send_file(BytesIO(a["datei"]), mimetype="application/pdf", as_attachment=True, download_name=a["dateiname"])


@app.post("/einkauf/<int:nr>/auswahl")
@bearbeiten
def auswahl(con, e):
    liste = angebote_lesen(con, e["id"])
    a = next((x for x in liste if str(x["id"]) == request.form.get("auswahl")), None)
    if not a or not all(x["geprueft"] for x in liste):
        return angebote_seite(con, e, "Bitte prüfen Sie alle Angebote und wählen Sie eines aus.", 400)
    if ueber_grenze(e, a["preis"]):
        return angebote_seite(con, e, f"Der Preis liegt über der Grenze von {euro(grenze(e['art']))}. Bitte die Vergabestelle einbeziehen.", 400)
    if a["id"] != e["auswahl"]:
        con.execute("UPDATE einkaeufe SET auswahl=? WHERE id=?", (a["id"], e["id"]))
        geaendert(con, e["id"])
    return redirect(url_for("schritt_begruendung", nr=e["id"]))


def vorschlag(liste, a):
    """Nur, was aus den Angeboten hervorgeht. Den eigentlichen Grund ergänzt die Verwaltung."""
    satz = "Es lag ein Angebot vor." if len(liste) == 1 else f"Es wurden {len(liste)} Angebote verglichen."
    billigster = min(x["preis"] for x in liste)
    lieferzeit = f" Die Lieferzeit beträgt laut Angebot: {a['lieferzeit']}." if a["lieferzeit"] else ""
    if len(liste) == 1:
        return f"{satz} {a['anbieter']} bietet die Leistung für {euro(a['preis'])} an.{lieferzeit} {OFFEN} "
    if a["preis"] == billigster:
        return f"{satz} {a['anbieter']} hat mit {euro(a['preis'])} den niedrigsten Preis angeboten.{lieferzeit}"
    return f"{satz} {a['anbieter']} liegt mit {euro(a['preis'])} um {euro(a['preis'] - billigster)} über dem niedrigsten Preis.{lieferzeit} {OFFEN} "


def grund_fehlt(grund):
    """Hinter „Ausschlaggebend war:“ muss ein eigener Grund stehen."""
    rest = grund.split(OFFEN, 1)[1] if OFFEN in grund else grund
    return len(re.findall(r"\w", rest)) < 10


@app.route("/einkauf/<int:nr>/begruendung", methods=["GET", "POST"])
@bearbeiten
def schritt_begruendung(con, e):
    liste = angebote_lesen(con, e["id"])
    a = next((x for x in liste if x["id"] == e["auswahl"]), None)
    if not a or not all(x["geprueft"] for x in liste) or ueber_grenze(e, a["preis"]):
        return redirect(url_for("schritt_angebote", nr=e["id"]))

    def seite(grund, wechsel, ausland, fehler="", stand=200):
        return render_template("begruendung.html", e=e, a=a, grund=grund, wechsel=wechsel, ausland=ausland, freigabe=freigabe_noetig(a, liste), schritt=3, fehler=fehler), stand

    if request.method != "POST":
        return seite(e["begruendung"] or vorschlag(liste, a), e["wechsel"], e["ausland"])
    if request.form.get("fassung") != str(e["fassung"]):
        return seite(vorschlag(liste, a), False, False, "Der Einkauf wurde inzwischen geändert. Bitte prüfen Sie Auswahl und Begründung noch einmal.", 409)
    grund, wechsel, ausland = re.sub(OFFEN + r"(?=\S)|" + OFFEN + "$", OFFEN + " ", text("grund", 3000, True)), request.form.get("wechsel") == "1", request.form.get("ausland") == "1"
    con.execute("UPDATE einkaeufe SET begruendung=?,wechsel=?,ausland=? WHERE id=?", (grund, wechsel, ausland, e["id"]))
    if grund_fehlt(grund):
        return seite(grund, wechsel, ausland, "Bitte ergänzen Sie, warum dieses Angebot ausgewählt wurde.", 400)
    if not (wechsel and ausland):
        return seite(grund, wechsel, ausland, "Bitte prüfen und bestätigen Sie beide Punkte.", 400)
    if freigabe_noetig(a, liste):
        if not con.execute("SELECT 1 FROM nutzer WHERE gemeinde_id=? AND aktiv=1 AND rolle IN ('freigeben','leiten') AND id NOT IN (?,?)", (e["gemeinde_id"], e["von"], g.nutzer["id"])).fetchone():
            return seite(grund, wechsel, ausland, "Dieser Einkauf braucht eine Freigabe, aber keine andere Person darf freigeben. Das lässt sich unter „Einstellungen“ ändern.", 400)
        con.execute("UPDATE einkaeufe SET eingereicht=?,eingereicht_von=?,hinweis='' WHERE id=?", (datetime.now().isoformat(timespec="seconds"), g.nutzer["id"], e["id"]))
        protokoll(con, "Zur Freigabe eingereicht", e["id"])
        return redirect(url_for("schritt_freigabe", nr=e["id"]))
    abschliessen(con, {**dict(e), "begruendung": grund}, liste, a, g.nutzer["name"])
    return redirect(url_for("schritt_vermerk", nr=e["id"]))


def abschliessen(con, e, liste, a, person, freigabe=None):
    jetzt = datetime.now().isoformat(timespec="seconds")
    pdf = vermerk.erstellen(g.nutzer["gemeinde"], person, e, liste, a, jetzt, euro, freigabe)
    con.execute("UPDATE einkaeufe SET fertig=?,vermerk=?,pruefsumme=?,hinweis='' WHERE id=?", (jetzt, pdf, hashlib.sha256(pdf).hexdigest(), e["id"]))
    protokoll(con, "Vermerk erstellt", e["id"])


# --- Freigabe durch eine zweite Person ------------------------------------------

def freigabe_noetig(a, liste):
    """Regel der Gemeinde. Ohne Regel bleibt es beim direkten Abschluss."""
    ab = g.nutzer["freigabe_ab"]
    return (ab is not None and a["preis"] >= ab) or len(liste) < g.nutzer["mindest_angebote"]


def darf_freigeben(e):
    """Wer den Einkauf angelegt oder eingereicht hat, gibt ihn nicht selbst frei."""
    return g.freigeben and g.nutzer["id"] not in (e["von"], e["eingereicht_von"])


@app.route("/einkauf/<int:nr>/freigabe", methods=["GET", "POST"])
@angemeldet
def schritt_freigabe(nr):
    with db() as con:
        if request.method == "POST":
            con.execute("BEGIN IMMEDIATE")
        e = einkauf_lesen(con, nr)
        if e["fertig"] or not e["eingereicht"]:
            return redirect(url_for(seite_von(e), nr=nr))
        liste = angebote_lesen(con, nr)
        a = next(x for x in liste if x["id"] == e["auswahl"])
        person = con.execute("SELECT name FROM nutzer WHERE id=?", (e["eingereicht_von"],)).fetchone()["name"]
        darf, eigen, fehler = darf_freigeben(e), g.schreiben and g.nutzer["id"] in (e["von"], e["eingereicht_von"]), ""
        if request.method == "POST":
            was, hinweis = request.form.get("was"), text("hinweis", 500, True)
            if was == "zurueckziehen" and eigen:
                con.execute("UPDATE einkaeufe SET eingereicht=NULL,eingereicht_von=NULL WHERE id=?", (nr,))
                protokoll(con, "Freigabe zurückgezogen", nr)
                return redirect(url_for("schritt_begruendung", nr=nr))
            if not darf:
                abort(403)
            if was == "zurueckgeben":
                if hinweis:
                    con.execute("UPDATE einkaeufe SET eingereicht=NULL,eingereicht_von=NULL,hinweis=? WHERE id=?", (hinweis, nr))
                    protokoll(con, f"Zurückgegeben: {hinweis}", nr)
                    return redirect(url_for("uebersicht"))
                fehler = "Bitte schreiben Sie dazu, was fehlt."
            elif was == "freigeben" and request.form.get("eingereicht") != e["eingereicht"]:
                fehler = "Der Einkauf wurde inzwischen neu eingereicht. Bitte prüfen Sie ihn noch einmal."
            elif was == "freigeben" and ueber_grenze(e, a["preis"]):
                fehler = "Der Wert liegt über der geltenden Grenze. Bitte geben Sie den Einkauf zurück."
            elif was == "freigeben":
                con.execute("UPDATE einkaeufe SET freigegeben_von=? WHERE id=?", (g.nutzer["id"], nr))
                protokoll(con, "Freigegeben", nr)
                abschliessen(con, dict(e), liste, a, person, g.nutzer["name"])
                return redirect(url_for("schritt_vermerk", nr=nr))
            else:
                abort(400)
        historie = verlauf(con, nr)
    return render_template("freigabe.html", e=e, a=a, liste=liste, person=person, darf=darf, eigen=eigen, historie=historie, fehler=fehler), 400 if fehler else 200


@app.get("/einkauf/<int:nr>/vermerk")
@angemeldet
def schritt_vermerk(nr):
    with db() as con:
        e = einkauf_lesen(con, nr)
        if not e["fertig"]:
            return redirect(url_for("schritt_freigabe" if e["eingereicht"] else "schritt_begruendung", nr=nr))
        liste, historie = angebote_lesen(con, nr), verlauf(con, nr)
    return render_template("vermerk.html", e=e, liste=liste, historie=historie, a=next(x for x in liste if x["id"] == e["auswahl"]), schritt=0 if e["nachgetragen"] else 4)


@app.get("/einkauf/<int:nr>/vermerk.pdf")
@angemeldet
def vermerk_pdf(nr):
    with db() as con:
        e = einkauf_lesen(con, nr)
    return send_file(BytesIO(e["vermerk"]), mimetype="application/pdf", as_attachment=True, download_name=f"{'Uebung' if g.spiel else 'Vermerk'}-{nr}.pdf") if e["vermerk"] else abort(404)


def spiel_loeschen(con, spiel):
    """Eine Spielwiese samt erfundenen Personen entfernen. Echte Gemeinden trifft das nie."""
    if not con.execute("SELECT 1 FROM gemeinden WHERE id=? AND spiel_von IS NOT NULL", (spiel,)).fetchone():
        raise ValueError("Keine Spielwiese")
    con.execute("UPDATE sitzungen SET als=NULL WHERE als IN (SELECT id FROM nutzer WHERE gemeinde_id=?)", (spiel,))
    for tabelle in ("protokoll", "ki_nutzung", "einkaeufe", "nutzer"):
        con.execute(f"DELETE FROM {tabelle} WHERE gemeinde_id=?", (spiel,))
    con.execute("DELETE FROM gemeinden WHERE id=?", (spiel,))


# --- Verwaltung durch WP Workers: Gemeinden und Zugänge, keine Einkäufe --------

def zugang_umschalten(con, nr):
    con.execute("UPDATE nutzer SET aktiv=1-aktiv WHERE id=?", (nr,))
    for tabelle in ("sitzungen", "zugaenge", "freischaltungen"):
        con.execute(f"DELETE FROM {tabelle} WHERE nutzer_id=?", (nr,))
    con.execute("DELETE FROM codes WHERE email=(SELECT email FROM nutzer WHERE id=?)", (nr,))


@app.route("/verwaltung", methods=["GET", "POST"])
@angemeldet
def verwaltung():
    if not g.betreiber:
        abort(404)
    fehler = ""
    with db() as con:
        if request.method == "POST":
            con.execute("BEGIN IMMEDIATE")
            was, nr = request.form.get("was"), request.form.get("nr", type=int)
            if was in ("gemeinde", "nutzer"):
                email, name = text("email", 200).lower(), text("name", 120)
                gemeinde = text("gemeinde", 120)
                if not EMAIL.fullmatch(email) or not name or (was == "gemeinde" and not gemeinde):
                    fehler = "Bitte alle Felder ausfüllen."
                elif was == "nutzer" and not con.execute("SELECT 1 FROM gemeinden WHERE id=?", (nr,)).fetchone():
                    abort(404)
                elif con.execute("SELECT 1 FROM nutzer WHERE email=?", (email,)).fetchone():
                    fehler = "Diese E-Mail-Adresse hat schon einen Zugang."
                else:
                    if was == "gemeinde":
                        nr = con.execute("INSERT INTO gemeinden (name,test_bis,erstellt) VALUES (?,?,?)",
                                         (gemeinde, (date.today() + timedelta(days=92)).isoformat(), date.today().isoformat())).lastrowid
                    con.execute("INSERT INTO nutzer (gemeinde_id,email,name,rolle) VALUES (?,?,?,?)", (nr, email, name, "leiten" if was == "gemeinde" else "bearbeiten"))
            elif was == "bis" and re.fullmatch(r"\d{4}-\d\d-\d\d", request.form.get("bis", "")):
                con.execute("UPDATE gemeinden SET test_bis=? WHERE id=?", (request.form["bis"], nr))
            elif was == "aktiv" and nr != g.nutzer["id"]:
                zugang_umschalten(con, nr)
            if not fehler:
                return redirect(url_for("verwaltung"))
        gemeinden = con.execute("SELECT m.*, (SELECT count(*) FROM einkaeufe WHERE gemeinde_id=m.id) AS zahl FROM gemeinden m WHERE spiel_von IS NULL ORDER BY name").fetchall()
        nutzer = con.execute("SELECT * FROM nutzer ORDER BY email").fetchall()
    return render_template("verwaltung.html", gemeinden=gemeinden, nutzer=nutzer, fehler=fehler), 400 if fehler else 200


@app.errorhandler(OverflowError)
def zahl_zu_gross(_):
    return fehlerseite(NotFound())


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(429)
@app.errorhandler(500)
def fehlerseite(ausnahme):
    texte = {403: "Diese Anfrage wurde nicht angenommen. Bitte laden Sie die Seite neu.", 404: "Diese Seite gibt es nicht.", 429: "Das war sehr oft in kurzer Zeit. Bitte versuchen Sie es in einer Stunde wieder.", 413: "Die Datei ist zu groß. Möglich sind höchstens 10 MB."}
    if "nutzer" not in g:
        rechte(None)
    return render_template("fehler.html", text=texte.get(ausnahme.code, "Da ist etwas schiefgegangen. Bitte versuchen Sie es noch einmal.")), ausnahme.code
