"""Anfrage, Bestellung und Prüfblatt zur Rechnung als PDF. Verschickt wird nichts, das macht die Gemeinde selbst."""
from fpdf import FPDF
from fpdf.fonts import FontFace

from vermerk import SCHRIFT


def genau(cent):
    """Immer mit zwei Nachkommastellen, wie auf Rechnungen üblich."""
    return "" if cent is None else f"{cent // 100:,}".replace(",", ".") + f",{cent % 100:02d}\u00a0€"


def datum(tag):
    return f"{tag[8:10]}.{tag[5:7]}.{tag[:4]}" if tag else ""


def zeile(text, laenge=90):
    """Erste Zeile als Überschrift, gekürzt am Wortende."""
    erste = text.split("\n", 1)[0]
    return erste if len(erste) <= laenge else erste[:laenge].rsplit(" ", 1)[0] + " …"


def teilen(absatz, laenge=1000):
    """Auch ein einzelner sehr langer Absatz muss auf eine Seite passen."""
    while len(absatz) > laenge:
        stelle = absatz.rfind(" ", 1, laenge)
        stelle = stelle if stelle > 0 else laenge
        yield absatz[:stelle]
        absatz = absatz[stelle:].lstrip()
    yield absatz


def stuecke(text):
    """Eine Tabellenzeile passt nur ganz auf eine Seite, lange Texte werden deshalb geteilt."""
    teile = [""]
    for absatz in (stueck for zeile_ in text.split("\n") for stueck in teilen(zeile_)):
        if teile[-1] and (len(teile[-1]) + len(absatz) > 1200 or teile[-1].count("\n") >= 14):
            teile.append("")
        teile[-1] += ("\n" if teile[-1] else "") + absatz
    return teile


class Brief(FPDF):
    def __init__(self, titel):
        super().__init__(format="A4")
        self.set_margins(22, 20, 22)
        self.set_auto_page_break(True, 20)
        self.add_font("LF", "", SCHRIFT / "LibreFranklin-Regular.ttf")
        self.add_font("LF", "B", SCHRIFT / "LibreFranklin-SemiBold.ttf")
        self.set_title(titel)
        self.set_lang("de-DE")
        self.add_page()

    def absatz(self, inhalt, stil="", groesse=11, davor=0, richtung="L"):
        self.ln(davor)
        self.set_font("LF", stil, groesse)
        self.multi_cell(0, groesse * 0.52, inhalt, new_x="LMARGIN", new_y="NEXT", align=richtung)

    def kopf(self, gemeinde, anschrift, tag, nr):
        self.absatz(f"{datum(tag)}\nEinkauf Nr. {nr}", richtung="R")
        self.set_y(20)
        self.absatz(gemeinde, "B")
        if anschrift:
            self.absatz(anschrift)
        self.set_y(max(self.get_y(), 32))

    def angaben(self, zeilen, breiten=(28, 72)):
        self.ln(3)
        self.set_font("LF", "", 11)
        with self.table(col_widths=breiten, text_align="LEFT", v_align="TOP", line_height=6, padding=(1.6, 3, 1.6, 0), borders_layout="HORIZONTAL_LINES", first_row_as_headings=False) as tabelle:
            for titel, wert in zeilen:
                for i, stueck in enumerate(stuecke(wert)):
                    r = tabelle.row()
                    r.cell("" if i else titel, style=FontFace(emphasis="BOLD"))
                    r.cell(stueck)

    def unterschrift(self):
        if self.get_y() > 245:
            self.add_page()
        self.ln(24)
        self.line(22, self.get_y(), 98, self.get_y())
        self.ln(1)
        self.absatz("Unterschrift, Name, Amt", groesse=9.5)


