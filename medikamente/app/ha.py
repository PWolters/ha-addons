"""
Zugriff auf Home Assistant über den Supervisor-Proxy:
REST-API (Dienste, Zustände, Events) und Websocket (Ereignisse abonnieren).
"""

import asyncio
import json
import logging
import os

import aiohttp

_LOGGER = logging.getLogger("medikamente.ha")

# Im Add-on stellt der Supervisor die Core-API unter diesen Adressen bereit.
# Zum Testen lassen sie sich über Umgebungsvariablen überschreiben.
HA_URL = os.environ.get("HA_URL", "http://supervisor/core/api")
WS_URL = os.environ.get("WS_URL", "ws://supervisor/core/websocket")
SUPERVISOR_URL = os.environ.get("SUPERVISOR_URL", "http://supervisor")

# s6-overlay entfernt die Umgebungsvariablen des Containers vor dem Start
# des Programms und legt sie stattdessen als Dateien hier ab.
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


class HomeAssistant:

    def __init__(self, session: aiohttp.ClientSession):
        self._session = session
        self._token = supervisor_token()
        if not self._token:
            _LOGGER.error("Kein Supervisor-Token gefunden – Zugriff auf Home Assistant "
                          "nicht möglich (homeassistant_api in config.yaml aktiv?)")
        self._headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }
        self._zustaende_cache = {}

    # --- REST -------------------------------------------------------------

    async def _get(self, pfad):
        async with self._session.get(f"{HA_URL}{pfad}", headers=self._headers,
                                     timeout=aiohttp.ClientTimeout(total=30)) as r:
            if r.status != 200:
                text = await r.text()
                raise RuntimeError(f"HA-API {pfad}: HTTP {r.status} {text[:200]}")
            return await r.json()

    async def _post(self, pfad, daten, url=None):
        async with self._session.post(url or f"{HA_URL}{pfad}", headers=self._headers,
                                      json=daten,
                                      timeout=aiohttp.ClientTimeout(total=30)) as r:
            text = await r.text()
            if r.status not in (200, 201):
                raise RuntimeError(f"HA-API {pfad}: HTTP {r.status} {text[:200]}")
            return text

    async def konfiguration(self):
        return await self._get("/config")

    async def zustand(self, entity_id):
        return await self._get(f"/states/{entity_id}")

    async def zustaende(self):
        return await self._get("/states")

    async def dienste(self):
        return await self._get("/services")

    async def ws_befehl(self, typ, **daten):
        """Einzelner Websocket-Befehl (z. B. config/entity_registry/list)."""
        async with self._session.ws_connect(WS_URL, max_msg_size=0,
                                            timeout=aiohttp.ClientWSTimeout(ws_close=10)) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": self._token})
            antwort = await ws.receive_json()
            if antwort.get("type") != "auth_ok":
                raise RuntimeError(f"Websocket-Anmeldung fehlgeschlagen: {antwort}")
            await ws.send_json({"id": 1, "type": typ, **daten})
            while True:
                antwort = await asyncio.wait_for(ws.receive_json(), 30)
                if antwort.get("id") == 1 and antwort.get("type") == "result":
                    if not antwort.get("success"):
                        raise RuntimeError(f"{typ}: {antwort.get('error')}")
                    return antwort.get("result")

    async def dienst(self, domain, service, daten):
        """Ruft einen HA-Dienst auf. Fehler werden geloggt und weitergereicht."""
        _LOGGER.debug("Dienst %s.%s %s", domain, service, json.dumps(daten, ensure_ascii=False))
        return await self._post(f"/services/{domain}/{service}", daten)

    async def dienst_sicher(self, domain, service, daten):
        """Wie dienst(), aber ohne Ausnahme – gibt True/False zurück."""
        try:
            await self.dienst(domain, service, daten)
            return True
        except Exception as e:
            _LOGGER.error("Dienst %s.%s fehlgeschlagen: %s", domain, service, e)
            return False

    async def zustand_setzen(self, entity_id, state, attribute):
        """Legt eine Entität über die REST-API an bzw. aktualisiert sie.
        Nur senden, wenn sich etwas geändert hat."""
        neu = (str(state), json.dumps(attribute, sort_keys=True, ensure_ascii=False))
        if self._zustaende_cache.get(entity_id) == neu:
            return
        try:
            await self._post(f"/states/{entity_id}", {"state": state, "attributes": attribute})
            self._zustaende_cache[entity_id] = neu
        except Exception as e:
            _LOGGER.warning("Zustand %s nicht gesetzt: %s", entity_id, e)

    async def event_ausloesen(self, event_typ, daten=None):
        try:
            await self._post(f"/events/{event_typ}", daten or {})
        except Exception as e:
            _LOGGER.warning("Event %s konnte nicht gesendet werden: %s", event_typ, e)

    async def addon_slug(self):
        """Slug dieses Add-ons, wie ihn hassio.addon_stdin erwartet."""
        try:
            async with self._session.get(f"{SUPERVISOR_URL}/addons/self/info",
                                         headers=self._headers,
                                         timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status == 200:
                    slug = (await r.json()).get("data", {}).get("slug")
                    if slug:
                        return slug
        except Exception as e:
            _LOGGER.debug("addons/self/info nicht erreichbar: %s", e)
        # Ersatz: Der Hostname des Containers ist der Slug mit "-" statt "_"
        return os.environ.get("HOSTNAME", "").replace("-", "_") or "local_medikamente"

    async def empfangsadresse(self, port_intern):
        """Wie der Health-Empfang von außen erreichbar ist: (Host-IP oder None, Host-Port oder None)."""
        ip, port = None, port_intern
        try:
            async with self._session.get(f"{SUPERVISOR_URL}/addons/self/info", headers=self._headers,
                                         timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status == 200:
                    netz = (await r.json()).get("data", {}).get("network") or {}
                    if f"{port_intern}/tcp" in netz:
                        port = netz[f"{port_intern}/tcp"]   # None = vom Nutzer abgeschaltet
            async with self._session.get(f"{SUPERVISOR_URL}/network/info", headers=self._headers,
                                         timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status == 200:
                    for i in (await r.json()).get("data", {}).get("interfaces") or []:
                        adressen = (i.get("ipv4") or {}).get("address") or []
                        if i.get("primary") and adressen:
                            ip = adressen[0].split("/")[0]
                            break
        except Exception as e:
            _LOGGER.debug("Empfangsadresse nicht ermittelbar: %s", e)
        return ip, port

    # --- Websocket --------------------------------------------------------

    async def ereignisse_abonnieren(self, event_typen, rueckruf):
        """Verbindet sich dauerhaft mit dem HA-Websocket und ruft für jedes
        Ereignis der angegebenen Typen rueckruf(event_typ, daten) auf.
        Baut die Verbindung nach Fehlern selbstständig neu auf."""
        pause = 5
        while True:
            try:
                async with self._session.ws_connect(WS_URL, heartbeat=30, max_msg_size=0,
                                                    timeout=aiohttp.ClientWSTimeout(ws_close=10)) as ws:
                    erste = await ws.receive_json()
                    if erste.get("type") != "auth_required":
                        raise RuntimeError(f"Unerwartete Begrüßung: {erste}")
                    await ws.send_json({"type": "auth", "access_token": self._token})
                    antwort = await ws.receive_json()
                    if antwort.get("type") != "auth_ok":
                        raise RuntimeError(f"Websocket-Anmeldung fehlgeschlagen: {antwort}")
                    for nr, typ in enumerate(event_typen, start=1):
                        await ws.send_json({"id": nr, "type": "subscribe_events",
                                            "event_type": typ})
                    _LOGGER.info("Websocket verbunden, abonniert: %s", ", ".join(event_typen))
                    pause = 5
                    async for nachricht in ws:
                        if nachricht.type != aiohttp.WSMsgType.TEXT:
                            if nachricht.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                break
                            continue
                        daten = json.loads(nachricht.data)
                        if daten.get("type") == "event":
                            ev = daten.get("event", {})
                            try:
                                await rueckruf(ev.get("event_type"), ev.get("data") or {})
                            except Exception:
                                _LOGGER.exception("Fehler bei der Verarbeitung eines Ereignisses")
                        elif daten.get("type") == "result" and not daten.get("success", True):
                            _LOGGER.error("Websocket-Abo fehlgeschlagen: %s", daten)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                _LOGGER.warning("Websocket getrennt: %s – neuer Versuch in %d s", e, pause)
            await asyncio.sleep(pause)
            pause = min(pause * 2, 60)
