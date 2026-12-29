"""
Medikamente – Home-Assistant-Add-on
Einstiegspunkt: Optionen laden, Takt, Websocket, stdin-Befehle und Weboberfläche starten.
"""

import asyncio
import json
import logging
import os
import sys

import aiohttp
from aiohttp import web

from db import Datenbank
from dienst import Dienst
from ha import HomeAssistant
from web import HEALTH_PORT, app_erstellen, health_app_erstellen

OPTIONEN_DATEI = os.environ.get("OPTIONEN_DATEI", "/data/options.json")
PORT = int(os.environ.get("PORT", "8099"))

_LOGGER = logging.getLogger("medikamente")
_AUFGABEN = set()


def optionen_laden():
    with open(OPTIONEN_DATEI, encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------
# Befehle über hassio.addon_stdin, z. B. aus einer Automation (Taster, Voice).
# Bei mehreren Personen gehört "person" (Name oder Nummer) dazu.
#   input: "genommen"                                   (nur bei einer Person)
#   input: {"aktion": "genommen", "person": "Peter"}    (alles Fällige bestätigen)
#   input: {"aktion": "genommen", "person": "Peter", "geplant": "2026-11-28T08:00"}
#   input: {"aktion": "spaeter", "person": "Peter"}
#   input: {"aktion": "ausgelassen", "person": "Peter", "geplant": "2026-11-28T08:00"}
#   input: {"aktion": "gegessen", "person": "Peter"}   (außerplanmäßig gegessen; optional "zeit")
#   input: {"aktion": "tagebuch", "person": "Peter", "zustand": "off", "notiz": "Treppe schwer"}
#   input: {"aktion": "tagebuch", "person": "Peter", "zustand": "sturz", "umstand": "umdrehen", "verletzung": "leicht"}
#          zustand: on | off | dyskinesie | eingeschlafen | aufgewacht
# --------------------------------------------------------------------------

async def befehl_ausfuehren(d, befehl):
    if isinstance(befehl, str):
        befehl = {"aktion": befehl}
    if not isinstance(befehl, dict):
        _LOGGER.warning("Unbekannter Befehl: %r", befehl)
        return
    aktion = str(befehl.get("aktion", "")).lower()
    geplant = befehl.get("geplant") or None
    quelle = str(befehl.get("quelle") or "automation")
    try:
        pers = d.person_finden(befehl.get("person"))
        _LOGGER.info("Befehl: %s für Person %s %s", aktion, pers, geplant or "")
        if aktion == "genommen":
            n = await d.genommen(pers, geplant, quelle)
            if not n:
                _LOGGER.info("Keine offene Einnahme zum Bestätigen")
        elif aktion == "spaeter":
            await d.spaeter(pers, geplant, quelle)
        elif aktion in ("ausgelassen", "auslassen"):
            if not geplant:
                _LOGGER.warning("ausgelassen benötigt „geplant“")
                return
            await d.auslassen(pers, geplant, quelle)
        elif aktion == "gegessen":
            await d.gegessen(pers, befehl.get("zeit") or None, quelle)
        elif aktion == "tagebuch":
            await d.tagebuch(pers, str(befehl.get("zustand", "")).lower(),
                             str(befehl.get("notiz") or ""), quelle, zeit=befehl.get("zeit") or None,
                             umstand=str(befehl.get("umstand") or ""), verletzung=str(befehl.get("verletzung") or ""))
        else:
            _LOGGER.warning("Unbekannte Aktion: %s", aktion)
    except Exception as e:
        _LOGGER.error("Befehl %s fehlgeschlagen: %s", aktion, e)


async def stdin_lesen(d):
    """Liest Befehle von stdin (in einem Thread, funktioniert mit Pipe und Datei)."""
    loop = asyncio.get_running_loop()
    try:
        fd = sys.stdin.fileno()
    except (AttributeError, ValueError, OSError):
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
    _LOGGER.info("Medikamente startet")

    async with aiohttp.ClientSession() as session:
        ha = HomeAssistant(session)
        d = Dienst(optionen, ha, Datenbank())
        await d.starten()

        runner = web.AppRunner(app_erstellen(d), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        _LOGGER.info("Weboberfläche auf Port %d", PORT)

        # Empfang für Health Auto Export (eigener Port, nur mit Schlüssel)
        health = web.AppRunner(health_app_erstellen(d), access_log=None)
        await health.setup()
        try:
            await web.TCPSite(health, "0.0.0.0", HEALTH_PORT).start()
            _LOGGER.info("Empfang für Apple Health auf Port %d", HEALTH_PORT)
        except OSError as e:
            _LOGGER.warning("Empfang für Apple Health nicht gestartet: %s", e)

        await asyncio.gather(
            d.takt(),
            ha.ereignisse_abonnieren(["mobile_app_notification_action", "whatsapp_message_received"],
                                    d.ereignis),
            stdin_lesen(d),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
