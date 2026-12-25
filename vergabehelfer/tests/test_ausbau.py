import base64
import csv
import hashlib
import io
import json
import re
import sqlite3
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from test_helfer import KOPF, angebot, begruenden, einkauf, fertig, h, leer, rein  # noqa: F401  leer ist die gemeinsame Vorbereitung
import gemeinde  # noqa: E402
import ki  # noqa: E402
import spielwiese  # noqa: E402

GRUND = dict(grund="Liefert in zwei statt in neun Wochen, der Umzug steht fest.", wechsel="1", ausland="1")


def sql(befehl, *werte):
    with h.db() as con:
        return con.execute(befehl, werte).fetchall()


def person(mail, rolle, gemeinde_id=1):
    sql("INSERT INTO nutzer (gemeinde_id,email,name,rolle) VALUES (?,?,?,?)", gemeinde_id, mail, "Person " + rolle, rolle)
    return rein(mail)


def bis_begruendung(b, *preise):
    nr, _ = einkauf(b)
    a = [angebot(b, nr, f"Firma {i}", p) for i, p in enumerate(preise)][0]
    b.post(f"/einkauf/{nr}/auswahl", auswahl=a)
    return nr


# --- Freigabe und Rollen ---------------------------------------------------------

def test_ohne_regel_bleibt_alles_wie_bisher():
    b = rein("a@example.org")
    nr, _ = fertig(b)
    assert sql("SELECT eingereicht,freigegeben_von FROM einkaeufe WHERE id=?", nr)[0][:] == (None, None)


def test_freigabe_durch_zweite_person():
    a, zwei, pruefer, fremd = rein("a@example.org"), person("zwei@example.org", "freigeben"), person("p@example.org", "pruefen"), rein("b@example.org")
    assert a.post("/einstellungen", was="regeln", freigabe_ab="5.000", mindest_angebote="0").status_code == 302
    nr = bis_begruendung(a, "7.560", "7.390")
    assert "Zur Freigabe geben" in a.get(f"/einkauf/{nr}/begruendung").text
    assert begruenden(a, nr, **GRUND).location.endswith("/freigabe")
    marke = sql("SELECT eingereicht FROM einkaeufe WHERE id=?", nr)[0][0]
    # Eingereicht heißt gesperrt, und niemand gibt den eigenen Einkauf frei.
    assert a.post(f"/einkauf/{nr}/bedarf", bedarf="Etwas anderes", art="leistung", wert="1").location.endswith("/freigabe")
    assert a.post(f"/einkauf/{nr}/freigabe", was="freigeben", eingereicht=marke).status_code == 403
    assert pruefer.post(f"/einkauf/{nr}/freigabe", was="freigeben", eingereicht=marke).status_code == 403
    assert fremd.get(f"/einkauf/{nr}/freigabe").status_code == 404 and fremd.post(f"/einkauf/{nr}/freigabe", was="freigeben", eingereicht=marke).status_code == 404
    assert "Wartet auf Ihre Freigabe" in zwei.get("/").text and "Wartet auf Ihre Freigabe" not in a.get("/").text
    # Zurückgeben braucht einen Hinweis.
    assert zwei.post(f"/einkauf/{nr}/freigabe", was="zurueckgeben").status_code == 400
    assert zwei.post(f"/einkauf/{nr}/freigabe", was="zurueckgeben", hinweis="Bitte Lieferzeit belegen").status_code == 302
    assert "Bitte Lieferzeit belegen" in a.get(f"/einkauf/{nr}/begruendung").text
    begruenden(a, nr, **GRUND)
    sql("UPDATE einkaeufe SET eingereicht='2030-01-01T00:00:00' WHERE id=?", nr)
    assert zwei.post(f"/einkauf/{nr}/freigabe", was="freigeben", eingereicht=marke).status_code == 400  # veraltete Ansicht
    r = zwei.post(f"/einkauf/{nr}/freigabe", was="freigeben", eingereicht="2030-01-01T00:00:00")
    assert r.location.endswith("/vermerk")
    from pypdf import PdfReader
    inhalt = " ".join(PdfReader(io.BytesIO(a.get(f"/einkauf/{nr}/vermerk.pdf").data)).pages[0].extract_text().split())
    assert "bearbeitet von Person A-Dorf" in inhalt and "von Person freigeben" in inhalt
    assert "Freigegeben" in a.get(f"/einkauf/{nr}/vermerk").text


def test_lockern_der_regel_braucht_zweite_person():
    a = rein("a@example.org")
    zwei, fremd = person("zwei@example.org", "freigeben"), rein("b@example.org")
    regel = lambda: sql("SELECT freigabe_ab,mindest_angebote FROM gemeinden WHERE id=1")[0][:]
    am = lambda: sql("SELECT neu_am FROM gemeinden WHERE id=1")[0][0]
    a.post("/einstellungen", was="regeln", freigabe_ab="5.000", mindest_angebote="3")
    assert regel() == (500000, 3) and am() is None  # strenger gilt sofort
    for ab, n in (("", "3"), ("6.000", "3"), ("5.000", "2"), ("1.000", "0")):
        a.post("/einstellungen", was="regeln", freigabe_ab=ab, mindest_angebote=n)
        assert regel() == (500000, 3) and am()
    assert "wartet auf eine zweite Person" in a.get("/einstellungen").text and "lockern?" not in a.get("/").text
    assert "Freigaberegel lockern?" in zwei.get("/").text and "ab einem Preis von 1.000" in zwei.get("/").text
    assert a.post("/einstellungen/regel", was="ja", am=am()).status_code == 403 and fremd.post("/einstellungen/regel", was="ja", am=am()) and regel() == (500000, 3)
    zwei.post("/einstellungen/regel", was="ja", am="veraltet")
    assert regel() == (500000, 3)
    zwei.post("/einstellungen/regel", was="nein", am=am())
    assert am() is None and regel() == (500000, 3)
    a.post("/einstellungen", was="regeln", freigabe_ab="", mindest_angebote="0")
    zwei.post("/einstellungen/regel", was="ja", am=am())
    assert regel() == (None, 0) and am() is None and "Gelockerte Freigaberegel bestätigt" in a.get("/einstellungen").text
    # Strenger werden räumt einen offenen Vorschlag weg; ohne zweite Person gilt auch das Lockern sofort.
    a.post("/einstellungen", was="regeln", freigabe_ab="100", mindest_angebote="0")
    a.post("/einstellungen", was="regeln", freigabe_ab="200", mindest_angebote="0")
    a.post("/einstellungen", was="regeln", freigabe_ab="50", mindest_angebote="0")
    assert regel() == (5000, 0) and am() is None
    sql("UPDATE nutzer SET aktiv=0 WHERE email='zwei@example.org'")
    a.post("/einstellungen", was="regeln", freigabe_ab="", mindest_angebote="0")
    assert regel() == (None, 0)


