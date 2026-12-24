"""Werkzeuge für KI-Programme: ein Satz für den eingebauten Assistenten und für fremde Programme (MCP).

Grenze: Lesen und Entwürfe vorbereiten. Angebote bestätigen, Vermerk erstellen, freigeben und löschen kann nur ein Mensch
in der Oberfläche; dafür gibt es hier absichtlich kein Werkzeug. Jeder Zugriff ist an die Gemeinde in g.nutzer gebunden.
"""
from datetime import date
from decimal import Decimal

from flask import g
from werkzeug.exceptions import HTTPException

import auswertung
import helfer as h
from regeln import ARTEN, GRUNDLAGE, STAND, grenze
from warengruppen import GRUPPEN, name as gruppenname

SEITE = 50


class Abgelehnt(Exception):
    """Verständlicher Grund, der an das KI-Programm zurückgeht."""


def euro_zu_cent(wert):
    c = int((Decimal(str(wert)) * 100).to_integral_value())
    if not 0 < c <= 10 ** 11:
        raise Abgelehnt("Der Betrag ist nicht gültig.")
    return c


def betrag(c):
    return None if c is None else c / 100


def offen_lesen(con, nr):
    try:
        e = h.einkauf_lesen(con, nr)
    except HTTPException:
        raise Abgelehnt("Diesen Einkauf gibt es nicht.") from None
    return e


def entwurf(con, nr):
    e = offen_lesen(con, nr)
    if e["fertig"] or e["eingereicht"]:
        raise Abgelehnt("Dieser Einkauf ist abgeschlossen oder wartet auf Freigabe. Er lässt sich nicht mehr ändern.")
    return e


def bedarf_text(wert):
    wert = h.sauber(wert, 1000, True)
    if len(wert) < 5:
        raise Abgelehnt("Bitte den Bedarf genauer beschreiben.")
    return wert


def kurz(e):
    return {"nummer": e["id"], "bedarf": e["bedarf"], "stand": h.stand_von(e), "geschaetzter_wert_netto_euro": betrag(e["wert"]), "anbieter": e["anbieter"],
            "preis_netto_euro": betrag(e["preis"]), "warengruppe": gruppenname(e["warengruppe"]), "angelegt_am": e["erstellt"][:10], "adresse": f"{h.HERKUNFT}/einkauf/{e['id']}/{'vermerk' if e['fertig'] else 'angebote'}"}


def einkaeufe_auflisten(con, stand="alle", suche="", seite=1):
    liste = [kurz(e) for e in h.einkaeufe_liste(con)]
    if stand != "alle":
        liste = [e for e in liste if e["stand"] == stand]
    if suche:
        liste = [e for e in liste if suche.casefold() in f"{e['bedarf']} {e['anbieter'] or ''} {e['warengruppe']}".casefold()]
    return {"gesamt": len(liste), "seite": seite, "weitere_seiten": len(liste) > seite * SEITE, "einkaeufe": liste[(seite - 1) * SEITE:seite * SEITE]}


def naechster(e, angebote):
    if e["fertig"]:
        return "Der Auftrag ist nachgetragen, hier ist nichts mehr zu tun." if e["nachgetragen"] else "Der Vermerk ist fertig. Bestellung und Rechnung bearbeitet ein Mensch im Vergabehelfer."
    if e["eingereicht"]:
        return "Eine zweite Person muss im Vergabehelfer freigeben."
    if h.ueber_grenze(e):
        return "Der Wert liegt über der Grenze für den Direktauftrag. Die Vergabestelle einbeziehen."
    if e["ki_werte"]:
        return "Ein Mensch muss Bedarf, Art und Wert im Vergabehelfer bestätigen."
    if not angebote:
        return "Angebote hinzufügen."
    if not all(a["geprueft"] for a in angebote):
        return "Ein Mensch muss die Angaben zu den ungeprüften Angeboten im Vergabehelfer bestätigen."
    return "Auswahl und Begründung prüfen, beide Punkte bestätigen und den Vermerk im Vergabehelfer erstellen."


