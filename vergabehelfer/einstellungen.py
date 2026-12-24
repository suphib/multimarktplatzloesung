"""Regeln und Personen einer Gemeinde. Nur für die Rolle „leiten“."""
from datetime import datetime

from flask import abort, g, redirect, render_template, request, url_for

import helfer as h
import ki


def regel_setzen(con, ab, anzahl):
    con.execute("UPDATE gemeinden SET freigabe_ab=?,mindest_angebote=?,neu_ab=NULL,neu_angebote=NULL,neu_von=NULL,neu_am=NULL WHERE id=?", (ab, anzahl, g.nutzer["gemeinde_id"]))
    h.protokoll(con, f"Freigaberegel geändert: ab {h.euro(ab) if ab else 'keinem Betrag'}, bei weniger als {anzahl} Angeboten")


@h.app.post("/einstellungen/regel")
@h.angemeldet
def regel_entscheiden():
    """Lockern ist selbst eine Freigabe: Wer es vorschlägt, kann es zurückziehen, aber nicht bestätigen."""
    if not g.freigeben:
        abort(404)
    was = request.form.get("was")
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        v = h.regel_offen(con)
        if v and v["am"] == request.form.get("am"):  # sonst inzwischen geändert: Startseite zeigt den neuen Stand
            if was == "ja" and v["eigen"]:
                abort(403)
            if was == "ja":
                h.protokoll(con, f"Gelockerte Freigaberegel bestätigt, vorgeschlagen von {v['von']}")
                regel_setzen(con, v["ab"], v["anzahl"])
            elif was == "nein":
                con.execute("UPDATE gemeinden SET neu_ab=NULL,neu_angebote=NULL,neu_von=NULL,neu_am=NULL WHERE id=?", (g.nutzer["gemeinde_id"],))
                h.protokoll(con, "Vorschlag zur Freigaberegel zurückgezogen" if v["eigen"] else f"Vorschlag zur Freigaberegel von {v['von']} abgelehnt")
            else:
                abort(400)
    return redirect(url_for("einstellungen") if g.leiten else url_for("uebersicht"))


