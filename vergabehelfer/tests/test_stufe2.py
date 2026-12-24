import csv
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from datetime import date, timedelta

import pytest
from pypdf import PdfReader

from test_helfer import KOPF, angebot, begruenden, einkauf, fertig, h, leer, rein  # noqa: F401
from test_ausbau import person, sql
import erechnung  # noqa: E402
import gemeinde  # noqa: E402
import ki  # noqa: E402
import spielwiese  # noqa: E402
import vertraege  # noqa: E402
import kasse  # noqa: E402

HEUTE = date.today().isoformat()

CII = """<?xml version="1.0"?><rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:ram" xmlns:udt="urn:udt">
<rsm:ExchangedDocument><ram:ID>2026-88</ram:ID><ram:TypeCode>{art}</ram:TypeCode><ram:IssueDateTime><udt:DateTimeString format="102">20261201</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
<rsm:SupplyChainTradeTransaction><ram:ApplicableHeaderTradeAgreement><ram:SellerTradeParty><ram:Name>Büro Süd GmbH</ram:Name></ram:SellerTradeParty></ram:ApplicableHeaderTradeAgreement>
<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>{geld}</ram:InvoiceCurrencyCode><ram:SpecifiedTradePaymentTerms><ram:DueDateDateTime><udt:DateTimeString format="102">20261231</udt:DateTimeString></ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>
<ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:TaxBasisTotalAmount>7560.00</ram:TaxBasisTotalAmount><ram:TaxTotalAmount currencyID="EUR">1436.40</ram:TaxTotalAmount><ram:GrandTotalAmount>8996.40</ram:GrandTotalAmount><ram:DuePayableAmount>8996.40</ram:DuePayableAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation>
</ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>"""


def beleg(netto=756000, nummer="RE-4471", anbieter="Büro Süd GmbH", faellig="2027-01-20"):
    return spielwiese.beispiel_rechnung(anbieter, nummer, netto, "2026-12-01", faellig, "Schreibtische", 1)


def frei(*nummern):
    for nr in nummern or (1,):
        sql("UPDATE gemeinden SET erweitert=1 WHERE id=?", nr)


def bestellt(b):
    nr, _ = fertig(b)
    assert b.post(f"/einkauf/{nr}/bestellung", was="bestellt", anschrift="Büro Süd\nMusterstraße 5", angebot_vom="2026-12-01", liefern_bis="", lieferadresse="Rathaus", rechnung_an="r@a.example").status_code == 302
    return nr


def hoch(b, nr, inhalt, name="Rechnung.pdf", **mehr):
    return b.c.post(f"/einkauf/{nr}/rechnung", data={"datei": (io.BytesIO(inhalt), name), **mehr}, headers=KOPF, base_url="https://app.test", content_type="multipart/form-data")


def tun(b, r, was, **werte):
    fassung = sql("SELECT fassung FROM rechnungen WHERE id=?", r)[0][0]
    return b.post(f"/rechnung/{r}", was=was, fassung=fassung, **werte)


def neu(b, nr, inhalt, **mehr):
    antwort = hoch(b, nr, inhalt, **mehr)
    assert antwort.status_code == 302, antwort.text
    return int(antwort.location.rsplit("/", 1)[1])


def seiten(pdf):
    return " ".join(" ".join(s.extract_text() for s in PdfReader(io.BytesIO(pdf)).pages).split())


# --- Anfrage und Bestellung --------------------------------------------------------

def test_anfrage_als_pdf():
    a, fremd = rein("a@example.org"), rein("b@example.org")
    nr, _ = einkauf(a)
    assert "Anfrage an Anbieter schreiben" in a.get(f"/einkauf/{nr}/angebote").text
    assert "12 Schreibtische" in a.get(f"/einkauf/{nr}/anfrage").text
    morgen, spaeter = ((date.today() + timedelta(days=t)).isoformat() for t in (5, 30))
    daten = dict(leistung="12 Schreibtische", anforderungen="Platte 160 × 80 cm\nAufbau im 2. Stock", liefern_bis=spaeter, angebot_bis=morgen)
    assert a.post(f"/einkauf/{nr}/anfrage", **daten).location.endswith("/anfrage.pdf")
    inhalt = seiten(a.get(f"/einkauf/{nr}/anfrage.pdf").data)
    assert "Platte 160 × 80 cm" in inhalt and h.datum(morgen) in inhalt and "Person A-Dorf" in inhalt
    assert a.post(f"/einkauf/{nr}/anfrage", **{**daten, "angebot_bis": "2020-01-01"}).status_code == 400
    assert a.post(f"/einkauf/{nr}/anfrage", **{**daten, "liefern_bis": "Unsinn"}).status_code == 400
    assert fremd.get(f"/einkauf/{nr}/anfrage").status_code == 404 and fremd.get(f"/einkauf/{nr}/anfrage.pdf").status_code == 404
    # Freiwillig: Angebote gehen wie bisher ohne Anfrage.
    angebot(a, nr, "Büro Süd", "7.560")


def test_anfrage_sehr_lang():
    a = rein("a@example.org")
    nr, _ = einkauf(a)
    for text in ("Zeile\n" * 330, "lang " * 399, "\n" * 1900 + "Ende"):
        assert a.post(f"/einkauf/{nr}/anfrage", leistung="L\n" * 400 + "Tische", anforderungen=text).status_code == 302
        assert a.get(f"/einkauf/{nr}/anfrage.pdf").data.startswith(b"%PDF-")


def test_anfrage_ki_nur_vorschlag(monkeypatch):
    a = rein("a@example.org")
    nr, _ = einkauf(a)
    monkeypatch.setattr(ki, "weg", lambda con: "azure")
    monkeypatch.setattr(ki, "werte", lambda *_: {"anforderungen": "Aufbau\nGarantie ..."})
    assert a.post(f"/einkauf/{nr}/anfrage/ki", leistung="12 Tische").status_code == 302  # Assistent ist aus
    sql("UPDATE gemeinden SET assistent=1")
    seite = a.post(f"/einkauf/{nr}/anfrage/ki", leistung="12 Tische", anforderungen="Aufbau")
    assert "Garantie ..." in seite.text and "bitte prüfen" in seite.text.lower() and not sql("SELECT 1 FROM anfragen")
    monkeypatch.setattr(ki, "werte", lambda *_: 1 / 0)
    seite = a.post(f"/einkauf/{nr}/anfrage/ki", leistung="12 Tische", anforderungen="Meine Zeile")
    assert seite.status_code == 503 and "Meine Zeile" in seite.text