def einkauf_lesen(con, nummer):
    e = offen_lesen(con, nummer)
    angebote = h.angebote_lesen(con, nummer)
    return {"nummer": nummer, "bedarf": e["bedarf"], "art": ARTEN[e["art"]][0], "warengruppe": gruppenname(e["warengruppe"]), "geschaetzter_wert_netto_euro": betrag(e["wert"]),
            "stand": h.stand_von(e), "bedarf_art_wert_von_mensch_bestaetigt": not e["ki_werte"], "hinweis_aus_der_freigabe": e["hinweis"], "begruendung": e["begruendung"], "ausgewaehltes_angebot": e["auswahl"],
            "angebote": [{"nummer": a["id"], "anbieter": a["anbieter"], "preis_netto_euro": betrag(a["preis"]), "lieferzeit": a["lieferzeit"], "von_mensch_geprueft": bool(a["geprueft"])} for a in angebote],
            "naechster_schritt": naechster(e, angebote), "adresse": f"{h.HERKUNFT}/einkauf/{nummer}/{'vermerk' if e['fertig'] else 'angebote'}"}


def auswertung_lesen(con, jahr=None):
    return auswertung.daten(con, jahr or date.today().year, betrag)


def text_schuetzen(e):
    if e["begruendung"] and not e["ki_text"]:
        raise Abgelehnt("Zu diesem Einkauf hat ein Mensch schon eine Begründung geschrieben. Sie ginge dabei verloren. Bitte im Vergabehelfer selbst ändern.")


def wertgrenzen_lesen(con):
    return {"stand": STAND, "grundlage": GRUNDLAGE, "gilt_fuer": "Bayerische Kommunen, je Auftrag, ohne Umsatzsteuer",
            "direktauftrag_bis_einschliesslich_euro": {name: grenze(art) / 100 for art, (name, _) in ARTEN.items()},
            "freigabe_der_gemeinde_ab_euro": betrag(g.nutzer["freigabe_ab"]), "freigabe_bei_weniger_als_angeboten": g.nutzer["mindest_angebote"] or None,
            "warengruppen": GRUPPEN}


def einkauf_anlegen(con, bedarf, wert_euro, art="leistung", warengruppe=""):
    nr = h.einkauf_anlegen(con, {"bedarf": bedarf_text(bedarf), "art": art, "wert": euro_zu_cent(wert_euro), "warengruppe": warengruppe})
    return einkauf_lesen(con, nr)


def einkauf_aendern(con, nummer, bedarf=None, wert_euro=None, art=None, warengruppe=None):
    e = entwurf(con, nummer)
    if (bedarf, wert_euro, art) != (None, None, None):
        text_schuetzen(e)
    h.einkauf_aendern(con, e, {"bedarf": e["bedarf"] if bedarf is None else bedarf_text(bedarf), "art": art or e["art"], "wert": e["wert"] if wert_euro is None else euro_zu_cent(wert_euro),
                               "warengruppe": e["warengruppe"] if warengruppe is None else warengruppe})
    return einkauf_lesen(con, nummer)


def angebot_eintragen(con, nummer, anbieter, preis_netto_euro, lieferzeit=""):
    e = entwurf(con, nummer)
    anbieter = h.sauber(anbieter, 150)
    if not anbieter:
        raise Abgelehnt("Der Anbieter fehlt.")
    if len(h.angebote_lesen(con, nummer)) >= 20:
        raise Abgelehnt("Mehr als 20 Angebote sind nicht möglich.")
    text_schuetzen(e)
    h.angebot_anlegen(con, e, anbieter, euro_zu_cent(preis_netto_euro), h.sauber(lieferzeit, 80))
    return einkauf_lesen(con, nummer)


