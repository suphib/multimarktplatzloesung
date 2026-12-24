"""Bestätigte Rechnungen an die Kasse übergeben und Zahlungen aus einem Kontoauszug zuordnen.

Der Vergabehelfer überweist nichts und hat keinen Zugang zu einem Konto. Aus dem Kontoauszug wird nur gespeichert, was zu einer offenen Rechnung passen könnte.
"""
import csv
import io
import re
import zipfile
from datetime import datetime, timedelta

from flask import abort, g, redirect, render_template, request, send_file, url_for

import briefe
import erechnung
import helfer as h
import rechnungen
from auswertung import zelle
from rechnungen import erweitert, gleiche_nummer, gleicher_name, liste, schlicht

GROESSE, ANZAHL = 40 * 1024 * 1024, 100


def bereit(con):
    """Was in eine Übergabe passt, das Älteste zuerst. Der Rest folgt in der nächsten."""
    offen, gewaehlt, menge = liste(con, "r.bestaetigt IS NOT NULL AND r.uebergabe_id IS NULL AND r.bezahlt_am IS NULL ORDER BY r.faellig='',r.faellig,r.id"), [], 0
    for r in offen:
        menge += con.execute("SELECT length(datei) FROM rechnungen WHERE id=?", (r["id"],)).fetchone()[0]
        if len(gewaehlt) >= ANZAHL or (gewaehlt and menge > GROESSE):
            break
        gewaehlt.append(r)
    return gewaehlt, len(offen) - len(gewaehlt)


def unbezahlt(con):
    return liste(con, "r.bestaetigt IS NOT NULL AND r.bezahlt_am IS NULL ORDER BY r.faellig='',r.faellig,r.id")


def seite(con, fehler="", stand=200):
    gemeinde = g.nutzer["gemeinde_id"]
    zur_uebergabe, spaeter = bereit(con)
    auszug = con.execute("SELECT * FROM auszuege WHERE gemeinde_id=? ORDER BY id DESC LIMIT 1", (gemeinde,)).fetchone()
    offen = unbezahlt(con)
    uebergaben = con.execute("SELECT u.*,n.name,(SELECT count(*) FROM rechnungen WHERE uebergabe_id=u.id) AS zahl FROM uebergaben u LEFT JOIN nutzer n ON n.id=u.von WHERE u.gemeinde_id=? ORDER BY u.id DESC LIMIT 20", (gemeinde,)).fetchall()
    zurueck = rechnungen.rueckgaben(con)
    war = {r["id"]: rechnungen.schon_uebergeben(zurueck, r) for r in zur_uebergabe}
    buchungen = con.execute("SELECT * FROM buchungen WHERE gemeinde_id=? ORDER BY rechnung_id IS NULL,tag,id", (gemeinde,)).fetchall()
    return render_template("kasse.html", war=war, doch={b["id"]: z for b in buchungen if not b["rechnung_id"] for z in [zurueckgekommen(b, zurueck)] if z}, bereit=zur_uebergabe, spaeter=spaeter, offen=offen, uebergeben=[r for r in offen if r["uebergabe_id"]], auszug=auszug, uebergaben=uebergaben, zurueck=con.execute("SELECT r.*,n.name FROM rueckgaben r JOIN uebergaben u ON u.id=r.uebergabe_id LEFT JOIN nutzer n ON n.id=r.von WHERE u.gemeinde_id=? ORDER BY r.id", (gemeinde,)).fetchall(), neu=request.args.get("neu", type=int),
                           buchungen=buchungen, nach_nr={r["id"]: r for r in offen}, fehler=fehler), stand


@h.app.get("/kasse")
@erweitert
def kasse():
    with h.db() as con:
        return seite(con)


