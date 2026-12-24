import io
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ.update(DATEN=tempfile.mkdtemp(), VERSAND="1", BETREIBER_EMAILS="chef@example.org", HERKUNFT="https://app.test")
import helfer as h  # noqa: E402
import website  # noqa: E402
import wsgi  # noqa: E402

KOPF = {"Origin": "https://app.test"}


class Browser:
    def __init__(self):
        self.c = h.app.test_client()

    def get(self, pfad):
        return self.c.get(pfad, base_url="https://app.test")

    def post(self, pfad, **daten):
        return self.c.post(pfad, data=daten, headers=KOPF, base_url="https://app.test")


@pytest.fixture(autouse=True)
def leer(monkeypatch):
    with h.db() as con:
        con.execute("UPDATE gemeinden SET spiel_von=NULL")
        for t in ("angebote", "protokoll", "zugaenge", "freischaltungen", "ki_nutzung", "einkaeufe", "sitzungen", "codes", "zugriffe", "nutzer", "gemeinden"):
            con.execute(f"DELETE FROM {t}")
        for i, (name, mail) in enumerate((("A-Dorf", "a@example.org"), ("B-Dorf", "b@example.org"), ("Betreiber", "chef@example.org")), 1):
            con.execute("INSERT INTO gemeinden (id,name,test_bis,erstellt) VALUES (?,?,?,?)", (i, name, (date.today() + timedelta(days=5)).isoformat(), "2026-12-23"))
            con.execute("INSERT INTO nutzer (id,gemeinde_id,email,name,rolle) VALUES (?,?,?,?,'leiten')", (i, i, mail, "Person " + name))
    h.post = []
    monkeypatch.setattr(h, "mail_senden", lambda an, code: h.post.append((an, code)))
    monkeypatch.setattr(h.threading, "Thread", lambda target, args: type("T", (), {"start": lambda self: target(*args)})())


def rein(mail):
    b = Browser()
    b.post("/anmelden", email=mail)
    assert b.post("/code", code=h.post[-1][1]).status_code == 302
    return b


def einkauf(b, wert="7.800", art="leistung"):
    r = b.post("/einkauf/neu", bedarf="12 Schreibtische", art=art, wert=wert)
    assert r.status_code == 302, r.text
    return int(re.search(r"/einkauf/(\d+)", r.location)[1]), r.location


def angebot(b, nr, name, preis, zeit="2 Wochen"):
    ort = b.post(f"/einkauf/{nr}/angebote").location
    assert b.post(ort, anbieter=name, preis=preis, lieferzeit=zeit).status_code == 302
    return int(ort.rsplit("/", 1)[1])


def begruenden(b, nr, **werte):
    fassung = re.search(r'name="fassung" value="(\d+)"', b.get(f"/einkauf/{nr}/begruendung").text)
    return b.post(f"/einkauf/{nr}/begruendung", fassung=fassung[1] if fassung else "0", **werte)


def fertig(b):
    nr, _ = einkauf(b)
    a = angebot(b, nr, "Büro Süd", "7.560")
    angebot(b, nr, "Möbel & Söhne", "7.390,50", "9 Wochen")
    b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
    r = begruenden(b, nr, grund="Liefert in zwei statt in neun Wochen, der Umzug steht fest.", wechsel="1", ausland="1")
    assert r.location.endswith("/vermerk"), r.text
    return nr, a


@pytest.mark.parametrize("roh,soll", [("7.800", 780000), ("7800", 780000), ("7.800,5", 780050), ("7800.50", 780050), ("100.000 €", 10000000), ("1.23.4", None), ("-5", None), ("0", None), ("abc", None), ("7.80", 780), ("7,800", None), ("", None)])
def test_cent(roh, soll):
    assert h.cent(roh) == soll


def test_anmeldung():
    b = Browser()
    assert b.get("/").location == "/anmelden"
    unbekannt, bekannt = b.post("/anmelden", email="x@example.org"), b.post("/anmelden", email="A@example.org")
    assert unbekannt.text == bekannt.text and len(h.post) == 1
    richtig = h.post[0][1]
    falsch = "000000" if richtig != "000000" else "111111"
    assert Browser().post("/code", code=richtig).status_code == 400  # anderer Browser
    for _ in range(5):
        assert b.post("/code", code=falsch).status_code == 400
    assert b.post("/code", code=richtig).status_code == 400  # Versuche verbraucht
    b = rein("a@example.org")
    assert "A-Dorf" in b.get("/").text
    b.post("/abmelden")
    assert b.get("/").status_code == 302