def begruendung_vorbereiten(con, nummer, angebot, begruendung):
    e, angebote = entwurf(con, nummer), h.angebote_lesen(con, nummer)
    a = next((x for x in angebote if x["id"] == angebot), None)
    if not a:
        raise Abgelehnt("Dieses Angebot gehört nicht zu diesem Einkauf.")
    if not all(x["geprueft"] for x in angebote):
        raise Abgelehnt("Zuerst muss ein Mensch alle Angebote im Vergabehelfer bestätigen.")
    if h.ueber_grenze(e, a["preis"]):
        raise Abgelehnt("Der Preis liegt über der Grenze für den Direktauftrag. Bitte die Vergabestelle einbeziehen.")
    if e["ki_werte"]:
        raise Abgelehnt("Zuerst muss ein Mensch Bedarf, Art und Wert im Vergabehelfer bestätigen.")
    text_schuetzen(e)
    h.geaendert(con, nummer)
    con.execute("UPDATE einkaeufe SET auswahl=?,begruendung=?,ki_text=1 WHERE id=?", (angebot, h.sauber(begruendung, 3000, True), nummer))
    h.protokoll(con, "Auswahl und Begründung vorbereitet", nummer)
    return einkauf_lesen(con, nummer)


NUMMER = {"type": "integer", "minimum": 1, "description": "Nummer des Einkaufs aus einkaeufe_auflisten"}
ART = {"type": "string", "enum": list(ARTEN), "description": "leistung: Waren, Dienstleistungen, freiberufliche Leistungen. bau: Bauleistungen"}
GRUPPE = {"type": "string", "enum": ["", *GRUPPEN], "description": "Zweistellige Warengruppe, Bedeutung über wertgrenzen_lesen. Leer lassen, wenn unklar."}
WERT = {"type": "number", "description": "Geschätzter Wert in Euro ohne Umsatzsteuer. Nur eine Angabe der Person verwenden, nie selbst schätzen."}


def text_feld(laenge, was):
    return {"type": "string", "maxLength": laenge, "description": was}


# Name: (Funktion, schreibt, Titel, Beschreibung, Felder, Pflichtfelder)
WERKZEUGE = {
    "einkaeufe_auflisten": (einkaeufe_auflisten, False, "Einkäufe auflisten", "Einkäufe der Gemeinde mit Stand, Anbieter und Preis. Je Seite 50.", {
        "stand": {"type": "string", "enum": ["alle", "In Arbeit", "Zurückgegeben", "Wartet auf Freigabe", "Vermerk fertig", "Nachgetragen"]},
        "suche": text_feld(100, "Suchwort in Bedarf, Anbieter und Warengruppe"), "seite": {"type": "integer", "minimum": 1}}, []),
    "einkauf_lesen": (einkauf_lesen, False, "Einkauf lesen", "Ein Einkauf mit allen Angeboten, Begründung und nächstem Schritt.", {"nummer": NUMMER}, ["nummer"]),
    "auswertung_lesen": (auswertung_lesen, False, "Auswertung lesen", "Abgeschlossene und nachgetragene Direktaufträge eines Jahres nach Warengruppe und Anbieter.",
                         {"jahr": {"type": "integer", "minimum": 2000, "maximum": 2100}}, []),
    "wertgrenzen_lesen": (wertgrenzen_lesen, False, "Wertgrenzen lesen", "Geltende Grenzen für Direktaufträge in Bayern, Freigaberegeln der Gemeinde und Liste der Warengruppen.", {}, []),
    "einkauf_anlegen": (einkauf_anlegen, True, "Einkauf anlegen", "Neuen Einkauf als Entwurf anlegen. Fehlt der geschätzte Wert, zuerst nachfragen.",
                        {"bedarf": text_feld(1000, "Was gebraucht wird, sachlich und ohne Produktnamen, wenn möglich"), "wert_euro": WERT, "art": ART, "warengruppe": GRUPPE}, ["bedarf", "wert_euro"]),
    "einkauf_aendern": (einkauf_aendern, True, "Einkauf ändern", "Bedarf, Wert, Art oder Warengruppe eines Entwurfs ändern. Ein Mensch bestätigt die Angaben danach im Vergabehelfer. Eine von der KI vorbereitete Begründung wird dabei geleert.",
                        {"nummer": NUMMER, "bedarf": text_feld(1000, "Neuer Text"), "wert_euro": WERT, "art": ART, "warengruppe": GRUPPE}, ["nummer"]),
    "angebot_eintragen": (angebot_eintragen, True, "Angebot eintragen", "Ein vorliegendes Angebot eintragen. Ein Mensch bestätigt die Angaben danach im Vergabehelfer.",
                          {"nummer": NUMMER, "anbieter": text_feld(150, "Name des Unternehmens"), "preis_netto_euro": {"type": "number", "description": "Gesamtpreis ohne Umsatzsteuer in Euro"},
                           "lieferzeit": text_feld(80, "Wie im Angebot")}, ["nummer", "anbieter", "preis_netto_euro"]),
    "begruendung_vorbereiten": (begruendung_vorbereiten, True, "Begründung vorbereiten", "Angebot vormerken und Begründung als Entwurf ablegen. Nur Gründe verwenden, die in den Angeboten stehen oder die Person genannt hat.",
                                {"nummer": NUMMER, "angebot": {"type": "integer", "minimum": 1, "description": "Nummer des Angebots"}, "begruendung": text_feld(3000, "Sachliche Begründung der Auswahl")},
                                ["nummer", "angebot", "begruendung"]),
}