def test_bestellung():
    a, fremd = rein("a@example.org"), rein("b@example.org")
    nr, _ = einkauf(a)
    assert a.get(f"/einkauf/{nr}/bestellung").location.endswith("/angebote")
    nr, _ = fertig(a)
    vermerk = a.get(f"/einkauf/{nr}/vermerk.pdf").data
    assert "Zur Bestellung" in a.get(f"/einkauf/{nr}/vermerk").text and a.get(f"/einkauf/{nr}/bestellung.pdf").status_code == 404
    assert a.post("/einstellungen", was="brief", anschrift="Hauptstraße 1, 00000 A-Dorf", rechnung_an="rechnung@a-dorf.example").status_code == 302
    assert "rechnung@a-dorf.example" in a.get(f"/einkauf/{nr}/bestellung").text
    daten = dict(anschrift="Büro Süd GmbH\nMusterstraße 5", angebot_vom="2026-12-18", liefern_bis="2027-01-29", lieferadresse="Rathaus", rechnung_an="rechnung@a-dorf.example")
    assert a.post(f"/einkauf/{nr}/bestellung", was="pdf", **{**daten, "anschrift": ""}).status_code == 400
    assert a.post(f"/einkauf/{nr}/bestellung", was="pdf", **daten).location.endswith("/bestellung.pdf")
    inhalt = seiten(a.get(f"/einkauf/{nr}/bestellung.pdf").data)
    for wort in ("7.560,00 €", "18.12.2026", "29.01.2027", f"Einkauf Nr. {nr}", "Hauptstraße 1", "Musterstraße 5"):
        assert wort in inhalt
    assert sql("SELECT bestellt FROM bestellungen")[0][0] is None
    assert a.post(f"/einkauf/{nr}/bestellung", was="bestellt", **daten).status_code == 302
    fest = a.get(f"/einkauf/{nr}/bestellung.pdf").data
    a.post("/einstellungen", was="brief", anschrift="Andere Straße 9", rechnung_an="")
    a.post(f"/einkauf/{nr}/bestellung", was="pdf", **{**daten, "anschrift": "Jemand anders"})
    assert a.get(f"/einkauf/{nr}/bestellung.pdf").data == fest and a.get(f"/einkauf/{nr}/vermerk.pdf").data == vermerk
    assert ">Bestellt<" in a.get("/").text
    # Ohne Freischaltung gibt es weder Rechnung noch Kasse noch Verträge.
    assert "Rechnung hinzufügen" not in a.get(f"/einkauf/{nr}/bestellung").text and "/kasse" not in a.get("/").text
    for pfad in ("/kasse", "/vertraege", "/vertrag/neu", f"/einkauf/{nr}/rechnung"):
        assert a.get(pfad).status_code == 404
    assert hoch(a, nr, beleg()).status_code == 404
    assert fremd.get(f"/einkauf/{nr}/bestellung").status_code == 404 and fremd.post(f"/einkauf/{nr}/bestellung", was="zurueck").status_code == 404 and fremd.get(f"/einkauf/{nr}/bestellung.pdf").status_code == 404
    pruefer = person("p@example.org", "pruefen")
    assert pruefer.get(f"/einkauf/{nr}/bestellung").status_code == 200 and pruefer.post(f"/einkauf/{nr}/bestellung", was="zurueck").status_code == 403
    assert a.post(f"/einkauf/{nr}/bestellung", was="zurueck").status_code == 302 and sql("SELECT bestellt,schreiben FROM bestellungen")[0][:] == (None, None)


# --- Dateien lesen -------------------------------------------------------------------

def test_erechnung_lesen():
    soll = {"anbieter": "Büro Süd GmbH", "nummer": "2026-88", "datum": "2026-12-01", "faellig": "2026-12-31", "netto": 756000, "steuer": 143640, "zahlbetrag": 899640}
    assert erechnung.lesen(CII.format(art=380, geld="EUR").encode(), "rechnung") == soll
    assert erechnung.lesen(beleg(nummer="A & B"), "rechnung")["nummer"] == "A & B"
    from fpdf import FPDF
    leer_pdf = FPDF()
    leer_pdf.add_page()
    assert erechnung.lesen(bytes(leer_pdf.output()), "rechnung") == {}
    for inhalt, teil in ((CII.format(art=381, geld="EUR"), "Gutschrift"), (CII.format(art=380, geld="CHF"), "Euro"), ("<a/>", "keine E-Rechnung"), ("<a>", "ließ sich nicht lesen"),
                         ('<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', "nicht erlaubte")):
        for kodierung in ("utf-8", "utf-16"):
            with pytest.raises(erechnung.Unlesbar, match=teil):
                erechnung.lesen(inhalt.encode(kodierung), "rechnung")


def test_beiliegende_datei_bricht_nichts_ab():
    from fpdf import FPDF
    for inhalt in (b"<kaputt", b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>', b"<a/>"):
        pdf = FPDF()
        pdf.add_page()
        pdf.embed_file(bytes=inhalt, basename="factur-x.xml")
        assert erechnung.lesen(bytes(pdf.output()), "rechnung") == {}


# --- Rechnung prüfen -------------------------------------------------------------------

def test_rechnung_stimmt():
    a, fremd = rein("a@example.org"), rein("b@example.org")
    frei(1, 2)
    nr = bestellt(a)
    r = neu(a, nr, beleg())
    seite = a.get(f"/rechnung/{r}").text
    assert "Stimmt mit der Bestellung überein" in seite and "8.996,40\u00a0€" in seite and "Bitte nachsehen" not in seite
    assert tun(a, r, "bestaetigen").status_code == 400  # ohne Bestätigung der Lieferung
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302
    assert "Bestätigt" in a.get(f"/rechnung/{r}").text and "Rechnung: bestätigt" in a.get("/").text
    blatt = seiten(a.get(f"/rechnung/{r}/pruefung.pdf").data)
    assert "RE-4471" in blatt and "Person A-Dorf" in blatt and "Mehr als bestellt nein" in blatt
    assert a.get(f"/rechnung/{r}/datei").data == sql("SELECT datei FROM rechnungen")[0][0]
    for pfad in (f"/rechnung/{r}", f"/rechnung/{r}/datei", f"/rechnung/{r}/pruefung.pdf", f"/einkauf/{nr}/rechnung"):
        assert fremd.get(pfad).status_code == 404
    assert fremd.post(f"/rechnung/{r}", was="aufheben", fassung="1").status_code == 404 and hoch(fremd, nr, beleg()).status_code == 404
    # Mit Rechnung bleibt die Bestellung stehen.
    assert a.post(f"/einkauf/{nr}/bestellung", was="zurueck").status_code == 400


def test_rechnung_zu_hoch_klaeren_und_ersetzen():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    vermerk = a.get(f"/einkauf/{nr}/vermerk.pdf").data
    r = neu(a, nr, beleg(769000))
    assert "130,00\u00a0€ mehr als bestellt" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "bestaetigen", ware="1").status_code == 400 and tun(a, r, "bestaetigen", ware="1", grund="ok").status_code == 400
    assert tun(a, r, "klaeren").status_code == 302 and "Wartet auf den Anbieter" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "bestaetigen", ware="1", grund="Doch in Ordnung, siehe Telefonat").status_code == 302 and not sql("SELECT bestaetigt FROM rechnungen")[0][0]  # angehalten
    zwei = neu(a, nr, beleg(756000), ersetzt=r)
    assert sql("SELECT ersetzt_durch FROM rechnungen WHERE id=?", r)[0][0] == zwei and "berichtigte Rechnung ersetzt" in a.get(f"/rechnung/{r}").text
    assert tun(a, zwei, "bestaetigen", ware="1").status_code == 302  # gleiche Nummer wie die ersetzte ist erlaubt
    assert hoch(a, nr, beleg(nummer="X"), ersetzt=zwei).status_code == 400
    assert a.get(f"/einkauf/{nr}/vermerk.pdf").data == vermerk


def test_mehrpreis_mit_zweiter_person():
    a, zwei = rein("a@example.org"), person("zwei@example.org", "freigeben")
    frei()
    nr = bestellt(a)
    sql("UPDATE gemeinden SET freigabe_ab=500000 WHERE id=1")
    r = neu(a, nr, beleg(769000))
    grund = "Zusätzlicher Transport in den zweiten Stock, vorab telefonisch vereinbart."
    assert tun(a, r, "bestaetigen", ware="1", grund=grund).status_code == 302
    assert sql("SELECT eingereicht IS NOT NULL,bestaetigt,mehr FROM rechnungen")[0][:] == (1, None, 13000)
    assert "Wartet auf Freigabe" in a.get(f"/rechnung/{r}").text and tun(a, r, "freigeben").status_code == 403
    assert "Freigeben" in zwei.get("/").text and "Diese Rechnung freigeben?" in zwei.get(f"/rechnung/{r}").text
    assert tun(zwei, r, "zurueckgeben").status_code == 400 and tun(zwei, r, "zurueckgeben", hinweis="Bitte Beleg nachreichen").status_code == 302
    assert "Bitte Beleg nachreichen" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "bestaetigen", ware="1", grund=grund).status_code == 302
    alt = sql("SELECT fassung FROM rechnungen")[0][0] - 1
    assert zwei.post(f"/rechnung/{r}", was="freigeben", fassung=alt).status_code == 400  # veraltete Ansicht
    assert tun(zwei, r, "freigeben").status_code == 302
    blatt = seiten(a.get(f"/rechnung/{r}/pruefung.pdf").data)
    assert grund in blatt and "freigegeben von Person freigeben" in blatt and "130,00 €" in blatt


def test_mehrpreis_ohne_freigeber():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    sql("UPDATE gemeinden SET freigabe_ab=500000 WHERE id=1")
    r = neu(a, nr, beleg(769000))
    assert "keine andere Person" in tun(a, r, "bestaetigen", ware="1", grund="Transport in den zweiten Stock").text


