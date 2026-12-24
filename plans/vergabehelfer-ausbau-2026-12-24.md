# Vergabehelfer: Ausbau (Auftrag Suphi, 24.12.2026)

Auftrag: alles bieten, was die Konkurrenz bietet, alles mit KI steuerbar, MCP, Bankanbindung bei Bedarf.
Entwurf: https://claude.ai/artifact/6NHe6PFHWJteBKZ2PQ1DgS#page-ausbau (von Suphi am 24.12.2026 freigegeben).

## Wettbewerb (Herstellerseiten gelesen am 24.12.2026)
- cosinex „Modul Direktauftrag“: Rollen (Prüfer, Genehmiger, Administrator), Freigabe nach Wertgrenze und Mindestzahl an Preisen,
  Nacherfassung mit drei Angaben, CPV-Vorschlag per KI, Auswertung, Historie, PDF/A, Ex-post-Bekanntmachung.
- Deutsche eVergabe: „Direktauftrag+“ und KI-Assistentin DEVA (Dialog, Leistungsbeschreibung, Angebotsvergleich).
- GovRadar: Leistungsbeschreibung mit KI, gemeinsamer Arbeitsraum, Preis auf Anfrage.
- Anbindung einer eigenen KI (MCP) auf keiner gelesenen Seite genannt.

## Stufe 1
Rollen und Freigabe (Regel je Gemeinde, Voreinstellung aus = heutiges Verhalten), Nacherfassung, Warengruppe aus fester CPV-Liste,
Dialog zum Anlegen, Auswertung mit Export, Protokoll, MCP mit Lesen und Vorbereiten.
Grenze: Freigeben, bestellen, übergeben, löschen nie über KI oder MCP. Dialog über Azure `gpt-5-eu`.

## Stufe 2
Leistungsbeschreibung, Bestellschreiben, Verträge und Fristen, Rechnung (PDF, XRechnung, ZUGFeRD) gegen Bestellung,
Übergabeliste an die Kasse, Kontoauszug als Datei (CAMT.053). Keine Überweisungen.

## Nicht geplant, begründet
- Förmliche Verfahren mit verschlüsselter Angebotsabgabe und EU-Bekanntmachung: dort sind die großen Anbieter etabliert.
- Direkter Bankzugang: vermutlich nur über einen lizenzierten Dienst mit eigenem Vertrag und Kosten. Vor einem Angebot prüfen.

## Vor dem Bau zu klären
- Vereinbarung zur Auftragsverarbeitung ergänzen (Rechnungen, Kontoauszüge, KI-Anbindung). Entwurf an Suphi, neue Freigabe nötig.
- Anmeldung mit echt zugestelltem Code noch nicht erprobt.

## Stand 24.12.2026, morgens

- Entwurf „Neue Website“ (Startseite, KI verbinden, Ratgeber), Logo A/B/C und Spielwiese im Design-Artifact; wartet auf Suphis Ja. Website-Texte zu Freigabe, Assistent, MCP und Spielwiese erst mit der jeweiligen Funktion live nehmen.
- Serverstandort: .135 und .100 liegen laut Messung (0,9 ms zum Netzknoten egh = Eygelshoven, 7 bis 9 ms nach Frankfurt) sehr wahrscheinlich in den Niederlanden, kein ISO-Nachweis gefunden. Website auf „EU“ berichtigt (Image 20261224-2, 30 Tests). Der AVV nennt noch „Deutschland“ (Anlage 1 und 2): vor der ersten Unterschrift berichtigen, mit Suphis Ja. Mailentwurf an 24fire liegt.
- KI in der Testphase über das Abo, nur für Testgemeinden mit erfundenen Daten; Sperre: echte Gemeinde nur über Azure EU.
- Stufe 1: Python-Module geschrieben (Branch `ausbau-stufe-1`), Vorlagen, Tests, Prüfung und Spielwiese offen.

## Stand 24.12.2026, live

- Stufe 1, Spielwiese und neue Website sind live (Image `20261224-3`, 57 Tests, Klickprobe Rechner und Handybreite, Erweiterung und Rückweg an einer Kopie der Datenbank geprobt).
- Prüfung durch Opus: Befunde 1 bis 18 und 20 behoben oder entschärft. Offen: 8 (Lockern der Freigaberegel ist für Prüfende sichtbar, braucht aber keine zweite Bestätigung), 19 (eine Leitung kann fremde Adressen anlegen; neue Personen erst nach eigener Bestätigung zählen), 21 (Spielwiese erzeugt Vermerke unter Schreibsperre, Dauer nicht gemessen).
- Assistent wartet auf die einmalige Anmeldung der Abo-Brücke durch Suphi, danach testen und `WEB_ASSISTENT=1` setzen. Azure-Weg des Assistenten vor der ersten echten Gemeinde einmal prüfen.
- AVV (EU statt Deutschland) und Nutzungsbedingungen für den Test: Entwürfe bei Suphi zum Lesen, noch nicht verwenden.
- Stufe 2: Entwurf liegt im Design-Artifact auf der Seite „Stufe 2“ (Anfrage, Bestellung, Rechnung prüfen, Kasse und Zahlungen, Vertrag, Bestellschreiben). Wartet auf Suphis Ja, noch nichts gebaut.

## Stand 24.12.2026, vormittags: Stufe 2 gebaut, noch nicht live

- Freigabe Suphi: „los, A und B ja“. Zweig `ausbau-stufe-2`: Anfrage, Bestellung, Rechnung prüfen, Kasse und Kontoauszug, Verträge.
- Rechnungen, Kasse und Verträge sind je Gemeinde gesperrt, bis die Vereinbarung zur Auftragsverarbeitung ergänzt ist (Suphis Ja nötig). Anfrage und Bestellung hat jede Gemeinde.
- Klickprobe mit erfundenen Daten an Rechner und Handybreite bestanden. Umstellung und Rückweg an einer Wegwerf-Kopie der Datenbank geprobt.
- Nicht im Browser geprüft: die einzelnen Rollen und die Freischaltung durch den Betreiber (nur Tests).
- Offen vor dem Ausrollen: unabhängige Prüfung, danach voller Testlauf im Container.
