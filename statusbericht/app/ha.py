"""
Zugriff auf die Home-Assistant-REST-API über den Supervisor-Proxy.
"""

import logging
import os
from urllib.parse import quote

import aiohttp

_LOGGER = logging.getLogger("statusbericht.ha")

# Im Add-on stellt der Supervisor die Core-API unter dieser Adresse bereit.
# HA_URL / SUPERVISOR_TOKEN lassen sich zum Testen überschreiben.
HA_URL = os.environ.get("HA_URL", "http://supervisor/core/api")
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
        token = supervisor_token()
        if not token:
            _LOGGER.error("Kein Supervisor-Token gefunden – Zugriff auf Home Assistant "
                          "nicht möglich (homeassistant_api in config.yaml aktiv?)")
        else:
            _LOGGER.debug("Supervisor-Token gefunden (%d Zeichen)", len(token))
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    async def _get(self, pfad, params=None):
        async with self._session.get(f"{HA_URL}{pfad}", headers=self._headers,
                                     params=params,
                                     timeout=aiohttp.ClientTimeout(total=60)) as r:
            if r.status != 200:
                text = await r.text()
                raise RuntimeError(f"HA-API {pfad}: HTTP {r.status} {text[:200]}")
            return await r.json()

    async def _post(self, url, daten):
        async with self._session.post(url, headers=self._headers, json=daten,
                                      timeout=aiohttp.ClientTimeout(total=30)) as r:
            text = await r.text()
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status} {text[:200]}")
            return text

    async def automation_speichern(self, automation_id, konfiguration):
        """Legt eine Automation an (oder überschreibt sie) und lädt neu."""
        await self._post(f"{HA_URL}/config/automation/config/{automation_id}", konfiguration)
        _LOGGER.info("Automation %s gespeichert", automation_id)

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
                _LOGGER.debug("addons/self/info: HTTP %s", r.status)
        except Exception as e:
            _LOGGER.debug("addons/self/info nicht erreichbar: %s", e)
        # Ersatz: Der Hostname des Containers ist der Slug mit "-" statt "_"
        return os.environ.get("HOSTNAME", "").replace("-", "_") or "local_statusbericht"

    async def konfiguration(self):
        return await self._get("/config")

    async def zustaende(self):
        return await self._get("/states")

    async def zustand(self, entity_id):
        return await self._get(f"/states/{entity_id}")

    async def personen(self):
        """Alle person.*-Entitäten."""
        return sorted(s["entity_id"] for s in await self.zustaende()
                      if s["entity_id"].startswith("person."))

    async def anzeigename(self, entity_id):
        try:
            z = await self.zustand(entity_id)
            return z.get("attributes", {}).get("friendly_name") or entity_id
        except Exception:
            return entity_id

    async def history(self, entity_ids, start, ende, mit_positionen=False):
        """
        History für mehrere Entitäten zwischen start und ende (aware datetimes).
        Rückgabe: {entity_id: [zustand, ...]}
        Der Zustand zum Startzeitpunkt ist enthalten.
        mit_positionen: auch alle Positions-Updates mit Attributen (latitude,
        longitude) – nötig für die Google-Maps-Links, liefert deutlich mehr Daten.
        """
        pfad = f"/history/period/{quote(start.isoformat(), safe='')}"
        params = {
            "filter_entity_id": ",".join(entity_ids),
            "end_time": ende.isoformat(),
        }
        if mit_positionen:
            params["significant_changes_only"] = "0"
        else:
            params["no_attributes"] = ""
        daten = await self._get(pfad, params=params)
        ergebnis = {eid: [] for eid in entity_ids}
        for liste in daten or []:
            if liste:
                eid = liste[0].get("entity_id")
                if eid in ergebnis:
                    ergebnis[eid] = liste
        return ergebnis

    async def event_ausloesen(self, event_typ, daten=None):
        try:
            async with self._session.post(f"{HA_URL}/events/{event_typ}",
                                          headers=self._headers, json=daten or {},
                                          timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    _LOGGER.warning("Event %s: HTTP %s", event_typ, r.status)
        except Exception as e:
            _LOGGER.warning("Event %s konnte nicht gesendet werden: %s", event_typ, e)