def test_teilrechnungen_und_doppelte():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    eins, zwei, drei = neu(a, nr, beleg(500000, "T-001")), neu(a, nr, beleg(256000, "T-002")), neu(a, nr, beleg(10000, "T-003"))
    assert "Weniger als bestellt" in a.get(f"/rechnung/{eins}").text and "2.560,00\u00a0€ sind noch offen" in a.get(f"/rechnung/{eins}").text
    assert tun(a, eins, "bestaetigen", ware="1").status_code == 302 and tun(a, zwei, "bestaetigen", ware="1").status_code == 302
    assert "100,00\u00a0€ mehr als bestellt" in a.get(f"/rechnung/{drei}").text
    # Dieselbe Rechnung noch einmal, auch bei einem anderen Einkauf und anders geschrieben.
    andere = bestellt(a)
    doppelt = neu(a, andere, beleg(500000, "t 001", "BUERO SUED"))
    antwort = tun(a, doppelt, "bestaetigen", ware="1")
    assert antwort.status_code == 400 and "gibt es schon" in antwort.text


def schluss(nummer, gezahlt=0, netto=756000):
    return spielwiese.beispiel_rechnung("Büro Süd GmbH", nummer, netto, "2026-12-01", "2027-01-20", "Tische", 1, gezahlt)


def von_hand(a, r, nummer, netto, steuer, zahlbetrag):
    werte = dict(anbieter="Büro Süd GmbH", nummer=nummer, datum="2026-12-01", faellig="", netto=netto, steuer=steuer, zahlbetrag=zahlbetrag)
    assert tun(a, r, "angaben", **werte).status_code == 302


def test_schlussrechnung_mit_abschlag():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    eins = neu(a, nr, beleg(300000, "A-1"))
    assert tun(a, eins, "bestaetigen", ware="1").status_code == 302
    # Abschlag nicht abgezogen: Das zählt als Mehrpreis und braucht eine Begründung.
    falsch = neu(a, nr, schluss("A-2"))
    assert "Enthält diese Rechnung die früheren?" in a.get(f"/rechnung/{falsch}").text
    assert "zuerst" in tun(a, falsch, "bestaetigen", ware="1", grund="Einfach so in Ordnung").text and tun(a, falsch, "abziehen").status_code == 400 and tun(a, falsch, "abziehen", enthaelt="999").status_code == 400
    assert tun(a, falsch, "abziehen", enthaelt=eins).status_code == 302
    seite = a.get(f"/rechnung/{falsch}").text
    assert "3.570,00\u00a0€ mehr als offen" in seite and "bleiben 5.426,40\u00a0€ zu zahlen" in seite and tun(a, falsch, "bestaetigen", ware="1").status_code == 400
    tun(a, falsch, "neu_fragen")
    assert tun(a, falsch, "dazu").status_code == 302 and "3.000,00\u00a0€ mehr als bestellt" in a.get(f"/rechnung/{falsch}").text
    r = neu(a, nr, schluss("A-3", 357000))
    assert tun(a, r, "abziehen", enthaelt=eins).status_code == 302
    seite = a.get(f"/rechnung/{r}").text
    assert "Stimmt mit der Bestellung überein" in seite and "4.560,00\u00a0€" in seite and "Bitte nachsehen" not in seite
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and sql("SELECT mehr,abzug FROM rechnungen WHERE id=?", r)[0][:] == (0, 300000)
    assert "Davon schon berechnet 3.000,00 €" in seiten(a.get(f"/rechnung/{r}/pruefung.pdf").data)
    # Danach ist der Auftrag voll berechnet.
    assert "10,00\u00a0€ mehr als bestellt" in a.get(f"/rechnung/{neu(a, nr, beleg(1000, 'A-4'))}").text


def test_abschlag_nach_vorkasse_versteckt_nichts():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    eins = neu(a, nr, beleg(300000, "A-1"))
    von_hand(a, eins, "A-1", "3.000", "570", "0")
    assert tun(a, eins, "bestaetigen", ware="1").status_code == 302
    r = neu(a, nr, schluss("A-2"))
    tun(a, r, "abziehen", enthaelt=eins)
    assert "3.570,00\u00a0€ mehr als offen" in a.get(f"/rechnung/{r}").text


def test_schlussrechnung_enthaelt_nur_den_abschlag():
    """Bestellt 7.560: Abschlag 3.000, getrennte Lieferung 1.000, Schlussrechnung über die übrigen 6.560 mit Abschlag."""
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    eins, zwei = neu(a, nr, beleg(300000, "A-1")), neu(a, nr, beleg(100000, "L-1"))
    for x in (eins, zwei):
        assert tun(a, x, "bestaetigen", ware="1").status_code == 302
    r = neu(a, nr, schluss("A-2", 357000, 656000))
    assert tun(a, r, "abziehen", enthaelt=eins).status_code == 302 and "Stimmt mit der Bestellung überein" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302


def test_schlussrechnung_unter_dem_bestellwert():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    eins = neu(a, nr, beleg(300000, "A-1"))
    tun(a, eins, "bestaetigen", ware="1")
    r = neu(a, nr, schluss("A-2", 0, 450000))
    assert "Enthält diese Rechnung die früheren?" in a.get(f"/rechnung/{r}").text and tun(a, r, "bestaetigen", ware="1").status_code == 400
    tun(a, r, "abziehen", enthaelt=eins)
    assert "3.570,00\u00a0€ mehr als offen" in a.get(f"/rechnung/{r}").text


def test_schlussrechnung_mit_steuer_auf_den_rest():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    eins = neu(a, nr, beleg(300000, "A-1"))
    tun(a, eins, "bestaetigen", ware="1")
    r = neu(a, nr, schluss("A-2"))
    von_hand(a, r, "A-2", "7.560", "866,40", "5.500")
    tun(a, r, "abziehen", enthaelt=eins)
    assert "73,60\u00a0€ mehr als offen" in a.get(f"/rechnung/{r}").text
    von_hand(a, r, "A-2", "7.560", "866,40", "5.426,40")
    tun(a, r, "abziehen", enthaelt=eins)
    seite = a.get(f"/rechnung/{r}").text
    assert "passt weder" not in seite and "mehr als" not in seite


def test_freigabe_wenn_sich_inzwischen_etwas_geaendert_hat():
    a, karl = rein("a@example.org"), person("zwei@example.org", "freigeben")
    frei()
    nr = bestellt(a)
    sql("UPDATE gemeinden SET freigabe_ab=100000 WHERE id=1")
    eins, zwei = neu(a, nr, beleg(766000, "A-1")), neu(a, nr, beleg(50000, "A-2"))
    assert tun(a, eins, "bestaetigen", ware="1", grund="Zusätzlicher Transport nötig").status_code == 302
    sql("UPDATE rechnungen SET bestaetigt=?,bestaetigt_von=1,mehr=50000 WHERE id=?", HEUTE, zwei)
    assert "stimmt nicht mehr" in tun(karl, eins, "freigeben").text and not sql("SELECT bestaetigt FROM rechnungen WHERE id=?", eins)[0][0]
    assert tun(karl, eins, "zurueckgeben", hinweis="Bitte neu prüfen").status_code == 302