@h.app.route("/einstellungen", methods=["GET", "POST"])
@h.angemeldet
def einstellungen():
    if not g.leiten:
        abort(404)
    fehler, eigene, neue = "", g.nutzer["gemeinde_id"], None
    with h.db() as con:
        if request.method == "POST":
            con.execute("BEGIN IMMEDIATE")
            was, nr = request.form.get("was"), request.form.get("nr", type=int)
            person = con.execute("SELECT * FROM nutzer WHERE id=? AND gemeinde_id=?", (nr, eigene)).fetchone()
            aus = (was == "aktiv" and request.form.get("aktiv") == "0") or (was in ("ki", "assistent") and request.form.get("an") != "1")
            if not g.offen and not aus:  # Sperren und Abschalten geht immer
                fehler = "Der Test ist beendet. Einstellungen lassen sich nicht mehr ändern."
            elif g.spiel and was not in ("regeln", "brief"):
                fehler = "In der Spielwiese lassen sich nur die Freigaberegeln und der Briefkopf ändern. Personen und KI-Programme verwalten Sie in Ihrer Gemeinde."
            elif was == "regeln":
                roh, anzahl = h.text("freigabe_ab", 30), request.form.get("mindest_angebote", type=int)
                ab = h.cent(roh)
                if (roh and ab is None) or anzahl not in range(0, 6):
                    fehler = "Bitte geben Sie einen Betrag wie 5.000 an oder lassen Sie das Feld leer."
                elif not g.spiel and (ab is not None or anzahl) and con.execute("SELECT count(*) FROM nutzer WHERE gemeinde_id=? AND aktiv=1 AND rolle IN ('freigeben','leiten')", (eigene,)).fetchone()[0] < 2:
                    fehler = "Für eine Freigabe brauchen Sie mindestens zwei Personen, die freigeben dürfen. Bitte zuerst unten ergänzen."
                else:
                    alt = con.execute("SELECT * FROM gemeinden WHERE id=?", (eigene,)).fetchone()
                    lockerer = (alt["freigabe_ab"] is not None and (ab is None or ab > alt["freigabe_ab"])) or anzahl < alt["mindest_angebote"]
                    # Ist sonst niemand da, der bestätigen kann, gilt es sofort. Im Verlauf steht es in jedem Fall.
                    if lockerer and con.execute("SELECT 1 FROM nutzer WHERE gemeinde_id=? AND aktiv=1 AND rolle IN ('freigeben','leiten') AND id<>?", (eigene, g.nutzer["id"])).fetchone():
                        con.execute("UPDATE gemeinden SET neu_ab=?,neu_angebote=?,neu_von=?,neu_am=? WHERE id=?", (ab, anzahl, g.nutzer["id"], datetime.now().isoformat(), eigene))
                        h.protokoll(con, f"Lockerung der Freigaberegel vorgeschlagen: {h.regel_text(ab, anzahl)}")
                    else:
                        regel_setzen(con, ab, anzahl)
            elif was == "brief":
                con.execute("UPDATE gemeinden SET anschrift=?,rechnung_an=? WHERE id=?", (h.text("anschrift", 300, True), h.text("rechnung_an", 200), eigene))
                h.protokoll(con, "Briefkopf geändert")
            elif was == "ki":
                an = request.form.get("an") == "1"
                con.execute("UPDATE gemeinden SET ki_extern=? WHERE id=?", (an, eigene))
                if not an:
                    for tabelle in ("zugaenge", "freischaltungen"):
                        con.execute(f"DELETE FROM {tabelle} WHERE nutzer_id IN (SELECT id FROM nutzer WHERE gemeinde_id=?)", (eigene,))
                h.protokoll(con, "Eigene KI-Programme erlaubt" if an else "Eigene KI-Programme gesperrt und alle getrennt")
            elif was == "assistent":
                an = request.form.get("an") == "1"
                con.execute("UPDATE gemeinden SET assistent=? WHERE id=?", (an, eigene))
                h.protokoll(con, "Eingebauten Assistenten eingeschaltet" if an else "Eingebauten Assistenten ausgeschaltet")
            elif was == "person":
                email, name, rolle = h.text("email", 200).lower(), h.text("name", 120), request.form.get("rolle")
                ende, unser = email.rpartition("@")[2], g.nutzer["email"].rpartition("@")[2]
                neue = {"email": email, "name": name, "rolle": rolle, "ende": ende if ende != unser else ""}
                if not h.EMAIL.fullmatch(email) or not name or rolle not in h.ROLLEN:
                    fehler = "Bitte alle Felder ausfüllen."
                elif con.execute("SELECT 1 FROM nutzer WHERE email=?", (email,)).fetchone():
                    fehler = "Diese E-Mail-Adresse kann nicht angelegt werden. Bitte wenden Sie sich an uns."
                elif con.execute("SELECT count(*) FROM nutzer WHERE gemeinde_id=?", (eigene,)).fetchone()[0] >= 100:
                    fehler = "Mehr als 100 Personen sind nicht möglich."
                elif ende != unser and request.form.get("fremd") != "1":
                    fehler = f"Diese Adresse endet auf @{ende}, Ihre auf @{unser}. Bitte prüfen Sie die Adresse und bestätigen Sie unten, dass die Person für Ihre Gemeinde arbeitet."
                else:
                    con.execute("INSERT INTO nutzer (gemeinde_id,email,name,rolle) VALUES (?,?,?,?)", (eigene, email, name, rolle))
                    h.protokoll(con, f"Zugang für {name} angelegt: {h.ROLLEN[rolle]}{f', Adresse endet auf @{ende}' if ende != unser else ''}")
            elif was in ("rolle", "aktiv") and person and person["id"] != g.nutzer["id"]:
                if was == "aktiv" and request.form.get("aktiv") in ("0", "1"):
                    aktiv = int(request.form["aktiv"])
                    if aktiv != person["aktiv"]:
                        h.zugang_setzen(con, nr, aktiv)
                        h.protokoll(con, f"Zugang für {person['name']} {'freigegeben' if aktiv else 'gesperrt'}")
                elif request.form.get("rolle") in h.ROLLEN:
                    con.execute("UPDATE nutzer SET rolle=? WHERE id=?", (request.form["rolle"], nr))
                    h.protokoll(con, f"Aufgabe von {person['name']} geändert: {h.ROLLEN[request.form['rolle']]}")
            else:
                abort(400)
            if not fehler:
                return redirect(url_for("einstellungen", gespeichert=1))
        m = con.execute("SELECT * FROM gemeinden WHERE id=?", (eigene,)).fetchone()
        personen = con.execute("SELECT * FROM nutzer WHERE gemeinde_id=? ORDER BY aktiv DESC,name", (eigene,)).fetchall()
        historie, ki_weg, regel = h.aenderungen(con), ki.weg(con), h.regel_offen(con)
    return render_template("einstellungen.html", m=m, personen=personen, historie=historie, ki_weg=ki_weg, fehler=fehler, regel=regel, neue=neue if fehler else None, gespeichert=request.args.get("gespeichert") == "1" and not fehler), 400 if fehler else 200
