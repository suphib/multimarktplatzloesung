"""Laufende Verträge mit berechnetem Kündigungstermin und Erinnerung auf der Startseite. Maßgeblich ist immer der Vertragstext."""
import secrets
from calendar import monthrange
from datetime import date, datetime, timedelta
from io import BytesIO

from flask import abort, g, redirect, render_template, request, send_file, url_for

import helfer as h
from rechnungen import erweitert
from regeln import cent

VORLAUF = 3
SPALTEN = "id,gemeinde_id,titel,partner,laeuft_bis,frist,verlaengert,kosten,dateiname,von,erstellt,fassung,gekuendigt,gekuendigt_zum,geprueft_bis"


def verschieben(ende, monate):
    """Monate ab dem Tag nach dem Ende gerechnet: Drei Monate vor dem 30.04. ist der 31.01."""
    danach = ende + timedelta(days=1)
    jahr, monat = divmod(danach.year * 12 + danach.month - 1 + monate, 12)
    return date(jahr, monat + 1, min(danach.day, monthrange(jahr, monat + 1)[1])) - timedelta(days=1)


def termine(v, heute=None):
    """Ende der laufenden Zeit, letzter Tag für die Kündigung, neues Ende ohne Kündigung und ob der letzte Tag schon vorbei ist."""
    heute, erstes, runde = heute or date.today(), date.fromisoformat(v["laeuft_bis"]), 0
    if v["gekuendigt"] or not v["verlaengert"]:
        # Der Vertrag endet von selbst: Bis dahin muss feststehen, wie es weitergeht.
        ende = v["gekuendigt_zum"] or v["laeuft_bis"]
        return {"ende": ende, "bis": ende, "danach": "", "erinnern": verschieben(date.fromisoformat(ende), -VORLAUF).isoformat(), "vorbei": ende < heute.isoformat()}
    ende, bis, vorher, ende_vorher = erstes, verschieben(erstes, -v["frist"]), None, None
    # Ist die Frist für eine Laufzeit vorbei, zählt die nächste, deren letzter Tag noch kommt.
    while bis < heute and runde < 2000:
        runde, vorher, ende_vorher = runde + 1, bis, ende
        ende = verschieben(erstes, runde * v["verlaengert"])
        bis = verschieben(ende, -v["frist"])
    return {"ende": ende.isoformat(), "bis": bis.isoformat(), "danach": verschieben(ende, v["verlaengert"]).isoformat(), "erinnern": verschieben(bis, -VORLAUF).isoformat(), "vorbei": False,
            "vorher": vorher.isoformat() if vorher else "", "ende_vorher": ende_vorher.isoformat() if ende_vorher else ""}


def verpasst(v, t):
    """Letzter Kündigungstag, der verstrichen ist, ohne dass jemand entschieden hat. Bei kurzen Verlängerungen kommt der nächste ohnehin bald."""
    tag = t.get("vorher", "")
    return tag if tag and v["verlaengert"] > VORLAUF and v["erstellt"][:10] <= tag and v["geprueft_bis"] < tag else ""


def faellig(v, t):
    """Steht auf der Startseite, bis jemand entscheidet: gekündigt oder läuft weiter."""
    return bool(verpasst(v, t)) or (not v["gekuendigt"] and not t["vorbei"] and t["erinnern"] <= date.today().isoformat() and v["geprueft_bis"] != t["bis"])


def alle(con):
    zeilen = con.execute(f"SELECT {SPALTEN} FROM vertraege WHERE gemeinde_id=?", (g.nutzer["gemeinde_id"],)).fetchall()
    return sorted(((v, termine(v)) for v in zeilen), key=lambda x: (bool(x[0]["gekuendigt"]) or x[1]["vorbei"], x[1]["bis"], x[0]["id"]))