def test_gleiche_nummer_braucht_grund_und_zweite_person():
    a = rein("a@example.org")
    frei()
    eins, zwei = bestellt(a), bestellt(a)
    assert tun(a, neu(a, eins, beleg(500000, "S-1")), "bestaetigen", ware="1").status_code == 302
    mehr = dict(ware="1", gleiche="sammel", gleich_grund="Eine Rechnung für beide Lieferungen")
    # Gleiche Anteile sind erlaubt, die Summe steht dabei.
    r = neu(a, zwei, beleg(500000, "S-1"))
    seite = a.get(f"/rechnung/{r}").text
    assert "Diese Rechnung gibt es schon" in seite and "Zusammen wären 11.900,00\u00a0€ zu zahlen" in seite
    assert tun(a, r, "bestaetigen", ware="1", gleiche="sammel", gleich_grund="ok").status_code == 400 and tun(a, r, "bestaetigen", ware="1", gleiche="x", gleich_grund=mehr["gleich_grund"]).status_code == 400
    assert "keine andere Person" in tun(a, r, "bestaetigen", **mehr).text  # auch ohne Freigaberegel nie allein
    karl = person("zwei@example.org", "freigeben")
    assert tun(a, r, "bestaetigen", **mehr).status_code == 302 and sql("SELECT bestaetigt,gleiche FROM rechnungen WHERE id=?", r)[0][:] == (None, "sammel")
    seite = karl.get(f"/rechnung/{r}").text
    assert "Dieselbe Nummer oder Datei liegt hier" in seite and "Zusammen wären" in seite and mehr["gleich_grund"] in seite and tun(a, r, "freigeben").status_code == 403
    assert tun(karl, r, "freigeben").status_code == 302
    assert "Sammelrechnung" in seiten(a.get(f"/rechnung/{r}/pruefung.pdf").data)
    # Zweimal beim selben Einkauf ist keine Sammelrechnung, kann aber eine wiederverwendete Nummer sein.
    noch = neu(a, zwei, beleg(1000, "S-1"))
    assert "gehören zu diesem Einkauf" in tun(a, noch, "bestaetigen", **mehr).text
    assert tun(a, noch, "bestaetigen", **{**mehr, "gleiche": "berichtigt"}).status_code == 302


def test_dieselbe_datei_mit_anderer_nummer():
    a = rein("a@example.org")
    frei()
    datei = beleg(500000, "S-1")
    neu(a, bestellt(a), datei)
    zwei = neu(a, bestellt(a), datei)
    von_hand(a, zwei, "S-1a", "5.000", "950", "5.950")
    assert sql("SELECT quelle FROM rechnungen WHERE id=?", zwei)[0][0] == "geaendert"
    assert "Diese Rechnung gibt es schon" in a.get(f"/rechnung/{zwei}").text and tun(a, zwei, "bestaetigen", ware="1").status_code == 400


def test_zurueckgegebene_rechnung_wird_nicht_still_zweimal_bezahlt():
    a = rein("a@example.org")
    r = bereit(a, (756000, "RE-1111", "Büro Süd"))[0]
    a.post("/kasse/uebergabe", stand=stand(a))
    tun(a, r, "kasse_zurueck", hinweis="Bankverbindung fehlt")
    erste = sql("SELECT id FROM uebergaben")[0][0]
    # Die Kasse hat trotzdem gezahlt: Die Buchung fällt nicht weg.
    assert auszug(a, camt(("BUERO SUED", 899640, "RE-1111"))).status_code == 302
    assert "kam von der Kasse zurück und wurde offenbar trotzdem bezahlt" in a.get("/kasse").text
    # Entfernen und neu hochladen verdeckt die frühere Übergabe nicht.
    tun(a, r, "entfernen")
    r = neu(a, sql("SELECT id FROM einkaeufe")[0][0], beleg(756000, "RE-1111"))
    assert f"war schon in Übergabe {erste}" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and f"War schon in Übergabe {erste}" in a.get("/kasse").text
    a.post("/kasse/uebergabe", stand=stand(a))
    with zipfile.ZipFile(io.BytesIO(a.get(f"/kasse/uebergabe/{erste + 1}.zip").data)) as z:
        assert f"War schon in Übergabe {erste}, bitte nur einmal bezahlen" in z.read("Rechnungen.csv").decode("utf-8-sig")


def test_von_der_kasse_zurueck():
    a = rein("a@example.org")
    frei()
    r = bereit(a, (756000, "RE-1111", "Büro Süd"))[0]
    assert tun(a, r, "kasse_zurueck", hinweis="Bankverbindung fehlt").status_code == 302 and sql("SELECT bestaetigt IS NOT NULL FROM rechnungen")[0][0]  # noch nicht übergeben
    assert a.post("/kasse/uebergabe", stand=stand(a)).status_code == 302
    assert tun(a, r, "aufheben").status_code == 302 and (erste := sql("SELECT uebergabe_id FROM rechnungen")[0][0])
    pruefer = person("p@example.org", "pruefen")
    assert tun(pruefer, r, "kasse_zurueck", hinweis="Nein").status_code == 403 and tun(a, r, "kasse_zurueck").status_code == 400
    assert tun(a, r, "kasse_zurueck", hinweis="Bankverbindung fehlt").status_code == 302
    assert sql("SELECT uebergabe_id,bestaetigt,freigegeben_von FROM rechnungen")[0][:] == (None, None, None) and "Bankverbindung fehlt" in a.get(f"/rechnung/{r}").text
    assert "zurückgenommen von Person A-Dorf: Bankverbindung fehlt" in a.get("/kasse").text
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and a.post("/kasse/uebergabe", stand=stand(a)).status_code == 302
    assert sql("SELECT uebergabe_id FROM rechnungen")[0][0] == erste + 1
    # Bezahltes kommt nicht zurück, und die Rückgabe überlebt das Entfernen der Rechnung.
    tun(a, r, "bezahlt", bezahlt_am=HEUTE)
    assert tun(a, r, "kasse_zurueck", hinweis="Zu spät").status_code == 302 and sql("SELECT bezahlt_am FROM rechnungen")[0][0] == HEUTE
    tun(a, r, "unbezahlt")
    tun(a, r, "kasse_zurueck", hinweis="Doch falsch")
    assert tun(a, r, "entfernen").status_code == 302 and sql("SELECT count(*),count(rechnung_id) FROM rueckgaben")[0][:] == (2, 0) and "Doch falsch" in a.get("/kasse").text


def test_bestellt_am_und_heruntergeladenes_schreiben():
    a = rein("a@example.org")
    nr, _ = fertig(a)
    gestern, morgen = ((date.today() + timedelta(days=t)).isoformat() for t in (-1, 1))
    daten = dict(anschrift="Büro Süd", angebot_vom="", liefern_bis="", lieferadresse="Rathaus", rechnung_an="")
    a.post(f"/einkauf/{nr}/bestellung", was="pdf", **daten)
    blatt = a.get(f"/einkauf/{nr}/bestellung.pdf").data
    assert "liegt in der Akte" in a.get(f"/einkauf/{nr}/bestellung").text
    for falsch in (morgen, "Unsinn"):
        assert a.post(f"/einkauf/{nr}/bestellung", was="bestellt", bestellt_am=falsch, **daten).status_code == 400
    assert a.post(f"/einkauf/{nr}/bestellung", was="bestellt", bestellt_am=gestern, **{**daten, "angebot_vom": HEUTE}).status_code == 400
    assert a.post(f"/einkauf/{nr}/bestellung", was="bestellt", bestellt_am=gestern, **daten).status_code == 302
    assert sql("SELECT bestellt FROM bestellungen")[0][0] == gestern and a.get(f"/einkauf/{nr}/bestellung.pdf").data == blatt
    # Andere Angaben als im heruntergeladenen Schreiben: Dann entsteht ein neues.
    a.post(f"/einkauf/{nr}/bestellung", was="zurueck")
    a.post(f"/einkauf/{nr}/bestellung", was="pdf", **daten)
    a.post(f"/einkauf/{nr}/bestellung", was="bestellt", **{**daten, "lieferadresse": "Bauhof"})
    assert "Bauhof" in seiten(a.get(f"/einkauf/{nr}/bestellung.pdf").data)


def test_uebersicht_filtern_und_suchen():
    a = rein("a@example.org")
    offen_, _ = einkauf(a)
    fertig(a)
    sql("UPDATE einkaeufe SET bedarf='Streusalz für 100 % Winter' WHERE id=?", offen_)
    alle, arbeit, zu = (a.get("/?zeige=" + x).text for x in ("", "arbeit", "fertig"))
    assert "Streusalz" in alle and "Streusalz" in arbeit and "Streusalz" not in zu
    assert "Streusalz" in a.get("/?suche=streusalz").text and "Streusalz" in a.get("/?suche=100+%25").text and "Streusalz" not in a.get("/?suche=Traktor").text
    assert "Streusalz" in a.get(f"/?suche=Nr.+{offen_}").text
    assert a.get("/?zeige=quatsch&suche=" + "x" * 500).status_code == 200
    assert h.stand_art("Wartet auf Freigabe") == "warten" and h.stand_art("Vermerk fertig") == "gut" and h.stand_art("Zurückgegeben") == "halt"


