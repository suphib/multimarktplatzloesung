"""Spielwiese: je Person eine eigene erfundene Gemeinde mit fertigen Beispielen, auch schwierigen Fällen.

Sie ist eine normale Gemeinde mit eigenen Personen. Dadurch gelten dieselben Regeln und dieselbe Trennung wie im echten Betrieb,
und nichts daraus erscheint in den Einkäufen, der Auswertung oder der Datenausgabe der echten Gemeinde.
"""
import hashlib
import secrets
from datetime import date, datetime, timedelta
from functools import lru_cache
from io import BytesIO
from xml.sax.saxutils import escape

from flask import abort, g, redirect, request, send_file, url_for
from fpdf import FPDF

import bestellung
import briefe
import helfer as h
import kasse
import vermerk
import vertraege

ORT = "Musterhausen (Spielwiese)"
GRUND = "Ausschlaggebend war: "
ANSCHRIFT = "Hauptstraße 1, 00000 Musterhausen"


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


def beispiel_rechnung(anbieter, nummer, netto, tag, faellig, bedarf, nr, gezahlt=0):
    """E-Rechnung wie von einem Anbieter: PDF zum Ansehen, die Werte stecken als XML darin."""
    steuer = round(netto * 0.19)
    betrag = lambda c: f"{c // 100}.{c % 100:02d}"  # noqa: E731
    xml = ('<?xml version="1.0" encoding="UTF-8"?><Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
           f'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"><cbc:ID>{escape(nummer)}</cbc:ID><cbc:IssueDate>{tag}</cbc:IssueDate><cbc:DueDate>{faellig}</cbc:DueDate>'
           "<cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode><cac:AccountingSupplierParty><cac:Party><cac:PartyLegalEntity>"
           f"<cbc:RegistrationName>{escape(anbieter)}</cbc:RegistrationName></cac:PartyLegalEntity></cac:Party></cac:AccountingSupplierParty>"
           f'<cac:TaxTotal><cbc:TaxAmount currencyID="EUR">{betrag(steuer)}</cbc:TaxAmount></cac:TaxTotal><cac:LegalMonetaryTotal><cbc:TaxExclusiveAmount currencyID="EUR">{betrag(netto)}</cbc:TaxExclusiveAmount>'
           f'<cbc:TaxInclusiveAmount currencyID="EUR">{betrag(netto + steuer)}</cbc:TaxInclusiveAmount><cbc:PayableAmount currencyID="EUR">{betrag(netto + steuer - gezahlt)}</cbc:PayableAmount></cac:LegalMonetaryTotal></Invoice>')
    pdf = briefe.Brief("Rechnung")
    pdf.absatz(anbieter, "B", 16)
    pdf.absatz("Musterweg 1, 00000 Musterstadt")
    pdf.absatz(f"Rechnung {nummer} (erfunden, nur zum Üben)", "B", 14, 12)
    pdf.angaben([("An", ORT), ("Rechnungsdatum", h.datum(tag)), ("Leistung", bedarf), ("Einkauf Nr.", str(nr)), ("Ohne Umsatzsteuer", briefe.genau(netto)), ("Umsatzsteuer 19 %", briefe.genau(steuer)),
                 *([("Schon gezahlt", briefe.genau(gezahlt))] if gezahlt else []), ("Zu zahlen", briefe.genau(netto + steuer - gezahlt)), ("Fällig am", h.datum(faellig))])
    pdf.embed_file(bytes=xml.encode(), basename="xrechnung.xml")
    return bytes(pdf.output())