def test_adresse_mit_anderer_endung_ausdruecklich_bestaetigen():
    a = rein("a@example.org")
    werte = dict(was="person", email="planer@buero.example", name="Planer", rolle="bearbeiten")
    r = a.post("/einstellungen", **werte)
    assert r.status_code == 400 and 'name="fremd"' in r.text and "planer@buero.example" in r.text
    assert a.post("/einstellungen", **werte, fremd="1").status_code == 302
    assert "Adresse endet auf @buero.example" in a.get("/einstellungen").text


def test_zurueckziehen_und_zu_wenige_angebote():
    a = rein("a@example.org")
    assert a.post("/einstellungen", was="regeln", freigabe_ab="", mindest_angebote="3").status_code == 400  # niemand sonst da
    person("zwei@example.org", "freigeben")
    a.post("/einstellungen", was="regeln", freigabe_ab="", mindest_angebote="3")
    nr = bis_begruendung(a, "100", "90")
    begruenden(a, nr, **GRUND)
    assert a.post(f"/einkauf/{nr}/freigabe", was="zurueckziehen").location.endswith("/begruendung")
    angebot(a, nr, "Dritte", "95")
    assert begruenden(a, nr, **GRUND).location.endswith("/vermerk")
    # Fällt die zweite Person weg, bleibt der Einkauf nicht unbemerkt hängen.
    sql("UPDATE nutzer SET aktiv=0 WHERE email='zwei@example.org'")
    nr = bis_begruendung(a, "100")
    assert "keine andere Person darf freigeben" in begruenden(a, nr, **GRUND).text


def test_pruefer_liest_nur():
    a, p = rein("a@example.org"), person("p@example.org", "pruefen")
    nr, _ = einkauf(a)
    angebot(a, nr, "Firma", "70")
    assert p.get("/einkauf/neu").location == "/" and p.post("/einkauf/neu", bedarf="Tische", art="leistung", wert="9").location == "/"
    assert "Firma" in p.get(f"/einkauf/{nr}/lesen").text and p.post(f"/einkauf/{nr}/loeschen").location.endswith("/lesen")
    p.post(f"/einkauf/{nr}/angebote")
    assert len(sql("SELECT 1 FROM angebote")) == 1 and len(sql("SELECT 1 FROM einkaeufe")) == 1
    assert p.get("/einstellungen").status_code == 404 and p.post("/einstellungen", was="ki", an="1").status_code == 404
    assert p.get("/auswertung").status_code == 200 and "Einstellungen" not in p.get("/").text
    assert p.post("/einkauf/nachtragen", bedarf="Tische", art="leistung", wert="9", anbieter="X", auftrag_am="2026-01-01").location == "/"


def test_einstellungen_nur_eigene_gemeinde():
    a, b = rein("a@example.org"), rein("b@example.org")
    a.post("/einstellungen", was="aktiv", nr="2", aktiv="0")
    a.post("/einstellungen", was="rolle", nr="2", rolle="pruefen")
    assert sql("SELECT aktiv,rolle FROM nutzer WHERE id=2")[0][:] == (1, "leiten")
    a.post("/einstellungen", was="aktiv", nr="1", aktiv="0")  # sich selbst nicht aussperren
    assert a.get("/einstellungen").status_code == 200 and "b@example.org" not in a.get("/einstellungen").text
    assert a.post("/einstellungen", was="person", email="b@example.org", name="B", rolle="freigeben").status_code == 400
    assert a.post("/einstellungen", was="person", email="neu@example.org", name="Neu", rolle="freigeben").status_code == 302
    n = rein("neu@example.org")
    assert n.get("/").status_code == 200
    nr = sql("SELECT id FROM nutzer WHERE email='neu@example.org'")[0][0]
    a.post("/einstellungen", was="aktiv", nr=str(nr), aktiv="0")
    a.post("/einstellungen", was="aktiv", nr=str(nr), aktiv="0")  # Doppelklick schaltet nicht zurück
    assert n.get("/").location == "/anmelden" and b.get("/").status_code == 200


# --- Nachtrag und Auswertung ---------------------------------------------------------