def test_fremde_herkunft_und_code_grenze():
    assert h.app.test_client().post("/anmelden", data={"email": "a@example.org"}, headers={"Origin": "https://boese.test"}).status_code == 403
    assert h.app.test_client().post("/anmelden", data={"email": "a@example.org"}).status_code == 403
    assert [Browser().post("/anmelden", email="a@example.org").status_code for _ in range(6)][-1] == 429


def test_ganzer_weg_bis_vermerk():
    b = rein("a@example.org")
    nr, a = fertig(b)
    seite = b.get(f"/einkauf/{nr}/vermerk").text
    assert "Büro Süd" in seite and "7.560 €" in seite
    pdf = b.get(f"/einkauf/{nr}/vermerk.pdf").data
    from pypdf import PdfReader
    inhalt = " ".join(PdfReader(io.BytesIO(pdf)).pages[0].extract_text().split())
    for wort in ("A-Dorf", "12 Schreibtische", "100.000 €", "Möbel & Söhne", "7.390,50 €", "zwei statt in neun", "Art. 20 BayWiVG"):
        assert wort in inhalt, wort
    # Fertiges bleibt unverändert.
    b.post(f"/einkauf/{nr}/bedarf", bedarf="Etwas anderes", art="leistung", wert="1")
    b.post(f"/einkauf/{nr}/angebote/{a}", entfernen="1")
    b.post(f"/einkauf/{nr}/loeschen")
    assert b.get(f"/einkauf/{nr}/vermerk.pdf").data == pdf and "Büro Süd" in b.get(f"/einkauf/{nr}/vermerk").text


def test_wertgrenze():
    b = rein("a@example.org")
    assert einkauf(b, "100.000")[1].endswith("/angebote")
    nr, ort = einkauf(b, "100.000,01")
    assert ort.endswith("/bedarf") and "Vergabestelle" in b.get(ort).text
    assert b.get(f"/einkauf/{nr}/angebote").location.endswith("/bedarf")
    assert einkauf(b, "250.000", "bau")[1].endswith("/angebote")
    # Schätzung darunter, Angebot darüber
    nr, _ = einkauf(b, "99.000")
    a = angebot(b, nr, "Teuer", "100.001")
    assert b.post(f"/einkauf/{nr}/auswahl", auswahl=a).status_code == 400
    # Nachträglich über die Grenze gehoben
    nr, _ = einkauf(b)
    a = angebot(b, nr, "Gut", "7.000")
    b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
    b.post(f"/einkauf/{nr}/bedarf", bedarf="Viel mehr davon", art="leistung", wert="120.000")
    begruenden(b, nr, grund="Eine lange genug geratene Begründung.", wechsel="1", ausland="1")
    assert b.get(f"/einkauf/{nr}/vermerk.pdf").status_code == 404


def test_begruendung_braucht_grund_und_haken():
    b = rein("a@example.org")
    nr, _ = einkauf(b)
    a = angebot(b, nr, "Teurer", "7.560")
    angebot(b, nr, "Billiger", "7.390")
    b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
    seite = b.get(f"/einkauf/{nr}/begruendung").text
    assert "um 170 € über dem niedrigsten Preis" in seite
    vorschlag = re.search(r"<textarea[^>]*>(.*?)</textarea>", seite, re.S)[1]
    assert begruenden(b, nr, grund=vorschlag, wechsel="1", ausland="1").status_code == 400
    assert begruenden(b, nr, grund=vorschlag.strip() + "liefert früher.", wechsel="1").status_code == 400
    assert "war: liefert" in b.get(f"/einkauf/{nr}/begruendung").text
    assert "liefert früher" in b.get(f"/einkauf/{nr}/begruendung").text  # Eingabe bleibt erhalten
    b.post(f"/einkauf/{nr}/angebote/{a}", anbieter="Teurer", preis="7.600", lieferzeit="")
    neu = b.get(f"/einkauf/{nr}/begruendung").text
    assert "um 210 €" in neu and "liefert früher" not in neu  # überholter Text verschwindet


