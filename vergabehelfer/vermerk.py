"""Vermerk zum Direktauftrag als PDF."""
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

from regeln import ARTEN, GRUNDLAGE, STAND, grenze

SCHRIFT = Path(__file__).parent / "schrift"


def erstellen(gemeinde, person, e, angebote, gewaehlt, zeit, euro, freigabe=None):
    pdf = FPDF(format="A4")
    pdf.set_margins(22, 20, 22)
    pdf.set_auto_page_break(True, 20)
    pdf.add_font("LF", "", SCHRIFT / "LibreFranklin-Regular.ttf")
    pdf.add_font("LF", "B", SCHRIFT / "LibreFranklin-SemiBold.ttf")
    pdf.set_title("Vermerk zum Direktauftrag")
    pdf.set_lang("de-DE")
    pdf.add_page()
    tag = f"{zeit[8:10]}.{zeit[5:7]}.{zeit[:4]}"

    def absatz(inhalt, stil="", groesse=11, davor=0):
        pdf.ln(davor)
        pdf.set_font("LF", stil, groesse)
        pdf.multi_cell(0, groesse * 0.52, inhalt, new_x="LMARGIN", new_y="NEXT", align="L")

    absatz(f"{gemeinde}, {tag}")
    absatz("Vermerk zum Direktauftrag", "B", 20, 5)
    for titel, inhalt in (("Bedarf", e["bedarf"]), ("Art", ARTEN[e["art"]][0]), ("Geschätzter Wert", f"{euro(e['wert'])} ohne Umsatzsteuer"),
                          ("Grundlage", f"Direktauftrag bis einschließlich {euro(grenze(e['art']))} ohne Umsatzsteuer, {GRUNDLAGE} ({STAND})")):
        absatz(titel, "B", 11, 3)
        absatz(inhalt)
    absatz("Vorliegende Angebote", "B", 14, 7)
    pdf.ln(2)
    pdf.set_font("LF", "", 10.5)
    with pdf.table(col_widths=(48, 26, 26), text_align=("LEFT", "RIGHT", "LEFT"), line_height=6.5, padding=(1, 3, 1, 0), borders_layout="HORIZONTAL_LINES", headings_style=FontFace(emphasis="BOLD")) as tabelle:
        for zeile in [("Anbieter", "Preis ohne USt.", "Lieferzeit")] + [(a["anbieter"], euro(a["preis"]), a["lieferzeit"] or "keine Angabe") for a in angebote]:
            tabelle.row(zeile)
    absatz("Entscheidung und Begründung", "B", 14, 7)
    absatz(f"Beauftragt werden soll {gewaehlt['anbieter']} für {euro(gewaehlt['preis'])} ohne Umsatzsteuer.", davor=2)
    absatz(e["begruendung"], davor=2)
    absatz("Geprüft", "B", 14, 7)
    absatz("Der Wechsel der Anbieter ist berücksichtigt. Ein eindeutiges Interesse von Anbietern aus dem Ausland ist voraussichtlich nicht gegeben.", davor=2)
    if pdf.get_y() > 245:
        pdf.add_page()
    pdf.ln(24)
    y = pdf.get_y()
    pdf.line(22, y, 98, y)
    pdf.line(112, y, 188, y)
    pdf.set_font("LF", "", 9.5)
    pdf.set_xy(22, y + 1)
    pdf.multi_cell(76, 5, f"Datum, bearbeitet von {person}", align="L")
    pdf.set_xy(112, y + 1)
    pdf.multi_cell(76, 5, f"Freigegeben im Vergabehelfer am {tag} von {freigabe}" if freigabe else "Datum, freigegeben von", align="L")
    return bytes(pdf.output())