@h.app.post("/kasse/uebergabe")
@erweitert
def uebergeben():
    if not g.schreiben:
        abort(403)
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        auswahl, _ = bereit(con)
        # Übergeben wird genau, was die Person gesehen hat.
        if not auswahl or request.form.get("stand") != ",".join(f"{r['id']}-{r['fassung']}" for r in auswahl):
            return seite(con, "Die Liste hat sich inzwischen geändert. Hier steht der neue Stand.", 409)
        nr = con.execute("INSERT INTO uebergaben (gemeinde_id,von,erstellt) VALUES (?,?,?)", (g.nutzer["gemeinde_id"], g.nutzer["id"], datetime.now().isoformat(timespec="seconds"))).lastrowid
        for r in auswahl:
            con.execute("UPDATE rechnungen SET uebergabe_id=?,fassung=fassung+1 WHERE id=?", (nr, r["id"]))
            h.protokoll(con, f"Rechnung {r['nummer']} an die Kasse übergeben (Übergabe {nr})", r["einkauf_id"])
    return redirect(url_for("kasse", neu=nr))


@h.app.get("/kasse/uebergabe/<int:u_nr>.zip")
@erweitert
def uebergabe_zip(u_nr):
    ziel, tabelle = io.BytesIO(), io.StringIO()
    w = csv.writer(tabelle, delimiter=";", lineterminator="\r\n")
    w.writerow(["Einkauf Nr.", "Rechnung von", "Rechnungsnummer", "Rechnungsdatum", "Fällig am", "Ohne Umsatzsteuer in Euro", "Umsatzsteuer in Euro", "Zu zahlen in Euro", "Mehr als bestellt in Euro", "Begründung",
                "Bestätigt am", "Bestätigt von", "Freigegeben von", "Beleg", "Prüfung", "Hinweis"])
    with h.db() as con:
        u = con.execute("SELECT * FROM uebergaben WHERE id=? AND gemeinde_id=?", (u_nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)
        with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
            zurueck = rechnungen.rueckgaben(con)
            for r in liste(con, "r.uebergabe_id=? ORDER BY r.faellig='',r.faellig,r.id", u_nr):
                war = [x for x in rechnungen.schon_uebergeben(zurueck, r) if x < u_nr]
                kennung = f"{r['einkauf_id']}-{r['id']}"
                beleg, pruefung = f"Belege/{kennung}-{re.sub(r'[^A-Za-z0-9]+', '-', schlicht(r['anbieter'])).strip('-')[:40]}{r['dateiname'][-4:]}", f"Pruefung/{kennung}.pdf"
                z.writestr(beleg, con.execute("SELECT datei FROM rechnungen WHERE id=?", (r["id"],)).fetchone()[0])
                z.writestr(pruefung, rechnungen.blatt(con, r))
                w.writerow([r["einkauf_id"], zelle(r["anbieter"]), zelle(r["nummer"]), h.datum(r["datum"]), h.datum(r["faellig"]), *(f"{x // 100},{x % 100:02d}" for x in (r["netto"], r["steuer"], r["zahlbetrag"], r["mehr"])),
                            zelle(r["begruendung"]), h.datum(r["bestaetigt"]), zelle(r["person"]), zelle(r["freigabe"]), beleg, pruefung,
                            zelle(". ".join(x for x in (f"War schon in Übergabe {' und '.join(map(str, war))}, bitte nur einmal bezahlen" if war else "", rechnungen.GLEICHE.get(r["gleiche"], ""), f"Enthält {briefe.genau(r['abzug'])} aus früheren Rechnungen, schon abgezogen" if r["abzug"] else "") if x))])
            z.writestr("Rechnungen.csv", "\ufeff" + tabelle.getvalue())
    ziel.seek(0)
    return send_file(ziel, mimetype="application/zip", as_attachment=True, download_name=f"Uebergabe-Kasse-{u['erstellt'][:10]}-{u_nr}.zip")


# --- Kontoauszug -----------------------------------------------------------------

def muster(nummer):
    """„RE-77/1“ steht im Verwendungszweck auch als „RE 77 1“ oder „RE771“, aber nicht in „RE 77 12“."""
    teile = re.findall(r"[a-z]+|\d+", schlicht(nummer))
    return re.compile(r"(?<!\d)" * bool(teile and teile[0].isdigit()) + " ?".join(teile) + r"(?!\d)" * bool(teile and teile[-1].isdigit())) if len("".join(teile)) >= 3 else None


def zuordnen(b, offen, andere=()):
    """Sicher ist ein Treffer nur, wenn der Betrag genau stimmt und Rechnungsnummer oder Name dazu passen. Liefert Nummer, None für unklar oder False für „gehört nicht dazu“. andere sind Nummern schon bezahlter Rechnungen."""
    text = schlicht(b["zweck"])
    zweck = text.replace(" ", "")

    def nummer(r, mindestens):
        n = schlicht(r["nummer"]).replace(" ", "")
        return len(n) >= mindestens and n in zweck

    def genannt(wert):
        m = muster(wert)
        return bool(m and m.search(text))

    genau = [r for r in offen if r["zahlbetrag"] == b["betrag"]]
    for treffer in ([r for r in genau if genannt(r["nummer"])], [r for r in genau if gleicher_name(r["anbieter"], b["name"])]):
        if len(treffer) == 1:
            r = treffer[0]
            # Vor dem Rechnungsdatum gezahlt oder eine andere Rechnung genannt: Dann entscheidet die Person.
            fremd = any(genannt(n) for n in (*andere, *(x["nummer"] for x in offen if x["id"] != r["id"])) if len(schlicht(n)) >= 5 and not gleiche_nummer(n, r["nummer"]))
            return None if fremd or b["tag"] < r["datum"] else r["id"]
        if treffer:
            return None
    # Gleicher Betrag, bekannte Rechnungsnummer oder bis zu fünf Prozent weniger bei gleichem Namen, etwa durch Skonto.
    return None if genau or any(nummer(r, 5) or (gleicher_name(r["anbieter"], b["name"]) and r["zahlbetrag"] * 0.95 <= b["betrag"] < r["zahlbetrag"]) for r in offen) else False


def zurueckgekommen(b, zurueck):
    """Zahlung zu einer Rechnung, die eigentlich von der Kasse zurückkam: Das darf nicht still wegfallen."""
    text = schlicht(b["zweck"])
    return next((z for z in zurueck if z["zahlbetrag"] == b["betrag"] and (gleicher_name(z["anbieter"], b["name"]) or (muster(z["nummer"]) and muster(z["nummer"]).search(text)))), None)


@h.app.post("/kasse/auszug")
@erweitert
def auszug_lesen():
    if not g.schreiben:
        abort(403)
    datei = request.files.get("datei")
    inhalt, fehler, a = datei.read() if datei and datei.filename else b"", "", None
    try:
        if not inhalt:
            raise erechnung.Unlesbar("Bitte wählen Sie die Datei mit dem Kontoauszug aus.")
        a = erechnung.lesen(inhalt, "auszug")
    except erechnung.Unlesbar as grund:
        fehler = str(grund)
    with h.db() as con:
        if fehler:
            return seite(con, fehler, 400)
        gemeinde, offen, jetzt = g.nutzer["gemeinde_id"], unbezahlt(con), datetime.now()
        andere = [r["nummer"] for r in liste(con, "r.bezahlt_am IS NOT NULL")]
        erledigt = {z["kennung"] for z in con.execute("SELECT kennung FROM erledigt WHERE gemeinde_id=?", (gemeinde,))}
        zurueck = rechnungen.rueckgaben(con)
    # Vergleichen ohne Schreibsperre, damit ein großer Auszug niemanden aufhält.
    ausgaenge = {b["kennung"]: b for b in a["ausgaenge"] if b["kennung"] not in erledigt}.values()
    treffer = [(b, x) for b in ausgaenge for x in [zuordnen(b, offen, andere)] if x is not False or zurueckgekommen(b, zurueck)][:500]
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        noch_offen = {r["id"] for r in unbezahlt(con)}
        # Was zwei Monate lang niemand zugeordnet hat, wird gelöscht.
        con.execute("DELETE FROM auszuege WHERE gemeinde_id=? AND erstellt<?", (gemeinde, (jetzt - timedelta(days=60)).isoformat()))
        # Zwei Zahlungen für dieselbe Rechnung: Dann entscheidet die Person.
        nummern = [x for _, x in treffer if x]
        treffer = [(b, x or None) for b, x in treffer]
        treffer = [(b, x if x in noch_offen and nummern.count(x) == 1 else None) for b, x in treffer]
        passt = sum(1 for _, x in treffer if x)
        nr = con.execute("INSERT INTO auszuege (gemeinde_id,tag,gelesen,passt,unklar,von,erstellt) VALUES (?,?,?,?,?,?,?)", (gemeinde, a["tag"], a["gelesen"], passt, len(treffer) - passt, g.nutzer["id"], jetzt.isoformat(timespec="seconds"))).lastrowid
        for b, x in treffer:
            # Derselbe Auszug noch einmal: Die Buchung wird ersetzt, nicht verdoppelt.
            con.execute("DELETE FROM buchungen WHERE gemeinde_id=? AND kennung=?", (gemeinde, b["kennung"]))
            con.execute("INSERT INTO buchungen (gemeinde_id,auszug_id,kennung,tag,name,zweck,betrag,rechnung_id) VALUES (?,?,?,?,?,?,?,?)", (gemeinde, nr, b["kennung"], b["tag"], h.sauber(b["name"], 140) or "Ohne Namen", h.sauber(b["zweck"], 200), b["betrag"], x))
        h.protokoll(con, f"Kontoauszug vom {h.datum(a['tag'])} gelesen: {a['gelesen']} Buchungen, {passt} passend, {len(treffer) - passt} unklar")
    return redirect(url_for("kasse") + "#auszug")


@h.app.post("/kasse/buchung/<int:b_nr>")
@erweitert
def buchung(b_nr):
    if not g.schreiben:
        abort(403)
    r = None
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        b = con.execute("SELECT * FROM buchungen WHERE id=? AND gemeinde_id=?", (b_nr, g.nutzer["gemeinde_id"])).fetchone()
        if not b:
            return redirect(url_for("kasse") + "#auszug")
        if request.form.get("was") == "zuordnen":
            r = next((x for x in unbezahlt(con) if x["id"] == request.form.get("rechnung", type=int)), None)
            if not r:
                return seite(con, "Bitte wählen Sie eine offene Rechnung aus.", 400)
            con.execute("UPDATE rechnungen SET bezahlt_am=?,bezahlt=?,fassung=fassung+1 WHERE id=?", (b["tag"], b["betrag"], r["id"]))
            h.protokoll(con, f"Zahlung vom {h.datum(b['tag'])} der Rechnung {r['nummer']} zugeordnet", r["einkauf_id"])
        elif request.form.get("was") != "verwerfen":
            abort(400)
        # Nur die Prüfsumme bleibt, damit dieselbe Buchung nicht aus dem nächsten Auszug wiederkommt.
        con.execute("INSERT OR REPLACE INTO erledigt (gemeinde_id,kennung,rechnung_id) VALUES (?,?,?)", (b["gemeinde_id"], b["kennung"], r and r["id"]))
        con.execute("DELETE FROM buchungen WHERE id=?", (b_nr,))
    return redirect(url_for("kasse") + "#auszug")


def aufgaben(con):
    if g.erweitert:
        zahl, unklar = len(bereit(con)[0]), con.execute("SELECT count(*) FROM buchungen WHERE gemeinde_id=?", (g.nutzer["gemeinde_id"],)).fetchone()[0]
        if zahl:
            yield {"titel": f"{zahl} bestätigte {'Rechnung' if zahl == 1 else 'Rechnungen'} an die Kasse übergeben", "stand": "Übergeben", "bis": "", "tag": "", "ziel": url_for("kasse")}
        if unklar:
            yield {"titel": f"{unklar} {'Zahlung' if unklar == 1 else 'Zahlungen'} aus dem Kontoauszug zuordnen", "stand": "Zuordnen", "bis": "", "tag": "", "ziel": url_for("kasse") + "#auszug"}


h.AUFGABEN.append(aufgaben)
