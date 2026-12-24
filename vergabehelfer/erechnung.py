"""Liest E-Rechnungen (XRechnung in beiden Schreibweisen, ZUGFeRD und Factur-X im PDF) und Kontoauszüge (CAMT.053).

Fremde Dateien werden in einem eigenen Prozess mit festen Grenzen gelesen, ohne Dokumenttyp und ohne Verweise nach außen.
Als Programm: Datei über die Standardeingabe, Ergebnis als JSON.
"""
import hashlib
import io
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.parsers import expat

GUTSCHRIFT = "Das ist eine Gutschrift. Bitte geben Sie sie direkt an Ihre Kasse."
WAEHRUNG = "Die Rechnung ist nicht in Euro ausgestellt. Das kann der Vergabehelfer nicht prüfen."
KEIN_AUSZUG = "Die Datei ist kein Kontoauszug im Format CAMT.053. Ihre Bank bietet ihn meist unter „Umsätze“ oder „Elektronische Auszüge“ an."


class Unlesbar(Exception):
    """Trägt einen Grund, den die Person versteht."""


def lesen(inhalt, art):
    """„rechnung“: Felder oder leer, wenn keine E-Rechnung enthalten ist. „auszug“: Datum, Anzahl und Ausgänge."""
    from auslesen import EINZELN
    try:
        with EINZELN:
            lauf = subprocess.run([sys.executable, __file__, art], input=inhalt, capture_output=True, timeout=20, check=True)
        ergebnis = json.loads(lauf.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise Unlesbar("Die Datei ließ sich nicht lesen. Bitte prüfen Sie, ob sie vollständig ist.") from None
    if "fehler" in ergebnis:
        raise Unlesbar(ergebnis["fehler"])
    return ergebnis


def baum(roh):
    def verboten(*_):
        raise Unlesbar("Die Datei enthält nicht erlaubte Angaben und wurde nicht gelesen.")
    pruefer = expat.ParserCreate()
    pruefer.StartDoctypeDeclHandler = verboten
    try:
        pruefer.Parse(roh, True)
        return ET.fromstring(roh)
    except (expat.ExpatError, ET.ParseError, ValueError, LookupError):
        raise Unlesbar("Die Datei ließ sich nicht lesen. Bitte prüfen Sie, ob sie vollständig ist.") from None


def lokal(e):
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def alle(e, *weg):
    treffer = [e]
    for name in weg:
        treffer = [k for t in treffer for k in t if lokal(k) == name]
    return treffer


def eins(e, *weg):
    return next(iter(alle(e, *weg)), None)


def wort(e, *weg):
    k = eins(e, *weg)
    return " ".join("".join(k.itertext()).split()) if k is not None else ""


def cent(roh):
    try:
        wert = Decimal(roh)
        return int(wert.scaleb(2).to_integral_value()) if wert.is_finite() and abs(wert) < 10 ** 9 else None
    except (InvalidOperation, ValueError):
        return None


def tag(roh):
    """„2026-12-24“, „20261224“ oder mit Uhrzeit dahinter."""
    m = re.match(r"(\d{4})-?(\d\d)-?(\d\d)", roh)
    try:
        return date(*map(int, m.groups())).isoformat() if m else ""
    except ValueError:
        return ""


def ubl(w):
    if lokal(w) == "CreditNote" or wort(w, "InvoiceTypeCode") == "381":
        raise Unlesbar(GUTSCHRIFT)
    firma, summe = eins(w, "AccountingSupplierParty", "Party"), eins(w, "LegalMonetaryTotal")
    if firma is None or summe is None:
        return {}
    waehrung = wort(w, "DocumentCurrencyCode")
    steuer = next((k for k in alle(w, "TaxTotal", "TaxAmount") if k.get("currencyID", waehrung) == waehrung), None)
    return {"waehrung": waehrung, "anbieter": wort(firma, "PartyLegalEntity", "RegistrationName") or wort(firma, "PartyName", "Name"), "nummer": wort(w, "ID"),
            "datum": tag(wort(w, "IssueDate")), "faellig": tag(wort(w, "DueDate")), "netto": cent(wort(summe, "TaxExclusiveAmount")),
            "steuer": cent(steuer.text or "") if steuer is not None else 0, "zahlbetrag": cent(wort(summe, "PayableAmount"))}


def cii(w):
    kopf, handel = eins(w, "ExchangedDocument"), eins(w, "SupplyChainTradeTransaction")
    if kopf is None or handel is None:
        return {}
    if wort(kopf, "TypeCode") == "381":
        raise Unlesbar(GUTSCHRIFT)
    zahlung = eins(handel, "ApplicableHeaderTradeSettlement")
    summe = eins(zahlung, "SpecifiedTradeSettlementHeaderMonetarySummation") if zahlung is not None else None
    if summe is None:
        return {}
    waehrung = wort(zahlung, "InvoiceCurrencyCode")
    steuer = next((k for k in alle(summe, "TaxTotalAmount") if k.get("currencyID", waehrung) == waehrung), None)
    return {"waehrung": waehrung, "anbieter": wort(handel, "ApplicableHeaderTradeAgreement", "SellerTradeParty", "Name"), "nummer": wort(kopf, "ID"),
            "datum": tag(wort(kopf, "IssueDateTime", "DateTimeString")), "faellig": tag(wort(zahlung, "SpecifiedTradePaymentTerms", "DueDateDateTime", "DateTimeString")),
            "netto": cent(wort(summe, "TaxBasisTotalAmount")), "steuer": cent(steuer.text or "") if steuer is not None else 0, "zahlbetrag": cent(wort(summe, "DuePayableAmount"))}


def rechnung(roh):
    if roh.startswith(b"%PDF-"):
        from pypdf import PdfReader
        for name, dateien in PdfReader(io.BytesIO(roh)).attachments.items():
            if name.lower().endswith(".xml"):
                for datei in dateien:
                    try:
                        werte = aus_xml(baum(datei))
                    except Unlesbar as grund:
                        if str(grund) in (GUTSCHRIFT, WAEHRUNG):
                            raise
                        continue
                    if werte:
                        return werte
        return {}
    werte = aus_xml(baum(roh))
    if not werte:
        raise Unlesbar("Diese XML-Datei ist keine E-Rechnung im Format XRechnung oder ZUGFeRD.")
    return werte


def aus_xml(w):
    werte = {"Invoice": ubl, "CreditNote": ubl, "CrossIndustryInvoice": cii}.get(lokal(w), lambda _: {})(w)
    if not werte:
        return {}
    if werte.pop("waehrung") != "EUR":
        raise Unlesbar(WAEHRUNG)
    if any(werte[k] is not None and werte[k] < 0 for k in ("netto", "steuer", "zahlbetrag")):
        raise Unlesbar(GUTSCHRIFT)
    return {**werte, "anbieter": werte["anbieter"][:150], "nummer": werte["nummer"][:60]}


def auszug(roh):
    if roh.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            eintraege = [i for i in z.infolist() if i.filename.lower().endswith(".xml")]
            if not eintraege or len(eintraege) > 40 or sum(i.file_size for i in eintraege) > 20 * 1024 * 1024:
                raise Unlesbar(KEIN_AUSZUG)
            dateien = [z.read(i) for i in eintraege]
    else:
        dateien = [roh]
    gelesen, stand, ausgaenge = 0, "", []
    for datei in dateien:
        w = baum(datei)
        konten = alle(w, "BkToCstmrStmt", "Stmt")
        if "camt.053" not in w.tag or not konten:
            raise Unlesbar(KEIN_AUSZUG)
        for konto in konten:
            konto_nr, gezaehlt = wort(konto, "Acct", "Id"), {}
            for b in alle(konto, "Ntry"):
                gelesen += 1
                gebucht = tag(wort(b, "BookgDt")) or tag(wort(b, "ValDt"))
                stand = max(stand, gebucht)
                if wort(b, "CdtDbtInd") != "DBIT" or wort(b, "RvslInd") == "true" or wort(b, "Sts") not in ("BOOK", ""):
                    continue
                teile = alle(b, "NtryDtls", "TxDtls")
                einzeln = [(t, eins(t, "Amt") if eins(t, "Amt") is not None else eins(t, "AmtDtls", "TxAmt", "Amt")) for t in teile]
                if len(teile) < 2 or any(x is None for _, x in einzeln):
                    einzeln = [(teile[0] if teile else b, eins(b, "Amt"))]
                for t, x in einzeln:
                    betrag = cent((x.text or "").strip()) if x is not None and x.get("Ccy") == "EUR" else None
                    if not betrag or betrag < 0:
                        continue
                    name = wort(t, "RltdPties", "Cdtr", "Nm") or wort(t, "RltdPties", "Cdtr", "Pty", "Nm")
                    zweck = " ".join([*(" ".join("".join(k.itertext()).split()) for k in alle(t, "RmtInf", "Ustrd")), wort(t, "RmtInf", "Strd", "CdtrRefInf", "Ref"), wort(t, "Refs", "EndToEndId"), wort(b, "AddtlNtryInf")])
                    # Ohne Nummer des Auszugs: Dieselbe Buchung ist auch in einem überlappenden Auszug dieselbe.
                    kennung = "|".join([konto_nr, gebucht, str(betrag), wort(b, "AcctSvcrRef"), name, zweck])
                    gezaehlt[kennung] = gezaehlt.get(kennung, 0) + 1
                    kennung += f"|{gezaehlt[kennung]}"
                    ausgaenge.append({"tag": gebucht, "betrag": betrag, "name": name[:140], "zweck": zweck[:600], "kennung": hashlib.sha256(kennung.encode()).hexdigest()})
    if not stand:
        raise Unlesbar("Der Kontoauszug enthält keine Buchungen.")
    return {"tag": stand, "gelesen": gelesen, "ausgaenge": ausgaenge[:20000]}


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (200 * 1024 * 1024,) * 2)
    try:
        ergebnis = {"rechnung": rechnung, "auszug": auszug}[sys.argv[1]](sys.stdin.buffer.read())
    except Unlesbar as grund:
        ergebnis = {"fehler": str(grund)}
    sys.stdout.write(json.dumps(ergebnis))
