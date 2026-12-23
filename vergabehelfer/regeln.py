"""Wertgrenzen für Direktaufträge bayerischer Kommunen, in Cent und ohne Umsatzsteuer.

Quelle: Bayerisches Staatsministerium des Innern, Übersicht „Wertgrenzen kommunaler Auftraggeber“,
Stand 01.01.2026 (gelesen am 23.12.2026). Jeweils „bis einschließlich“.
Befristet bis 31.12.2029 (Art. 20 BayWiVG). Vor Änderungen immer die amtliche Übersicht lesen.
"""
from datetime import date

GUELTIG_BIS = date(2029, 12, 31)
STAND = "Stand 01.01.2026"
GRUNDLAGE = "Art. 20 BayWiVG und Bekanntmachung über die Vergabe von Aufträgen im kommunalen Bereich"
ARTEN = {"leistung": ("Waren, Dienstleistungen, freiberufliche Leistungen", 100_000_00), "bau": ("Bauleistungen", 250_000_00)}


def grenze(art):
    """Nach Ablauf der Befristung 0: Dann entsteht kein Vermerk mehr auf überholter Grundlage."""
    return ARTEN[art][1] if date.today() <= GUELTIG_BIS else 0