def test_gemeinden_getrennt():
    a, b = rein("a@example.org"), rein("b@example.org")
    nr, an = fertig(a)
    offen, _ = einkauf(a)
    eigen, _ = einkauf(b)
    assert "Schreibtische" in a.get("/").text and f"/einkauf/{nr}/" not in b.get("/").text
    for pfad in (f"/einkauf/{nr}/vermerk", f"/einkauf/{nr}/vermerk.pdf", f"/einkauf/{offen}/bedarf", f"/einkauf/{offen}/angebote", f"/einkauf/{nr}/angebote/{an}/datei"):
        assert b.get(pfad).status_code == 404, pfad
    for pfad in ("loeschen", "bedarf", "angebote", "auswahl", "begruendung", f"angebote/{an}"):
        assert b.post(f"/einkauf/{offen}/{pfad}").status_code == 404, pfad
    assert b.get(f"/einkauf/{eigen}/angebote/{an}").status_code == 404
    assert b.post(f"/einkauf/{eigen}/auswahl", auswahl=an).status_code == 400


def test_pdf_hochladen(monkeypatch):
    import auslesen
    b = rein("a@example.org")
    nr, _ = einkauf(b)
    ruf = []
    monkeypatch.setattr(h, "ki_an", lambda: "azure")
    monkeypatch.setattr(auslesen, "angebot", lambda x, weg: ruf.append(1) or {"anbieter": "<b>Firma", "preis": "7560,00", "lieferzeit": "sofort"})

    def hoch(inhalt, **mehr):
        return b.c.post(f"/einkauf/{nr}/angebote", data={"datei": (io.BytesIO(inhalt), "../An\"gebot.pdf"), **mehr}, headers=KOPF, base_url="https://app.test")
    assert hoch(b"kein pdf").status_code == 400
    ohne = hoch(b"%PDF-1.4 x").location
    assert not ruf and 'value=""' in b.get(ohne).text
    b.post(ohne, entfernen="1")
    mit = hoch(b"%PDF-1.4 x", auslesen="1").location
    seite = b.get(mit).text
    assert ruf and "&lt;b&gt;Firma" in seite and "7.560" in seite
    nummer = mit.rsplit("/", 1)[1]
    assert b.post(f"/einkauf/{nr}/auswahl", auswahl=nummer).status_code == 400  # ungeprüft zählt nicht
    r = b.get(mit + "/datei")
    assert r.data == b"%PDF-1.4 x" and "attachment" in r.headers["Content-Disposition"]


def test_testzeit_vorbei():
    b = rein("a@example.org")
    nr, _ = fertig(b)
    offen, _ = einkauf(b)
    with h.db() as con:
        con.execute("UPDATE gemeinden SET test_bis='2026-01-01'")
    assert "beendet" in b.get("/").text and b.get("/einkauf/neu").location == "/"
    assert b.post(f"/einkauf/{offen}/loeschen").location.endswith("/lesen")
    seite = b.get(f"/einkauf/{offen}/lesen").text
    assert "Schreibtische" in seite and "nicht ändern" in seite
    assert b.get(f"/einkauf/{nr}/vermerk.pdf").status_code == 200


def test_verwaltung():
    a, chef = rein("a@example.org"), rein("chef@example.org")
    fertig(a)
    assert a.get("/verwaltung").status_code == 404 and a.post("/verwaltung", was="gemeinde").status_code == 404
    assert "Schreibtische" not in chef.get("/verwaltung").text
    assert chef.post("/verwaltung", was="gemeinde", gemeinde="Neudorf", name="N", email="neu@example.org").status_code == 302
    assert "Neudorf" in rein("neu@example.org").get("/").text
    assert chef.post("/verwaltung", was="nutzer", nr=1, name="N", email="neu@example.org").status_code == 400
    chef.post("/verwaltung", was="aktiv", nr=1, aktiv="0")
    assert a.get("/").location == "/anmelden"


