"""Spielwiese: je Person eine eigene erfundene Gemeinde mit fertigen Beispielen, auch schwierigen Fällen.

Sie ist eine normale Gemeinde mit eigenen Personen. Dadurch gelten dieselben Regeln und dieselbe Trennung wie im echten Betrieb,
und nichts daraus erscheint in den Einkäufen, der Auswertung oder der Datenausgabe der echten Gemeinde.
"""
import hashlib
import secrets
from datetime import date, datetime, timedelta
from functools import lru_cache
from io import BytesIO

from flask import abort, g, redirect, request, send_file, url_for
from fpdf import FPDF

import helfer as h
import vermerk

ORT = "Musterhausen (Spielwiese)"
GRUND = "Ausschlaggebend war: "


@lru_cache(maxsize=1)
def beispiel_pdf():
    """Ein Angebot mit Stolperstelle: Der Endbetrag enthält die Umsatzsteuer."""
    pdf = FPDF(format="A4")
    pdf.set_margins(22, 24, 22)
    pdf.add_font("LF", "", vermerk.SCHRIFT / "LibreFranklin-Regular.ttf")
    pdf.add_font("LF", "B", vermerk.SCHRIFT / "LibreFranklin-SemiBold.ttf")
    pdf.add_page()
    for stil, groesse, zeile in (("B", 16, "Salzhandel Beispiel GmbH"), ("", 11, "Musterweg 1, 00000 Musterstadt"), ("", 11, " "), ("B", 14, "Angebot 4711 (erfunden, nur zum Üben)"), ("", 11, "An: Bauhof Musterhausen"),
                                 ("", 11, " "), ("", 11, "20 Tonnen Streusalz, lose, frei Bauhof"), ("", 11, "Zwischensumme: 3.780,00 Euro"), ("", 11, "Umsatzsteuer 19 Prozent: 718,20 Euro"),
                                 ("B", 11, "Endbetrag: 4.498,20 Euro"), ("", 11, " "), ("", 11, "Lieferzeit: 1 Woche nach Bestellung")):
        pdf.set_font("LF", stil, groesse)
        pdf.multi_cell(0, 8, zeile, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def faelle():
    """Was, Art, geschätzter Wert, Warengruppe, Übung, Angebote (Anbieter, Preis, Lieferzeit, geprüft) und Stand."""
    return [
        dict(bedarf="12 höhenverstellbare Schreibtische für das Rathaus, mit Lieferung und Aufbau", wert=800000, gruppe="39", uebung="Wechseln Sie oben zu Karl. Er prüft den Einkauf und gibt ihn frei oder mit einem Hinweis zurück.",
             angebote=[("Möbelhaus Nord", 824000, "3 Wochen", 1), ("Büro Süd", 756000, "2 Wochen", 1), ("Kontor West", 739000, "9 Wochen", 1)], wahl=1, wartet=2,
             grund="Es wurden 3 Angebote verglichen. Büro Süd liegt mit 7.560 € um 170 € über dem niedrigsten Preis. " + GRUND + "Lieferung in 2 statt in 9 Wochen. Der Umzug ins Rathaus ist in 4 Wochen."),
        dict(bedarf="20 Tonnen Streusalz für den Bauhof", wert=400000, gruppe="14", uebung="Das Angebot liegt als PDF bei, geprüft ist es noch nicht. Achtung: Der Endbetrag im PDF enthält die Umsatzsteuer, gebraucht wird der Preis ohne.",
             angebote=[("Salzhandel Beispiel GmbH", None, "1 Woche", 0)], pdf=0),
        dict(bedarf="Mobile Beschallungsanlage für die Mehrzweckhalle", wert=1250000, gruppe="32", uebung="Karl hat den Einkauf zurückgegeben. Lesen Sie seinen Hinweis und ergänzen Sie die Begründung.",
             angebote=[("Tonwerk Beispiel", 1240000, "4 Wochen", 1), ("Klangstudio Muster", 1185000, "4 Wochen", 1), ("Eventtechnik Probe", 1390000, "2 Wochen", 1)], wahl=0,
             grund="Es wurden 3 Angebote verglichen. " + GRUND + "besserer Eindruck.", hinweis="Bitte konkret begründen, warum das günstigere Angebot nicht passt. „Besserer Eindruck“ reicht nicht."),
        dict(bedarf="Kommunaltraktor mit Frontlader", wert=10000000, gruppe="16", uebung="Genau an der Grenze: 100.000 € sind noch direkt möglich, das zweite Angebot liegt einen Cent darüber und lässt sich nicht auswählen.",
             angebote=[("Landtechnik Beispiel", 10000000, "3 Monate", 1), ("Traktoren Muster", 10000001, "6 Wochen", 1)]),
        dict(bedarf="Löschfahrzeug für die Feuerwehr", wert=39000000, gruppe="35", uebung="Weit über der Grenze. Der Vergabehelfer verweist an die Vergabestelle und erstellt keinen Vermerk.", angebote=[]),
        dict(bedarf="Fallschutz und Einfassung für den Spielplatz am Bach", art="bau", wert=18000000, gruppe="45", uebung="Bauleistungen haben eine eigene Grenze von 250.000 €. Bei Waren wäre dieser Betrag zu hoch.",
             angebote=[("Garten- und Landschaftsbau Muster", 17650000, "6 Wochen", 1), ("Tiefbau Beispiel", 18420000, "4 Wochen", 1)]),
        dict(bedarf="Kopierpapier für ein Jahr, 400 Pakete", wert=190000, gruppe="30", uebung="Zwei Angebote kosten genau gleich viel. Begründen Sie, was den Ausschlag gibt.",
             angebote=[("Papier Probe", 184000, "3 Tage", 1), ("Bürobedarf Muster", 184000, "2 Wochen", 1), ("Schreibwaren Beispiel", 197550, "", 1)]),
        dict(bedarf="Verlängerung der Softwarepflege für das Einwohnermeldewesen", wert=620000, gruppe="72", uebung="Nur ein Anbieter kommt infrage. Weil weniger als drei Angebote vorliegen, geht der Einkauf zur Freigabe.",
             angebote=[("Kommunalsoftware Beispiel", 615050, "ab 1. Januar", 1)], wahl=0),
        dict(bedarf="Bücher & Medien für die Bücherei, Sachgebiet „Natur <heimisch>“", wert=45000, gruppe="22", uebung="Ganz am Anfang: Es liegt noch kein Angebot vor. Tragen Sie zwei von Hand ein.", angebote=[]),
        dict(bedarf="Drei Laubbläser mit Akku für den Bauhof", wert=210000, gruppe="16", uebung="Eine KI hat diesen Einkauf aus einem Satz vorbereitet. Weiter geht es erst, wenn Sie Bedarf, Art und Wert geprüft haben.", angebote=[], ki=1),
        *[dict(bedarf=f"{n} Tablets für die Grundschule, {teil}. Lieferung", wert=3600000, gruppe="30", uebung="Dreimal einzeln gekauft, zusammen 108.000 €. In der Auswertung erscheint dazu ein Hinweis.",
               angebote=[("Schulgeräte Beispiel", 3600000, "2 Wochen", 1), ("IT-Haus Muster", 3710000, "1 Woche", 1), ("Technik Probe", 3695000, "3 Wochen", 1)], wahl=0, fertig=tage,
               grund="Es wurden 3 Angebote verglichen. Schulgeräte Beispiel hat mit 36.000 € den niedrigsten Preis angeboten.") for n, teil, tage in ((80, 1, 150), (80, 2, 90), (80, 3, 30))],
        dict(bedarf="Reinigungsmittel für Schule und Kindergarten", wert=310000, gruppe="39", uebung="Aus dem Vorjahr. In der Auswertung sehen Sie ihn, wenn Sie das Jahr wechseln.",
             angebote=[("Sauber Beispiel", 298000, "1 Woche", 1), ("Hygiene Muster", 305000, "3 Tage", 1), ("Glanz Probe", 331000, "1 Woche", 1)], wahl=0, fertig=-1,
             grund="Es wurden 3 Angebote verglichen. Sauber Beispiel hat mit 2.980 € den niedrigsten Preis angeboten."),
        dict(bedarf="Erste-Hilfe-Kurs für 16 Beschäftigte", wert=64000, gruppe="80", uebung="Schon erteilt und nur nachgetragen: Der Auftrag zählt in der Auswertung, hat aber keinen Vermerk.",
             angebote=[("Rettungsschule Muster", 64000, "", 1)], wahl=0, nachtrag=12),
    ]


def tag_vor(tage):
    """Innerhalb des laufenden Jahres, auch Anfang Januar. -1 steht für das Vorjahr."""
    heute = date.today()
    return date(heute.year - 1, 11, 14) if tage == -1 else max(heute - timedelta(days=tage), date(heute.year, 1, 1))


def anlegen(con, nutzer_id):
    for (alt,) in con.execute("SELECT id FROM gemeinden WHERE spiel_von=?", (nutzer_id,)).fetchall():
        h.spiel_loeschen(con, alt)
    heute = date.today().isoformat()
    m = con.execute("INSERT INTO gemeinden (name,test_bis,erstellt,freigabe_ab,mindest_angebote,spiel_von) VALUES (?,'9999-12-31',?,500000,3,?)", (ORT, heute, nutzer_id)).lastrowid
    # Diese Adressen gibt es nicht; die Anmeldung schließt Spielwiesen zusätzlich aus.
    wer = {k: con.execute("INSERT INTO nutzer (gemeinde_id,email,name,rolle) VALUES (?,?,?,?)", (m, f"{k}-{secrets.token_hex(8)}@spielwiese.invalid", name, rolle)).lastrowid for k, (name, rolle, _) in h.SPIEL_PERSONEN.items()}
    anna, karl = wer["anna"], wer["karl"]

    def notiz(nr, person, was, zeit, weg=""):
        con.execute("INSERT INTO protokoll (gemeinde_id,nutzer_id,einkauf_id,was,zeit,weg) VALUES (?,?,?,?,?,?)", (m, person, nr, was, zeit, weg))

    # Rückwärts, damit die Übersicht (neueste zuerst) mit dem ersten Beispiel beginnt.
    for f in reversed(faelle()):
        ab = f.get("fertig", f.get("nachtrag"))
        zeit = (datetime.combine(tag_vor(ab), datetime.min.time()).replace(hour=10) if ab is not None else datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
        art = f.get("art", "leistung")
        nr = con.execute("INSERT INTO einkaeufe (gemeinde_id,bedarf,art,wert,warengruppe,uebung,begruendung,hinweis,von,erstellt,ki_werte) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (m, f["bedarf"], art, f["wert"], f["gruppe"], f["uebung"].replace(" €", "\u00a0€"), f.get("grund", ""), f.get("hinweis", ""), anna, zeit, f.get("ki", 0))).lastrowid
        notiz(nr, anna, "Einkauf angelegt", zeit, "KI-Assistent" if f.get("ki") else "")
        nummern = [con.execute("INSERT INTO angebote (einkauf_id,anbieter,preis,lieferzeit,geprueft,dateiname,datei) VALUES (?,?,?,?,?,?,?)",
                               (nr, *a, *(("Angebot-Streusalz.pdf", beispiel_pdf()) if f.get("pdf") == i else (None, None)))).lastrowid for i, a in enumerate(f["angebote"])]
        if "wahl" not in f:
            continue
        con.execute("UPDATE einkaeufe SET auswahl=? WHERE id=?", (nummern[f["wahl"]], nr))
        if f.get("wartet"):
            con.execute("UPDATE einkaeufe SET eingereicht=?,eingereicht_von=?,wechsel=1,ausland=1 WHERE id=?", (zeit, anna, nr))
            notiz(nr, anna, "Zur Freigabe eingereicht", zeit)
        elif f.get("hinweis"):
            notiz(nr, anna, "Zur Freigabe eingereicht", zeit)
            notiz(nr, karl, f"Zurückgegeben: {f['hinweis']}", zeit)
        elif "nachtrag" in f:
            con.execute("UPDATE einkaeufe SET nachgetragen=1,auftrag_am=?,fertig=? WHERE id=?", (zeit[:10], datetime.now().isoformat(timespec="seconds"), nr))
            notiz(nr, anna, "Erteilten Auftrag nachgetragen", zeit)
        elif "fertig" in f:
            liste = h.angebote_lesen(con, nr)
            pdf = vermerk.erstellen(ORT, "Anna Beispiel", {"bedarf": f["bedarf"], "art": art, "wert": f["wert"], "begruendung": f["grund"]}, liste, liste[f["wahl"]], zeit, h.euro, "Karl Muster")
            con.execute("UPDATE einkaeufe SET fertig=?,wechsel=1,ausland=1,eingereicht=?,eingereicht_von=?,freigegeben_von=?,vermerk=?,pruefsumme=? WHERE id=?",
                        (zeit, zeit, anna, karl, pdf, hashlib.sha256(pdf).hexdigest(), nr))
            for person, was in ((anna, "Zur Freigabe eingereicht"), (karl, "Freigegeben"), (karl, "Vermerk erstellt")):
                notiz(nr, person, was, zeit)
    return anna


@h.app.post("/spielwiese")
@h.angemeldet
def spielwiese():
    was, echt = request.form.get("was"), g.echt
    sitzung = h.digest(request.cookies.get(h.COOKIE, ""))
    if was not in ("start", "neu", "raus", *h.SPIEL_PERSONEN):
        abort(400)
    if echt["test_bis"] < date.today().isoformat():
        return redirect(url_for("uebersicht"))
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        if was == "raus":
            person = None
        else:
            vorhanden = con.execute("SELECT id FROM gemeinden WHERE spiel_von=?", (echt["id"],)).fetchone()
            if was == "neu" or not vorhanden:
                if h.zu_viele(con, "spiel", str(echt["id"]), 20):
                    abort(429)
                person = anlegen(con, echt["id"])
            else:
                name = h.SPIEL_PERSONEN[was if was != "start" else "anna"][0]
                person = con.execute("SELECT id FROM nutzer WHERE gemeinde_id=? AND name=?", (vorhanden["id"], name)).fetchone()["id"]
        con.execute("UPDATE sitzungen SET als=? WHERE schluessel=? AND nutzer_id=?", (person, sitzung, echt["id"]))
    return redirect(url_for("uebersicht"))


@h.app.get("/spielwiese/angebot.pdf")
@h.angemeldet
def spiel_angebot():
    return send_file(BytesIO(beispiel_pdf()), mimetype="application/pdf", as_attachment=True, download_name="Beispielangebot.pdf")