def test_nachtrag_und_auswertung():
    a, b, bearbeiter = rein("a@example.org"), rein("b@example.org"), person("x@example.org", "bearbeiten")
    fertig(a)
    heute = date.today().isoformat()
    werte = dict(bedarf="=Pumpe; dringend", art="leistung", wert="640", anbieter="+Pumpen Müller", auftrag_am=heute, warengruppe="42")
    for falsch in (dict(auftrag_am="2999-01-01"), dict(auftrag_am="gestern"), dict(anbieter=""), dict(wert="viel")):
        assert a.post("/einkauf/nachtragen", **{**werte, **falsch}).status_code == 400
    ort = a.post("/einkauf/nachtragen", **werte).location
    seite = a.get(ort)
    assert "Nachgetragener Auftrag" in seite.text and a.get(ort + ".pdf").status_code == 404
    seite = a.get("/auswertung").text
    assert "2 Aufträge" in seite and "8.200 €" in seite and "Industriemaschinen" in seite
    assert "Pumpe" not in b.get("/auswertung.csv").text and "noch keinen" in b.get("/auswertung").text
    zeilen = list(csv.reader(io.StringIO(a.get("/auswertung.csv").text.lstrip("\ufeff")), delimiter=";"))
    pumpe = next(z for z in zeilen if "Pumpe" in z[2])
    assert pumpe[2].startswith("'=") and pumpe[5].startswith("'+") and pumpe[6] == "640,00" and pumpe[11] == "Direktauftrag" and "100.000 €" in pumpe[12] and len(zeilen) == 3
    nr = ort.split("/")[2]
    assert b.post(f"/einkauf/{nr}/nachtrag-loeschen").status_code == 404 and bearbeiter.post(f"/einkauf/{nr}/nachtrag-loeschen").status_code == 403
    assert a.post(f"/einkauf/{nr}/nachtrag-loeschen").location == "/" and "1 Auftrag," in a.get("/auswertung").text
    fertig_nr = sql("SELECT id FROM einkaeufe WHERE nachgetragen=0")[0][0]
    assert a.post(f"/einkauf/{fertig_nr}/nachtrag-loeschen").status_code == 403


# --- Spielwiese ---------------------------------------------------------------------

def test_spielwiese_getrennt_und_vollstaendig():
    a, b = rein("a@example.org"), rein("b@example.org")
    echt, _ = einkauf(a, "1.234")
    assert a.post("/spielwiese", was="start").location == "/"
    seite = a.get("/").text
    assert "Spielwiese mit erfundenen Daten" in seite and "1.234 €" not in seite and "Streusalz" in seite
    assert a.get(f"/einkauf/{echt}/angebote").status_code == 404
    assert "Streusalz" not in b.get("/").text
    # Jede Seite jedes Beispiels öffnet sich für alle drei Personen.
    nummern = [z["id"] for z in sql("SELECT e.id FROM einkaeufe e JOIN gemeinden m ON m.id=e.gemeinde_id WHERE m.spiel_von=1")]
    assert len(nummern) == len(spielwiese.faelle())
    for wer in h.SPIEL_PERSONEN:
        a.post("/spielwiese", was=wer)
        for nr in nummern:
            for seite in ("bedarf", "angebote", "begruendung", "freigabe", "vermerk", "lesen"):
                r = a.c.get(f"/einkauf/{nr}/{seite}", base_url="https://app.test", follow_redirects=True)
                assert r.status_code == 200, (wer, nr, seite)
                assert b.get(f"/einkauf/{nr}/{seite}").status_code == 404
        assert a.get("/auswertung").status_code == 200 and a.get("/ki").status_code == 200
    # Petra liest nur, Karl gibt frei, Anna nicht.
    wartet = sql("SELECT id,eingereicht FROM einkaeufe WHERE eingereicht IS NOT NULL AND fertig IS NULL")[0]
    assert a.get("/einkauf/neu").location == "/"
    a.post("/spielwiese", was="anna")
    assert a.post(f"/einkauf/{wartet['id']}/freigabe", was="freigeben", eingereicht=wartet["eingereicht"]).status_code == 403
    a.post("/spielwiese", was="karl")
    assert a.post(f"/einkauf/{wartet['id']}/freigabe", was="freigeben", eingereicht=wartet["eingereicht"]).location.endswith("/vermerk")
    seite = a.get("/auswertung").text
    assert "Mehrfach einzeln gekauft" in seite and "108.000 €" in seite and "über der Grenze" in seite
    assert "2.980 €" in a.get(f"/auswertung?jahr={date.today().year - 1}").text
    # Zurück: Die echten Einkäufe sind unverändert, die Auswertung bleibt leer.
    a.post("/spielwiese", was="raus")
    seite = a.get("/").text
    assert "1.234 €" in seite and "Streusalz" not in seite and "noch keinen" in a.get("/auswertung").text
    a.post("/spielwiese", was="start")
    assert "Vermerk fertig" in a.get(f"/einkauf/{wartet['id']}/vermerk").text or a.get(f"/einkauf/{wartet['id']}/vermerk").status_code == 200  # Stand bleibt erhalten
    a.post("/spielwiese", was="neu")
    assert a.get(f"/einkauf/{wartet['id']}/vermerk").status_code == 404
    assert len(sql("SELECT 1 FROM gemeinden WHERE spiel_von=1")) == 1 and not sql("PRAGMA foreign_key_check")


def test_spielwiese_ist_kein_hintereingang(monkeypatch):
    a, b, chef = rein("a@example.org"), rein("b@example.org"), rein("chef@example.org")
    a.post("/spielwiese", was="start")
    mail = sql("SELECT n.email,n.id FROM nutzer n JOIN gemeinden m ON m.id=n.gemeinde_id WHERE m.spiel_von=1 AND rolle='leiten'")[0]
    vorher = len(h.post)
    from test_helfer import Browser
    Browser().post("/anmelden", email=mail["email"])
    assert len(h.post) == vorher
    # Untergeschobene Person einer fremden Spielwiese oder echten Gemeinde wirkt nicht.
    for als in (mail["id"], 1, 3):
        sql("UPDATE sitzungen SET als=? WHERE nutzer_id=2", als)
        assert "B-Dorf" in b.get("/").text and "Streusalz" not in b.get("/").text
    # Auch der Betreiber hat in der Spielwiese keine Verwaltung, und echte Personen lassen sich dort nicht anlegen.
    chef.post("/spielwiese", was="karl")
    chef.post("/spielwiese", was="karl")
    assert chef.get("/verwaltung").status_code == 404
    assert chef.post("/einstellungen", was="person", email="neu@example.org", name="N", rolle="leiten").status_code == 400
    assert chef.post("/einstellungen", was="ki", an="1").status_code == 400
    chef.post("/spielwiese", was="raus")
    assert "spielwiese.invalid" not in chef.get("/verwaltung").text and "Musterhausen" not in chef.get("/verwaltung").text
    # Gesperrte Person und beendeter Test: kein Zugriff über die Spielwiese.
    sql("UPDATE gemeinden SET test_bis='2026-01-01' WHERE id=1")
    assert "A-Dorf" in a.get("/").text and "beendet" in a.get("/").text
    a.post("/spielwiese", was="neu")
    assert "A-Dorf" in a.get("/").text
    sql("UPDATE nutzer SET aktiv=0 WHERE id=1")
    assert a.get("/").location == "/anmelden"
    # Löschen der Gemeinde nimmt die Spielwiese mit.
    gemeinde.loeschen(1, "A-Dorf")
    assert not sql("SELECT 1 FROM gemeinden WHERE spiel_von=1") and not sql("PRAGMA foreign_key_check")
    with pytest.raises(ValueError), h.db() as con:
        h.spiel_loeschen(con, 2)


