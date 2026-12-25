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

## Stand 24.12.2026, vormittags: Stufe 2 gebaut

- Freigabe Suphi: „los, A und B ja“. Zweig `ausbau-stufe-2`: Anfrage, Bestellung, Rechnung prüfen, Kasse und Kontoauszug, Verträge.
- Rechnungen, Kasse und Verträge sind je Gemeinde gesperrt, bis die Vereinbarung zur Auftragsverarbeitung ergänzt ist (Suphis Ja nötig). Anfrage und Bestellung hat jede Gemeinde.
- Klickprobe mit erfundenen Daten an Rechner und Handybreite bestanden. Umstellung und Rückweg an einer Wegwerf-Kopie der Datenbank geprobt.
- Nicht im Browser geprüft: die einzelnen Rollen und die Freischaltung durch den Betreiber (nur Tests).

## Stand 24.12.2026, 10:17 Uhr: Stufe 2 live

- Image `20261224-4`, 96 Tests im Container, danach Startseite, Anmeldung, Sperre, MCP und Datenbank geprüft. Sicherung davor: `/opt/backups/vergabehelfer-vor-stufe2-20261224/`. Rückweg: `.env.vorher` (Image `-3` läuft mit der erweiterten Datenbank).
- Unabhängige Prüfung (Opus): 19 Befunde. Behoben: 1 bis 7, 10, 11, 13 bis 19, aus 9 Währung und Zahlbetrag null. Neu seitdem: Tabelle `erledigt` (nur Prüfsummen zugeordneter Buchungen).

### Vor der ersten Freischaltung von Rechnungen, Kasse und Verträgen
- Vereinbarung zur Auftragsverarbeitung ergänzen (Suphis Ja).
- „Von der Kasse zurück“ mit Grund; berichtigte Rechnung mit gleicher Nummer und Sammelrechnung für zwei Einkäufe mit Begründung und zweiter Person zulassen (Befund 8). Neue Knöpfe, deshalb zuerst Entwurf.
- Schlussrechnung mit abgezogenem Abschlag erkennen oder abfragen (Befund 9). Entwurf nötig.

### Für alle, bei Gelegenheit
- „Bestellt am“ abfragen und das heruntergeladene Schreiben behalten; heute gilt immer der Tag des Vermerkens (Befund 12). Entwurf nötig.
- Bekannte Grenze: Eine mit „Gehört nicht dazu“ verworfene Buchung kommt nicht wieder. Die Rechnung lässt sich dann von Hand als bezahlt vermerken.

## Stand 24.12.2026, mittags: Stufe 3 live (Image `20261224-8`, 114 Tests)

- Neues Aussehen im Programm: Seitenmenü, Kennzahlen, Schrittleiste, Handyansicht. Überblendung beim Seitenwechsel entfernt, sie verschluckte schnelle Klicks.
- Rechnungen: Sammelrechnung, gleiche Nummer mit Begründung und zweiter Person, Schlussrechnung mit einzeln wählbaren früheren Beträgen, „Von der Kasse zurück“ mit Grund und Hinweis gegen Doppelzahlung, „Bestellt am“ wählbar. Unabhängige Prüfung (Opus) mit neun Befunden, alle bearbeitet.
- Offene Punkte aus Stufe 1 erledigt: 8 (Lockern der Freigaberegel gilt erst nach Bestätigung durch eine zweite Person; gibt es keine, sofort und im Verlauf sichtbar), 19 (Adresse mit anderer Endung nur mit ausdrücklichem Haken, steht im Verlauf), 21 (Schreibsperre beim Anlegen der Spielwiese von 2,5 auf 1,5 Sekunden, Vermerke entstehen vorher).
- Website: echte Bilder aus dem Programm mit erfundenen Daten (`static/bilder/`, eigene Fassung fürs Handy). Kasse und Verträge kommen darin nicht vor.
- Rückweg an einer Kopie der Datenbank geprüft: Image `-5` läuft mit der erweiterten Datenbank von `-6`. Image `-6` läuft mit der Datenbank von `-8`, ebenfalls geprobt.
- Vertragszusatz `docs/vertrag/avv-zusatz-rechnungen-2026-12.html` (von Suphi am 24.12.2026 freigegeben, ebenso Hauptvereinbarung und Nutzungsbedingungen) (PDF daneben) für Rechnungen, Kasse und Verträge. Hauptvereinbarung an zwei Stellen ergänzt (Anfragen und Bestellungen, Ergänzen der Anforderungen durch KI). Beides wartet auf Suphis Ja.

## Stand 24.12.2026, 14:20: KI verbunden, Verträge gültig

- Hauptvereinbarung, Zusatz und Nutzungsbedingungen von Suphi freigegeben, Fassung 2026-12, PDFs neu erzeugt und angesehen.
- Rechnungen, Kasse und Verträge: im eigenen Zugang freigeschaltet. Jede weitere Gemeinde erst nach Unterschrift, Menü „Gemeinden“ (Knopf im Browser geprüft).
- ChatGPT-Abo angemeldet, Brücke `vergabehelfer-abo:20261224-2`: Der Starthinweis zu `code_mode_host` wurde fälschlich als unerlaubter Schritt verworfen.
- Mit erfundenen Daten im Browser geprüft: Assistent (anlegen, nachfragen, Freigeben und Löschen abgelehnt, Überblick über 20 Einkäufe in 31 Sekunden, Fachfremdes abgelehnt), Angebot aus PDF auslesen (auch mit untergeschobenem Befehl), Anfrage ergänzen.
- Zweite Sicherung: erste Kopie auf 194.117.224.100 unter `/opt/backups/vergabehelfer/`, Prüfsumme gleich.

## Stand 25.12.2026: EU-Weg der KI repariert, Zweitkopie läuft (Image `20261225-1`)

- Probe über Azure mit erfundenen Daten deckte drei Fehler auf: Bereitstellung `gpt-5-eu` gab es nicht mehr, das Nachfolgemodell nimmt Werkzeuge nur ohne Nachdenken an, und die ergänzte Anfrage kam als Liste statt als Text. Eine echte Gemeinde hätte keine KI gehabt. Jetzt `gpt-6.1-terra-eu` (Datenzonenstandard EUR).
- Danach im Browser geprüft: Einkauf anlegen, Angebot eintragen, Rückfrage ohne Wert, Freigeben und Löschen abgelehnt, Überblick (7 Sekunden), Angebot und Rechnung auslesen, untergeschobener Befehl ohne Wirkung, Anfrage ergänzen. 115 Tests grün.
- Absagen von Azure stehen jetzt mit Nummer im Protokoll („Azure lehnt ab: 404“).
- Zweitkopie: täglich 02:40 auf 194.117.224.100, eigener Zugang nur zum Ablegen (andere Befehle, Dateizugriff, Weiterleitung und Anmeldung als root abgewiesen), Löschen nach 14 Tagen geprüft.
- Website stellt den Assistenten vor (`WEB_ASSISTENT=1`).

### Bei Suphi
- Assistenten im eigenen Zugang unter „Einstellungen“ einschalten. Anfrage an 24fire absenden (macht er später). DNS-Eintrag dlr-demo.wp-workers.de entfernen. Search-Console-Zugriff.

### Offen
- Schlägt eine Sicherung fehl oder verschwindet das KI-Modell, kommt keine Meldung von selbst, es steht nur im Protokoll.