def test_website():
    c = website.app.test_client()
    for pfad, (_, titel, text) in website.SEITEN.items():
        r = c.get(f"/{pfad}/" if pfad else "/")
        assert r.status_code == 200 and len(titel) <= 60 and len(text) <= 160, pfad
        assert "FESTLEGEN" not in r.text and "fonts.googleapis" not in r.text
    assert "kostenlos" in c.get("/").text
    assert c.get("/kontakt").status_code == 301 and c.get("/preise/").status_code == 302 and c.get("/blog/x/").location == "/ratgeber/"
    assert c.get("/gibtsnicht/").status_code == 404 and "/impressum/" not in c.get("/sitemap.xml").text
    import json
    ziele = set()
    for pfad in website.SEITEN:
        text = c.get(f"/{pfad}/" if pfad else "/").text
        json.loads(re.search(r'ld\+json">(.*?)</script>', text, re.S)[1])
        assert " style=" not in text and "onclick" not in text and text.count("<h1") == 1, pfad
        ziele |= {z for z in re.findall(r'(?:href|src)="(/[^"]*)"', text)}
    start = c.get("/").text
    for z in ziele:
        assert c.get(z.split("#")[0]).status_code == 200, z
        assert "#" not in z or f'id="{z.split("#")[1]}"' in start, z


def test_wertgrenze_pruefen():
    c = website.app.test_client()
    def frage(wert, art="leistung"):
        return c.get("/wertgrenze-pruefen/", query_string={"wert": wert, "art": art}).text
    assert "Ja, ein direkter Kauf" in frage("100.000") and "Nein, dafür" in frage("100.000,01")
    assert "Ja, ein direkter Kauf" in frage("250.000", "bau") and "Nein, dafür" in frage("250.001", "bau")
    assert "verstehen wir nicht" in frage("viel") and "&lt;b&gt;" in frage("<b>") and "Ja, ein direkter Kauf" in frage("5", "quatsch")


def test_verteilung_nach_adresse():
    from werkzeug.test import Client
    c = Client(wsgi.app)
    assert c.get("/", base_url="https://app.procurement-ai.de").location == "/anmelden"
    assert "Pilotgemeinden" in c.get("/", base_url="https://procurement-ai.de").text
    assert c.get("/anmelden", base_url="https://procurement-ai.de").status_code == 404


def test_formulare_oeffnen_und_kopfabfrage_schreibt_nicht():
    b = rein("a@example.org")
    assert b.get("/einkauf/neu").status_code == 200
    nr, _ = einkauf(b)
    a = angebot(b, nr, "Teurer", "7.560")
    b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
    begruenden(b, nr, grund="Einziger Anbieter mit passender Höhe.", wechsel="1")
    assert b.c.head(f"/einkauf/{nr}/begruendung", base_url="https://app.test").status_code == 200
    assert "passender Höhe" in b.get(f"/einkauf/{nr}/begruendung").text


def test_ueberholte_begruendung_wird_abgelehnt():
    b = rein("a@example.org")
    nr, _ = einkauf(b)
    a = angebot(b, nr, "Müller", "7.000")
    b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
    alt = re.search(r'name="fassung" value="(\d+)"', b.get(f"/einkauf/{nr}/begruendung").text)[1]
    b.post(f"/einkauf/{nr}/angebote/{a}", anbieter="Müller", preis="8.000", lieferzeit="")
    r = b.post(f"/einkauf/{nr}/begruendung", fassung=alt, grund="Müller ist für 7.000 am günstigsten.", wechsel="1", ausland="1")
    assert r.status_code == 409 and "8.000 €" in r.text
    assert begruenden(b, nr, grund="Es lag ein Angebot vor. Ausschlaggebend war: .", wechsel="1", ausland="1").status_code == 400
    assert begruenden(b, nr, grund="Einziger Anbieter mit passender Höhe.", wechsel="0", ausland="1").status_code == 400


def test_unerwartete_eingaben():
    b, chef = rein("a@example.org"), rein("chef@example.org")
    assert b.get("/einkauf/99999999999999999999999/bedarf").status_code == 404
    assert b.post("/einkauf/neu", bedarf="Tische", art="leistung", wert="9" * 5000).status_code == 400
    assert chef.post("/verwaltung", was="nutzer", nr=777, name="N", email="n@example.org").status_code == 404
    assert chef.post("/verwaltung", was="nutzer", name="N", email="n@example.org").status_code == 404


def test_pdf_text_im_eigenen_prozess():
    import auslesen
    from fpdf import FPDF
    p = FPDF()
    p.add_page()
    p.set_font("Helvetica", "", 12)
    p.cell(0, 8, "Nettobetrag 7.560,00 EUR")
    assert "7.560,00" in auslesen.pdf_text(bytes(p.output()))
    with pytest.raises(Exception):
        auslesen.pdf_text(b"%PDF-1.4 kaputt")


