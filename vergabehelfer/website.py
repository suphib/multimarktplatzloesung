"""Website procurement-ai.de."""
import hashlib
import os
import re
from pathlib import Path

from flask import Flask, Response, redirect, render_template, request

from glossar import BEGRIFFE
from regeln import ARTEN, cent, euro, grenze

ADRESSE = "https://procurement-ai.de"
# Pfad: Vorlage, Titel (höchstens 60 Zeichen), Beschreibung (höchstens 160)
SEITEN = {
    "": ("start", "Vergabehelfer: Direktaufträge sauber begründen", "Bayerische Gemeinden kaufen bis 100.000 € direkt. Der Vergabehelfer führt vom Bedarf über Angebote und Freigabe zum fertigen Vermerk. Kostenlos testen."),
    "ki-verbinden": ("ki-verbinden", "Claude oder ChatGPT verbinden | Vergabehelfer", "So verbinden Sie Ihr KI-Programm über MCP mit dem Vergabehelfer, was die KI darf und warum die Freigabe immer bei einem Menschen bleibt."),
    "sicherheit": ("sicherheit", "Sicherheit und Datenschutz | Vergabehelfer", "Wo die Daten Ihrer Gemeinde liegen, wer sie sieht, wie die KI damit umgeht und was am Ende der Nutzung passiert."),
    "wertgrenze-pruefen": ("wertgrenze", "Wertgrenze prüfen: direkt kaufen in Bayern?", "Betrag eingeben und sofort sehen, ob eine bayerische Gemeinde direkt kaufen darf. Für Waren, Dienstleistungen und Bauleistungen."),
    "ratgeber": ("ratgeber", "Ratgeber für den Einkauf in der Gemeinde", "Wertgrenzen, Vermerk, Zahl der Angebote, Freigabe und KI: kurze Antworten für den Einkauf in bayerischen Gemeinden, mit amtlichen Quellen."),
    "ueber-uns": ("ueber-uns", "Über uns | Vergabehelfer", "Hinter dem Vergabehelfer steht die WP Workers GmbH aus Eichenau bei München. Ihr Ansprechpartner ist Suphi Basdemir."),
    "kontakt": ("kontakt", "Kontakt | Vergabehelfer", "Fragen zum Vergabehelfer oder Interesse am kostenlosen Test für Ihre Gemeinde? Schreiben Sie uns oder rufen Sie an."),
    "glossar": ("glossar", "Glossar zur Vergabe in Kommunen | Vergabehelfer", "Begriffe aus der öffentlichen Beschaffung kurz erklärt: Direktauftrag, Schwellenwert, UVgO, CPV-Code und Vergabevermerk."),
    "impressum": ("impressum", "Impressum | Vergabehelfer", "Impressum der WP Workers GmbH für procurement-ai.de."),
    "datenschutz": ("datenschutz", "Datenschutz | Vergabehelfer", "Datenschutzerklärung für procurement-ai.de und den Vergabehelfer."),
}
# Beiträge: Überschrift, Titel, Beschreibung, Anreißer, großes Bildwort
BEITRAEGE = {
    "wertgrenzen-bayern": ("Wertgrenzen in Bayern 2026: Wann darf die Gemeinde direkt kaufen?", "Wertgrenzen Bayern 2026 für Kommunen", "Bis 100.000 € für Waren und Dienstleistungen, bis 250.000 € für Bauleistungen: die Wertgrenzen für Direktaufträge bayerischer Kommunen mit Quellen.", "Bis zu welchem Betrag Gemeinden direkt kaufen dürfen, für Waren, Dienstleistungen und Bau.", "100.000 €"),
    "vermerk-direktauftrag": ("Was gehört in den Vermerk zum Direktauftrag?", "Vermerk zum Direktauftrag: Was gehört hinein?", "Was Bayern bei Direktaufträgen ausdrücklich verlangt und welche acht Angaben eine Entscheidung auch nach Jahren nachvollziehbar machen.", "Acht Angaben, mit denen eine Entscheidung auch nach Jahren nachvollziehbar bleibt.", "8 Angaben"),
    "auftrag-nicht-aufteilen": ("Wenn drei kleine Käufe ein großer sind", "Auftrag aufteilen: Was in Bayern verboten ist", "Aufträge dürfen nicht aufgeteilt werden, um unter der Wertgrenze zu bleiben. Woran Sie erkennen, dass Käufe zusammengehören.", "Woran Sie erkennen, dass Käufe zusammengehören.", "3 = 1"),
    "wie-viele-angebote": ("Wie viele Angebote sind bei einem Direktauftrag sinnvoll?", "Direktauftrag: Wie viele Angebote sind nötig?", "Für Direktaufträge ist in Bayern keine feste Zahl vorgeschrieben. Welche Wege zum Preisvergleich genannt werden und was sich im Alltag bewährt.", "Eine feste Zahl gibt es nicht. Welche Wege zum Preisvergleich anerkannt sind.", "1, 2 oder 3"),
    "liste-direktauftraege": ("Die Liste der Direktaufträge ab 5.000 €", "Liste der Direktaufträge ab 5.000 € in Bayern", "Die bayerische Korruptionsbekämpfungsrichtlinie sieht eine laufende Liste der Direktaufträge ab 5.000 € vor. Was hineingehört und wofür sie hilft.", "Was die Korruptionsbekämpfungsrichtlinie vorsieht und welche Spalten Sie brauchen.", "ab 5.000 €"),
    "freigabe-zweite-person": ("Freigabe durch eine zweite Person regeln", "Vier Augen beim Einkauf: Freigabe regeln", "Warum bei Einkäufen eine zweite Person mitentscheiden sollte, was die bayerische Richtlinie dazu sagt und wie eine einfache Regel aussieht.", "Eine einfache Regel, die im Alltag nicht bremst.", "4 Augen"),
    "dringend-gekauft": ("Dringend gekauft: den Auftrag richtig nachtragen", "Dringend gekauft? Auftrag richtig nachtragen", "Die Pumpe ist ausgefallen und der Auftrag schon erteilt. So halten Sie den Kauf nachträglich ehrlich und vollständig fest.", "Die Pumpe fiel aus, der Auftrag ist schon erteilt. Was jetzt in die Akte gehört.", "Sofort"),
    "ki-im-einkauf": ("KI im Einkauf der Gemeinde: Was sie darf und was nicht", "KI im Einkauf der Gemeinde: Was ist erlaubt?", "Wobei KI beim Einkauf hilft, welche Daten nicht hineingehören und warum Auswahl und Freigabe bei Menschen bleiben sollten.", "Wobei sie hilft und was bei Menschen bleiben sollte.", "Ja, aber"),
    "checkliste-direktauftrag": ("Checkliste für den Direktauftrag", "Checkliste Direktauftrag zum Ausdrucken", "Vom Bedarf bis zur Ablage: eine Seite zum Abhaken für Direktaufträge in bayerischen Gemeinden. Kostenlos, ohne Anmeldung, zum Ausdrucken.", "Eine Seite zum Abhaken, vom Bedarf bis zur Ablage.", "Abhaken"),
}
SEITEN.update({f"ratgeber/{k}": (f"ratgeber/{k}", v[1], v[2]) for k, v in BEITRAEGE.items()})
STAND_BEITRAEGE = "2026-12-24"
NICHT_INDEX = {"impressum", "datenschutz"}
# Seiten der früheren Website mit überholten Angaben.
ALT = re.compile(r"(features|integrationen|preise|referenzen|faq|oci-integration|cpv-klassifizierung|agb|anwendungsfaelle|vergleich|rss\.xml)(/.*)?")
ALT_WISSEN = re.compile(r"(blog|vergaberecht)(/.*)?")
ORDNER = Path(__file__).parent
VERSION = hashlib.sha256(b"".join((ORDNER / "static" / n).read_bytes() for n in ("stil.css", "web.css", "anfrage.js", *sorted(f"bilder/{p.name}" for p in (ORDNER / "static" / "bilder").iterdir())))).hexdigest()[:10]
# Der eingebaute Assistent wird erst beworben, wenn er für Gemeinden bereitsteht.
ASSISTENT = os.environ.get("WEB_ASSISTENT") == "1"

