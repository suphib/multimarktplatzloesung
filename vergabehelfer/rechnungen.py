"""Rechnung gegen Bestellung prüfen: lesen, vergleichen, klären oder bestätigen, bei Mehrpreis mit zweiter Person.

Der Vermerk zum Einkauf bleibt immer unverändert. Bezahlt wird hier nichts.
"""
import re
from datetime import date, datetime
from functools import wraps
from io import BytesIO

from flask import abort, g, redirect, render_template, request, send_file, url_for

import auslesen
import bestellung
import briefe
import erechnung
import helfer as h
import ki
from regeln import cent, cent_oder_null, grenze

SPALTEN = ("id,gemeinde_id,einkauf_id,anbieter,nummer,datum,faellig,netto,steuer,zahlbetrag,quelle,geprueft,dateiname,von,erstellt,fassung,angehalten,ersetzt_durch,mehr,begruendung,hinweis,"
           "eingereicht,eingereicht_von,bestaetigt,bestaetigt_von,freigegeben_von,uebergabe_id,bezahlt_am,bezahlt")
RECHTSFORM = {"gmbh", "mbh", "ohg", "gbr", "inh", "inhaber", "gmbhcokg", "cokg", "und", "die", "der", "haftungsbeschraenkt"}


def erweitert(f):
    """Rechnungen, Kasse und Verträge gibt es nur, wo der Betreiber sie freigeschaltet hat, und in der Spielwiese."""
    @wraps(f)
    @h.angemeldet
    def huelle(**werte):
        return f(**werte) if g.erweitert else abort(404)
    return huelle


def schlicht(wert):
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        wert = wert.casefold().replace(a, b)
    return re.sub(r"[^a-z0-9]+", " ", wert).strip()


def gleicher_name(a, b):
    """„Büro Süd“ und „BUERO SUED GMBH“ sind dieselbe Firma: Alle Wörter des kürzeren Namens kommen im längeren vor."""
    a, b = ({w for w in schlicht(x).split() if len(w) > 2} - RECHTSFORM for x in (a, b))
    return bool(a and b) and (a <= b or b <= a)


def gleiche_nummer(a, b):
    return schlicht(a).replace(" ", "") == schlicht(b).replace(" ", "") != ""


