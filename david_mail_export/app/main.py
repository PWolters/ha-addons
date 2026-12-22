"""David Mail-Export – Start und Optionen."""
import json
import logging
import os
import sys
import threading

import web
from dienst import Dienst, zielordner
from speicher import Speicher

DATEN = os.environ.get("DATEN", "/data")
VORGABEN = {"david_port": 143, "david_verschluesselung": "keine", "zertifikat_pruefen": True,
            "ordner": [], "intervall_sekunden": 60, "nach_export": "behalten", "nur_ab": "",
            "externe_bilder": False, "original_einbetten": True, "log_level": "info"}


def main():
    with open(os.path.join(DATEN, "options.json"), encoding="utf-8") as f:
        o = {**VORGABEN, **json.load(f)}
    logging.basicConfig(level=o["log_level"].upper(), stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%d.%m. %H:%M:%S")
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    log = logging.getLogger("main")

    fehlt = [k for k in ("david_server", "gotenberg_url", "paperless_url", "paperless_token",
                         "ordner") if not o.get(k)]
    namen = [x["name"] for x in o["ordner"]]
    if fehlt:
        log.error("In der Konfiguration fehlt noch: %s", ", ".join(fehlt))
        sys.exit(1)
    if len(set(namen)) != len(namen):
        log.error("Jeder Ordner braucht einen eigenen Namen")
        sys.exit(1)

    if o["nach_export"] == "verschieben":
        def ort(x):
            return x["benutzer"].lower(), (x.get("imap_ordner") or "INBOX").lower()
        quellen = {ort(x) for x in o["ordner"]}
        for x in o["ordner"]:
            if not x.get("ziel_ordner") and not x.get("ziel_benutzer"):
                log.error("Ordner %s: Zum Verschieben fehlt ziel_ordner oder ziel_benutzer",
                          x["name"])
                sys.exit(1)
            if ort(zielordner(x)) in quellen:
                log.error("Ordner %s: Das Ziel wird selbst überwacht", x["name"])
                sys.exit(1)

    dienst = Dienst(o, Speicher(os.path.join(DATEN, "mails.db")))
    log.info("Überwache %s, alle %d Sekunden, danach: %s", ", ".join(namen),
             o["intervall_sekunden"], o["nach_export"])
    threading.Thread(target=dienst.dauerlauf, daemon=True).start()
    web.starten(dienst)


if __name__ == "__main__":
    main()