def test_spielwiese_grenzen():
    a = rein("a@example.org")
    assert a.post("/spielwiese", was="quatsch").status_code == 400
    assert [a.post("/spielwiese", was="neu").status_code for _ in range(21)][-1] == 429
    assert a.get("/spielwiese/angebot.pdf").data.startswith(b"%PDF")


# --- KI ------------------------------------------------------------------------------

def ki_an(monkeypatch, *antworten):
    monkeypatch.setattr(h, "ki_an", lambda: "azure")
    monkeypatch.setattr(ki, "weg", lambda con: "azure")
    sql("UPDATE gemeinden SET assistent=1 WHERE spiel_von IS NULL")
    gesehen, folge = [], iter(antworten)

    def gespraech(weg, nachrichten, werkzeuge, zeit, an=True):
        gesehen.append((json.loads(json.dumps(nachrichten)), [w["function"]["name"] for w in werkzeuge]))
        n = next(folge)
        if isinstance(n, Exception):
            raise n
        return n, 10
    monkeypatch.setattr(ki, "gespraech", gespraech)
    return gesehen


def ruf(name, **werte):
    return {"content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(werte)}}]}


def test_assistent_bereitet_vor_aber_entscheidet_nicht(monkeypatch):
    import assistent  # noqa: F401
    a, b = rein("a@example.org"), rein("b@example.org")
    fremd, _ = einkauf(b)
    gesehen = ki_an(monkeypatch, ruf("einkauf_anlegen", bedarf="20 Tonnen Streusalz", wert_euro=4000), ruf("einkauf_lesen", nummer=fremd), ruf("freigeben", nummer=1), {"content": "Angelegt. <script>", "tool_calls": []})
    r = a.post("/assistent", frage="Streusalz, 20 Tonnen, 4000 Euro")
    assert r.status_code == 200 and "Streusalz" in r.text and "&lt;script&gt;" in r.text
    letzte = gesehen[-1][0]
    assert "gibt es nicht" in letzte[5]["content"] and "Dieses Werkzeug gibt es nicht" in letzte[7]["content"]
    e = sql("SELECT gemeinde_id,wert,fertig FROM einkaeufe WHERE bedarf LIKE '%Streusalz%'")[0]
    assert e[:] == (1, 400000, None)
    assert sql("SELECT weg FROM protokoll WHERE gemeinde_id=1 ORDER BY id DESC")[0][0] == "KI-Assistent"
    assert sql("SELECT anfragen,tokens FROM ki_nutzung")[0][:] == (1, 40)


def test_assistent_grenzen(monkeypatch):
    a, p = rein("a@example.org"), person("p@example.org", "pruefen")
    assert a.post("/assistent", frage="Hallo Welt").location == "/"  # nicht eingeschaltet
    a.post("/einstellungen", was="assistent", an="1")
    assert a.post("/assistent", frage="Hallo Welt").status_code == 503  # kein Dienst eingerichtet
    assert "Vorbereiten lassen" not in a.get("/").text
    gesehen = ki_an(monkeypatch, RuntimeError("kaputt"), ruf("einkauf_anlegen", bedarf="Tische", wert_euro=5), {"content": "Nur lesen.", "tool_calls": []})
    assert a.post("/assistent", frage="Hallo Welt").status_code == 503
    p.post("/assistent", frage="Lege Tische an")
    assert "einkauf_anlegen" not in gesehen[1][1] and not sql("SELECT 1 FROM einkaeufe")
    monkeypatch.setattr(h, "KI_JE_MONAT", 2)
    assert "aufgebraucht" in a.post("/assistent", frage="Noch eine Frage").text
    # Die Spielwiese hat kein eigenes Kontingent.
    a.post("/spielwiese", was="start")
    assert "aufgebraucht" in a.post("/assistent", frage="Noch eine Frage").text


def test_abo_nur_ohne_echte_gemeinde(monkeypatch, tmp_path):
    leitung = tmp_path / "abo.sock"
    leitung.touch()
    monkeypatch.setenv("KI_ABO", str(leitung))
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "x")
    with h.db() as con:
        assert ki.weg(con) == "azure"  # A-Dorf und B-Dorf gehören nicht zum Betreiber
        con.execute("DELETE FROM nutzer WHERE id IN (1,2)")
        assert ki.weg(con) == "abo"
        leitung.unlink()
        assert ki.weg(con) == ""  # im Testbetrieb kein stilles Ausweichen auf den bezahlten Dienst
    chef = rein("chef@example.org")
    leitung.touch()
    chef.post("/spielwiese", was="start")
    with h.db() as con:
        assert ki.weg(con) == "abo"  # erfundene Personen zählen nicht
        con.execute("INSERT INTO nutzer (gemeinde_id,email,name,aktiv) VALUES (1,'neu@gemeinde.example','N',0)")
        assert ki.weg(con) == "azure"