def test_rechnung_von_hand_und_ki(monkeypatch):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="Rechnung 88 vom 1.12.2026, Betrag 7.560,00 Euro zuzueglich Umsatzsteuer")
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    r = neu(a, nr, bytes(pdf.output()))
    assert "Angaben stimmen" in a.get(f"/rechnung/{r}").text and tun(a, r, "bestaetigen", ware="1").status_code == 302 and not sql("SELECT bestaetigt FROM rechnungen")[0][0]
    werte = dict(anbieter="Büro Süd", nummer="88", datum="2026-12-01", faellig="", netto="7.560,00", steuer="1.436,40", zahlbetrag="8.996,40")
    for falsch in ({"netto": "abc"}, {"steuer": ""}, {"nummer": ""}, {"datum": "x"}, {"zahlbetrag": "9.996,40"}):
        assert tun(a, r, "angaben", **{**werte, **falsch}).status_code == 400
    assert tun(a, r, "angaben", **werte).status_code == 302 and "Von Hand eingetragen" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "angaben", **{**werte, "steuer": "0", "zahlbetrag": "7.560"}).status_code == 302 and "keine Umsatzsteuer" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "entfernen").status_code == 302 and not sql("SELECT 1 FROM rechnungen")
    monkeypatch.setattr(ki, "weg", lambda con: "azure")
    monkeypatch.setattr(ki, "werte", lambda *_: {"anbieter": "Büro Süd", "nummer": "88", "datum": "2026-12-01", "faellig": "bald", "netto": "7560,00", "steuer": "1436,40", "zahlbetrag": "8996,40"})
    r = neu(a, nr, bytes(pdf.output()), auslesen="1")
    assert sql("SELECT geprueft,quelle,netto,faellig FROM rechnungen")[0][:] == (0, "ki", 756000, "") and "Eine KI hat die Werte vorgeschlagen" in a.get(f"/rechnung/{r}").text


def test_rechnung_falsche_dateien():
    a = rein("a@example.org")
    nr, _ = fertig(a)
    frei()
    assert a.get(f"/einkauf/{nr}/rechnung").location.endswith("/bestellung") and hoch(a, nr, beleg()).status_code == 400  # noch nicht bestellt
    nr = bestellt(a)
    for inhalt in (b"", b"PK\x03\x04", b"MZ", b"<html></html>", CII.format(art=381, geld="EUR").encode(), b"<!DOCTYPE a><a/>"):
        assert hoch(a, nr, inhalt).status_code == 400
    assert not sql("SELECT 1 FROM rechnungen")
    r = int(hoch(a, nr, CII.format(art=380, geld="EUR").encode(), "../../x.exe.xml").location.rsplit("/", 1)[1])
    datei = a.get(f"/rechnung/{r}/datei")
    assert datei.mimetype == "application/octet-stream" and "attachment" in datei.headers["Content-Disposition"] and "/" not in sql("SELECT dateiname FROM rechnungen")[0][0]


def test_testzeit_vorbei_und_nur_lesen():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    r = neu(a, nr, beleg())
    pruefer = person("p@example.org", "pruefen")
    assert pruefer.get(f"/rechnung/{r}").status_code == 200 and tun(pruefer, r, "bestaetigen", ware="1").status_code == 403 and pruefer.get("/kasse").status_code == 200
    sql("UPDATE gemeinden SET test_bis='2020-01-01' WHERE id=1")
    assert a.get(f"/rechnung/{r}").status_code == 200 and tun(a, r, "bestaetigen", ware="1").status_code == 403
    assert a.get(f"/rechnung/{r}/datei").status_code == 200 and hoch(a, nr, beleg()).status_code == 403 and a.post("/kasse/uebergabe").status_code == 403


def test_nachgetragener_auftrag():
    a = rein("a@example.org")
    frei()
    a.post("/einkauf/nachtragen", bedarf="Traktor gebraucht", anbieter="Büro Süd", wert="7.560", auftrag_am="2026-02-03", art="leistung", einmal="x1")
    nr = sql("SELECT id FROM einkaeufe")[0][0]
    r = neu(a, nr, beleg())
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and a.get(f"/rechnung/{r}").status_code == 200
    a.post(f"/einkauf/{nr}/nachtrag-loeschen")
    assert sql("SELECT count(*) FROM einkaeufe")[0][0] == 1  # mit Rechnung nicht mehr löschbar


# --- Kasse und Kontoauszug ----------------------------------------------------------------

def bereit(a, *rechnungen):
    frei()
    nummern = []
    for netto, nummer, anbieter in rechnungen:
        nummern.append(neu(a, bestellt(a), beleg(netto, nummer, anbieter)))
        assert tun(a, nummern[-1], "bestaetigen", ware="1").status_code == 302
    return nummern


def stand(b):
    return re.search(r'name="stand" value="([^"]*)"', b.get("/kasse").text)[1]


def test_uebergabe_an_die_kasse():
    a, fremd = rein("a@example.org"), rein("b@example.org")
    eins, zwei = bereit(a, (756000, "RE-1111", "Büro Süd"), (100000, "=1+1", "Büro Süd"))
    frei(2)
    alt = stand(a)
    assert a.post("/kasse/uebergabe", stand="falsch").status_code == 409
    antwort = a.post("/kasse/uebergabe", stand=alt)
    assert antwort.status_code == 302 and "Ordner herunterladen" in a.get(antwort.location).text
    assert a.post("/kasse/uebergabe", stand=alt).status_code == 409  # zweiter Klick
    u = sql("SELECT id FROM uebergaben")[0][0]
    assert fremd.get(f"/kasse/uebergabe/{u}.zip").status_code == 404
    with zipfile.ZipFile(io.BytesIO(a.get(f"/kasse/uebergabe/{u}.zip").data)) as z:
        zeilen = list(csv.DictReader(io.StringIO(z.read("Rechnungen.csv").decode("utf-8-sig")), delimiter=";"))
        assert {x["Rechnungsnummer"] for x in zeilen} == {"RE-1111", "'=1+1"} and {x["Zu zahlen in Euro"] for x in zeilen} == {"8996,40", "1190,00"}
        for x in zeilen:
            assert z.read(x["Beleg"]).startswith(b"%PDF-") and z.read(x["Prüfung"]).startswith(b"%PDF-")
    assert tun(a, eins, "aufheben").status_code == 302 and sql("SELECT bestaetigt IS NOT NULL FROM rechnungen WHERE id=?", eins)[0][0] == 1  # nach der Übergabe fest
    assert tun(a, eins, "bezahlt", bezahlt_am="2099-01-01").status_code == 400 and tun(a, eins, "bezahlt", bezahlt_am=HEUTE).status_code == 302
    assert "Rechnung: bezahlt" in a.get("/").text and tun(a, eins, "unbezahlt").status_code == 302


def camt(*buchungen, version="camt.053.001.08"):
    offen = [dict(anbieter=n, zahlbetrag=b, nummer=z) for n, b, z in buchungen]
    roh = spielwiese.beispiel_auszug(offen, "2026-12-23").decode()
    return roh.replace("camt.053.001.08", version).encode()


def auszug(b, inhalt, name="auszug.xml"):
    return b.c.post("/kasse/auszug", data={"datei": (io.BytesIO(inhalt), name)}, headers=KOPF, base_url="https://app.test", content_type="multipart/form-data")


