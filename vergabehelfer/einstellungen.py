"""Regeln und Personen einer Gemeinde. Nur für die Rolle „leiten“."""
from flask import abort, g, redirect, render_template, request, url_for

import helfer as h
import ki


@h.app.route("/einstellungen", methods=["GET", "POST"])
@h.angemeldet
def einstellungen():
    if not g.leiten:
        abort(404)
    fehler, eigene = "", g.nutzer["gemeinde_id"]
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
                elif (ab is not None or anzahl) and con.execute("SELECT count(*) FROM nutzer WHERE gemeinde_id=? AND aktiv=1 AND rolle IN ('freigeben','leiten')", (eigene,)).fetchone()[0] < 2:
                    fehler = "Für eine Freigabe brauchen Sie mindestens zwei Personen, die freigeben dürfen. Bitte zuerst unten ergänzen."
                else:
                    con.execute("UPDATE gemeinden SET freigabe_ab=?,mindest_angebote=? WHERE id=?", (ab, anzahl, eigene))
                    h.protokoll(con, f"Freigaberegel geändert: ab {h.euro(ab) if ab else 'keinem Betrag'}, bei weniger als {anzahl} Angeboten")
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
                if not h.EMAIL.fullmatch(email) or not name or rolle not in h.ROLLEN:
                    fehler = "Bitte alle Felder ausfüllen."
                elif con.execute("SELECT 1 FROM nutzer WHERE email=?", (email,)).fetchone():
                    fehler = "Diese E-Mail-Adresse kann nicht angelegt werden. Bitte wenden Sie sich an uns."
                elif con.execute("SELECT count(*) FROM nutzer WHERE gemeinde_id=?", (eigene,)).fetchone()[0] >= 100:
                    fehler = "Mehr als 100 Personen sind nicht möglich."
                else:
                    con.execute("INSERT INTO nutzer (gemeinde_id,email,name,rolle) VALUES (?,?,?,?)", (eigene, email, name, rolle))
                    h.protokoll(con, f"Zugang für {name} angelegt: {h.ROLLEN[rolle]}")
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
        historie, ki_weg = h.aenderungen(con), ki.weg(con)
    return render_template("einstellungen.html", m=m, personen=personen, historie=historie, ki_weg=ki_weg, fehler=fehler, gespeichert=request.args.get("gespeichert") == "1" and not fehler), 400 if fehler else 200
