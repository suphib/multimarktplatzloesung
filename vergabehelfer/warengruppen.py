"""Warengruppen: die 45 Abteilungen des Gemeinsamen Vokabulars für öffentliche Aufträge (CPV).

Quelle: Verordnung (EG) Nr. 213/2008, gelesen am 24.12.2026. Bezeichnungen gekürzt, Nummern unverändert.
"""
GRUPPEN = {
    "03": "Landwirtschaft, Fischerei, Forst: Erzeugnisse", "09": "Brennstoffe, Strom und andere Energie", "14": "Bergbau und Metalle, auch Streusalz",
    "15": "Nahrungsmittel und Getränke", "16": "Landwirtschaftsmaschinen", "18": "Kleidung und Schuhe", "19": "Leder, Textilien, Kunststoff, Gummi",
    "22": "Drucksachen, Bücher, Formulare", "24": "Chemische Erzeugnisse", "30": "Büromaschinen, Computer, Büromaterial", "31": "Elektrische Geräte und Beleuchtung",
    "32": "Kommunikations- und Medientechnik", "33": "Medizin, Arzneimittel, Körperpflege", "34": "Fahrzeuge und Verkehr", "35": "Feuerwehr und Sicherheit",
    "37": "Sport, Spiel, Musik, Kunst", "38": "Mess- und Laborgeräte", "39": "Möbel, Hausrat, Reinigungsmittel", "41": "Wasser", "42": "Industriemaschinen",
    "43": "Baumaschinen", "44": "Baustoffe und Bauteile", "45": "Bauarbeiten", "48": "Software", "50": "Reparatur und Wartung", "51": "Installation von Geräten",
    "55": "Hotel, Gaststätte, Verpflegung", "60": "Transport und Beförderung", "63": "Verkehrsnebenleistungen und Reisebüro", "64": "Post und Telefon",
    "65": "Versorgungsunternehmen", "66": "Banken und Versicherungen", "70": "Immobiliendienste", "71": "Architekten, Ingenieure, Prüfstellen", "72": "IT-Dienste",
    "73": "Forschung und Entwicklung", "75": "Öffentliche Verwaltung", "76": "Dienste zu Erdöl und Erdgas", "77": "Gartenbau, Forst, Landwirtschaft: Dienste",
    "79": "Beratung, Recht, Werbung, Druck, Bewachung", "80": "Bildung und Schulung", "85": "Gesundheit und Soziales", "90": "Abwasser, Abfall, Reinigung, Umwelt",
    "92": "Kultur, Sport, Erholung", "98": "Sonstige Dienste",
}


def name(nr):
    return GRUPPEN.get(nr, "Ohne Warengruppe")
