"""Daten einer Gemeinde herausgeben oder löschen (Vereinbarung zur Auftragsverarbeitung, Ziffer 12). Nur auf dem Server:

docker exec vergabehelfer python gemeinde.py liste
docker exec vergabehelfer python gemeinde.py ausgeben 3 > gemeinde-3.zip
docker exec vergabehelfer python gemeinde.py loeschen 3 "Name der Gemeinde"
"""
import json
import sys
import zipfile
from datetime import date

import helfer as h


def lesen(con, nr):
    return con.execute("SELECT * FROM gemeinden WHERE id=?", (nr,)).fetchone() or sys.exit(f"Gemeinde {nr} gibt es nicht.")


def euro(cent):
    return None if cent is None else f"{cent // 100}.{cent % 100:02d}"


def ausgeben(nr, ziel):
    with h.db() as con:
        con.execute("BEGIN")
        m = lesen(con, nr)
        personen = con.execute("SELECT id,name,email,aktiv,rolle FROM nutzer WHERE gemeinde_id=? ORDER BY id", (nr,)).fetchall()
        namen = {p["id"]: p["name"] for p in personen}
        einkaeufe = []
        with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
            for e in con.execute("SELECT * FROM einkaeufe WHERE gemeinde_id=? ORDER BY id", (nr,)):
                ordner, angebote = f"einkauf-{e['id']}", []
                for a in con.execute("SELECT * FROM angebote WHERE einkauf_id=? ORDER BY id", (e["id"],)):
                    datei = f"{ordner}/angebot-{a['id']}.pdf" if a["datei"] else None
                    if datei:
                        z.writestr(datei, a["datei"])
                    angebote.append({"nummer": a["id"], "anbieter": a["anbieter"], "preis_netto_euro": euro(a["preis"]), "lieferzeit": a["lieferzeit"],
                                     "bestaetigt": bool(a["geprueft"]), "ausgewaehlt": a["id"] == e["auswahl"], "dateiname": a["dateiname"], "datei": datei})
                blatt = f"{ordner}/vermerk.pdf" if e["vermerk"] else None
                if blatt:
                    z.writestr(blatt, e["vermerk"])
                einkaeufe.append({"nummer": e["id"], "bedarf": e["bedarf"], "art": e["art"], "schaetzwert_netto_euro": euro(e["wert"]), "begruendung": e["begruendung"],
                                  "wechsel_bestaetigt": bool(e["wechsel"]), "ausland_bestaetigt": bool(e["ausland"]), "angelegt_von": namen.get(e["von"]),
                                  "angelegt_am": e["erstellt"], "warengruppe": e["warengruppe"], "ki_angaben_unbestaetigt": bool(e["ki_werte"]), "nachgetragen": bool(e["nachgetragen"]), "auftrag_am": e["auftrag_am"],
                                  "eingereicht_am": e["eingereicht"], "eingereicht_von": namen.get(e["eingereicht_von"]), "freigegeben_von": namen.get(e["freigegeben_von"]), "hinweis": e["hinweis"], "vermerk_am": e["fertig"], "vermerk": blatt, "vermerk_pruefsumme_sha256": e["pruefsumme"], "angebote": angebote})
            protokoll = [{"zeit": p["zeit"], "person": namen.get(p["nutzer_id"]), "weg": p["weg"], "was": p["was"], "einkauf": p["einkauf_id"]}
                         for p in con.execute("SELECT * FROM protokoll WHERE gemeinde_id=? ORDER BY id", (nr,))]
            z.writestr("daten.json", json.dumps({
                "gemeinde": m["name"], "angelegt_am": m["erstellt"], "test_bis": m["test_bis"], "ausgegeben_am": date.today().isoformat(),
                "personen": [{"name": p["name"], "email": p["email"], "zugang_aktiv": bool(p["aktiv"]), "aufgabe": h.ROLLEN.get(p["rolle"])} for p in personen], "einkaeufe": einkaeufe,
                "freigabe_ab_netto_euro": euro(m["freigabe_ab"]), "mindest_angebote": m["mindest_angebote"], "eigene_ki_erlaubt": bool(m["ki_extern"]), "assistent_eingeschaltet": bool(m["assistent"]), "protokoll": protokoll}, ensure_ascii=False, indent=2))


def loeschen(nr, name):
    with h.db() as con:
        con.execute("BEGIN IMMEDIATE")
        m = lesen(con, nr)
        if m["name"] != name:
            sys.exit("Der Name passt nicht zur Nummer. Es wurde nichts gelöscht.")
        if any(p["email"] in h.BETREIBER for p in con.execute("SELECT email FROM nutzer WHERE gemeinde_id=?", (nr,))):
            sys.exit("Hier ist ein Betreiber angemeldet. Es wurde nichts gelöscht.")
        for (spiel,) in con.execute("SELECT id FROM gemeinden WHERE spiel_von IN (SELECT id FROM nutzer WHERE gemeinde_id=?)", (nr,)).fetchall():
            h.spiel_loeschen(con, spiel)
        for tabelle in ("sitzungen", "zugaenge", "freischaltungen"):
            con.execute(f"DELETE FROM {tabelle} WHERE nutzer_id IN (SELECT id FROM nutzer WHERE gemeinde_id=?)", (nr,))
        for tabelle in ("protokoll", "ki_nutzung"):
            con.execute(f"DELETE FROM {tabelle} WHERE gemeinde_id=?", (nr,))
        con.execute("DELETE FROM codes WHERE email IN (SELECT email FROM nutzer WHERE gemeinde_id=?)", (nr,))
        zahl = con.execute("DELETE FROM einkaeufe WHERE gemeinde_id=?", (nr,)).rowcount
        con.execute("DELETE FROM nutzer WHERE gemeinde_id=?", (nr,))
        con.execute("DELETE FROM gemeinden WHERE id=?", (nr,))
    with h.db() as con:
        # Sonst stünden die alten Seiten noch im Änderungsprotokoll der Datenbank.
        rest = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    print(f"Gelöscht: Gemeinde {nr} mit {zahl} Einkäufen. In den Sicherungen verschwindet sie nach 14 Tagen.")
    if rest:
        sys.exit("Das Änderungsprotokoll war gerade belegt. Bitte Programm neu starten, damit es geleert wird.")


if __name__ == "__main__":
    was, *rest = sys.argv[1:] or [""]
    if was == "liste" and not rest:
        with h.db() as con:
            for m in con.execute("SELECT m.*, (SELECT count(*) FROM einkaeufe WHERE gemeinde_id=m.id) AS zahl FROM gemeinden m WHERE spiel_von IS NULL ORDER BY id"):
                print(m["id"], m["name"], f"Test bis {m['test_bis']}", f"{m['zahl']} Einkäufe", sep=" | ")
    elif was == "ausgeben" and len(rest) == 1 and rest[0].isdigit() and not sys.stdout.isatty():
        ausgeben(int(rest[0]), sys.stdout.buffer)
    elif was == "loeschen" and len(rest) == 2 and rest[0].isdigit():
        loeschen(int(rest[0]), rest[1])
    else:
        sys.exit(__doc__)
