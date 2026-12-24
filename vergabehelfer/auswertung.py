"""Auswertung der abgeschlossenen und nachgetragenen Direktaufträge, auch als Liste für die Rechnungsprüfung."""
import csv
import io
from datetime import date

from flask import Response, g, render_template, request

import helfer as h
from regeln import ARTEN, GRUNDLAGE, euro, grenze, nachtrag_pruefen
from warengruppen import name as gruppenname


def lesen(con, jahr):
    """Es zählt das Auftragsdatum, bei Vermerken das Datum des Vermerks."""
    return con.execute("SELECT e.id,e.bedarf,e.art,e.warengruppe,e.nachgetragen,coalesce(e.auftrag_am,substr(e.fertig,1,10)) AS tag,a.anbieter,a.preis,"
                       "(SELECT count(*) FROM angebote WHERE einkauf_id=e.id) AS angebote,n.name AS person,f.name AS freigabe FROM einkaeufe e JOIN angebote a ON a.id=e.auswahl "
                       "JOIN nutzer n ON n.id=e.von LEFT JOIN nutzer f ON f.id=e.freigegeben_von WHERE e.gemeinde_id=? AND e.fertig IS NOT NULL AND tag LIKE ? ORDER BY tag,e.id",
                       (g.nutzer["gemeinde_id"], f"{jahr}-%")).fetchall()


def summen(liste, schluessel):
    s = {}
    for z in liste:
        anzahl, summe = s.get(schluessel(z), (0, 0))
        s[schluessel(z)] = (anzahl + 1, summe + z["preis"])
    return sorted(((k, n, summe) for k, (n, summe) in s.items()), key=lambda x: -x[2])


def buendeln(liste):
    """Gruppen, die eine gemeinsame Betrachtung verdienen: mehrfach einzeln gekauft. Nur ein Hinweis, keine Bewertung."""
    treffer = []
    for (art, nr), n, summe in summen([z for z in liste if z["warengruppe"]], lambda z: (z["art"], z["warengruppe"])):
        if n >= 3 or (n >= 2 and summe > grenze(art)):
            treffer.append({"name": gruppenname(nr), "anzahl": n, "summe": summe, "ueber_grenze": summe > grenze(art)})
    return treffer


def daten(con, jahr, betrag):
    liste = lesen(con, jahr)
    return {"jahr": jahr, "anzahl": len(liste), "summe_netto_euro": betrag(sum(z["preis"] for z in liste)),
            "nach_warengruppe": [{"name": k, "anzahl": n, "summe_netto_euro": betrag(s)} for k, n, s in summen(liste, lambda z: gruppenname(z["warengruppe"]))],
            "nach_anbieter": [{"name": k, "anzahl": n, "summe_netto_euro": betrag(s)} for k, n, s in summen(liste, lambda z: z["anbieter"])[:20]],
            "mehrfach_einzeln_gekauft": [{**b, "summe": betrag(b["summe"])} for b in buendeln(liste)]}


def jahr_wahl():
    jahr = request.args.get("jahr", type=int) or date.today().year
    return jahr if 2000 <= jahr <= 2100 else date.today().year


@h.app.get("/auswertung")
@h.angemeldet
def auswertung_seite():
    jahr = jahr_wahl()
    with h.db() as con:
        liste = lesen(con, jahr)
        historie = h.aenderungen(con) if g.nutzer["rolle"] != "bearbeiten" else []
        jahre = [int(z[0]) for z in con.execute("SELECT DISTINCT substr(coalesce(auftrag_am,fertig),1,4) FROM einkaeufe WHERE gemeinde_id=? AND fertig IS NOT NULL ORDER BY 1 DESC", (g.nutzer["gemeinde_id"],))]
    return render_template("auswertung.html", jahr=jahr, jahre=jahre, anzahl=len(liste), summe=sum(z["preis"] for z in liste), gruppen_summe=summen(liste, lambda z: gruppenname(z["warengruppe"])),
                           anbieter=summen(liste, lambda z: z["anbieter"])[:10], buendel=buendeln(liste), historie=historie)


def zelle(wert):
    """Tabellenprogramme führen Texte mit diesen Anfängen als Formel aus."""
    wert = str(wert or "").replace("\n", " ")
    return "'" + wert if wert[:1] in tuple("=+-@\t\r") else wert


@h.app.get("/auswertung.csv")
@h.angemeldet
def auswertung_csv():
    jahr, ziel = jahr_wahl(), io.StringIO()
    with h.db() as con:
        liste = lesen(con, jahr)
    w = csv.writer(ziel, delimiter=";", lineterminator="\r\n")
    w.writerow(["Nummer", "Datum", "Bedarf", "Art", "Warengruppe", "Auftragnehmer", "Preis ohne USt. in Euro", "Angebote", "Angelegt von", "Freigegeben von", "Nachgetragen", "Verfahrensart", "Grund für die Verfahrenswahl"])
    for z in liste:
        offen = nachtrag_pruefen(z["art"], z["tag"], z["preis"]) if z["nachgetragen"] else ""
        w.writerow([z["id"], h.datum(z["tag"]), zelle(z["bedarf"]), ARTEN[z["art"]][0], gruppenname(z["warengruppe"]), zelle(z["anbieter"]), f"{z['preis'] // 100},{z['preis'] % 100:02d}",
                    "" if z["nachgetragen"] else z["angebote"], zelle(z["person"]), zelle(z["freigabe"]), "ja" if z["nachgetragen"] else "nein", "Bitte prüfen" if offen else "Direktauftrag", offen or f"Wert bis {euro(ARTEN[z['art']][1])} ohne USt., {GRUNDLAGE}"])
    return Response("\ufeff" + ziel.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="Direktauftraege-{jahr}.csv"'})
