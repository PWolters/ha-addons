"""
Statusbericht – Home-Assistant-Add-on
Einstiegspunkt: Optionen laden, Zeitplan, stdin-Befehle und Weboberfläche starten.
"""

import asyncio
import faulthandler
import json
import logging
import os
import sys
from datetime import date

import aiohttp
from aiohttp import web

import dienst
from dienst import Dienst
from ha import HomeAssistant
from web import app_erstellen

OPTIONEN_DATEI = os.environ.get("OPTIONEN_DATEI", "/data/options.json")
PORT = int(os.environ.get("PORT", "8099"))

_LOGGER = logging.getLogger("statusbericht")
_AUFGABEN = set()


def optionen_laden():
    with open(OPTIONEN_DATEI, encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------
# Befehle über hassio.addon_stdin
#   input: "erstellen"                                   (Bericht für gestern)
#   input: {"aktion": "erstellen", "datum": "2026-11-26", "drucken": false}
#   input: {"aktion": "erstellen", "von": "2026-11-01", "bis": "2026-11-26", "mailen": true}
#   input: {"aktion": "drucken", "datum": "2026-11-26"}
#   input: {"aktion": "mailen", "von": "2026-11-01", "bis": "2026-11-26"}
#   input: {"aktion": "ablegen", "datum": "2026-11-26"}         (auf SMB-Freigabe)
#   input: {"aktion": "erstellen", "zeitraum": "vormonat", "drucken": true}
#          zeitraum: gestern | letzte_7_tage | letzte_30_tage | vorwoche | vormonat
#   optional bei "erstellen":
#          personen: ["person.peter", "person.sohn"]   (sonst Standardauswahl)
#          mit_zeiten: true                             (Tagesablauf mit Uhrzeiten)
#          smb: true                                    (auf SMB-Freigabe ablegen)
# --------------------------------------------------------------------------

def _zeitraum(d, befehl):
    """(von, bis) aus zeitraum, datum oder von/bis, Standard = gestern."""
    if befehl.get("zeitraum"):
        von, bis = d.zeitraum_relativ(str(befehl["zeitraum"]).lower())
    elif befehl.get("von"):
        von = date.fromisoformat(befehl["von"])
        bis = date.fromisoformat(befehl["bis"]) if befehl.get("bis") else von
    elif befehl.get("datum"):
        von = bis = date.fromisoformat(befehl["datum"])
    else:
        von = bis = d.gestern()
    return von, bis


async def befehl_ausfuehren(d, befehl):
    if isinstance(befehl, str):
        befehl = {"aktion": befehl}
    if not isinstance(befehl, dict):
        _LOGGER.warning("Unbekannter Befehl: %r", befehl)
        return
    aktion = str(befehl.get("aktion", "erstellen")).lower()

    try:
        von, bis = _zeitraum(d, befehl)
        _LOGGER.info("Befehl: %s für %s bis %s", aktion, von, bis)
        if aktion == "erstellen":
            personen = befehl.get("personen")
            if isinstance(personen, str):
                personen = [p.strip() for p in personen.split(",") if p.strip()]
            await d.erstellen(von, bis, befehl.get("drucken"), befehl.get("mailen"),
                              personen=personen or None, mit_zeiten=befehl.get("mit_zeiten"),
                              smb_an=befehl.get("smb"))
        elif aktion == "drucken":
            await d.drucken(dienst.dateiname(von, bis))
        elif aktion == "mailen":
            await d.mailen(dienst.dateiname(von, bis))
        elif aktion in ("ablegen", "smb"):
            await d.ablegen(dienst.dateiname(von, bis))
        else:
            _LOGGER.warning("Unbekannte Aktion: %s", aktion)
    except Exception as e:
        _LOGGER.error("Befehl %s fehlgeschlagen: %s", aktion, e)


async def stdin_lesen(d):
    """Liest Befehle von stdin (in einem Thread, funktioniert mit Pipe und Datei)."""
    loop = asyncio.get_running_loop()
    fd = sys.stdin.fileno() if sys.stdin else None
    if fd is None:
        return

    decoder = json.JSONDecoder()
    puffer = ""
    while True:
        daten = await loop.run_in_executor(None, os.read, fd, 4096)
        if not daten:
            _LOGGER.debug("stdin geschlossen")
            return
        puffer += daten.decode("utf-8", "replace")
        while True:
            puffer = puffer.lstrip()
            if not puffer:
                break
            try:
                befehl, ende = decoder.raw_decode(puffer)
                puffer = puffer[ende:]
            except json.JSONDecodeError:
                # kein JSON: einfache Textzeile wie  erstellen
                if "\n" not in puffer:
                    break
                zeile, puffer = puffer.split("\n", 1)
                befehl = zeile.strip().strip('"')
            aufgabe = asyncio.create_task(befehl_ausfuehren(d, befehl))
            _AUFGABEN.add(aufgabe)
            aufgabe.add_done_callback(_AUFGABEN.discard)


async def main():
    optionen = optionen_laden()
    logging.basicConfig(
        level=getattr(logging, str(optionen.get("log_level", "info")).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    # Bei einem Absturz in nativem Code den Stack ins Protokoll schreiben
    faulthandler.enable()
    # SMB-Bibliotheken: Kerberos-Hinweise und Protokolldetails nur bei Problemen
    for name in ("spnego", "smbprotocol", "smbclient"):
        logging.getLogger(name).setLevel(logging.WARNING)
    _LOGGER.info("Statusbericht startet")

    async with aiohttp.ClientSession() as session:
        ha = HomeAssistant(session)
        d = Dienst(optionen, ha, session)
        await d.starten()

        runner = web.AppRunner(app_erstellen(d), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        _LOGGER.info("Weboberfläche auf Port %d", PORT)

        await asyncio.gather(d.zeitplan(), stdin_lesen(d))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