def beispiel_auszug(offen, tag):
    """Kontoauszug mit passenden Zahlungen, einer unklaren und vielen, die nichts mit Einkäufen zu tun haben."""
    zeilen = [(r["anbieter"], r["zahlbetrag"], f"Rechnung {r['nummer']}", "DBIT") for r in offen]
    zeilen += [("Garten Muster", offen[0]["zahlbetrag"], "Pflege Grünanlage", "DBIT")] if offen else []
    zeilen += [("Stadtwerke Beispiel", 41230, "Abschlag Strom", "DBIT"), ("Muster, Erika", 12000, "Kindergartengebühr", "CRDT"), ("Landkreis Beispiel", 1850000, "Kreisumlage", "DBIT"), ("Probe, Max", 4800, "Hundesteuer", "CRDT")]
    ntry = "".join(f'<Ntry><Amt Ccy="EUR">{b // 100}.{b % 100:02d}</Amt><CdtDbtInd>{art}</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts><BookgDt><Dt>{tag}</Dt></BookgDt><NtryDtls><TxDtls><RltdPties><Cdtr><Pty><Nm>{escape(name)}</Nm></Pty></Cdtr></RltdPties>'
                   f"<RmtInf><Ustrd>{escape(zweck)}</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>" for name, b, zweck, art in zeilen)
    return (f'<?xml version="1.0" encoding="UTF-8"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt><Stmt><Id>UEBUNG-{tag}</Id><Acct><Id><Othr><Id>UEBUNG</Id></Othr></Id></Acct>{ntry}</Stmt></BkToCstmrStmt></Document>').encode()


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
        dict(bedarf="Winterreifen für drei Fahrzeuge des Bauhofs, mit Montage", wert=260000, gruppe="34", uebung="Bestellt, und die Rechnung ist da: Sie liegt 130 € über der Bestellung. Klären Sie das mit dem Anbieter oder begründen Sie den Mehrpreis.",
             angebote=[("Reifen Beispiel", 248000, "1 Woche", 1), ("Autohaus Muster", 259000, "3 Tage", 1), ("Werkstatt Probe", 266000, "1 Woche", 1)], wahl=0, fertig=20,
             grund="Es wurden 3 Angebote verglichen. Reifen Beispiel hat mit 2.480 € den niedrigsten Preis angeboten.", bestellt=1, rechnung=261000),
        dict(bedarf="Sechs Bürostühle für das Bürgerbüro", wert=200000, gruppe="39", uebung="Die Rechnung ist bestätigt. Unter „Kasse“ geben Sie sie weiter und ordnen danach die Zahlung aus dem Kontoauszug zu.",
             angebote=[("Stuhlwerk Beispiel", 189000, "2 Wochen", 1), ("Sitzgut Muster", 194000, "1 Woche", 1), ("Kontor West", 201500, "3 Wochen", 1)], wahl=0, fertig=25,
             grund="Es wurden 3 Angebote verglichen. Stuhlwerk Beispiel hat mit 1.890 € den niedrigsten Preis angeboten.", bestellt=1, rechnung=189000, bestaetigt=1, sammel=1),
        dict(bedarf="Vier Rollcontainer für das Bürgerbüro", wert=90000, gruppe="39", uebung="Sammelrechnung: Dieselbe Rechnungsnummer liegt schon bei den Bürostühlen. Begründen Sie, warum sie nicht doppelt ist. Karl gibt sie frei.",
             angebote=[("Stuhlwerk Beispiel", 76000, "2 Wochen", 1), ("Sitzgut Muster", 81000, "1 Woche", 1), ("Kontor West", 84500, "3 Wochen", 1)], wahl=0, fertig=25,
             grund="Es wurden 3 Angebote verglichen. Stuhlwerk Beispiel hat mit 760 € den niedrigsten Preis angeboten.", bestellt=1, rechnung=76000, sammel=1),
        dict(bedarf="Neuer Bodenbelag für zwei Gruppenräume im Kindergarten", wert=850000, gruppe="44", uebung="Schlussrechnung: 3.000 € wurden schon als Abschlag berechnet und bezahlt. Die neue Rechnung nennt den ganzen Auftrag. Ziehen Sie den Abschlag ab.",
             angebote=[("Bodenleger Beispiel", 820000, "3 Wochen", 1), ("Raum Muster", 845000, "5 Wochen", 1), ("Belag Probe", 871000, "2 Wochen", 1)], wahl=0, fertig=40,
             grund="Es wurden 3 Angebote verglichen. Bodenleger Beispiel hat mit 8.200 € den niedrigsten Preis angeboten.", bestellt=1, abschlag=300000, rechnung=820000),
        dict(bedarf="Spülmaschine für das Feuerwehrhaus", wert=150000, gruppe="39", uebung="Bestellt, die Rechnung fehlt noch. Laden Sie unter „Rechnung“ die Beispielrechnung herunter und wieder hoch.",
             angebote=[("Küchentechnik Beispiel", 142000, "1 Woche", 1), ("Gastro Muster", 148000, "2 Wochen", 1), ("Hausgeräte Probe", 155000, "4 Tage", 1)], wahl=0, fertig=15,
             grund="Es wurden 3 Angebote verglichen. Küchentechnik Beispiel hat mit 1.420 € den niedrigsten Preis angeboten.", bestellt=1),
    ]


def tag_vor(tage):
    """Innerhalb des laufenden Jahres, auch Anfang Januar. -1 steht für das Vorjahr."""
    heute = date.today()
    return date(heute.year - 1, 11, 14) if tage == -1 else max(heute - timedelta(days=tage), date(heute.year, 1, 1))


