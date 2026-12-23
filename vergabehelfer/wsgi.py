"""Verteilt nach Adresse: app.procurement-ai.de ist der Helfer, alles andere die Website."""
import os

import helfer
import website

HELFER = os.environ.get("HELFER_HOST", "app.procurement-ai.de")


def app(umgebung, antwort):
    host = umgebung.get("HTTP_HOST", "").split(":")[0].lower()
    ziel = helfer.app if host == HELFER or umgebung.get("PATH_INFO") == "/status" else website.app
    return ziel(umgebung, antwort)