app = Flask(__name__, template_folder="vorlagen/web")
app.template_filter("euro")(euro)


@app.after_request
def nachher(antwort):
    antwort.headers.update({
        "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; font-src 'self'; img-src 'self'; connect-src https://termine.wp-workers.de; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin"})
    if request.endpoint == "static" and "v" in request.args and antwort.status_code in (200, 304):
        antwort.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.endpoint != "static":
        antwort.headers["Cache-Control"] = "public, max-age=300" if antwort.status_code == 200 else "no-store"
    return antwort


def pruefen():
    """Eingabe des Wertgrenzen-Prüfers; None, solange nichts eingegeben ist."""
    roh = request.args.get("wert", "")[:40].strip()
    art = request.args.get("art") if request.args.get("art") in ARTEN else "leistung"
    wert = cent(roh)
    return {"roh": roh, "art": art, "wert": wert, "grenze": grenze(art), "erlaubt": bool(wert) and wert <= grenze(art)}


def zeigen(pfad):
    vorlage, titel, beschreibung = SEITEN[pfad]
    return render_template(vorlage + ".html", titel=titel, beschreibung=beschreibung, version=VERSION, begriffe=BEGRIFFE, beitraege=BEITRAEGE, assistent=ASSISTENT,
                           beitrag=pfad.partition("/")[2], stand=STAND_BEITRAEGE, arten=ARTEN, pruefung=pruefen() if pfad == "wertgrenze-pruefen" else None,
                           ziel=f"{ADRESSE}/{pfad}/" if pfad else ADRESSE + "/", noindex=pfad in NICHT_INDEX, seite=pfad).replace(" €", "\u00a0€")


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
    if ALT_WISSEN.fullmatch(pfad):
        return redirect("/ratgeber/", 302)
    name = pfad.rstrip("/")
    if name not in SEITEN or not name:
        return render_template("fehlt.html", titel="Seite nicht gefunden | Vergabehelfer", beschreibung="", version=VERSION, ziel="", noindex=True, seite="", assistent=ASSISTENT), 404
    return zeigen(name) if pfad == name + "/" else redirect(f"/{name}/", 301)
