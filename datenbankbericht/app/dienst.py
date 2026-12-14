"""
Ablauf: Analyse ausführen, PDF erzeugen, mailen, Verlauf führen, Zeitplan.
"""

import asyncio
import glob
import json
import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import aiohttp

import analyse
import bericht
import mail
from ha import HA_URL, supervisor_token

_LOGGER = logging.getLogger("datenbankbericht")

ORDNER = os.environ.get("BERICHT_ORDNER", "/share/datenbankbericht")
VERLAUF_DATEI = os.environ.get("VERLAUF_DATEI", "/data/verlauf.json")
VERLAUF_MAX = 400


def dateiname(tag):
    return f"datenbankbericht_{tag.isoformat()}.pdf"


class Dienst:

    def __init__(self, optionen, session: aiohttp.ClientSession):
        self.optionen = optionen
        self.session = session
        self.tz = ZoneInfo("Europe/Berlin")
        self.letzter_lauf = None
        self.datenbank = None
        self.verwaist = []
        self._sperre = asyncio.Lock()
        os.makedirs(ORDNER, exist_ok=True)

    # ------------------------------------------------------------------ HA

    async def _ha(self, pfad):
        headers = {"Authorization": f"Bearer {supervisor_token()}"}
        async with self.session.get(f"{HA_URL}{pfad}", headers=headers,
                                    timeout=aiohttp.ClientTimeout(total=60)) as r:
            if r.status != 200:
                raise RuntimeError(f"HA-API {pfad}: HTTP {r.status}")
            return await r.json()

    async def starten(self):
        try:
            cfg = await self._ha("/config")
            self.tz = ZoneInfo(cfg.get("time_zone") or "Europe/Berlin")
        except Exception as e:
            _LOGGER.warning("Zeitzone nicht abrufbar (%s) – nutze Europe/Berlin", e)
        url, quelle = analyse.db_url_ermitteln(self.optionen.get("db_url"))
        self.datenbank = f"{analyse.url_ohne_passwort(url)} (aus: {quelle})"
        _LOGGER.info("Datenbank: %s", self.datenbank)
        _LOGGER.info("Zeitzone: %s, Berichtsordner: %s", self.tz, ORDNER)

    async def anzeigenamen(self):
        try:
            return {s["entity_id"]: s.get("attributes", {}).get("friendly_name")
                    for s in await self._ha("/states")}
        except Exception as e:
            _LOGGER.warning("Anzeigenamen nicht abrufbar: %s", e)
            return {}

    async def event(self, typ, daten):
        headers = {"Authorization": f"Bearer {supervisor_token()}"}
        try:
            async with self.session.post(f"{HA_URL}/events/{typ}", headers=headers, json=daten,
                                         timeout=aiohttp.ClientTimeout(total=15)):
                pass
        except Exception as e:
            _LOGGER.debug("Event %s: %s", typ, e)

    # ------------------------------------------------------------ Verlauf

    def verlauf_laden(self):
        try:
            with open(VERLAUF_DATEI, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def verlauf_speichern(self, verlauf):
        tmp = VERLAUF_DATEI + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(verlauf[-VERLAUF_MAX:], f)
        os.replace(tmp, VERLAUF_DATEI)

    # ------------------------------------------------------------ Bericht

    async def erstellen(self, mailen=None):
        """Analyse + PDF; mailt, wenn mailen True ist (None = laut Option)."""
        if self._sperre.locked():
            raise RuntimeError("Es läuft bereits eine Analyse")
        async with self._sperre:
            url, _ = analyse.db_url_ermitteln(self.optionen.get("db_url"))
            a = await asyncio.to_thread(analyse.analysieren, url,
                                        self.optionen.get("integritaetspruefung", True))
            namen = await self.anzeigenamen()

            # Entitäten, die es in HA nicht mehr gibt (nur wenn die Namensliste kam)
            a["verwaist"] = [e for e in a["entitaeten"] if e["entity_id"] not in namen] \
                if namen else []
            self.verwaist = [e["entity_id"] for e in a["verwaist"]]

            # Verlauf nur derselben Datenbank (kein Mischen nach einem Wechsel)
            alle = [p for p in self.verlauf_laden() if not a["fehler"] or p.get("url")]
            gleiche = [p for p in alle if p.get("url") == a["url"]]
            vorher = gleiche[-1] if gleiche else None
            if a["gesamt_bytes"] and (a.get("zustand") or {}).get("intakt") is not False:
                eintrag = {"zeitpunkt": a["zeitpunkt"], "url": a["url"],
                           "gesamt_bytes": a["gesamt_bytes"],
                           "tabellen": {t["name"]: t["bytes"] for t in a["tabellen"]}}
                alle.append(eintrag)
                gleiche.append(eintrag)
                self.verlauf_speichern([p for p in alle if p.get("url")])
            tage = int(self.optionen.get("verlauf_tage") or 30)
            grenze = a["zeitpunkt"] - tage * 86400
            anzeige = [p for p in gleiche if p["zeitpunkt"] >= grenze]

            tag = datetime.fromtimestamp(a["zeitpunkt"], self.tz).date()
            pfad = os.path.join(ORDNER, dateiname(tag))
            tmp = pfad + ".tmp"
            await asyncio.to_thread(bericht.pdf_erzeugen, tmp, a, self.tz, namen, anzeige,
                                    vorher, int(self.optionen.get("top_anzahl") or 25))
            os.replace(tmp, pfad)
            _LOGGER.info("Bericht erstellt: %s", pfad)

            gemailt = None
            if mailen if mailen is not None else self.optionen.get("mail"):
                gemailt = await self.mailen(os.path.basename(pfad), a, vorher)

            self.letzter_lauf = {
                "zeit": datetime.now(self.tz).strftime("%d.%m.%Y %H:%M"),
                "datei": os.path.basename(pfad),
                "groesse": bericht.groesse(a["gesamt_bytes"]),
                "dauer_s": a.get("dauer_s"),
                "gemailt": gemailt,
                "zustand": bericht.zustand_text(a),
                "intakt": (a.get("zustand") or {}).get("intakt"),
                "fehler": a.get("fehler") or [],
                "verwaist": len(self.verwaist),
            }
            await self.event("datenbankbericht_erstellt", {
                "datei": pfad, "gesamt_bytes": a["gesamt_bytes"],
                "intakt": (a.get("zustand") or {}).get("intakt"),
                "zustand": bericht.zustand_text(a),
                "gemailt": bool(gemailt)})
            return self.letzter_lauf

    async def mailen(self, datei, a=None, vorher=None):
        pfad = os.path.join(ORDNER, os.path.basename(datei))
        if not os.path.exists(pfad):
            raise RuntimeError(f"Bericht {datei} nicht gefunden")
        datum = datei.replace("datenbankbericht_", "").replace(".pdf", "")
        try:
            datum = datetime.fromisoformat(datum).strftime("%d.%m.%Y")
        except ValueError:
            pass
        text = f"Datenbankbericht vom {datum} im Anhang."
        betreff = f"Datenbankbericht {datum}"
        if a:
            zustand = bericht.zustand_text(a)
            if zustand == "BESCHÄDIGT":
                betreff = f"⚠ Datenbank beschädigt – {betreff}"
            elif a.get("fehler"):
                betreff = f"⚠ {betreff} (unvollständig)"
            text = (f"Datenbankbericht vom {datum}\n\n"
                    f"Zustand: {zustand}\n"
                    f"Gesamtgröße: {bericht.groesse(a['gesamt_bytes'])}")
            if vorher and vorher.get("gesamt_bytes"):
                text += f" ({bericht.delta_groesse(a['gesamt_bytes'] - vorher['gesamt_bytes'])}" \
                        " seit dem letzten Bericht)"
            top = [e for e in a["entitaeten"][:5]]
            if top:
                text += "\n\nGrößte Entitäten:\n" + "\n".join(
                    f"  {e['entity_id']}: {bericht.groesse(e['bytes'])}, "
                    f"{bericht.zahl(e['zeilen'])} Zeilen" for e in top)
            meldungen = ((a.get("zustand") or {}).get("meldungen") or [])[:5] + \
                (a.get("fehler") or [])[:5]
            if meldungen:
                text += "\n\nGefundene Fehler:\n" + "\n".join(f"  {m}" for m in meldungen)
            text += "\n\nDetails im PDF-Anhang."
        return await mail.senden(self.optionen, betreff, text, pfad)

    def bereinigungs_yaml(self):
        """Fertige Aktion für Entwicklerwerkzeuge → Aktionen (wird nicht automatisch ausgeführt)."""
        if not self.verwaist:
            return ""
        zeilen = "\n".join(f"    - {e}" for e in sorted(self.verwaist))
        return ("action: recorder.purge_entities\n"
                "data:\n"
                "  keep_days: 0\n"
                "  entity_globs:\n"
                f"{zeilen}\n")

    def berichte(self):
        liste = []
        for pfad in sorted(glob.glob(os.path.join(ORDNER, "datenbankbericht_*.pdf")),
                           reverse=True):
            liste.append({
                "datei": os.path.basename(pfad),
                "groesse": bericht.groesse(os.path.getsize(pfad)),
                "erstellt": datetime.fromtimestamp(os.path.getmtime(pfad), self.tz)
                .strftime("%d.%m.%Y %H:%M"),
            })
        return liste

    def aufraeumen(self):
        tage = int(self.optionen.get("aufbewahrung_tage") or 0)
        if tage <= 0:
            return
        grenze = datetime.now().timestamp() - tage * 86400
        for pfad in glob.glob(os.path.join(ORDNER, "datenbankbericht_*.pdf")):
            if os.path.getmtime(pfad) < grenze:
                os.remove(pfad)
                _LOGGER.info("Alter Bericht gelöscht: %s", os.path.basename(pfad))

    # ------------------------------------------------------------ Zeitplan

    async def zeitplan(self):
        stunde, minute = (int(x) for x in self.optionen.get("uhrzeit", "06:00").split(":"))
        while True:
            jetzt = datetime.now(self.tz)
            naechster = jetzt.replace(hour=stunde, minute=minute, second=0, microsecond=0)
            if naechster <= jetzt:
                naechster = (naechster + timedelta(days=1)).replace(hour=stunde, minute=minute)
            warten = (naechster - jetzt).total_seconds()
            _LOGGER.info("Nächster Bericht: %s", naechster.strftime("%d.%m.%Y %H:%M"))
            await asyncio.sleep(max(warten, 1))
            try:
                await self.erstellen()
                self.aufraeumen()
            except Exception:
                _LOGGER.exception("Fehler im Zeitplan")
            await asyncio.sleep(61)