def test_azure_anfragen(monkeypatch, caplog):
    """So nimmt die EU-Bereitstellung die Anfragen an, geprüft am 25.12.2026."""
    for name in ("ENDPOINT", "DEPLOYMENT_CHAT", "API_VERSION", "API_KEY"):
        monkeypatch.setenv("AZURE_OPENAI_" + name, "https://azure.example" if name == "ENDPOINT" else "x")
    gesehen = []

    def antworten(anfrage, timeout):
        gesehen.append(json.loads(anfrage.data))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": '{"anforderungen": "a"}'}}], "usage": {"total_tokens": 7}}).encode())

    monkeypatch.setattr(ki.urllib.request, "urlopen", antworten)
    assert ki.werte("azure", "Lies", "Text", ("anforderungen",), 10) == {"anforderungen": "a"}
    form = gesehen[0]["response_format"]["json_schema"]
    assert form["strict"] and form["schema"]["properties"] == {"anforderungen": {"type": "string"}} and form["schema"]["required"] == ["anforderungen"]
    assert ki.gespraech("azure", [{"role": "user", "content": "Frage"}], [{"type": "function"}], 10)[1] == 7
    assert gesehen[1]["reasoning_effort"] == "none" and gesehen[1]["tools"]  # Werkzeuge gehen dort nur ohne Nachdenken

    def absagen(anfrage, timeout):
        raise ki.urllib.error.HTTPError("u", 404, "geheime Eingabe", {}, None)

    monkeypatch.setattr(ki.urllib.request, "urlopen", absagen)
    with pytest.raises(ki.urllib.error.HTTPError):
        ki.werte("azure", "Lies", "Text", ("anforderungen",), 10)
    assert "Azure lehnt ab: 404" in caplog.text and "geheime" not in caplog.text


def test_abo_gespraech_und_werte(monkeypatch):
    import werkzeuge
    angebot_ = [{"type": "function", "function": {"name": "einkaeufe_auflisten", "description": "", "parameters": werkzeuge.schema("einkaeufe_auflisten")}}]
    gesehen = []
    monkeypatch.setattr(ki, "abo", lambda text, schema, zeit: gesehen.append((text, schema)) or {"antwort": "", "rufe": [{"name": "einkaeufe_auflisten", "angaben": "{}"}]})
    n, _ = ki.gespraech("abo", [{"role": "system", "content": "Regeln"}, {"role": "user", "content": "Frage"}], angebot_, 10)
    assert n["tool_calls"][0]["function"] == {"name": "einkaeufe_auflisten", "arguments": "{}"} and "Regeln" in gesehen[0][0] and "Frage" in gesehen[0][0]
    n, _ = ki.gespraech("abo", [{"role": "system", "content": "Regeln"}], angebot_, 10, False)
    assert not n["tool_calls"]


# --- Verbindung fremder KI-Programme -----------------------------------------------------

ZIEL = "https://claude.ai/api/mcp/auth_callback"


def verbinden(b, ziel=ZIEL, **anders):
    c = h.app.test_client()
    kennung = c.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [ziel]}, base_url="https://app.test").get_json()["client_id"]
    geheim = "x" * 50
    w = dict(response_type="code", client_id=kennung, redirect_uri=ziel, code_challenge=base64.urlsafe_b64encode(hashlib.sha256(geheim.encode()).digest()).decode().rstrip("="),
             code_challenge_method="S256", state="s1", resource="https://app.test/mcp", **anders)
    return w, geheim, b.get("/oauth/authorize?" + urlencode(w))


def einloesen(w, geheim, code, **anders):
    return h.app.test_client().post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "code_verifier": geheim, "client_id": w["client_id"], "redirect_uri": w["redirect_uri"], **anders}, base_url="https://app.test")


def mcp(schluessel, methode, nr=1, kopf=None, **p):
    return h.app.test_client().post("/mcp", json={"jsonrpc": "2.0", "id": nr, "method": methode, "params": p}, headers={"Authorization": f"Bearer {schluessel}", **(kopf or {})}, base_url="https://app.test")


def verbunden(b):
    w, geheim, _ = verbinden(b)
    r = b.post("/oauth/authorize", **w, entscheidung="ja")
    return w, einloesen(w, geheim, parse_qs(urlsplit(r.location).query)["code"][0]).get_json()