def lesen(con, nr):
    return con.execute(f"SELECT {SPALTEN} FROM rechnungen WHERE id=? AND gemeinde_id=?", (nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)


def liste(con, wo, *werte):
    """Rechnungen der eigenen Gemeinde mit Bedarf und Namen, wo ist fester Text aus diesem Programm."""
    spalten = ",".join("r." + s for s in SPALTEN.split(","))
    return con.execute(f"SELECT {spalten},e.bedarf,n.name AS person,f.name AS freigabe FROM rechnungen r JOIN einkaeufe e ON e.id=r.einkauf_id LEFT JOIN nutzer n ON n.id=r.bestaetigt_von "
                       f"LEFT JOIN nutzer f ON f.id=r.freigegeben_von WHERE r.gemeinde_id=? AND {wo}", (g.nutzer["gemeinde_id"], *werte)).fetchall()


def stand_r(r):
    return ("Ersetzt" if r["ersetzt_durch"] else "Bezahlt" if r["bezahlt_am"] else "An die Kasse übergeben" if r["uebergabe_id"] else "Bestätigt" if r["bestaetigt"] else "Wartet auf Freigabe" if r["eingereicht"]
            else "Wartet auf den Anbieter" if r["angehalten"] else "Zu prüfen" if r["geprueft"] else "Angaben fehlen")


@h.app.context_processor
def allgemein():
    return {"stand_r": stand_r}


# --- Hinzufügen ------------------------------------------------------------------

def bestellt(con, e):
    return bool(e["nachgetragen"] or con.execute("SELECT 1 FROM bestellungen WHERE einkauf_id=? AND bestellt IS NOT NULL", (e["id"],)).fetchone())


def seite(con, e, fehler="", stand=200):
    zeilen = liste(con, "r.einkauf_id=? ORDER BY r.id DESC", e["id"])
    return render_template("rechnungen.html", e=e, a=bestellung.gewaehlt(con, e), liste=zeilen, ki_weg=ki.weg(con) if g.schreiben else "", schritt=0 if e["nachgetragen"] else 6, fehler=fehler), stand


@h.app.get("/einkauf/<int:nr>/rechnung")
@erweitert
def rechnungen_seite(nr):
    with h.db() as con:
        e = h.einkauf_lesen(con, nr)
        if not e["fertig"]:
            return redirect(url_for(h.seite_von(e), nr=nr))
        return seite(con, e) if bestellt(con, e) else redirect(url_for("bestellung", nr=nr))


@h.app.post("/einkauf/<int:nr>/rechnung")
@erweitert
def rechnung_neu(nr):
    """Datei lesen vor der Transaktion, damit niemand darauf wartet."""
    if not g.schreiben:
        abort(403)
    with h.db() as con:
        e = h.einkauf_lesen(con, nr)
        if not e["fertig"] or not bestellt(con, e):
            abort(400)
    datei, werte, quelle, fehler, ohne_ki = request.files.get("datei"), {}, "", "", None
    inhalt = datei.read() if datei and datei.filename else b""
    ist_pdf = inhalt.startswith(b"%PDF-")
    if not inhalt or len(inhalt) > 10 * 1024 * 1024 or not (ist_pdf or inhalt.lstrip(b"\xef\xbb\xbf\xff\xfe \r\n\t").startswith(b"<")):
        fehler = "Bitte laden Sie die Rechnung als PDF- oder XML-Datei mit höchstens 10 MB hoch."
    else:
        try:
            werte = erechnung.lesen(inhalt, "rechnung")
            quelle = "erechnung" if werte else ""
        except erechnung.Unlesbar as grund:
            # Ein PDF ohne lesbare E-Rechnung bleibt ein Beleg, dessen Werte die Person einträgt.
            if not ist_pdf or str(grund) in (erechnung.GUTSCHRIFT, erechnung.WAEHRUNG):
                fehler = str(grund)
    if not fehler and not werte and request.form.get("auslesen") == "1" and h.ki_an():
        ohne_ki = "kontingent" if h.ki_nehmen() else None
        if not ohne_ki:
            try:
                roh = auslesen.rechnung(inhalt, h.ki_an())
                werte = {**roh, "netto": cent(roh.get("netto")), "steuer": cent_oder_null(roh.get("steuer")), "zahlbetrag": cent_oder_null(roh.get("zahlbetrag")),
                         "datum": erechnung.tag(roh.get("datum", "")), "faellig": erechnung.tag(roh.get("faellig", ""))} if any(roh.values()) else {}
                quelle = "ki" if werte else ""
            except Exception as ausnahme:
                h.app.logger.warning("Rechnung nicht ausgelesen: %s", type(ausnahme).__name__)
            ohne_ki = None if quelle else "leer"
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        e = h.einkauf_lesen(con, nr)
        alt = request.form.get("ersetzt", type=int)
        alt = lesen(con, alt) if alt else None
        if alt and (alt["einkauf_id"] != nr or alt["ersetzt_durch"] or alt["bestaetigt"] or alt["eingereicht"]):
            fehler = "Diese Rechnung lässt sich nicht mehr ersetzen."
        if not fehler and con.execute("SELECT count(*) FROM rechnungen WHERE einkauf_id=?", (nr,)).fetchone()[0] >= 50:
            fehler = "Mehr als 50 Rechnungen zu einem Einkauf sind nicht möglich."
        if fehler:
            return seite(con, e, fehler, 400)
        werte = {**dict.fromkeys(("anbieter", "nummer", "datum", "faellig"), ""), **dict.fromkeys(("netto", "steuer", "zahlbetrag")), **werte}
        vollstaendig = quelle == "erechnung" and bool(werte["nummer"] and werte["anbieter"] and werte["netto"]) and None not in (werte["steuer"], werte["zahlbetrag"])
        neu = con.execute("INSERT INTO rechnungen (gemeinde_id,einkauf_id,anbieter,nummer,datum,faellig,netto,steuer,zahlbetrag,quelle,geprueft,dateiname,datei,von,erstellt) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (e["gemeinde_id"], nr, h.sauber(werte["anbieter"], 150), h.sauber(werte["nummer"], 60), werte["datum"], werte["faellig"], werte["netto"], werte["steuer"], werte["zahlbetrag"], quelle, vollstaendig,
                           h.dateiname(datei.filename, ".pdf" if ist_pdf else ".xml"), inhalt, g.nutzer["id"], datetime.now().isoformat(timespec="seconds"))).lastrowid
        h.protokoll(con, "Rechnung hinzugefügt", nr)
        if alt:
            con.execute("UPDATE rechnungen SET ersetzt_durch=?,fassung=fassung+1 WHERE id=?", (neu, alt["id"]))
            h.protokoll(con, f"Rechnung {alt['nummer'] or 'ohne Nummer'} durch eine berichtigte ersetzt", nr)
    return redirect(url_for("rechnung", r_nr=neu, ohne_ki=ohne_ki))