def test_kontoauszug():
    a, fremd = rein("a@example.org"), rein("b@example.org")
    eins, zwei = bereit(a, (756000, "RE-1111", "Büro Süd"), (100000, "RE-2222", "Büro Süd"))
    frei(2)
    datei = camt(("BUERO SUED GMBH", 899640, "RE 1111"), ("Andere Bezeichnung", 119000, "ohne"))
    assert auszug(a, datei).status_code == 302
    gespeichert = sql("SELECT name,betrag,rechnung_id FROM buchungen ORDER BY id")
    # Erste passt. Gleicher Betrag ohne Namen und Nummer ist unklar, ebenso „Garten Muster“ mit dem Betrag der ersten. Der Rest wird nie gespeichert.
    assert [tuple(z) for z in gespeichert] == [("BUERO SUED GMBH", 899640, eins), ("Andere Bezeichnung", 119000, None), ("Garten Muster", 899640, None)]
    with h.db() as con:
        assert not [z for z in con.iterdump() if "Erika" in z or "Kreisumlage" in z or "Landkreis" in z]
    seite = a.get("/kasse").text
    assert "7 Buchungen gelesen. 1 passt zu offenen Rechnungen, 2 sind unklar" in seite and "Kein eindeutiger Treffer" in seite
    assert auszug(a, datei).status_code == 302 and sql("SELECT count(*) FROM buchungen")[0][0] == 3  # noch einmal derselbe
    b1, b2, b3 = [z[0] for z in sql("SELECT id FROM buchungen ORDER BY id")]
    assert fremd.post(f"/kasse/buchung/{b1}", was="zuordnen", rechnung=eins).status_code == 302 and sql("SELECT count(*) FROM buchungen")[0][0] == 3
    assert auszug(fremd, datei).status_code == 302 and not sql("SELECT 1 FROM buchungen WHERE gemeinde_id=2")
    assert a.post(f"/kasse/buchung/{b1}", was="zuordnen", rechnung=eins).status_code == 302
    assert sql("SELECT bezahlt_am,bezahlt FROM rechnungen WHERE id=?", eins)[0][:] == ("2026-12-23", 899640)
    assert a.post(f"/kasse/buchung/{b2}", was="zuordnen", rechnung=eins).status_code == 400  # schon bezahlt
    assert a.post(f"/kasse/buchung/{b2}", was="zuordnen", rechnung="").status_code == 400
    assert a.post(f"/kasse/buchung/{b2}", was="zuordnen", rechnung=zwei).status_code == 302 and a.post(f"/kasse/buchung/{b3}", was="verwerfen").status_code == 302
    assert not sql("SELECT 1 FROM buchungen") and auszug(a, datei).status_code == 302 and not sql("SELECT 1 FROM buchungen")


def test_kontoauszug_formate():
    a = rein("a@example.org")
    frei()
    ziel = io.BytesIO()
    with zipfile.ZipFile(ziel, "w") as z:
        z.writestr("eins.xml", camt())
        z.writestr("zwei.xml", camt())
    assert erechnung.lesen(ziel.getvalue(), "auszug")["gelesen"] == 8
    for falsch in (b"", b"kein xml", b"<a/>", camt(version="camt.052.001.08"), b"PK\x03\x04kaputt", b'<!DOCTYPE x [<!ENTITY a "b">]><x/>'):
        assert auszug(a, falsch).status_code == 400
    # Sammelbuchung: Die einzelnen Zahlungen zählen, nicht die Summe. Stornos zählen nicht.
    teil = '<TxDtls><AmtDtls><TxAmt><Amt Ccy="EUR">{}</Amt></TxAmt></AmtDtls><RltdPties><Cdtr><Nm>{}</Nm></Cdtr></RltdPties></TxDtls>'
    sammel = ('<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt><Id>1</Id><Ntry><Amt Ccy="EUR">30.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts><BookgDt><Dt>2026-12-23</Dt></BookgDt><NtryDtls>'
              + teil.format("10.00", "A") + teil.format("20.00", "B") + '</NtryDtls></Ntry><Ntry><Amt Ccy="EUR">5.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><RvslInd>true</RvslInd><Sts>BOOK</Sts><BookgDt><Dt>2026-12-23</Dt></BookgDt></Ntry></Stmt></BkToCstmrStmt></Document>')
    ergebnis = erechnung.lesen(sammel.encode(), "auszug")
    assert [(b["name"], b["betrag"]) for b in ergebnis["ausgaenge"]] == [("A", 1000), ("B", 2000)] and ergebnis["gelesen"] == 2


def test_zuordnen_nur_eindeutig():
    r = lambda nr, betrag, nummer="", name="Büro Süd": dict(id=nr, zahlbetrag=betrag, nummer=nummer, anbieter=name, datum="2026-12-01")  # noqa: E731
    b = lambda betrag, name="", zweck="", tag="2026-12-20": dict(betrag=betrag, name=name, zweck=zweck, tag=tag)  # noqa: E731
    assert kasse.zuordnen(b(100, zweck="Rechnung RE-77/1"), [r(1, 100, "RE 77-1"), r(2, 100, "RE 78")]) == 1
    assert kasse.zuordnen(b(100, "Büro Süd"), [r(1, 100, "A1"), r(2, 100, "A2")]) is None
    assert kasse.zuordnen(b(98, "Büro Süd"), [r(1, 100)]) is None  # Skonto
    assert kasse.zuordnen(b(100, "Büro Süd", tag="2026-11-20"), [r(1, 100)]) is None  # vor der Rechnung gezahlt
    assert kasse.zuordnen(b(100, "Büro Süd", "RE-2026-11"), [r(1, 100, "RE-2026-12")], ["RE-2026-11"]) is None  # nennt eine andere Rechnung
    assert kasse.zuordnen(b(100, zweck="RE-2026-12"), [r(1, 100, "RE-2026-1")]) is None and kasse.zuordnen(b(100, zweck="RE2026 12 vom 20.12."), [r(1, 100, "RE-2026-12")]) == 1
    assert kasse.zuordnen(b(50, "Büro Süd"), [r(1, 100)]) is False and kasse.zuordnen(b(50, "Stadtwerke"), []) is False


# --- Verträge --------------------------------------------------------------------------------

@pytest.mark.parametrize("ende,frist,verlaengert,heute,bis,danach", [
    ("2027-04-30", 3, 12, "2026-12-24", "2027-01-31", "2028-04-30"), ("2027-04-30", 3, 12, "2027-01-31", "2027-01-31", "2028-04-30"), ("2027-04-30", 3, 12, "2027-02-01", "2028-01-31", "2029-04-30"),
    ("2020-04-30", 3, 12, "2026-12-24", "2027-01-31", "2028-04-30"), ("2027-04-15", 1, 1, "2026-12-24", "2027-03-15", "2027-05-15"), ("2027-02-28", 0, 12, "2026-12-24", "2027-02-28", "2028-02-29"),
    ("2028-02-29", 6, 12, "2026-12-24", "2027-08-31", "2029-02-28"),
    ("2026-12-31", 3, 1, "2026-12-24", "2026-12-31", "2027-04-30")])
def test_kuendigungstermin(ende, frist, verlaengert, heute, bis, danach):
    t = vertraege.termine({"laeuft_bis": ende, "frist": frist, "verlaengert": verlaengert, "gekuendigt": None, "gekuendigt_zum": None}, date.fromisoformat(heute))
    assert (t["bis"], t["danach"]) == (bis, danach)