def anfrage(gemeinde, anschrift, tag, nr, a, kontakt):
    pdf = Brief("Anfrage")
    pdf.kopf(gemeinde, anschrift, tag, nr)
    pdf.absatz(f"Bitte um ein Angebot: {zeile(a['leistung'])}", "B", 17, 10)
    pdf.absatz("Sehr geehrte Damen und Herren,", davor=5)
    pdf.absatz("wir bitten um Ihr Angebot für folgende Leistung:", davor=3)
    pdf.angaben([z for z in (("Leistung", a["leistung"]), ("Anforderungen", "\n".join(f"• {x.strip()}" for x in a["anforderungen"].split("\n") if x.strip())),
                             ("Lieferung bis", datum(a["liefern_bis"])), ("Angebot bis", datum(a["angebot_bis"])), ("Angebot an", kontakt)) if z[1]])
    pdf.absatz("Bitte nennen Sie den Gesamtpreis ohne Umsatzsteuer mit allen Nebenkosten, die Lieferzeit und wie lange Ihr Angebot gilt. Gleichwertige Lösungen können Sie anbieten. "
               f"Geben Sie bitte „Einkauf Nr. {nr}“ an.", davor=6)
    pdf.absatz("Diese Anfrage ist unverbindlich. Für das Angebot entstehen uns keine Kosten.", davor=3)
    pdf.absatz("Mit freundlichen Grüßen", davor=5)
    pdf.unterschrift()
    return bytes(pdf.output())


def bestellung(gemeinde, anschrift, tag, nr, b, bedarf, preis):
    pdf = Brief("Bestellung")
    pdf.kopf(gemeinde, anschrift, tag, nr)
    pdf.absatz(b["anschrift"], davor=12)
    pdf.absatz(f"Bestellung: {zeile(bedarf)}", "B", 17, 12)
    pdf.absatz("Sehr geehrte Damen und Herren,", davor=5)
    pdf.absatz(f"wir bestellen auf Grundlage Ihres Angebots{' vom ' + datum(b['angebot_vom']) if b['angebot_vom'] else ''}:", davor=3)
    pdf.angaben([z for z in (("Leistung", bedarf), ("Preis", f"{genau(preis)} ohne Umsatzsteuer"), ("Lieferung bis", datum(b["liefern_bis"])),
                             ("Lieferadresse", b["lieferadresse"]), ("Rechnung an", b["rechnung_an"])) if z[1]])
    pdf.absatz(f"Bitte geben Sie auf der Rechnung „Einkauf Nr. {nr}“ an und bestätigen Sie uns die Bestellung und den Liefertermin.", davor=6)
    pdf.absatz("Mit freundlichen Grüßen", davor=5)
    pdf.unterschrift()
    return bytes(pdf.output())


def pruefblatt(gemeinde, nr, bedarf, bestellt, r, bestaetigt_von, freigegeben_von):
    pdf = Brief("Prüfung der Rechnung")
    pdf.kopf(gemeinde, "", r["bestaetigt"][:10], nr)
    pdf.absatz("Prüfung der Rechnung", "B", 20, 6)
    pdf.angaben([z for z in (("Bestellt", zeile(bedarf, 200)), ("Bestellwert", f"{genau(bestellt)} ohne Umsatzsteuer"), ("Rechnung von", r["anbieter"]), ("Rechnungsnummer", r["nummer"]),
                             ("Rechnungsdatum", datum(r["datum"])), ("Ohne Umsatzsteuer", genau(r["netto"])), ("Davon schon berechnet", genau(r["abzug"]) if r["abzug"] else ""), ("Umsatzsteuer", genau(r["steuer"])), ("Zu zahlen", genau(r["zahlbetrag"])),
                             ("Fällig am", datum(r["faellig"])), ("Mehr als bestellt", genau(r["mehr"]) if r["mehr"] else "nein"), ("Beträge", "gegenüber der E-Rechnung von Hand geändert" if r["quelle"] == "geaendert" else "")) if z[1]], (34, 66))
    if r["begruendung"]:
        pdf.absatz("Begründung für den Mehrpreis", "B", 14, 7)
        pdf.absatz(r["begruendung"], davor=2)
    if r["gleiche"]:
        pdf.absatz("Gleiche Rechnungsnummer", "B", 14, 7)
        pdf.absatz(f"{ {'sammel': 'Sammelrechnung für mehrere Einkäufe. Hier steht nur der Anteil dieses Einkaufs.', 'berichtigt': 'Der Anbieter hat dieselbe Nummer noch einmal verwendet.'}[r['gleiche']] } {r['gleich_grund']}", davor=2)
    pdf.absatz("Bestätigt", "B", 14, 7)
    pdf.absatz("Die Leistung aus dieser Rechnung ist vollständig angekommen und in Ordnung.", davor=2)
    pdf.absatz(f"Bestätigt im Vergabehelfer von {bestaetigt_von}" + (f", freigegeben von {freigegeben_von}" if freigegeben_von else "") + f" am {datum(r['bestaetigt'])}.", davor=2)
    return bytes(pdf.output())
