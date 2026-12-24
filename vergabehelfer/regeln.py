"""Wertgrenzen für Direktaufträge bayerischer Kommunen, in Cent und ohne Umsatzsteuer.

Quelle: Bayerisches Staatsministerium des Innern, Übersicht „Wertgrenzen kommunaler Auftraggeber“,
Stand 01.01.2026 (gelesen am 23.12.2026). Jeweils „bis einschließlich“.
Befristet bis 31.12.2029 (Art. 20 BayWiVG). Vor Änderungen immer die amtliche Übersicht lesen.
"""
import re
from datetime import date

GUELTIG_AB = date(2026, 1, 1)
GUELTIG_BIS = date(2029, 12, 31)
STAND = "Stand 01.01.2026"
GRUNDLAGE = "Art. 20 BayWiVG und Bekanntmachung über die Vergabe von Aufträgen im kommunalen Bereich"
ARTEN = {"leistung": ("Waren, Dienstleistungen, freiberufliche Leistungen", 100_000_00), "bau": ("Bauleistungen", 250_000_00)}


def grenze(art):
    """Nach Ablauf der Befristung 0: Dann entsteht kein Vermerk mehr auf überholter Grundlage."""
    return ARTEN[art][1] if date.today() <= GUELTIG_BIS else 0


def nachtrag_pruefen(art, tag, preis):
    """Ein nachgetragener Auftrag kann nach anderen Regeln vergeben worden sein. Liefert den Grund oder leer."""
    if not GUELTIG_AB.isoformat() <= tag <= GUELTIG_BIS.isoformat():
        return "Für dieses Datum können andere Wertgrenzen gegolten haben als die hier hinterlegten."
    if preis > ARTEN[art][1]:
        return f"Der Preis liegt über der Grenze für Direktaufträge von {euro(ARTEN[art][1])}."
    return ""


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


def cent_oder_null(roh):
    """Wie cent, lässt aber eine ausdrückliche Null zu, zum Beispiel bei der Umsatzsteuer."""
    return 0 if re.fullmatch(r"\s*0+([.,]0{1,2})?\s*€?\s*", str(roh or "")) else cent(roh)


def euro(wert):
    if not isinstance(wert, int):
        return ""
    ganz = f"{wert // 100:,}".replace(",", ".")
    return f"{ganz} €" if wert % 100 == 0 else f"{ganz},{wert % 100:02d} €"