def test_oauth_und_mcp():
    a, b = rein("a@example.org"), rein("b@example.org")
    w, geheim, r = verbinden(a)
    assert "noch gesperrt" in r.text and a.post("/oauth/authorize", **w, entscheidung="ja").status_code == 403
    a.post("/einstellungen", was="ki", an="1")
    w, geheim, r = verbinden(a)
    assert "claude.ai" in r.text and "https://claude.ai" in r.headers["Content-Security-Policy"]
    assert "error=access_denied" in a.post("/oauth/authorize", **w, entscheidung="nein").location
    ort = a.post("/oauth/authorize", **w, entscheidung="ja").location
    q = parse_qs(urlsplit(ort).query)
    assert ort.startswith(ZIEL + "?") and q["state"] == ["s1"] and q["iss"] == ["https://app.test"]
    assert einloesen(w, "falsch" * 10, q["code"][0]).status_code == 400
    assert einloesen(w, geheim, q["code"][0]).status_code == 400  # nach einem Fehlversuch verbraucht
    w, s = verbunden(a)
    liste = mcp(s["access_token"], "tools/list").get_json()["result"]["tools"]
    assert {"einkauf_anlegen", "einkaeufe_auflisten"} <= {x["name"] for x in liste} and not any(re.search("freigeb|loesch|bestaetig|vermerk", x["name"]) for x in liste)
    start = mcp(s["access_token"], "initialize", protocolVersion="2099-01-01").get_json()["result"]
    assert start["protocolVersion"] == "2025-11-25"
    r = mcp(s["access_token"], "tools/call", name="einkauf_anlegen", arguments={"bedarf": "Neue Stühle", "wert_euro": 900}).get_json()["result"]
    nr = r["structuredContent"]["nummer"]
    assert "Neue Stühle" in a.get("/").text and "KI: Claude" in a.get(f"/einkauf/{nr}/angebote").text + str(sql("SELECT weg FROM protokoll WHERE einkauf_id=?", nr)[0][0])
    fremd, _ = einkauf(b)
    for name, werte in (("einkauf_lesen", {"nummer": fremd}), ("einkauf_aendern", {"nummer": fremd, "bedarf": "Gekapert"}), ("angebot_eintragen", {"nummer": fremd, "anbieter": "X", "preis_netto_euro": 1})):
        assert mcp(s["access_token"], "tools/call", name=name, arguments=werte).get_json()["result"]["isError"]
    assert fremd not in [e["nummer"] for e in mcp(s["access_token"], "tools/call", name="einkaeufe_auflisten", arguments={}).get_json()["result"]["structuredContent"]["einkaeufe"]]
    for werte in ({"nummer": "1"}, {"nummer": True}, {"nummer": -1}, {}, {"nummer": 1, "mehr": 2}, [1], {"nummer": 10 ** 30}):
        r = mcp(s["access_token"], "tools/call", name="einkauf_lesen", arguments=werte)
        assert r.status_code == 200 and r.get_json()["result"]["isError"], werte
    assert mcp(s["access_token"], "gibtsnicht").status_code == 404 and mcp(s["access_token"], "ping").status_code == 200
    assert mcp(s["access_token"], "ping", kopf={"MCP-Protocol-Version": "2026-07-28"}).get_json()["error"]["data"]["supported"]
    assert mcp(s["access_token"], "ping", kopf={"Origin": "https://boese.example"}).status_code == 403
    # Erneuern tauscht beide Schlüssel; der alte Erneuerungsschlüssel beendet den Zugang.
    def neu(t):
        return h.app.test_client().post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": t, "client_id": w["client_id"]}, base_url="https://app.test")
    z = neu(s["refresh_token"]).get_json()
    assert mcp(s["access_token"], "ping").status_code == 401 and mcp(z["access_token"], "ping").status_code == 200
    assert neu(s["refresh_token"]).status_code == 400 and mcp(z["access_token"], "ping").status_code == 401


def test_mcp_ohne_und_nach_entzug():
    r = h.app.test_client().post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, base_url="https://app.test")
    assert r.status_code == 401 and "resource_metadata" in r.headers["WWW-Authenticate"]
    a, b = rein("a@example.org"), rein("b@example.org")
    a.post("/einstellungen", was="ki", an="1")
    _, s = verbunden(a)
    nr = sql("SELECT id FROM zugaenge")[0][0]
    b.post("/ki", nr=str(nr))
    assert mcp(s["access_token"], "ping").status_code == 200 and "Claude" in a.get("/ki").text and "Claude</" not in b.get("/ki").text
    # Lesende Person bekommt nur lesende Werkzeuge.
    sql("UPDATE nutzer SET rolle='pruefen' WHERE id=1")
    assert "einkauf_anlegen" not in mcp(s["access_token"], "tools/list").text
    assert mcp(s["access_token"], "tools/call", name="einkauf_anlegen", arguments={"bedarf": "Tische", "wert_euro": 9}).get_json()["result"]["isError"]
    sql("UPDATE nutzer SET rolle='leiten' WHERE id=1")
    a.post("/einstellungen", was="ki", an="0")
    assert mcp(s["access_token"], "ping").status_code == 401 and not sql("SELECT 1 FROM zugaenge")


def test_oauth_kein_offener_umleiter():
    c = h.app.test_client()
    for ziel in ("https://boese.example/cb", "https://claude.ai.boese.example/api/mcp/auth_callback", "http://localhost.boese.example/cb", "https://claude.ai/api/mcp/auth_callback/../x", "http://127.0.0.1@boese.example/", "javascript:alert(1)"):
        assert c.post("/oauth/register", json={"redirect_uris": [ziel]}, base_url="https://app.test").status_code == 400, ziel
    a = rein("a@example.org")
    w, _, _ = verbinden(a)
    assert a.get("/oauth/authorize?" + urlencode({**w, "redirect_uri": "https://boese.example/cb"})).status_code == 400
    assert a.get("/oauth/authorize?" + urlencode({**w, "client_id": w["client_id"][:-2] + "xx"})).status_code == 400
    assert a.get("/oauth/authorize?" + urlencode({**w, "client_id": "ä.ö"})).status_code == 400
    assert "error=invalid_request" in a.get("/oauth/authorize?" + urlencode({**w, "code_challenge_method": "plain"})).location
    # Lokale Programme: freier Port, sonst gleiche Adresse. Nach der Anmeldung geht es dort weiter.
    w, _, r = verbinden(a, "http://localhost:4711/callback")
    assert a.get("/oauth/authorize?" + urlencode({**w, "redirect_uri": "http://localhost:9999/callback"})).status_code == 200
    assert a.get("/oauth/authorize?" + urlencode({**w, "redirect_uri": "http://localhost:9999/anders"})).status_code == 400
    from test_helfer import Browser
    neu = Browser()
    assert neu.get("/oauth/authorize?" + urlencode(w)).location == "/anmelden"
    neu.post("/anmelden", email="a@example.org")
    assert neu.post("/code", code=h.post[-1][1]).location.startswith("/oauth/authorize?")


# --- Bestand und Datenausgabe ------------------------------------------------------------