# Diese beiden können einen vorhandenen Entwurf ersetzen.
ERSETZT = {"einkauf_aendern", "begruendung_vorbereiten"}


def schema(name):
    _, _, _, _, felder, pflicht = WERKZEUGE[name]
    return {"type": "object", "properties": felder, "required": pflicht, "additionalProperties": False}


def pruefen(name, werte):
    felder, pflicht = WERKZEUGE[name][4], WERKZEUGE[name][5]
    if not isinstance(werte, dict) or set(werte) - set(felder) or set(pflicht) - set(werte):
        raise Abgelehnt(f"Erlaubte Angaben: {', '.join(felder) or 'keine'}. Pflicht: {', '.join(pflicht) or 'keine'}.")
    for feld, wert in werte.items():
        f = felder[feld]
        gut = {"string": isinstance(wert, str), "integer": type(wert) is int, "number": type(wert) in (int, float) and abs(wert) < 10 ** 12}[f["type"]]
        if not gut or ("enum" in f and wert not in f["enum"]) or (f["type"] == "integer" and not f.get("minimum", wert) <= wert <= f.get("maximum", 2 ** 53)) \
                or (f["type"] == "string" and len(wert) > f.get("maxLength", 3000)):
            raise Abgelehnt(f"Die Angabe „{feld}“ ist nicht gültig.")


def ausfuehren(name, werte):
    """Prüft Eingabe und Rechte und führt in einer Transaktion aus. Abgelehnt trägt immer einen verständlichen Grund."""
    funktion, schreibt = WERKZEUGE[name][:2]
    pruefen(name, werte)
    if schreibt and not g.schreiben:
        raise Abgelehnt("Dieser Zugang darf nur lesen, oder der Test ist beendet.")
    with h.db() as con:
        if schreibt:
            con.execute("BEGIN IMMEDIATE")
        # Der Assistent läuft bis zu einer Minute: Eine Sperre oder neue Aufgabe gilt sofort.
        for n in (g.nutzer, g.echt):
            if not con.execute("SELECT 1 FROM nutzer WHERE id=? AND aktiv=1 AND rolle=?", (n["id"], n["rolle"])).fetchone():
                raise Abgelehnt("Der Zugang wurde inzwischen geändert.")
        return funktion(con, **werte)
