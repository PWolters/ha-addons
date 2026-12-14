"""
Zugang zur Home-Assistant-REST-API über den Supervisor-Proxy.
"""

import os

# HA_URL / SUPERVISOR_TOKEN lassen sich zum Testen überschreiben.
HA_URL = os.environ.get("HA_URL", "http://supervisor/core/api")

# s6-overlay legt die Umgebungsvariablen des Containers hier als Dateien ab.
S6_UMGEBUNG = "/run/s6/container_environment"


def supervisor_token():
    """Token aus der Umgebung oder aus der s6-Containerumgebung lesen."""
    for name in ("SUPERVISOR_TOKEN", "HASSIO_TOKEN"):
        wert = os.environ.get(name)
        if wert:
            return wert.strip()
        try:
            with open(os.path.join(S6_UMGEBUNG, name), encoding="utf-8") as f:
                wert = f.read().strip()
            if wert:
                return wert
        except OSError:
            pass
    return ""