def lesen(con, nr):
    return con.execute(f"SELECT {SPALTEN} FROM vertraege WHERE id=? AND gemeinde_id=?", (nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)


@h.app.get("/vertraege")
@erweitert
def vertraege():
    with h.db() as con:
        return render_template("vertraege.html", liste=[(v, t, faellig(v, t), verpasst(v, t)) for v, t in alle(con)])


def monate(name):
    roh = h.text(name, 5) or "0"
    return int(roh) if roh.isascii() and roh.isdigit() and int(roh) <= 120 else None


@h.app.route("/vertrag/neu", methods=["GET", "POST"], endpoint="vertrag_neu")
@h.app.route("/vertrag/<int:v_nr>", methods=["GET", "POST"])
@erweitert
def vertrag(v_nr=None):
    if (v_nr is None or request.method == "POST") and not g.schreiben:
        return redirect(url_for("vertraege"))
    datei = request.files.get("datei") if request.method == "POST" else None
    inhalt = datei.read() if datei and datei.filename else None
    with h.db() as con:
        if request.method == "POST":
            con.execute("BEGIN IMMEDIATE")
        v = lesen(con, v_nr) if v_nr else None
        namen = {z["id"]: z["name"] for z in con.execute("SELECT id,name FROM nutzer WHERE gemeinde_id=?", (g.nutzer["gemeinde_id"],))}
        if request.method != "POST":
            return seite(v, dict(v) if v else {"einmal": secrets.token_hex(8)}, namen)
        if v and request.form.get("fassung") != str(v["fassung"]):
            return seite(v, dict(v), namen, "Der Vertrag wurde inzwischen geändert. Hier steht der neue Stand.", 409)
        was = request.form.get("was", "speichern")
        if v and was in ("gekuendigt", "weiter", "zurueck", "loeschen"):
            zum = h.tag_feld("zum")
            if was == "gekuendigt" and not (zum and "2000-01-01" <= zum <= "2100-12-31"):
                return seite(v, dict(v), namen, "Bitte geben Sie an, wann der Vertrag endet.", 400)
            t = termine(v)
            if was == "weiter" and h.text("termin", 10) != (verpasst(v, t) or t["bis"]):
                return seite(v, dict(v), namen, "Der Termin hat sich inzwischen geändert. Hier steht der neue Stand.", 409)
            return entscheiden(con, v, was, zum)
        w = {"titel": h.text("titel", 200), "partner": h.text("partner", 150), "laeuft_bis": h.tag_feld("laeuft_bis"), "frist": monate("frist"), "verlaengert": monate("verlaengert"), "kosten": cent(request.form.get("kosten"))}
        roh = {**w, "laeuft_bis": w["laeuft_bis"] or "", "frist": h.text("frist", 5), "verlaengert": h.text("verlaengert", 5), "roh": h.text("kosten", 30), "einmal": h.text("einmal", 32)}
        if not (w["titel"] and w["partner"] and w["laeuft_bis"]) or None in (w["frist"], w["verlaengert"]) or (roh["roh"] and not w["kosten"]):
            return seite(v, roh, namen, "Bitte füllen Sie Gegenstand, Vertragspartner und Laufzeit aus. Fristen sind ganze Monate von 0 bis 120, Kosten zum Beispiel 4.320.", 400)
        if not "2000-01-01" <= w["laeuft_bis"] <= "2100-12-31":
            return seite(v, roh, namen, "Bitte prüfen Sie das Datum.", 400)
        if inhalt is not None and (len(inhalt) > 10 * 1024 * 1024 or not inhalt.startswith(b"%PDF-")):
            return seite(v, roh, namen, "Bitte laden Sie den Vertrag als PDF-Datei mit höchstens 10 MB hoch.", 400)
        if inhalt:
            w.update(dateiname=h.dateiname(datei.filename, ".pdf"), datei=inhalt)
        if v:
            con.execute(f"UPDATE vertraege SET fassung=fassung+1,{','.join(k + '=?' for k in w)} WHERE id=?", (*w.values(), v_nr))
            h.protokoll(con, f"Vertrag geändert: {w['titel']}")
        else:
            # Ein zweiter Klick auf dasselbe Formular legt nichts doppelt an.
            if roh["einmal"] and h.zu_viele(con, "einmal", roh["einmal"], 1, 86400):
                return redirect(url_for("vertraege"))
            if con.execute("SELECT count(*) FROM vertraege WHERE gemeinde_id=?", (g.nutzer["gemeinde_id"],)).fetchone()[0] >= 1000:
                return seite(v, roh, namen, "Mehr als 1.000 Verträge sind nicht möglich.", 400)
            w.update(gemeinde_id=g.nutzer["gemeinde_id"], von=g.nutzer["id"], erstellt=datetime.now().isoformat(timespec="seconds"))
            v_nr = con.execute(f"INSERT INTO vertraege ({','.join(w)}) VALUES ({','.join('?' * len(w))})", tuple(w.values())).lastrowid
            h.protokoll(con, f"Vertrag eingetragen: {w['titel']}")
    return redirect(url_for("vertrag", v_nr=v_nr, gespeichert=1))


def entscheiden(con, v, was, zum):
    if was == "loeschen":
        con.execute("DELETE FROM vertraege WHERE id=?", (v["id"],))
        h.protokoll(con, f"Vertrag gelöscht: {v['titel']}")
        return redirect(url_for("vertraege"))
    t = termine(v)
    if was == "gekuendigt":
        con.execute("UPDATE vertraege SET fassung=fassung+1,gekuendigt=?,gekuendigt_zum=? WHERE id=?", (date.today().isoformat(), zum, v["id"]))
        h.protokoll(con, f"Vertrag als gekündigt vermerkt: {v['titel']}, endet am {h.datum(zum)}")
    elif was == "zurueck" and v["gekuendigt"]:
        con.execute("UPDATE vertraege SET fassung=fassung+1,gekuendigt=NULL,gekuendigt_zum=NULL WHERE id=?", (v["id"],))
        h.protokoll(con, f"Kündigungsvermerk zurückgenommen: {v['titel']}")
    elif was == "weiter":
        con.execute("UPDATE vertraege SET fassung=fassung+1,geprueft_bis=? WHERE id=?", (verpasst(v, t) or t["bis"], v["id"]))
        h.protokoll(con, f"Vertrag geprüft, läuft weiter: {v['titel']}")
    return redirect(url_for("vertrag", v_nr=v["id"]))


def seite(v, werte, namen, fehler="", stand=200):
    t = termine(v) if v else None
    return render_template("vertrag.html", v=v, werte=werte, t=t, faellig=v and faellig(v, t), verpasst=v and verpasst(v, t), namen=namen, gespeichert=request.args.get("gespeichert") == "1" and not fehler, fehler=fehler), stand


@h.app.get("/vertrag/<int:v_nr>/datei")
@erweitert
def vertrag_datei(v_nr):
    with h.db() as con:
        v = con.execute("SELECT dateiname,datei FROM vertraege WHERE id=? AND gemeinde_id=? AND datei IS NOT NULL", (v_nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)
    return send_file(BytesIO(v["datei"]), mimetype="application/pdf", as_attachment=True, download_name=v["dateiname"])


def aufgaben(con):
    if g.erweitert:
        for v, t in alle(con):
            if verpasst(v, t):
                yield {"titel": f"{v['titel']}, {v['partner']}", "stand": "Kündigungstermin verstrichen", "bis": f"am {h.datum(verpasst(v, t))}", "tag": "", "ziel": url_for("vertrag", v_nr=v["id"])}
            elif faellig(v, t):
                yield {"titel": f"{v['titel']}, {v['partner']}", "stand": "Kündigen oder weiterlaufen lassen" if v["verlaengert"] else "Vertrag läuft aus", "bis": f"bis {h.datum(t['bis'])}", "tag": t["bis"], "ziel": url_for("vertrag", v_nr=v["id"])}


h.AUFGABEN.append(aufgaben)
