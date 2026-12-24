"""Kopf, Fuß und ruhiger Seitenwechsel auf Website und App."""
import re

from test_helfer import Browser, h, leer, rein, website  # noqa: F401


def test_anmeldung_ist_keine_sackgasse():
    b = Browser()
    for seite in (b.get("/anmelden").text, b.post("/anmelden", email="niemand@example.org").text, b.get("/gibt-es-nicht").text):
        assert 'class="marke" href="https://procurement-ai.de/"' in seite
        for ziel in ("ratgeber", "sicherheit", "kontakt", "datenschutz", "impressum"):
            assert f'href="https://procurement-ai.de/{ziel}/"' in seite
        assert seite.count("<footer") == 1 and 'href="/ratgeber/' not in seite


def test_angemeldet_eigener_kopf_mit_fuss():
    seite = rein("a@example.org").get("/").text
    assert 'class="marke" href="/"' in seite and "Abmelden" in seite and seite.count("<footer") == 1
    assert "Kostenlos testen" not in seite
    # Verweise auf die Website öffnen ein neues Fenster, sonst ginge eine halbe Eingabe verloren.
    assert all('target="_blank"' in a for a in re.findall(r'<a [^>]*href="https://procurement-ai.de/[^>]*>', seite))


def test_website_bleibt_auf_eigenen_adressen():
    seite = website.app.test_client().get("/kontakt/").text
    assert 'class="marke" href="/"' in seite and "{{" not in seite and 'target="_blank"' not in seite.split("<footer")[1]


def test_schrift_und_stil_bleiben_im_speicher():
    for app in (h.app, website.app):
        c = app.test_client()
        seite = c.get("/anmelden" if app is h.app else "/kontakt/", base_url="https://app.test").text
        schrift = re.search(r'rel="preload"[^>]*href="([^"]+)"', seite)[1]
        assert schrift.removeprefix("/static/") in c.get("/static/stil.css").text
        for pfad in [schrift] + re.findall(r'rel="stylesheet" href="([^"]+)"', seite):
            assert "immutable" in c.get(pfad.replace("&amp;", "&")).headers["Cache-Control"]
        assert "immutable" not in c.get("/static/stil.css").headers["Cache-Control"]
