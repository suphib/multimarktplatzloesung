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


def nach_dem_vermerk(con, z, e, ordner, namen):
    """Anfrage, Bestellung und Rechnungen zu einem Einkauf, Dateien daneben."""
    a, b = (con.execute(f"SELECT * FROM {t} WHERE einkauf_id=?", (e["id"],)).fetchone() for t in ("anfragen", "bestellungen"))
    felder = lambda x, namen_: {k: x[k] for k in namen_}  # noqa: E731
    ergebnis = {"anfrage": a and felder(a, ("leistung", "anforderungen", "liefern_bis", "angebot_bis")), "bestellung": None, "rechnungen": []}
    if b:
        datei = f"{ordner}/bestellung.pdf" if b["schreiben"] else None
        if datei:
            z.writestr(datei, b["schreiben"])
        ergebnis["bestellung"] = {**felder(b, ("anschrift", "angebot_vom", "liefern_bis", "lieferadresse", "rechnung_an")), "bestellt_am": b["bestellt"], "bestellt_von": namen.get(b["bestellt_von"]), "schreiben": datei, "schreiben_vom": b["schreiben_vom"], "pruefsumme_sha256": b["pruefsumme"]}
    for r in con.execute("SELECT * FROM rechnungen WHERE einkauf_id=? ORDER BY id", (e["id"],)):
        datei = f"{ordner}/rechnung-{r['id']}{r['dateiname'][-4:]}"
        z.writestr(datei, r["datei"])
        ergebnis["rechnungen"].append({"nummer": r["id"], "rechnungsnummer": r["nummer"], "rechnung_von": r["anbieter"], "datum": r["datum"], "faellig": r["faellig"], "netto_euro": euro(r["netto"]), "umsatzsteuer_euro": euro(r["steuer"]),
                                       "zu_zahlen_euro": euro(r["zahlbetrag"]), "mehr_als_bestellt_euro": euro(r["mehr"]), "davon_schon_berechnet_euro": euro(r["abzug"]), "gleiche_nummer": {"sammel": "Sammelrechnung", "berichtigt": "Nummer vom Anbieter noch einmal verwendet"}.get(r["gleiche"]), "begruendung_zur_nummer": r["gleich_grund"],
                                       "begruendung": r["begruendung"], "hinweis": r["hinweis"], "hinzugefuegt_am": r["erstellt"], "hinzugefuegt_von": namen.get(r["von"]),
                                       "ersetzt_durch": r["ersetzt_durch"], "angehalten": bool(r["angehalten"]), "angaben_geprueft": bool(r["geprueft"]),
                                       "herkunft_der_angaben": {"erechnung": "E-Rechnung", "geaendert": "E-Rechnung, Angaben von Hand geändert", "ki": "KI-Vorschlag"}.get(r["quelle"], "von Hand"), "eingereicht_am": r["eingereicht"], "eingereicht_von": namen.get(r["eingereicht_von"]), "bestaetigt_am": r["bestaetigt"], "bestaetigt_von": namen.get(r["bestaetigt_von"]),
                                       "freigegeben_von": namen.get(r["freigegeben_von"]), "uebergabe": r["uebergabe_id"], "bezahlt_am": r["bezahlt_am"], "bezahlt_euro": euro(r["bezahlt"]), "dateiname": r["dateiname"], "datei": datei})
    return ergebnis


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
                extra = nach_dem_vermerk(con, z, e, ordner, namen)
                einkaeufe.append({**extra, "nummer": e["id"], "bedarf": e["bedarf"], "art": e["art"], "schaetzwert_netto_euro": euro(e["wert"]), "begruendung": e["begruendung"],
                                  "wechsel_bestaetigt": bool(e["wechsel"]), "ausland_bestaetigt": bool(e["ausland"]), "angelegt_von": namen.get(e["von"]),
                                  "angelegt_am": e["erstellt"], "warengruppe": e["warengruppe"], "ki_angaben_unbestaetigt": bool(e["ki_werte"]), "nachgetragen": bool(e["nachgetragen"]), "auftrag_am": e["auftrag_am"],
                                  "eingereicht_am": e["eingereicht"], "eingereicht_von": namen.get(e["eingereicht_von"]), "freigegeben_von": namen.get(e["freigegeben_von"]), "hinweis": e["hinweis"], "vermerk_am": e["fertig"], "vermerk": blatt, "vermerk_pruefsumme_sha256": e["pruefsumme"], "angebote": angebote})
            vertraege = []
            for v in con.execute("SELECT * FROM vertraege WHERE gemeinde_id=? ORDER BY id", (nr,)):
                datei = f"vertraege/vertrag-{v['id']}.pdf" if v["datei"] else None
                if datei:
                    z.writestr(datei, v["datei"])
                vertraege.append({"gegenstand": v["titel"], "partner": v["partner"], "laeuft_bis": v["laeuft_bis"], "kuendigungsfrist_monate": v["frist"], "verlaengerung_monate": v["verlaengert"], "kosten_im_jahr_netto_euro": euro(v["kosten"]),
                                  "gekuendigt_am": v["gekuendigt"], "gekuendigt_zum": v["gekuendigt_zum"], "laeuft_weiter_entschieden_fuer_termin": v["geprueft_bis"] or None, "eingetragen_von": namen.get(v["von"]), "eingetragen_am": v["erstellt"], "dateiname": v["dateiname"], "datei": datei})
            uebergaben = [{"nummer": u["id"], "am": u["erstellt"], "von": namen.get(u["von"]), "von_der_kasse_zurueck": [{"rechnungsnummer": x["nummer"], "rechnung_von": x["anbieter"], "zu_zahlen_euro": euro(x["zahlbetrag"]), "einkauf": x["einkauf_id"], "grund": x["grund"], "am": x["erstellt"], "von": namen.get(x["von"])}
                                                                                                              for x in con.execute("SELECT * FROM rueckgaben WHERE uebergabe_id=? ORDER BY id", (u["id"],))]} for u in con.execute("SELECT * FROM uebergaben WHERE gemeinde_id=? ORDER BY id", (nr,))]
            buchungen = [{"tag": b["tag"], "name": b["name"], "verwendungszweck": b["zweck"], "betrag_euro": euro(b["betrag"])} for b in con.execute("SELECT * FROM buchungen WHERE gemeinde_id=? ORDER BY id", (nr,))]
            auszuege = [{"stand": x["tag"], "buchungen": x["gelesen"], "passend": x["passt"], "unklar": x["unklar"], "gelesen_am": x["erstellt"], "gelesen_von": namen.get(x["von"])}
                        for x in con.execute("SELECT * FROM auszuege WHERE gemeinde_id=? ORDER BY id", (nr,))]
            protokoll = [{"zeit": p["zeit"], "person": namen.get(p["nutzer_id"]), "weg": p["weg"], "was": p["was"], "einkauf": p["einkauf_id"]}
                         for p in con.execute("SELECT * FROM protokoll WHERE gemeinde_id=? ORDER BY id", (nr,))]
            z.writestr("daten.json", json.dumps({
                "gemeinde": m["name"], "angelegt_am": m["erstellt"], "test_bis": m["test_bis"], "ausgegeben_am": date.today().isoformat(),
                "personen": [{"name": p["name"], "email": p["email"], "zugang_aktiv": bool(p["aktiv"]), "aufgabe": h.ROLLEN.get(p["rolle"])} for p in personen], "einkaeufe": einkaeufe,
                "vertraege": vertraege, "uebergaben_an_die_kasse": uebergaben, "gelesene_kontoauszuege": auszuege, "noch_nicht_zugeordnete_zahlungen": buchungen, "anschrift": m["anschrift"], "rechnungen_an": m["rechnung_an"],
                "freigabe_ab_netto_euro": euro(m["freigabe_ab"]), "mindest_angebote": m["mindest_angebote"], "wartende_lockerung_der_freigabe": h.regel_text(m["neu_ab"], m["neu_angebote"]) if m["neu_am"] else None, "eigene_ki_erlaubt": bool(m["ki_extern"]), "assistent_eingeschaltet": bool(m["assistent"]), "protokoll": protokoll}, ensure_ascii=False, indent=2))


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
        con.execute("UPDATE gemeinden SET neu_von=NULL WHERE id=?", (nr,))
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