def test_sicherung():
    import subprocess
    lauf = lambda: subprocess.run([sys.executable, str(Path(h.__file__).parent / "sichern.py")], capture_output=True, text=True)  # noqa: E731
    assert "gesichert" in lauf().stdout
    ordner = Path(os.environ["DATEN"]) / "sicherungen"
    vorher = sorted(ordner.iterdir())
    with h.db() as con:
        con.execute("DELETE FROM nutzer")
    assert lauf().returncode != 0 and sorted(p for p in ordner.iterdir() if p.suffix == ".db") == vorher


def test_gemeinde_ausgeben_und_loeschen(capsys):
    import json
    import zipfile
    import gemeinde
    a, b = rein("a@example.org"), rein("b@example.org")
    nr, fremd = einkauf(a)[0], einkauf(b)[0]
    angebot(a, nr, "Geheimwort-Tischlerei", "7.560,50")
    with h.db() as con:
        con.execute("UPDATE angebote SET datei=?,dateiname='x.pdf' WHERE einkauf_id=?", (b"%PDF-Geheimwort-Datei" * 900, nr))
        con.execute("UPDATE einkaeufe SET vermerk=?,fertig='2026-12-23' WHERE id=?", (b"%PDF-Vermerk", nr))
    ziel = io.BytesIO()
    gemeinde.ausgeben(1, ziel)
    z = zipfile.ZipFile(ziel)
    daten = json.loads(z.read("daten.json"))
    assert daten["gemeinde"] == "A-Dorf" and [p["email"] for p in daten["personen"]] == ["a@example.org"]
    assert [e["nummer"] for e in daten["einkaeufe"]] == [nr] and daten["einkaeufe"][0]["angelegt_von"] == "Person A-Dorf"
    zeile = daten["einkaeufe"][0]["angebote"][0]
    assert zeile["preis_netto_euro"] == "7560.50" and z.read(zeile["datei"]).startswith(b"%PDF-Geheimwort")
    assert z.read(daten["einkaeufe"][0]["vermerk"]) == b"%PDF-Vermerk"

    for nummer, name in ((1, "B-Dorf"), (3, "Betreiber"), (99, "A-Dorf")):
        with pytest.raises(SystemExit):
            gemeinde.loeschen(nummer, name)
    assert a.get(f"/einkauf/{nr}/vermerk.pdf").status_code == 200
    gemeinde.loeschen(1, "A-Dorf")
    assert "1 Einkäufen" in capsys.readouterr().out
    assert a.get("/").status_code == 302 and b.get(f"/einkauf/{fremd}/angebote").status_code == 200
    with h.db() as con:
        assert not con.execute("SELECT 1 FROM angebote WHERE einkauf_id=?", (nr,)).fetchone()
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
    for datei in Path(os.environ["DATEN"]).glob("helfer.db*"):
        assert b"Geheimwort" not in datei.read_bytes()


def test_gleichzeitig_aendern_und_abschliessen():
    b = rein("a@example.org")
    for _ in range(6):
        nr, _ = einkauf(b)
        a = angebot(b, nr, "Müller", "7.000")
        b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
        fassung = re.search(r'name="fassung" value="(\d+)"', b.get(f"/einkauf/{nr}/begruendung").text)[1]
        keks = b.c.get_cookie("__Host-helfer", domain="app.test").value

        def los(pfad, **daten):
            c = h.app.test_client()
            c.set_cookie("__Host-helfer", keks, domain="app.test", secure=True)
            c.post(pfad, data=daten, headers=KOPF, base_url="https://app.test")
        from _thread import start_new_thread, allocate_lock
        sperren = []
        for pfad, daten in ((f"/einkauf/{nr}/begruendung", dict(fassung=fassung, grund="Einziger Anbieter mit passender Höhe.", wechsel="1", ausland="1")),
                            (f"/einkauf/{nr}/angebote/{a}", dict(anbieter="Müller", preis="200.000", lieferzeit=""))):
            s = allocate_lock()
            s.acquire()
            sperren.append(s)
            start_new_thread(lambda p=pfad, d=daten, s=s: (los(p, **d), s.release()), ())
        for s in sperren:
            assert s.acquire(timeout=30)
        with h.db() as con:
            e = con.execute("SELECT fertig FROM einkaeufe WHERE id=?", (nr,)).fetchone()
            preis = con.execute("SELECT preis FROM angebote WHERE id=?", (a,)).fetchone()[0]
        assert not (e["fertig"] and preis > 700000)
