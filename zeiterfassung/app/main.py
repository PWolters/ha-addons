"""
Zeiterfassung – Home-Assistant-App
Einstiegspunkt: Optionen laden, beide Weboberflächen und die NFC-Ereignisse starten.
"""

import asyncio
import json
import logging
import os
import time

import aiohttp
from aiohttp import web

from db import Datenbank
from ha import HomeAssistant
from kern import Kern
from web import PORTAL_PORT, Dienst, ingress_app, portal_app

OPTIONEN_DATEI = os.environ.get("OPTIONEN_DATEI", "/data/options.json")
PORT = int(os.environ.get("PORT", "8099"))
ENTPRELLEN = 20         # Sekunden, in denen derselbe Chip nicht erneut stempelt

_LOGGER = logging.getLogger("zeiterfassung")


def nfc_empfang(d):
    """Chips, die ein Leser an Home Assistant meldet (Ereignis tag_scanned): einmal vorhalten
    stempelt Kommen, Gehen oder das Ende der Pause."""
    zuletzt = {}

    async def ereignis(typ, daten):
        pid, neu = d.kern.karte(daten.get("tag_id"))
        if not pid or neu:
            return
        if time.time() - zuletzt.get(pid, 0) < ENTPRELLEN:
            return
        zuletzt[pid] = time.time()
        try:
            aktion = d.kern.stempeln(pid, "wechsel", None, "NFC-Leser")
        except ValueError as e:
            _LOGGER.warning("NFC-Stempel für Person %s abgelehnt: %s", pid, e)
            return
        _LOGGER.info("NFC-Stempel: %s für Person %s", aktion, pid)
        await d.anwesend_melden()
    return ereignis


async def takt(d):
    while True:
        await d.anwesend_melden()
        await asyncio.sleep(300)


async def main():
    with open(OPTIONEN_DATEI, encoding="utf-8") as f:
        optionen = json.load(f)
    logging.basicConfig(level=getattr(logging, str(optionen.get("log_level", "info")).upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s [%(name)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    async with aiohttp.ClientSession() as session:
        ha = HomeAssistant(session)
        try:
            zone = (await ha.konfiguration()).get("time_zone") or "Europe/Berlin"
        except Exception as e:
            _LOGGER.warning("Zeitzone nicht lesbar (%s) – nehme Europe/Berlin", e)
            zone = "Europe/Berlin"
        kern = Kern(Datenbank(), zone, optionen.get("bundesland") or "NW",
                    int(optionen.get("max_schicht_stunden") or 14))
        d = Dienst(kern, ha, optionen)
        for app, port in ((ingress_app(d), PORT), (portal_app(d), PORTAL_PORT)):
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            await web.TCPSite(runner, "0.0.0.0", port).start()
        _LOGGER.info("Zeiterfassung läuft (Zeitzone %s, Portal: %s)", zone, await d.portal())
        await asyncio.gather(takt(d), ha.ereignisse_abonnieren(["tag_scanned"], nfc_empfang(d)))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
