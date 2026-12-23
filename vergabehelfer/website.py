"""Website procurement-ai.de."""
import hashlib
import re
from pathlib import Path

from flask import Flask, Response, redirect, render_template, request

from glossar import BEGRIFFE

ADRESSE = "https://procurement-ai.de"
SEITEN = {
    "": ("start", "Vergabehelfer: Direktaufträge sauber begründen", "Bayerische Gemeinden kaufen bis 100.000 € direkt. Der Vergabehelfer macht aus Bedarf und Angeboten einen Vermerk für die Akte. Drei Monate kostenlos testen."),
    "ueber-uns": ("ueber-uns", "Über uns | procurement-ai", "Hinter dem Vergabehelfer steht die WP Workers GmbH aus Eichenau bei München. Ihr Ansprechpartner ist Suphi Basdemir."),
    "kontakt": ("kontakt", "Kontakt | procurement-ai", "Fragen zum Vergabehelfer oder Interesse am kostenlosen Test für Ihre Gemeinde? Schreiben Sie uns oder rufen Sie an."),
    "glossar": ("glossar", "Glossar zur Vergabe in Kommunen | procurement-ai", "Begriffe aus der öffentlichen Beschaffung kurz erklärt: Direktauftrag, Schwellenwert, UVgO, CPV-Code und Vergabevermerk."),
    "impressum": ("impressum", "Impressum | procurement-ai", "Impressum der WP Workers GmbH für procurement-ai.de."),
    "datenschutz": ("datenschutz", "Datenschutz | procurement-ai", "Datenschutzerklärung für procurement-ai.de und den Vergabehelfer."),
}
NICHT_INDEX = {"impressum", "datenschutz"}
# Seiten der früheren Website mit überholten Angaben.
ALT = re.compile(r"(features|integrationen|preise|referenzen|sicherheit|faq|oci-integration|cpv-klassifizierung|vergaberecht|agb|anwendungsfaelle|vergleich|blog|rss\.xml)(/.*)?")
ORDNER = Path(__file__).parent
VERSION = hashlib.sha256(b"".join((ORDNER / "static" / n).read_bytes() for n in ("stil.css", "anfrage.js"))).hexdigest()[:10]

app = Flask(__name__, template_folder="vorlagen/web")


@app.after_request
def nachher(antwort):
    antwort.headers.update({
        "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; font-src 'self'; img-src 'self'; connect-src https://termine.wp-workers.de; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin"})
    if request.endpoint != "static":
        antwort.headers["Cache-Control"] = "public, max-age=300" if antwort.status_code == 200 else "no-store"
    return antwort


def zeigen(pfad):
    vorlage, titel, beschreibung = SEITEN[pfad]
    return render_template(vorlage + ".html", titel=titel, beschreibung=beschreibung, version=VERSION, begriffe=BEGRIFFE,
                           ziel=f"{ADRESSE}/{pfad}/" if pfad else ADRESSE + "/", noindex=pfad in NICHT_INDEX, seite=pfad)


@app.get("/")
def start():
    return zeigen("")


@app.get("/robots.txt")
def robots():
    return Response(f"User-agent: *\nAllow: /\n\nSitemap: {ADRESSE}/sitemap.xml\n", mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap():
    orte = "".join(f"<url><loc>{ADRESSE}/{p + '/' if p else ''}</loc></url>" for p in SEITEN if p not in NICHT_INDEX)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{orte}</urlset>', mimetype="application/xml")


@app.get("/favicon.svg")
@app.get("/favicon.ico")
def symbol():
    return app.send_static_file("favicon.svg")


@app.get("/sitemap-index.xml")
def sitemap_alt():
    return redirect("/sitemap.xml", 301)


@app.get("/<path:pfad>")
def seite(pfad):
    if ALT.fullmatch(pfad):
        return redirect("/", 302)
    name = pfad.rstrip("/")
    if name not in SEITEN or not name:
        return render_template("fehlt.html", titel="Seite nicht gefunden | procurement-ai", beschreibung="", version=VERSION, ziel="", noindex=True, seite=""), 404
    return zeigen(name) if pfad == name + "/" else redirect(f"/{name}/", 301)