# --- Vergleichen und entscheiden -----------------------------------------------------

def vergleich(con, e, a, r):
    """Alles ohne Umsatzsteuer: Preis der Bestellung gegen alle Rechnungen, die zu ihr schon bestätigt oder eingereicht sind."""
    frueher = con.execute("SELECT coalesce(sum(netto),0) FROM rechnungen WHERE einkauf_id=? AND id<>? AND ersetzt_durch IS NULL AND (bestaetigt IS NOT NULL OR eingereicht IS NOT NULL)"
                          + (" AND coalesce(bestaetigt,eingereicht)<=?" if r["bestaetigt"] else ""), (e["id"], r["id"], *([r["bestaetigt"]] if r["bestaetigt"] else []))).fetchone()[0]
    netto = r["netto"] or 0
    gesamt = frueher + netto
    # Mehrpreis nur, soweit er aus dieser Rechnung kommt: Ein früherer ist schon begründet.
    mehr = r["mehr"] if r["bestaetigt"] or r["eingereicht"] else max(0, min(gesamt - a["preis"], netto))
    satz = r["steuer"] / netto if netto and r["steuer"] is not None else None
    # Mehr als 19 Prozent Umsatzsteuer gibt es nicht. Was darüber liegt, ist Mehrpreis, sonst ließe er sich dort verstecken.
    zuviel = max(0, (r["steuer"] or 0) - (netto * 19 + 50) // 100 - 5)
    if not (r["bestaetigt"] or r["eingereicht"]):
        mehr += zuviel
    return {"frueher": frueher, "gesamt": gesamt, "mehr": mehr, "weniger": max(0, a["preis"] - gesamt), "steuer": round(a["preis"] * min(satz, 0.19)) if satz is not None else None,
            "wert": gesamt + zuviel, "ueber_grenze": gesamt + zuviel > grenze(e["art"]) and mehr > 0, "satz": satz}


def auffaellig(r, a, v):
    """Hinweise zum Nachsehen. Sie sperren nichts."""
    punkte = []
    if not gleicher_name(r["anbieter"], a["anbieter"]):
        punkte.append(f"Die Rechnung kommt von {r['anbieter']}. Bestellt wurde bei {a['anbieter']}.")
    summe = r["netto"] + r["steuer"]
    if summe != r["zahlbetrag"]:
        punkte.append(f"Netto und Umsatzsteuer ergeben {briefe.genau(summe)}, zu zahlen sind laut Rechnung {briefe.genau(r['zahlbetrag'])}. Das kann an einem Abschlag liegen.")
    if not r["steuer"]:
        punkte.append("Die Rechnung weist keine Umsatzsteuer aus. Bitte klären Sie den Grund.")
    elif not 0.0695 < v["satz"] < 0.1905:
        punkte.append("Die Umsatzsteuer passt weder zu 7 noch zu 19 Prozent." + (" Was über 19 Prozent liegt, zählt als Mehrpreis." if v["satz"] > 0.19 else ""))
    if not r["zahlbetrag"]:
        punkte.append("Laut Rechnung ist nichts mehr zu zahlen. Vermerken Sie sie nach dem Bestätigen als bezahlt.")
    if r["quelle"] == "geaendert":
        punkte.append("Die Beträge wurden von Hand geändert und weichen von der E-Rechnung ab.")
    if r["faellig"] and r["faellig"] < date.today().isoformat() and not r["bezahlt_am"]:
        punkte.append(f"Die Rechnung war am {h.datum(r['faellig'])} fällig.")
    if v["ueber_grenze"]:
        punkte.append("Mit dem Mehrpreis liegt der Auftrag über der Grenze für Direktaufträge. Bitte beziehen Sie die Vergabestelle ein.")
    return punkte


def freigabe_noetig(v, e, r):
    """Grund für die zweite Person oder leer. Ohne Regel der Gemeinde oder unter ihrer Grenze entscheidet eine Person allein."""
    ab = g.nutzer["freigabe_ab"]
    if ab is None or v["wert"] < ab:
        return ""
    return (f"{briefe.genau(v['mehr'])} mehr als bestellt" if v["mehr"] else "Der Auftrag wurde nachgetragen und hatte noch keine Freigabe" if e["nachgetragen"]
            else "Beträge weichen von der E-Rechnung ab" if r["quelle"] == "geaendert" else "")


def doppelt(con, r):
    return next((x for x in liste(con, "r.id<>? AND r.ersetzt_durch IS NULL AND r.nummer<>''", r["id"]) if gleiche_nummer(x["nummer"], r["nummer"]) and gleicher_name(x["anbieter"], r["anbieter"])), None)


def angaben_formular():
    return {"anbieter": h.text("anbieter", 150), "nummer": h.text("nummer", 60), "datum": h.tag_feld("datum"), "faellig": h.tag_feld("faellig"), "netto": cent(request.form.get("netto")),
            "steuer": cent_oder_null(request.form.get("steuer")), "zahlbetrag": cent_oder_null(request.form.get("zahlbetrag"))}


@h.app.route("/rechnung/<int:r_nr>", methods=["GET", "POST"])
@erweitert
def rechnung(r_nr):
    with h.db() as con:
        if request.method == "POST":
            if not g.schreiben:
                abort(403)
            con.execute("BEGIN IMMEDIATE")
        r = lesen(con, r_nr)
        e = h.einkauf_lesen(con, r["einkauf_id"])
        a = bestellung.gewaehlt(con, e)
        fehler, ansicht, form = "", request.args.get("ansicht", ""), None
        if request.method == "POST":
            ziel, fehler, ansicht, form = handeln(con, r, e, a)
            if ziel:
                return ziel
        elif not (r["geprueft"] and ansicht != "angaben") and offen(r) and g.schreiben:
            ansicht = "angaben"
        else:
            ansicht = ansicht if ansicht == "begruenden" else ""
        v = vergleich(con, e, a, r) if r["geprueft"] else None
        eigen = g.nutzer["id"] in (r["von"], r["eingereicht_von"], e["von"])
        inhalt = dict(r=r, e=e, a=a, v=v, ansicht=ansicht, form=form, punkte=auffaellig(r, a, v) if v and not r["ersetzt_durch"] else [], freigabe=v and freigabe_noetig(v, e, r), ki_weg=ki.weg(con) if g.schreiben else "",
                      ohne_ki=request.args.get("ohne_ki"), darf=g.freigeben and not eigen,
                      zurueckziehen=g.schreiben and g.nutzer["id"] == r["eingereicht_von"], namen={z["id"]: z["name"] for z in con.execute("SELECT id,name FROM nutzer WHERE gemeinde_id=?", (e["gemeinde_id"],))},
                      historie=h.verlauf(con, e["id"]), heute=date.today().isoformat(), schritt=0 if e["nachgetragen"] else 6, fehler=fehler)
    return render_template("rechnung.html", **inhalt), 400 if fehler else 200


def offen(r):
    return not (r["ersetzt_durch"] or r["bestaetigt"] or r["eingereicht"])


def handeln(con, r, e, a):
    """Liefert die Weiterleitung oder Fehler, Ansicht und eingegebene Werte."""
    was, hier = request.form.get("was"), redirect(url_for("rechnung", r_nr=r["id"]))
    if request.form.get("fassung") != str(r["fassung"]):
        return None, "Die Rechnung wurde inzwischen geändert. Hier steht der neue Stand.", "", None

    def setzen(notiz, **werte):
        con.execute(f"UPDATE rechnungen SET fassung=fassung+1,{','.join(k + '=?' for k in werte)} WHERE id=?", (*werte.values(), r["id"]))
        h.protokoll(con, notiz, e["id"])
        return hier, "", "", None

    jetzt = datetime.now().isoformat(timespec="seconds")
    if was == "angaben" and offen(r):
        w = angaben_formular()
        roh = {**{k: x or "" for k, x in w.items()}, **{k: h.text(k, 30) for k in ("netto", "steuer", "zahlbetrag")}}
        if not (w["anbieter"] and w["nummer"] and w["netto"]) or None in w.values():
            return None, "Bitte füllen Sie alle Felder aus. Beträge zum Beispiel als 2.480,00, Umsatzsteuer und „Zu zahlen“ dürfen 0 sein.", "angaben", roh
        if w["zahlbetrag"] > w["netto"] + w["steuer"] + 5:
            return None, "Zu zahlen ist mehr als Netto und Umsatzsteuer zusammen. Bitte prüfen Sie die Beträge.", "angaben", roh
        gleich = all(r[k] == x for k, x in w.items())
        aus_datei = r["quelle"] in ("erechnung", "geaendert")
        quelle = r["quelle"] if gleich else "hand" if not aus_datei else "geaendert" if any(r[k] not in (None, w[k]) for k in ("netto", "steuer", "zahlbetrag")) else r["quelle"]
        return setzen("Aus der E-Rechnung gelesene Angaben geändert" if aus_datei and not gleich else "Angaben zur Rechnung geprüft", **w, geprueft=1, angehalten=0, hinweis="", quelle=quelle)
    if was == "entfernen" and offen(r):
        con.execute("UPDATE rechnungen SET ersetzt_durch=NULL,fassung=fassung+1 WHERE ersetzt_durch=?", (r["id"],))
        con.execute("DELETE FROM rechnungen WHERE id=?", (r["id"],))
        h.protokoll(con, f"Rechnung {r['nummer'] or 'ohne Nummer'} entfernt", e["id"])
        return redirect(url_for("rechnungen_seite", nr=e["id"])), "", "", None
    if was == "klaeren" and offen(r):
        return setzen("Rechnung angehalten, Klärung mit dem Anbieter", angehalten=1)
    if was == "weiter" and offen(r):
        return setzen("Prüfung der Rechnung fortgesetzt", angehalten=0)
    if was == "bestaetigen" and offen(r) and r["geprueft"] and not r["angehalten"]:
        v, grund = vergleich(con, e, a, r), h.text("grund", 2000, True)
        form = {"grund": grund, "ware": request.form.get("ware") == "1"}
        ansicht = "begruenden" if v["mehr"] else ""
        zwilling = doppelt(con, r)
        if r["zahlbetrag"] > r["netto"] + r["steuer"] + 5:
            return None, "Zu zahlen ist mehr als Netto und Umsatzsteuer zusammen. Bitte klären Sie das mit dem Anbieter oder berichtigen Sie die Angaben.", "", form
        if zwilling:
            return None, f"Die Rechnung {r['nummer']} von {r['anbieter']} gibt es schon bei Einkauf Nr. {zwilling['einkauf_id']}. Bitte prüfen Sie, ob sie doppelt gestellt wurde.", ansicht, form
        if not form["ware"]:
            return None, "Bitte bestätigen Sie, dass alles angekommen und in Ordnung ist. Fehlt noch etwas, warten Sie mit der Rechnung.", ansicht, form
        if v["mehr"] and len(re.findall(r"\w", grund)) < 10:
            return None, "Bitte begründen Sie, warum der Mehrpreis in Ordnung ist.", ansicht, form
        werte = {"mehr": v["mehr"], "begruendung": grund if v["mehr"] else "", "hinweis": ""}
        zweite = freigabe_noetig(v, e, r)
        if zweite:
            if not con.execute("SELECT 1 FROM nutzer WHERE gemeinde_id=? AND aktiv=1 AND rolle IN ('freigeben','leiten') AND id NOT IN (?,?,?)", (e["gemeinde_id"], r["von"], e["von"], g.nutzer["id"])).fetchone():
                return None, "Diese Rechnung braucht eine Freigabe, aber keine andere Person darf freigeben. Das lässt sich unter „Einstellungen“ ändern.", ansicht, form
            return setzen(f"Rechnung {r['nummer']} zur Freigabe eingereicht: {zweite}." + (f" Begründung: {grund}" if v["mehr"] else ""), **werte, eingereicht=jetzt, eingereicht_von=g.nutzer["id"])
        return setzen(f"Rechnung {r['nummer']} bestätigt" + (f", Mehrpreis {briefe.genau(v['mehr'])}. Begründung: {grund}" if v["mehr"] else ""), **werte, bestaetigt=jetzt, bestaetigt_von=g.nutzer["id"])
    if r["eingereicht"] and not r["bestaetigt"]:
        if was == "zurueckziehen" and g.nutzer["id"] == r["eingereicht_von"]:
            return setzen("Freigabe der Rechnung zurückgezogen", eingereicht=None, eingereicht_von=None, mehr=0)
        if was in ("freigeben", "zurueckgeben"):
            if not g.freigeben or g.nutzer["id"] in (r["von"], r["eingereicht_von"], e["von"]):
                abort(403)
            if was == "freigeben":
                return setzen(f"Rechnung {r['nummer']} freigegeben", bestaetigt=jetzt, bestaetigt_von=r["eingereicht_von"], freigegeben_von=g.nutzer["id"])
            hinweis = h.text("hinweis", 500, True)
            if not hinweis:
                return None, "Bitte schreiben Sie dazu, was fehlt.", "", None
            return setzen(f"Rechnung zurückgegeben: {hinweis}", eingereicht=None, eingereicht_von=None, mehr=0, hinweis=hinweis)
    if was == "aufheben" and r["bestaetigt"] and not r["uebergabe_id"] and not r["bezahlt_am"]:
        return setzen(f"Bestätigung der Rechnung {r['nummer']} zurückgenommen", bestaetigt=None, bestaetigt_von=None, freigegeben_von=None, eingereicht=None, eingereicht_von=None, mehr=0)
    if was == "bezahlt" and r["bestaetigt"] and not r["bezahlt_am"]:
        am = h.tag_feld("bezahlt_am")
        if not am or not r["datum"] <= am <= date.today().isoformat():
            return None, "Bitte geben Sie an, wann bezahlt wurde. Der Tag darf nicht in der Zukunft und nicht vor der Rechnung liegen.", "", None
        return setzen(f"Rechnung {r['nummer']} als bezahlt vermerkt", bezahlt_am=am, bezahlt=r["zahlbetrag"])
    if was == "unbezahlt" and r["bezahlt_am"]:
        # Die Buchung dazu darf beim nächsten Kontoauszug wieder erscheinen.
        con.execute("DELETE FROM erledigt WHERE rechnung_id=?", (r["id"],))
        return setzen(f"Vermerk „bezahlt“ zur Rechnung {r['nummer']} zurückgenommen", bezahlt_am=None, bezahlt=None)
    return hier, "", "", None


@h.app.get("/rechnung/<int:r_nr>/datei")
@erweitert
def rechnung_datei(r_nr):
    with h.db() as con:
        r = con.execute("SELECT dateiname,datei FROM rechnungen WHERE id=? AND gemeinde_id=?", (r_nr, g.nutzer["gemeinde_id"])).fetchone() or abort(404)
    return send_file(BytesIO(r["datei"]), mimetype="application/pdf" if r["dateiname"].endswith(".pdf") else "application/octet-stream", as_attachment=True, download_name=r["dateiname"])


def blatt(con, r):
    """Prüfblatt für die Akte und die Kasse, mit Begründung und Namen."""
    e = h.einkauf_lesen(con, r["einkauf_id"])
    name = lambda nr: nr and con.execute("SELECT name FROM nutzer WHERE id=?", (nr,)).fetchone()["name"]  # noqa: E731
    return briefe.pruefblatt(g.nutzer["gemeinde"], e["id"], e["bedarf"], bestellung.gewaehlt(con, e)["preis"], r, name(r["bestaetigt_von"]), name(r["freigegeben_von"]))


@h.app.get("/rechnung/<int:r_nr>/pruefung.pdf")
@erweitert
def rechnung_pruefung(r_nr):
    with h.db() as con:
        r = lesen(con, r_nr)
        return bestellung.pdf(blatt(con, r), f"Pruefung-Rechnung-{r['einkauf_id']}-{r_nr}.pdf") if r["bestaetigt"] else abort(404)


def aufgaben(con):
    """Für die Startseite: Rechnungen, bei denen diese Person etwas tun kann."""
    if not g.erweitert:
        return
    for r in liste(con, "r.ersetzt_durch IS NULL AND r.bestaetigt IS NULL ORDER BY r.faellig='',r.faellig,r.id"):
        if r["eingereicht"]:
            besitzer = con.execute("SELECT von FROM einkaeufe WHERE id=?", (r["einkauf_id"],)).fetchone()["von"]
            if not g.freigeben or g.nutzer["id"] in (r["von"], r["eingereicht_von"], besitzer):
                continue
        elif r["angehalten"]:
            continue
        yield {"titel": f"Rechnung {r['nummer']} von {r['anbieter'] or 'unbekannt'}", "stand": "Freigeben" if r["eingereicht"] else stand_r(r), "bis": r["faellig"] and "fällig " + h.datum(r["faellig"]), "tag": r["faellig"] or "9999", "ziel": url_for("rechnung", r_nr=r["id"])}


def staende(con):
    # Kleinste zuerst, damit bei mehreren Rechnungen die jüngste zählt.
    return {r["einkauf_id"]: "Rechnung: " + stand_r(r)[0].lower() + stand_r(r)[1:] for r in liste(con, "r.ersetzt_durch IS NULL ORDER BY r.id")} if g.erweitert else {}


h.AUFGABEN.append(aufgaben)
h.STAENDE.append(staende)