def test_vertrag():
    a, fremd, pruefer = rein("a@example.org"), rein("b@example.org"), person("p@example.org", "pruefen")
    frei(1, 2)
    ende = vertraege.verschieben(date.today().replace(day=1) - timedelta(days=1), 5).isoformat()
    daten = dict(titel="Miete Kopierer", partner="Technik Beispiel", laeuft_bis=ende, frist="3", verlaengert="12", kosten="4.320", einmal="abc")
    for falsch in ({"titel": ""}, {"laeuft_bis": "x"}, {"frist": "drei"}, {"frist": "-1"}, {"verlaengert": "999"}, {"kosten": "viel"}, {"laeuft_bis": "0001-01-01"}):
        assert a.post("/vertrag/neu", **{**daten, **falsch}).status_code == 400
    ort = a.post("/vertrag/neu", **daten).location
    assert a.post("/vertrag/neu", **daten).location.endswith("/vertraege") and sql("SELECT count(*) FROM vertraege")[0][0] == 1
    v = sql("SELECT id FROM vertraege")[0][0]
    assert "Kündigen bis" in a.get(ort).text and "4.320" in a.get(ort).text and "Miete Kopierer" in a.get("/").text
    assert fremd.get(f"/vertrag/{v}").status_code == 404 and fremd.post(f"/vertrag/{v}", was="loeschen", fassung="0").status_code == 404 and "Kopierer" not in fremd.get("/vertraege").text
    assert pruefer.get(f"/vertrag/{v}").status_code == 200 and pruefer.post(f"/vertrag/{v}", was="loeschen", fassung="0").status_code == 302 and sql("SELECT 1 FROM vertraege")
    termin = re.search(r'name="termin" value="([^"]+)"', a.get(f"/vertrag/{v}").text)[1]
    tun_v = lambda was, **w: a.post(f"/vertrag/{v}", was=was, fassung=sql("SELECT fassung FROM vertraege")[0][0], **w)  # noqa: E731
    assert tun_v("weiter").status_code == 409 and tun_v("weiter", termin=termin).status_code == 302 and "Miete Kopierer" not in a.get("/").text and "läuft weiter" in a.get(f"/vertrag/{v}").text.replace("weiterläuft", "läuft weiter")
    assert a.post(f"/vertrag/{v}", fassung="0", **daten).status_code == 409
    assert tun_v("gekuendigt", zum="x").status_code == 400 and tun_v("gekuendigt", zum=ende).status_code == 302 and "Gekündigt, endet am" in a.get(f"/vertrag/{v}").text
    assert tun_v("zurueck").status_code == 302 and sql("SELECT gekuendigt,laeuft_bis FROM vertraege")[0][:] == (None, ende)
    assert tun_v("loeschen").status_code == 302 and not sql("SELECT 1 FROM vertraege")


def test_kuendigungstermin_verstrichen():
    a = rein("a@example.org")
    frei()
    a.post("/vertrag/neu", titel="Kopierer", partner="Technik", laeuft_bis="2024-12-31", frist="3", verlaengert="12", kosten="", einmal="k")
    assert "verstrichen" not in a.get("/").text  # Beim Eintragen schon vorbei: kein Vorwurf
    ort = f"/vertrag/{sql('SELECT id FROM vertraege')[0][0]}"
    sql("UPDATE vertraege SET erstellt='2024-01-01T08:00:00'")
    text = a.get(ort).text
    termin = re.search(r'name="termin" value="([^"]+)"', text)[1]
    assert "Kündigungstermin am" in text and termin < HEUTE and "Kündigungstermin verstrichen" in a.get("/").text and "verstrichen" in a.get("/vertraege").text
    assert a.post(ort, was="weiter", fassung="0", termin=vertraege.termine({"laeuft_bis": "2024-12-31", "frist": 3, "verlaengert": 12, "gekuendigt": None})["bis"]).status_code == 409
    assert a.post(ort, was="weiter", fassung="0", termin=termin).status_code == 302 and "Kündigungstermin verstrichen" not in a.get("/").text


# --- Befunde der Prüfung vom 24.12.2026 -------------------------------------------------------

class Formulare(HTMLParser):
    """Sendet wie ein Browser: alle Felder in ihrer Reihenfolge, dazu der gedrückte Knopf an seiner Stelle."""
    def __init__(self, text):
        super().__init__()
        self.alle, self.offen = [], None
        self.feed(text)

    def handle_starttag(self, art, attr):
        w = dict(attr)
        if art == "form":
            self.offen = []
            self.alle.append(self.offen)
        elif self.offen is not None and w.get("name") and art in ("input", "button") and not (w.get("type") == "checkbox" and "checked" not in w):
            self.offen.append((art, w["name"], w.get("value") or ""))

    def handle_endtag(self, art):
        if art == "form":
            self.offen = None

    def druecken(self, wert):
        form = next(f for f in self.alle if ("button", "was", wert) in f)
        return [(n, v) for art, n, v in form if art == "input" or (n, v) == ("was", wert)]


def druecken(b, pfad, wert):
    from urllib.parse import urlencode
    return b.c.post(pfad, data=urlencode(Formulare(b.get(pfad).text).druecken(wert)), content_type="application/x-www-form-urlencoded", headers=KOPF, base_url="https://app.test")


def test_knoepfe_wie_im_browser():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    r = neu(a, nr, beleg())
    assert druecken(a, f"/rechnung/{r}?ansicht=angaben", "angaben").status_code == 302 and sql("SELECT geprueft FROM rechnungen")[0][0] == 1
    assert druecken(a, f"/rechnung/{r}?ansicht=angaben", "entfernen").status_code == 302 and not sql("SELECT 1 FROM rechnungen")


def test_zweite_person_nicht_umgehbar():
    a = rein("a@example.org")
    person("zwei@example.org", "freigeben")
    frei()
    sql("UPDATE gemeinden SET freigabe_ab=9999999 WHERE id=1")
    nr = bestellt(a)
    sql("UPDATE gemeinden SET freigabe_ab=500000 WHERE id=1")
    werte = dict(anbieter="Büro Süd GmbH", nummer="RE-4471", datum="2026-12-01", faellig="", netto="7.560", steuer="4.340", zahlbetrag="11.900")
    # Mehrpreis in der Umsatzsteuer
    r = neu(a, nr, beleg(1000000))
    assert tun(a, r, "angaben", **werte).status_code == 302 and "zählt als Mehrpreis" in a.get(f"/rechnung/{r}").text
    assert tun(a, r, "bestaetigen", ware="1").status_code == 400 and tun(a, r, "bestaetigen", ware="1", grund="Ist so mit dem Anbieter vereinbart").status_code == 302
    assert sql("SELECT bestaetigt,eingereicht IS NOT NULL,mehr FROM rechnungen")[0][:] == (None, 1, 434000 - 143640 - 5)
    assert tun(a, r, "zurueckziehen").status_code == 302
    # Beträge anders als in der E-Rechnung, auch nach einer zweiten Änderung
    for netto, steuer, zahl in (("7.000", "1.330", "8.330"), ("7.560", "1.436,40", "8.996,40")):
        assert tun(a, r, "angaben", **{**werte, "netto": netto, "steuer": steuer, "zahlbetrag": zahl}).status_code == 302
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and sql("SELECT bestaetigt,quelle FROM rechnungen")[0][:] == (None, "geaendert")
    assert "weichen von der E-Rechnung ab" in a.get(f"/rechnung/{r}").text
    # Nachgetragener Auftrag
    a.post("/einkauf/nachtragen", bedarf="Traktor", anbieter="Büro Süd", wert="7.560", auftrag_am="2026-02-03", art="leistung", einmal="x1")
    r = neu(a, sql("SELECT max(id) FROM einkaeufe")[0][0], beleg(nummer="T-1"))
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and sql("SELECT bestaetigt,eingereicht IS NOT NULL FROM rechnungen WHERE id=?", r)[0][:] == (None, 1)
    assert "nachgetragen" in a.get(f"/rechnung/{r}").text


def test_unveraendert_und_nur_name_ohne_zweite_person():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    sql("UPDATE gemeinden SET freigabe_ab=500000 WHERE id=1")
    r = neu(a, nr, beleg())
    assert tun(a, r, "angaben", anbieter="Büro Süd", nummer="RE-4471", datum="2026-12-01", faellig="", netto="7.560", steuer="1.436,40", zahlbetrag="8.996,40").status_code == 302
    assert tun(a, r, "bestaetigen", ware="1").status_code == 302 and sql("SELECT bestaetigt IS NOT NULL,quelle FROM rechnungen")[0][:] == (1, "erechnung")


def test_zahlbetrag_null_und_fremde_waehrung(monkeypatch):
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    roh = CII.format(art=380, geld="EUR").replace("<ram:DuePayableAmount>8996.40", "<ram:DuePayableAmount>0.00")
    r = int(hoch(a, nr, roh.encode(), "r.xml").location.rsplit("/", 1)[1])
    assert "nichts mehr zu zahlen" in a.get(f"/rechnung/{r}").text and tun(a, r, "bestaetigen", ware="1").status_code == 302
    assert tun(a, r, "bezahlt", bezahlt_am=HEUTE).status_code == 302
    seite = type("S", (), {"attachments": {"factur-x.xml": [CII.format(art=380, geld="CHF").encode()]}})
    monkeypatch.setattr("pypdf.PdfReader", lambda _: seite)
    with pytest.raises(erechnung.Unlesbar, match="nicht in Euro"):
        erechnung.rechnung(b"%PDF-")