def test_alte_datenbank_wird_erweitert(tmp_path, monkeypatch):
    alt = sqlite3.connect(tmp_path / "helfer.db")
    alt.executescript("""CREATE TABLE gemeinden (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, test_bis TEXT NOT NULL, erstellt TEXT NOT NULL);
CREATE TABLE nutzer (id INTEGER PRIMARY KEY AUTOINCREMENT, gemeinde_id INTEGER NOT NULL REFERENCES gemeinden(id), email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, aktiv INTEGER NOT NULL DEFAULT 1);
CREATE TABLE sitzungen (schluessel TEXT PRIMARY KEY, nutzer_id INTEGER NOT NULL REFERENCES nutzer(id), erstellt INTEGER NOT NULL);
CREATE TABLE einkaeufe (id INTEGER PRIMARY KEY AUTOINCREMENT, gemeinde_id INTEGER NOT NULL REFERENCES gemeinden(id), bedarf TEXT NOT NULL, art TEXT NOT NULL, wert INTEGER NOT NULL, auswahl INTEGER, begruendung TEXT NOT NULL DEFAULT '', wechsel INTEGER NOT NULL DEFAULT 0, ausland INTEGER NOT NULL DEFAULT 0, von INTEGER NOT NULL REFERENCES nutzer(id), erstellt TEXT NOT NULL, fertig TEXT, vermerk BLOB, pruefsumme TEXT, fassung INTEGER NOT NULL DEFAULT 0);
INSERT INTO gemeinden VALUES (1,'Alt','2030-01-01','2026-12-23'); INSERT INTO nutzer VALUES (1,1,'eins@example.org','Eins',0),(2,1,'zwei@example.org','Zwei',1),(3,1,'drei@example.org','Drei',1);
INSERT INTO einkaeufe (gemeinde_id,bedarf,art,wert,von,erstellt) VALUES (1,'Tische','leistung',100,1,'2026-12-23T10:00:00');""")
    alt.close()
    monkeypatch.setattr(h, "DATEN", Path(tmp_path))
    h.start()
    h.start()
    assert [z[0] for z in sql("SELECT rolle FROM nutzer ORDER BY id")] == ["bearbeiten", "leiten", "bearbeiten"]
    assert sql("SELECT freigabe_ab,mindest_angebote,ki_extern,assistent,spiel_von FROM gemeinden")[0][:] == (None, 0, 0, 0, None)
    assert sql("SELECT warengruppe,nachgetragen,eingereicht FROM einkaeufe")[0][:] == ("", 0, None)


def test_ausgabe_enthaelt_neues_aber_keine_spielwiese():
    import zipfile
    a = rein("a@example.org")
    einkauf(a)
    a.post("/spielwiese", was="start")
    ziel = io.BytesIO()
    gemeinde.ausgeben(1, ziel)
    daten = json.loads(zipfile.ZipFile(ziel).read("daten.json"))
    assert len(daten["einkaeufe"]) == 1 and daten["protokoll"][0]["was"].startswith("Einkauf angelegt") and "Streusalz" not in json.dumps(daten)


# --- Befunde der Prüfung vom 24.12.2026 ------------------------------------------------------

def test_ki_werte_braucht_ein_mensch(monkeypatch):
    a = rein("a@example.org")
    ki_an(monkeypatch, ruf("einkauf_anlegen", bedarf="Pflaster am Dorfplatz", wert_euro=180000, art="bau"), {"content": "Fertig.", "tool_calls": []})
    a.post("/assistent", frage="Pflaster am Dorfplatz, 180000 Euro")
    nr = sql("SELECT id FROM einkaeufe")[0][0]
    assert a.get(f"/einkauf/{nr}/angebote").location.endswith("/bedarf")
    x = angebot(a, nr, "Tiefbau", "170.000")
    assert a.post(f"/einkauf/{nr}/auswahl", auswahl=x).location.endswith("/bedarf")
    seite = a.get(f"/einkauf/{nr}/bedarf").text
    assert "Stimmen diese Angaben?" in seite and "Angaben stimmen, weiter" in seite
    fassung = re.search(r'name="fassung" value="(\d+)"', seite)[1]
    # Der Mensch berichtigt die Art: Damit gilt die niedrigere Grenze, und der Verlauf nennt alt und neu.
    a.post(f"/einkauf/{nr}/bedarf", bedarf="Pflaster am Dorfplatz", art="leistung", wert="180.000", fassung=fassung)
    was = sql("SELECT was,weg FROM protokoll WHERE einkauf_id=? ORDER BY id DESC", nr)[0]
    assert "Art geändert von Bauleistungen auf Waren" in was[0] and "Angaben der KI geprüft" in was[0] and was[1] == ""
    assert "Vergabestelle" in a.get(f"/einkauf/{nr}/bedarf").text
    # Altes Formular überschreibt nichts.
    r = a.post(f"/einkauf/{nr}/bedarf", bedarf="Alt", art="bau", wert="5", fassung=fassung)
    assert r.status_code == 409 and "Dorfplatz" in r.text and sql("SELECT wert FROM einkaeufe")[0][0] == 18000000


def test_ki_ersetzt_keinen_fremden_text():
    a = rein("a@example.org")
    a.post("/einstellungen", was="ki", an="1")
    _, s = verbunden(a)

    def rufen(name, **w):
        return mcp(s["access_token"], "tools/call", name=name, arguments=w).get_json()["result"]
    nr, _ = einkauf(a)
    x = angebot(a, nr, "Firma", "70")
    assert not rufen("begruendung_vorbereiten", nummer=nr, angebot=x, begruendung="Einziger Anbieter mit Aufbau vor Ort.")["isError"]
    assert "von einer KI vorbereitet" in a.get(f"/einkauf/{nr}/begruendung").text
    assert not rufen("begruendung_vorbereiten", nummer=nr, angebot=x, begruendung="Einziger Anbieter mit Aufbau und Abholung.")["isError"]
    begruenden(a, nr, grund="Von Hand geschrieben und gut überlegt.")
    for name, w in (("begruendung_vorbereiten", dict(angebot=x, begruendung="Überschrieben")), ("einkauf_aendern", dict(wert_euro=5)), ("angebot_eintragen", dict(anbieter="Y", preis_netto_euro=1))):
        assert rufen(name, nummer=nr, **w)["isError"], name
    assert not rufen("einkauf_aendern", nummer=nr, warengruppe="39")["isError"]
    assert sql("SELECT begruendung,ki_werte FROM einkaeufe WHERE id=?", nr)[0][:] == ("Von Hand geschrieben und gut überlegt.", 0)
    hinweise = {x["name"]: x["annotations"]["destructiveHint"] for x in mcp(s["access_token"], "tools/list").get_json()["result"]["tools"]}
    assert hinweise["einkauf_aendern"] and hinweise["begruendung_vorbereiten"] and not hinweise["einkauf_anlegen"]
    # Rechte gelten je Aufruf, nicht je Lauf.
    import werkzeuge
    with h.app.test_request_context():
        with h.db() as con:
            h.rechte(con.execute(h.NUTZER.format("(SELECT 1 AS nutzer_id) x") + "1=1").fetchone(), "KI-Assistent")
        sql("UPDATE nutzer SET aktiv=0 WHERE id=1")
        with pytest.raises(werkzeuge.Abgelehnt):
            werkzeuge.ausfuehren("einkaeufe_auflisten", {})


