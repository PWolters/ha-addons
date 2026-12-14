"""
Datenbankbericht – Home-Assistant-Add-on
Einstiegspunkt: Optionen laden, Zeitplan, stdin-Befehle und Weboberfläche starten.

Befehle über hassio.addon_stdin:
    input: "erstellen"                           (Bericht erstellen, mailen laut Option)
    input: {"aktion": "erstellen", "mailen": true}
    input: {"aktion": "mailen"}                  (neuesten Bericht erneut mailen)
"""

import asyncio
import json
import logging
import os
import sys

import aiohttp
from aiohttp import web

from dienst import Dienst
from web import app_erstellen

OPTIONEN_DATEI = os.environ.get("OPTIONEN_DATEI", "/data/options.json")
PORT = int(os.environ.get("PORT", "8099"))

_LOGGER = logging.getLogger("datenbankbericht")
_AUFGABEN = set()


async def befehl_ausfuehren(d, befehl):
    if isinstance(befehl, str):
        befehl = {"aktion": befehl}
    if not isinstance(befehl, dict):
        _LOGGER.warning("Unbekannter Befehl: %r", befehl)
        return
    aktion = str(befehl.get("aktion", "erstellen")).lower()
    try:
        _LOGGER.info("Befehl: %s", aktion)
        if aktion == "erstellen":
            await d.erstellen(befehl.get("mailen"))
        elif aktion == "mailen":
            berichte = d.berichte()
            if not berichte:
                raise RuntimeError("Noch kein Bericht vorhanden")
            await d.mailen(berichte[0]["datei"])
        else:
            _LOGGER.warning("Unbekannte Aktion: %s", aktion)
    except Exception as e:
        _LOGGER.error("Befehl %s fehlgeschlagen: %s", aktion, e)


async def stdin_lesen(d):
    loop = asyncio.get_running_loop()
    if not sys.stdin:
        return
    fd = sys.stdin.fileno()
    decoder = json.JSONDecoder()
    puffer = ""
    while True:
        daten = await loop.run_in_executor(None, os.read, fd, 4096)
        if not daten:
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
                if "\n" not in puffer:
                    break
                zeile, puffer = puffer.split("\n", 1)
                befehl = zeile.strip().strip('"')
            aufgabe = asyncio.create_task(befehl_ausfuehren(d, befehl))
            _AUFGABEN.add(aufgabe)
            aufgabe.add_done_callback(_AUFGABEN.discard)


async def main():
    with open(OPTIONEN_DATEI, encoding="utf-8") as f:
        optionen = json.load(f)
    logging.basicConfig(
        level=getattr(logging, str(optionen.get("log_level", "info")).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    _LOGGER.info("Datenbankbericht startet")

    async with aiohttp.ClientSession() as session:
        d = Dienst(optionen, session)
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