def test_erledigte_buchung_kommt_nicht_wieder():
    a = rein("a@example.org")
    eins, zwei = bereit(a, (756000, "RE-2026-11", "Büro Süd"), (756000, "RE-2026-12", "Büro Süd"))
    datei = camt(("BUERO SUED GMBH", 899640, "RE-2026-11"))
    spaeter = datei.replace(b"<Id>", b"<Id>9", 1)
    assert auszug(a, datei).status_code == 302
    b = sql("SELECT id,zweck,rechnung_id FROM buchungen WHERE rechnung_id IS NOT NULL")
    assert len(b) == 1 and b[0][2] == eins and "RE-2026-11" in b[0][1] and "Zweck: Rechnung RE-2026-11" in a.get("/kasse").text
    assert a.post(f"/kasse/buchung/{b[0][0]}", was="zuordnen", rechnung=eins).status_code == 302
    assert auszug(a, datei).status_code == 302 and auszug(a, spaeter).status_code == 302
    assert not sql("SELECT 1 FROM buchungen WHERE rechnung_id IS NOT NULL OR name LIKE 'BUERO%'") and not sql("SELECT bezahlt_am FROM rechnungen WHERE id=?", zwei)[0][0]
    assert tun(a, eins, "unbezahlt").status_code == 302 and auszug(a, datei).status_code == 302 and sql("SELECT 1 FROM buchungen WHERE rechnung_id=?", eins)


def test_startseite_und_aenderungen_verdecken_nichts():
    a = rein("a@example.org")
    frei()
    nr = bestellt(a)
    for i in range(13):
        neu(a, nr, beleg(1000, f"N-{i:03d}", faellig="2099-01-20"))
    a.post("/vertrag/neu", titel="Kopierer", partner="Technik", laeuft_bis=(date.today() + timedelta(days=20)).isoformat(), frist="0", verlaengert="12", kosten="", einmal="k")
    text = a.get("/").text
    assert text.index("Kopierer") < text.index("N-000") and "8 weitere anzeigen" in text and "N-012" in text
    sql("INSERT INTO protokoll (gemeinde_id,nutzer_id,zeit,was) VALUES (1,1,'2026-01-01T08:00:00','Freigaberegel geändert')")
    for i in range(60):
        sql("INSERT INTO protokoll (gemeinde_id,nutzer_id,zeit,was) VALUES (1,1,'2026-01-02T08:00:00',?)", "Kontoauszug vom 01.01.2026 gelesen" if i % 2 else "Vertrag geändert: X")
    assert "Freigaberegel geändert" in a.get("/einstellungen").text


def test_langer_absatz_als_pdf():
    a = rein("a@example.org")
    nr, _ = einkauf(a)
    assert a.post(f"/einkauf/{nr}/anfrage", was="pdf", leistung="W" * 2000, anforderungen="M" * 2000, liefern_bis="", angebot_bis="").status_code == 302
    assert a.get(f"/einkauf/{nr}/anfrage.pdf").data.startswith(b"%PDF-")


# --- Übungsumgebung, Herausgabe, Löschen, Freischaltung ------------------------------------------

def test_spielwiese_ganzer_weg():
    a = rein("a@example.org")
    a.post("/spielwiese", was="start")
    start = a.get("/").text
    assert "Wartet auf Sie" in start and "Miete von drei Kopierern" in start and "Winterreifen" in start
    reifen, container, boden = (sql("SELECT r.id,r.einkauf_id FROM rechnungen r JOIN einkaeufe e ON e.id=r.einkauf_id WHERE r.bestaetigt IS NULL AND e.bedarf LIKE ?", w)[0] for w in ("Winterreifen%", "Vier Rollcontainer%", "Neuer Bodenbelag%"))
    offen = reifen
    assert "130,00\u00a0€ mehr als bestellt" in a.get(f"/rechnung/{offen[0]}").text
    tun(a, offen[0], "klaeren")
    neue = neu(a, offen[1], a.get(f"/spielwiese/rechnung/{offen[1]}.pdf").data, ersetzt=offen[0])
    assert "Stimmt mit der Bestellung überein" in a.get(f"/rechnung/{neue}").text and tun(a, neue, "bestaetigen", ware="1").status_code == 302
    # Schlussrechnung: Abschlag abziehen, dann stimmt sie. Sammelrechnung: Anna begründet, Karl gibt frei.
    assert "Enthält diese Rechnung die früheren?" in a.get(f"/rechnung/{boden[0]}").text and tun(a, boden[0], "abziehen", enthaelt=sql("SELECT id FROM rechnungen WHERE einkauf_id=? AND bestaetigt IS NOT NULL", boden[1])[0][0]).status_code == 302 and "Stimmt mit der Bestellung überein" in a.get(f"/rechnung/{boden[0]}").text
    assert "Diese Rechnung gibt es schon" in a.get(f"/rechnung/{container[0]}").text
    tun(a, container[0], "bestaetigen", ware="1", gleiche="sammel", gleich_grund="Stühle und Container kamen zusammen")
    a.post("/spielwiese", was="karl")
    assert tun(a, container[0], "freigeben").status_code == 302 and sql("SELECT bestaetigt IS NOT NULL FROM rechnungen WHERE id=?", container[0])[0][0]
    a.post("/spielwiese", was="anna")
    tun(a, container[0], "aufheben")
    assert a.post("/kasse/uebergabe", stand=stand(a)).status_code == 302
    assert auszug(a, a.get("/spielwiese/kontoauszug.xml").data).status_code == 302
    assert "2 passen zu offenen Rechnungen, 1 ist unklar" in a.get("/kasse").text
    a.post("/spielwiese", was="neu")
    assert sql("SELECT count(*) FROM rechnungen")[0][0] == 5 and not sql("SELECT 1 FROM uebergaben")
    a.post("/spielwiese", was="raus")
    assert a.get(f"/spielwiese/rechnung/{offen[1]}.pdf").status_code == 404 and a.get("/spielwiese/kontoauszug.xml").status_code == 404


def test_herausgeben_und_loeschen(tmp_path):
    a = rein("a@example.org")
    eins, zwei = bereit(a, (756000, "RE-1111", "Büro Süd"), (100000, "RE-2222", "Büro Süd"))
    a.post("/kasse/uebergabe", stand=stand(a))
    auszug(a, camt(("BUERO SUED", 899640, "RE-1111")))
    a.c.post("/vertrag/neu", data=dict(titel="Kopierer", partner="Technik", laeuft_bis="2027-04-30", datei=(io.BytesIO(b"%PDF-1.4 Vertrag"), "V.pdf")), headers=KOPF, base_url="https://app.test", content_type="multipart/form-data")
    ziel = tmp_path / "a.zip"
    gemeinde.ausgeben(1, ziel)
    with zipfile.ZipFile(ziel) as z:
        daten = json.loads(z.read("daten.json"))
        assert daten["vertraege"][0]["gegenstand"] == "Kopierer" and z.read(daten["vertraege"][0]["datei"]).startswith(b"%PDF-")
        e = daten["einkaeufe"][0]
        assert e["rechnungen"][0]["zu_zahlen_euro"] == "8996.40" and z.read(e["rechnungen"][0]["datei"]).startswith(b"%PDF-") and z.read(e["bestellung"]["schreiben"]).startswith(b"%PDF-")
        assert daten["uebergaben_an_die_kasse"] and daten["noch_nicht_zugeordnete_zahlungen"]
    gemeinde.loeschen(1, "A-Dorf")
    for t in ("rechnungen", "bestellungen", "vertraege", "uebergaben", "auszuege", "buchungen"):
        assert not sql(f"SELECT 1 FROM {t}")


def test_freischaltung_nur_durch_betreiber():
    chef, a = rein("chef@example.org"), rein("a@example.org")
    assert a.post("/verwaltung", was="erweitert", nr=1, an="1").status_code == 404
    assert "/kasse" not in a.get("/").text
    assert chef.post("/verwaltung", was="erweitert", nr=1, an="1").status_code == 302 and "/kasse" in a.get("/").text
    chef.post("/verwaltung", was="erweitert", nr=1, an="0")
    assert a.get("/kasse").status_code == 404
