"""Ein Eingang für beide KI-Wege: Azure OpenAI mit EU-Datenzone für Gemeinden, das ChatGPT-Abo nur für den eigenen Testbetrieb.

Das Abo ist gesperrt, sobald es eine Person gibt, die nicht zum Betreiber gehört. Dann gilt automatisch Azure in der EU.
"""
import http.client
import json
import os
import socket
import urllib.error
import urllib.request
from pathlib import Path


def echte_gemeinde(con):
    import helfer as h
    return any(z["email"] not in h.BETREIBER for z in con.execute("SELECT n.email FROM nutzer n JOIN gemeinden m ON m.id=n.gemeinde_id WHERE m.spiel_von IS NULL"))


def weg(con):
    """„azure“, „abo“ oder leer. Im Testbetrieb wird nie still auf den bezahlten Dienst ausgewichen."""
    abo = os.environ.get("KI_ABO", "")
    if abo and not echte_gemeinde(con):
        return "abo" if Path(abo).exists() else ""
    return "azure" if os.environ.get("AZURE_OPENAI_API_KEY") else ""


def azure(daten, zeit):
    url = "{}/openai/deployments/{}/chat/completions?api-version={}".format(
        os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/"), os.environ["AZURE_OPENAI_DEPLOYMENT_CHAT"], os.environ["AZURE_OPENAI_API_VERSION"])
    anfrage = urllib.request.Request(url, data=json.dumps(daten).encode(), headers={"Content-Type": "application/json", "api-key": os.environ["AZURE_OPENAI_API_KEY"]})
    try:
        with urllib.request.urlopen(anfrage, timeout=max(1, zeit)) as antwort:
            ergebnis = json.load(antwort)
    except urllib.error.HTTPError as absage:
        # Nur die Nummer: 404 heißt, die Bereitstellung gibt es nicht mehr. Der Text der Absage könnte Eingaben enthalten.
        import helfer as h
        h.app.logger.error("Azure lehnt ab: %s", absage.code)
        raise
    return ergebnis["choices"][0]["message"], ergebnis.get("usage", {}).get("total_tokens", 0)


class Leitung(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(os.environ["KI_ABO"])


def abo(text, schema, zeit):
    # Vor jeder einzelnen Anfrage: Eine echte Gemeinde kann während eines laufenden Gesprächs dazukommen.
    import helfer as h
    with h.db() as con:
        if echte_gemeinde(con):
            raise RuntimeError("Das Abo ist für echte Gemeinden gesperrt")
    leitung = Leitung("abo", timeout=max(1, zeit))
    try:
        leitung.request("POST", "/", json.dumps({"text": text, "schema": schema, "sekunden": max(1, int(zeit) - 2)}).encode(), {"Content-Type": "application/json"})
        antwort = leitung.getresponse()
        inhalt = antwort.read()
        if antwort.status != 200:
            raise RuntimeError("Das Abo hat nicht geantwortet")
        return json.loads(inhalt)
    finally:
        leitung.close()


def objekt(felder):
    return {"type": "object", "properties": felder, "required": list(felder), "additionalProperties": False}


def werte(weg, anweisung, text, felder, zeit):
    """Feste Textfelder aus einem Text lesen."""
    if weg == "abo":
        return abo(f"{anweisung}\n\nText:\n{text}", objekt({f: {"type": "string"} for f in felder}), zeit)
    n, _ = azure({"messages": [{"role": "system", "content": anweisung}, {"role": "user", "content": text}],
                  "response_format": {"type": "json_schema", "json_schema": {"name": "werte", "strict": True, "schema": objekt({f: {"type": "string"} for f in felder})}},
                  "max_completion_tokens": 3000}, zeit)
    return json.loads(n["content"])


def gespraech(weg, nachrichten, werkzeuge, zeit, werkzeuge_an=True):
    """Nächste Nachricht der KI in der Form von Azure und die verbrauchten Einheiten."""
    if weg != "abo":
        # Mit Werkzeugen nimmt Azure auf diesem Weg nur „none“ an.
        return azure({"messages": nachrichten, "max_completion_tokens": 4000, "reasoning_effort": "none", "tools": werkzeuge, "tool_choice": "auto" if werkzeuge_an else "none"}, zeit)
    text = "\n\n".join([
        nachrichten[0]["content"],
        "Verfügbare Werkzeuge als JSON. Benutze nur diese, nichts anderes auf diesem Rechner:\n" + json.dumps([w["function"] for w in werkzeuge], ensure_ascii=False),
        "Brauchst du Werkzeuge, nenne sie unter „rufe“, „angaben“ ist dabei ein JSON-Objekt als Text, und lass „antwort“ leer. Sonst lass „rufe“ leer und schreibe die Antwort an die Person." if werkzeuge_an
        else "Benutze jetzt keine Werkzeuge mehr. Lass „rufe“ leer und schreibe die Antwort an die Person.",
        "Bisheriger Verlauf als JSON:\n" + json.dumps(nachrichten[1:], ensure_ascii=False)])
    ruf = objekt({"name": {"type": "string", "enum": [w["function"]["name"] for w in werkzeuge]}, "angaben": {"type": "string"}})
    n = abo(text, objekt({"antwort": {"type": "string"}, "rufe": {"type": "array", "items": ruf}}), zeit)
    rufe = [{"id": f"r{len(nachrichten)}-{i}", "type": "function", "function": {"name": r["name"], "arguments": r["angaben"]}} for i, r in enumerate(n["rufe"][:8])] if werkzeuge_an else []
    return {"role": "assistant", "content": n["antwort"], "tool_calls": rufe}, 0