@lru_cache(maxsize=64)
def beispiel_vermerk(bedarf, zeit):
    f = next(f for f in faelle() if f["bedarf"] == bedarf)
    liste = [{"anbieter": a[0], "preis": a[1], "lieferzeit": a[2]} for a in f["angebote"]]
    return vermerk.erstellen(ORT, "Anna Beispiel", {"bedarf": f["bedarf"], "art": f.get("art", "leistung"), "wert": f["wert"], "begruendung": f["grund"]}, liste, liste[f["wahl"]], zeit, h.euro, "Karl Muster")


def zeit_vor(tage):
    return datetime.combine(tag_vor(tage), datetime.min.time()).replace(hour=10).isoformat(timespec="seconds")


def vorbereiten():
    """Die Vermerke entstehen vor der Schreibsperre, damit niemand auf eine neue Spielwiese wartet."""
    for f in faelle():
        if "fertig" in f:
            beispiel_vermerk(f["bedarf"], zeit_vor(f["fertig"]))


def anlegen(con, nutzer_id):
    for (alt,) in con.execute("SELECT id FROM gemeinden WHERE spiel_von=?", (nutzer_id,)).fetchall():
        h.spiel_loeschen(con, alt)
    heute = date.today().isoformat()
    m = con.execute("INSERT INTO gemeinden (name,test_bis,erstellt,freigabe_ab,mindest_angebote,spiel_von,anschrift,rechnung_an) VALUES (?,'9999-12-31',?,500000,3,?,?,'rechnung@musterhausen.example')", (ORT, heute, nutzer_id, ANSCHRIFT)).lastrowid
    # Diese Adressen gibt es nicht; die Anmeldung schließt Spielwiesen zusätzlich aus.
    wer = {k: con.execute("INSERT INTO nutzer (gemeinde_id,email,name,rolle) VALUES (?,?,?,?)", (m, f"{k}-{secrets.token_hex(8)}@spielwiese.invalid", name, rolle)).lastrowid for k, (name, rolle, _) in h.SPIEL_PERSONEN.items()}
    anna, karl = wer["anna"], wer["karl"]

    def notiz(nr, person, was, zeit, weg=""):
        con.execute("INSERT INTO protokoll (gemeinde_id,nutzer_id,einkauf_id,was,zeit,weg) VALUES (?,?,?,?,?,?)", (m, person, nr, was, zeit, weg))

    # Rückwärts, damit die Übersicht (neueste zuerst) mit dem ersten Beispiel beginnt.
    for f in reversed(faelle()):
        ab = f.get("fertig", f.get("nachtrag"))
        zeit = zeit_vor(ab) if ab is not None else (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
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
            pdf = beispiel_vermerk(f["bedarf"], zeit)
            con.execute("UPDATE einkaeufe SET fertig=?,wechsel=1,ausland=1,eingereicht=?,eingereicht_von=?,freigegeben_von=?,vermerk=?,pruefsumme=? WHERE id=?",
                        (zeit, zeit, anna, karl, pdf, hashlib.sha256(pdf).hexdigest(), nr))
            for person, was in ((anna, "Zur Freigabe eingereicht"), (karl, "Freigegeben"), (karl, "Vermerk erstellt")):
                notiz(nr, person, was, zeit)
            if f.get("bestellt"):
                nachher(con, m, anna, karl, nr, f, notiz)
    ende = vertraege.verschieben(date.today().replace(day=1) - timedelta(days=1), 5)
    for titel, partner, bis, kosten in (("Miete von drei Kopierern", "Technik Beispiel GmbH", ende, 432000), ("Wartung der Aufzüge im Rathaus", "Aufzug Muster", vertraege.verschieben(ende, 9), 186000)):
        con.execute("INSERT INTO vertraege (gemeinde_id,titel,partner,laeuft_bis,frist,verlaengert,kosten,von,erstellt) VALUES (?,?,?,?,3,12,?,?,?)", (m, titel, partner, bis.isoformat(), kosten, anna, heute))
    return anna


def nachher(con, m, anna, karl, nr, f, notiz):
    """Bestellung und Rechnung zu einem fertigen Beispiel."""
    bestellt = min(tag_vor(f["fertig"]) + timedelta(days=1), date.today())
    zeit, anbieter, preis = f"{bestellt.isoformat()}T11:00:00", *f["angebote"][f["wahl"]][:2]
    b = {"anschrift": f"{anbieter}\nMusterweg 1\n00000 Musterstadt", "angebot_vom": "", "liefern_bis": "", "lieferadresse": "Rathaus Musterhausen, Hauptstraße 1", "rechnung_an": "rechnung@musterhausen.example"}
    blatt = briefe.bestellung(ORT, ANSCHRIFT, bestellt.isoformat(), nr, b, f["bedarf"], preis)
    con.execute("INSERT INTO bestellungen (einkauf_id,anschrift,lieferadresse,rechnung_an,bestellt,bestellt_von,schreiben,pruefsumme) VALUES (?,?,?,?,?,?,?,?)",
                (nr, b["anschrift"], b["lieferadresse"], b["rechnung_an"], zeit, anna, blatt, hashlib.sha256(blatt).hexdigest()))
    notiz(nr, anna, "Als bestellt vermerkt", zeit)
    if "rechnung" not in f:
        return
    faellig = (date.today() + timedelta(days=14)).isoformat()

    def rechnung(nummer, netto, stand="", gezahlt=0):
        steuer = round(netto * 0.19)
        zahlen, fertig, bezahlt = netto + steuer - gezahlt, stand in ("bestaetigt", "bezahlt"), stand == "bezahlt"
        con.execute("INSERT INTO rechnungen (gemeinde_id,einkauf_id,anbieter,nummer,datum,faellig,netto,steuer,zahlbetrag,quelle,geprueft,dateiname,datei,von,erstellt,bestaetigt,bestaetigt_von,bezahlt_am,bezahlt) VALUES (?,?,?,?,?,?,?,?,?,'erechnung',1,?,?,?,?,?,?,?,?)",
                    (m, nr, anbieter, nummer, bestellt.isoformat(), faellig, netto, steuer, zahlen, f"Rechnung-{nummer}.pdf", beispiel_rechnung(anbieter, nummer, netto, bestellt.isoformat(), faellig, f["bedarf"], nr, gezahlt), anna, zeit,
                     zeit if fertig else None, anna if fertig else None, zeit[:10] if bezahlt else None, zahlen if bezahlt else None))
        notiz(nr, anna, "Rechnung hinzugefügt", zeit)
        if fertig:
            notiz(nr, anna, f"Rechnung {nummer} bestätigt", zeit)
        if bezahlt:
            notiz(nr, anna, f"Rechnung {nummer} als bezahlt vermerkt", zeit)
        return zahlen

    gezahlt = rechnung(f"RE-{bestellt.year}-{nr}-A", f["abschlag"], "bezahlt") if f.get("abschlag") else 0
    rechnung(f"RE-{bestellt.year}-S1" if f.get("sammel") else f"RE-{bestellt.year}-{nr}", f["rechnung"], "bestaetigt" if f.get("bestaetigt") else "", gezahlt)


@h.app.post("/spielwiese")
@h.angemeldet
def spielwiese():
    was, echt = request.form.get("was"), g.echt
    sitzung = h.digest(request.cookies.get(h.COOKIE, ""))
    if was not in ("start", "neu", "raus", *h.SPIEL_PERSONEN):
        abort(400)
    if echt["test_bis"] < date.today().isoformat():
        return redirect(url_for("uebersicht"))
    if was in ("start", "neu"):
        vorbereiten()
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


@h.app.get("/spielwiese/rechnung/<int:nr>.pdf")
@h.angemeldet
def spiel_rechnung(nr):
    """Rechnung genau in Höhe der Bestellung, auch als „berichtigte“ Rechnung."""
    if not g.spiel:
        abort(404)
    with h.db() as con:
        e = h.einkauf_lesen(con, nr)
        if not e["fertig"]:
            abort(404)
        a, zahl = bestellung.gewaehlt(con, e), con.execute("SELECT count(*) FROM rechnungen WHERE einkauf_id=?", (nr,)).fetchone()[0]
    heute = date.today()
    return bestellung.pdf(beispiel_rechnung(a["anbieter"], f"RE-{heute.year}-{nr}-{zahl + 1}", a["preis"], heute.isoformat(), (heute + timedelta(days=21)).isoformat(), e["bedarf"], nr), f"Beispielrechnung-{nr}.pdf")


@h.app.get("/spielwiese/kontoauszug.xml")
@h.angemeldet
def spiel_auszug():
    if not g.spiel:
        abort(404)
    with h.db() as con:
        inhalt = beispiel_auszug(kasse.unbezahlt(con)[:5], date.today().isoformat())
    return send_file(BytesIO(inhalt), mimetype="application/xml", as_attachment=True, download_name="Beispiel-Kontoauszug.xml")