def test_abo_sperre_gilt_mitten_im_gespraech(monkeypatch):
    monkeypatch.setattr(ki, "Leitung", lambda *a, **k: pytest.fail("Das Abo wurde trotz echter Gemeinde gefragt"))
    with pytest.raises(RuntimeError):
        ki.abo("Text", {}, 5)


def test_nachtrag_einmal_und_mit_hinweis():
    a = rein("a@example.org")
    werte = dict(bedarf="Alter Traktor", art="leistung", anbieter="Traktoren Muster", einmal="abc123")
    ort = a.post("/einkauf/nachtragen", wert="120.000", auftrag_am="20260203", **werte).location
    assert a.post("/einkauf/nachtragen", wert="120.000", auftrag_am="20260203", **werte).location == "/" and len(sql("SELECT 1 FROM einkaeufe")) == 1
    assert sql("SELECT auftrag_am FROM einkaeufe")[0][0] == "2026-02-03" and "über der Grenze" in a.get(ort).text
    a.post("/einkauf/nachtragen", wert="50", auftrag_am="2024-05-01", **{**werte, "einmal": "x"})
    for jahr, grund in ((2026, "über der Grenze"), (2024, "andere Wertgrenzen")):
        zeile = list(csv.reader(io.StringIO(a.get(f"/auswertung.csv?jahr={jahr}").text.lstrip("\ufeff")), delimiter=";"))[1]
        assert zeile[11] == "Bitte prüfen" and grund in zeile[12]


def test_pruefer_sieht_regeln_und_loeschungen():
    a, p, x = rein("a@example.org"), person("p@example.org", "pruefen"), person("x@example.org", "bearbeiten")
    person("zwei@example.org", "freigeben")
    a.post("/einstellungen", was="regeln", freigabe_ab="500", mindest_angebote="0")
    nr, _ = einkauf(a)
    a.post(f"/einkauf/{nr}/loeschen")
    assert "Freigaberegel geändert: ab 500 €" in p.get("/auswertung").text and f"Einkauf gelöscht (Nummer {nr})" in p.get("/auswertung").text
    assert "Freigaberegel geändert" not in x.get("/auswertung").text


def test_nach_testende_nur_noch_abschalten():
    a = rein("a@example.org")
    x = person("x@example.org", "bearbeiten")
    nr = sql("SELECT id FROM nutzer WHERE email='x@example.org'")[0][0]
    a.post("/einstellungen", was="ki", an="1")
    sql("UPDATE gemeinden SET test_bis='2026-01-01' WHERE id=1")
    assert a.post("/einstellungen", was="assistent", an="1").status_code == 400
    assert a.post("/einstellungen", was="ki", an="0").status_code == 302 and a.post("/einstellungen", was="aktiv", nr=str(nr), aktiv="0").status_code == 302
    assert x.get("/").location == "/anmelden" and sql("SELECT ki_extern FROM gemeinden WHERE id=1")[0][0] == 0


def test_tagesgrenzen_je_gemeinde(monkeypatch):
    a, b = rein("a@example.org"), rein("b@example.org")
    monkeypatch.setattr(h, "MAILS_JE_GEMEINDE", 1)
    vorher = len(h.post)
    a.post("/anmelden", email="a@example.org")
    assert len(h.post) == vorher  # A-Dorf ist für heute fertig
    monkeypatch.setattr(h, "MAILS_JE_TAG", 1)
    from test_helfer import Browser
    antworten = [Browser().post("/anmelden", email=m) for m in ("b@example.org", "gibtsnicht@example.org")]
    assert [r.status_code for r in antworten] == [503, 503] and "keine weiteren Codes" in antworten[0].text
    # Ist das KI-Kontingent leer, steht der Grund auf der Seite, und die Datei bleibt erhalten.
    ki_an(monkeypatch)
    monkeypatch.setattr(h, "KI_JE_TAG", 0)
    nr, _ = einkauf(b)
    r = b.c.post(f"/einkauf/{nr}/angebote", data={"datei": (io.BytesIO(b"%PDF-1.4"), "a.pdf"), "auslesen": "1"}, headers={"Origin": "https://app.test"}, base_url="https://app.test")
    assert "für heute aufgebraucht" in r.text and re.search(rf'action="/einkauf/{nr}/angebote/\d+"', r.text) and len(sql("SELECT 1 FROM angebote WHERE datei IS NOT NULL")) == 1


def test_betreiber_vergibt_aufgabe():
    chef = rein("chef@example.org")
    chef.post("/verwaltung", was="nutzer", nr="1", name="N", email="neu@example.org", rolle="freigeben")
    nr, rolle = sql("SELECT id,rolle FROM nutzer WHERE email='neu@example.org'")[0]
    assert rolle == "freigeben"
    chef.post("/verwaltung", was="rolle", nr=str(nr), rolle="leiten")
    assert sql("SELECT rolle FROM nutzer WHERE id=?", nr)[0][0] == "leiten"
