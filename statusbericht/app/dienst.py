"""
Statusbericht-Dienst: Daten holen, PDF erzeugen, drucken, mailen, aufräumen.
"""

import asyncio
import json
import logging
import os
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import bericht
import schriften
import drucken
import mail
import smb

_LOGGER = logging.getLogger("statusbericht")

ORDNER = os.environ.get("BERICHT_ORDNER", "/share/statusbericht")
AUSWAHL_DATEI = os.environ.get("AUSWAHL_DATEI", "/data/auswahl.json")

# statusbericht_2026-11-26.pdf  oder  statusbericht_2026-11-01_bis_2026-11-26.pdf
DATEINAME = re.compile(
    r"^statusbericht_(\d{4}-\d{2}-\d{2})(?:_bis_(\d{4}-\d{2}-\d{2}))?\.pdf$")

MAX_TAGE = 366

# Kennzeichnung neu angelegter Zonen – zum späteren Umbenennen leicht zu finden
ZONEN_VORSATZ = "Neu: "
ZONEN_SYMBOL = "mdi:map-marker-question"

# Relative Zeiträume für Automationen (werden beim Ausführen berechnet)
RELATIVE_ZEITRAEUME = {
    "gestern": "Gestern",
    "letzte_7_tage": "Letzte 7 Tage",
    "letzte_30_tage": "Letzte 30 Tage",
    "vorwoche": "Vorwoche (Mo–So)",
    "vormonat": "Vormonat",
}


def dateiname(von, bis=None):
    if bis is None or bis == von:
        return f"statusbericht_{von.isoformat()}.pdf"
    return f"statusbericht_{von.isoformat()}_bis_{bis.isoformat()}.pdf"


def zeitraum_aus_dateiname(name):
    """(von, bis) aus einem Dateinamen, sonst ValueError."""
    m = DATEINAME.match(name or "")
    if not m:
        raise ValueError(f"Ungültiger Berichtsname: {name}")
    von = date.fromisoformat(m.group(1))
    bis = date.fromisoformat(m.group(2)) if m.group(2) else von
    return von, bis


def zeitraum_bezeichnung(von, bis):
    if von == bis:
        return f"{bericht.WOCHENTAGE[von.weekday()]}, {von.strftime('%d.%m.%Y')}"
    return bericht.zeitraum_text(von, bis)


class Dienst:

    def __init__(self, optionen, ha, session):
        self.optionen = optionen
        self.ha = ha
        self.session = session
        self.tz = ZoneInfo("Europe/Berlin")
        self._sperre = asyncio.Lock()
        self.letzter_lauf = None          # {"zeit", "zeitraum", "ok", "meldung"}
        self.auswahl = self._auswahl_laden()   # gewählte person-Entitäten, leer = alle
        os.makedirs(ORDNER, exist_ok=True)

    async def starten(self):
        try:
            cfg = await self.ha.konfiguration()
            self.tz = ZoneInfo(cfg.get("time_zone") or "Europe/Berlin")
        except Exception as e:
            _LOGGER.warning("Zeitzone aus HA nicht lesbar, nutze Europe/Berlin: %s", e)
        _LOGGER.info("Zeitzone: %s, Berichtsordner: %s", self.tz, ORDNER)

    # --- Personenauswahl (in der Weboberfläche gepflegt) ----------------

    def _auswahl_laden(self):
        try:
            with open(AUSWAHL_DATEI, encoding="utf-8") as f:
                return list(json.load(f).get("personen", []))
        except FileNotFoundError:
            return []
        except Exception as e:
            _LOGGER.warning("Personenauswahl nicht lesbar: %s", e)
            return []

    def auswahl_speichern(self, personen):
        self.auswahl = [p for p in personen if str(p).startswith("person.")]
        tmp = AUSWAHL_DATEI + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"personen": self.auswahl}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, AUSWAHL_DATEI)
        _LOGGER.info("Personenauswahl gespeichert: %s",
                     ", ".join(self.auswahl) or "alle Personen")

    async def personen_liste(self):
        """Alle person-Entitäten mit Anzeigename und Auswahlstatus."""
        liste = []
        for z in await self.ha.zustaende():
            eid = z["entity_id"]
            if eid.startswith("person."):
                liste.append({
                    "entity_id": eid,
                    "name": z.get("attributes", {}).get("friendly_name") or eid,
                    "gewaehlt": (not self.auswahl) or eid in self.auswahl,
                })
        return sorted(liste, key=lambda p: p["name"].lower())

    # --- Hilfen -----------------------------------------------------------

    def heute(self):
        return datetime.now(self.tz).date()

    def gestern(self):
        return self.heute() - timedelta(days=1)

    def zeitraum_relativ(self, name):
        """(von, bis) für einen relativen Zeitraum, bezogen auf heute."""
        heute = self.heute()
        gestern = heute - timedelta(days=1)
        if name == "gestern":
            return gestern, gestern
        if name == "letzte_7_tage":
            return heute - timedelta(days=7), gestern
        if name == "letzte_30_tage":
            return heute - timedelta(days=30), gestern
        if name == "vorwoche":
            montag = heute - timedelta(days=heute.weekday() + 7)
            return montag, montag + timedelta(days=6)
        if name == "vormonat":
            letzter = heute.replace(day=1) - timedelta(days=1)
            return letzter.replace(day=1), letzter
        raise ValueError(f"Unbekannter Zeitraum: {name}")

    def pfad(self, datei):
        zeitraum_aus_dateiname(datei)          # prüft den Namen
        return os.path.join(ORDNER, datei)

    def berichte(self):
        """Alle vorhandenen Berichte, neueste zuerst."""
        liste = []
        for name in os.listdir(ORDNER):
            try:
                von, bis = zeitraum_aus_dateiname(name)
            except ValueError:
                continue
            pfad = os.path.join(ORDNER, name)
            liste.append({
                "datei": name,
                "von": von.isoformat(),
                "bis": bis.isoformat(),
                "bezeichnung": zeitraum_bezeichnung(von, bis),
                "zeitraum": von != bis,
                "groesse": os.path.getsize(pfad),
                "erstellt": datetime.fromtimestamp(os.path.getmtime(pfad), self.tz)
                                    .strftime("%d.%m.%Y %H:%M"),
            })
        return sorted(liste, key=lambda x: (x["bis"], x["von"]), reverse=True)

    def zeitraum_pruefen(self, von, bis):
        if bis < von:
            raise ValueError("„Bis“ liegt vor „Von“")
        if bis >= self.heute():
            raise ValueError("Der Zeitraum darf höchstens bis gestern gehen")
        if (bis - von).days + 1 > MAX_TAGE:
            raise ValueError(f"Höchstens {MAX_TAGE} Tage auf einmal")

    # --- Ablauf -----------------------------------------------------------

    async def erstellen(self, von: date, bis: date = None, drucken_an=None, mailen_an=None,
                        personen=None, mit_zeiten=None, smb_an=None):
        """
        Erstellt den Bericht für einen Tag (bis leer oder gleich von) oder
        einen Zeitraum. drucken_an/mailen_an/smb_an: None = laut Konfiguration.
        personen:   Liste von person-Entitäten, None/leer = Standardauswahl
        mit_zeiten: Tagesablauf mit genauen Uhrzeiten (None = beim Tagesbericht ja,
                    beim Zeitraum nein)
        """
        bis = bis or von
        if mit_zeiten is None:
            mit_zeiten = von == bis
        if drucken_an is None:
            drucken_an = self.optionen.get("drucken", False)
        if mailen_an is None:
            mailen_an = self.optionen.get("mail", False)
        if smb_an is None:
            smb_an = self.optionen.get("smb", False)

        async with self._sperre:
            datei = dateiname(von, bis)
            ergebnis = {"von": von.isoformat(), "bis": bis.isoformat(),
                        "zeitraum": zeitraum_bezeichnung(von, bis), "datei": datei,
                        "gedruckt": False, "gemailt": False, "abgelegt": False,
                        "fehler": []}
            try:
                self.zeitraum_pruefen(von, bis)
            except ValueError as e:
                _LOGGER.warning("Zeitraum ungültig: %s", e)
                ergebnis["fehler"].append(str(e))
                return await self._abschluss(ergebnis)
            try:
                await self._pdf_erzeugen(von, bis, personen, bool(mit_zeiten))
            except Exception as e:
                _LOGGER.exception("Bericht %s fehlgeschlagen", datei)
                ergebnis["fehler"].append(f"Erstellen: {e}")
                return await self._abschluss(ergebnis)

            if drucken_an:
                try:
                    await self.drucken(datei)
                    ergebnis["gedruckt"] = True
                except Exception as e:
                    _LOGGER.error("Drucken fehlgeschlagen: %s", e)
                    ergebnis["fehler"].append(f"Drucken: {e}")

            if mailen_an:
                try:
                    await self.mailen(datei)
                    ergebnis["gemailt"] = True
                except Exception as e:
                    _LOGGER.error("Mailversand fehlgeschlagen: %s", e)
                    ergebnis["fehler"].append(f"E-Mail: {e}")

            if smb_an:
                try:
                    ergebnis["smb_ziel"] = await self.ablegen(datei)
                    ergebnis["abgelegt"] = True
                except Exception as e:
                    _LOGGER.error("Ablage fehlgeschlagen: %s", e)
                    ergebnis["fehler"].append(f"Ablage: {e}")

            return await self._abschluss(ergebnis)

    async def _abschluss(self, ergebnis):
        ok = not ergebnis["fehler"]
        self.letzter_lauf = {
            "zeit": datetime.now(self.tz).strftime("%d.%m.%Y %H:%M"),
            "zeitraum": ergebnis["zeitraum"],
            "ok": ok,
            "meldung": "; ".join(ergebnis["fehler"]) if not ok else "erfolgreich",
        }
        await self.ha.event_ausloesen(
            "statusbericht_fertig" if ok else "statusbericht_fehler", ergebnis)
        return ergebnis

    async def _personen_ids(self, gewuenscht=None):
        vorhanden = await self.ha.personen()
        if gewuenscht:
            personen_ids = [p for p in gewuenscht if p in vorhanden]
            if not personen_ids:
                raise RuntimeError("Keine der gewählten Personen gibt es in Home Assistant")
        else:
            personen_ids = [p for p in self.auswahl if p in vorhanden] or vorhanden
        if not personen_ids:
            raise RuntimeError("Keine person-Entitäten gefunden")
        return personen_ids

    async def _personen_daten(self, von, bis, gewuenscht=None, mit_positionen=True):
        """
        Holt Verlauf, Zonen und GPS-Punkte und baut je Person die Abschnitte.
        Rückgabe: (personen, zonen) – personen enthält zusätzlich „roh“
        (ungeglättete Abschnitte) und „punkte“ (GPS).
        """
        start, ende = bericht.zeitraum_grenzen(von, bis, self.tz)
        personen_ids = await self._personen_ids(gewuenscht)

        historie = await self.ha.history(personen_ids, start, ende,
                                         mit_positionen=mit_positionen)
        zonen = {}
        if mit_positionen:
            try:
                zonen = bericht.zonen_aus_zustaenden(await self.ha.zustaende())
            except Exception as e:
                _LOGGER.warning("Zonen nicht lesbar, Links nur für Strecken: %s", e)
        mindestdauer = int(self.optionen.get("mindestdauer_minuten") or 0) * 60
        personen = []
        for eid in personen_ids:
            zustaende = historie.get(eid, [])
            roh = bericht.segmente_berechnen(zustaende, start, ende)
            person = {
                "entity_id": eid,
                "name": schriften.darstellbar(await self.ha.anzeigename(eid)),
                "segmente": bericht.kurze_aufenthalte_glaetten(roh, mindestdauer),
                "roh": roh,
                "punkte": bericht.punkte_aus_historie(zustaende) if mit_positionen else [],
            }
            personen.append(person)
        return personen, zonen

    async def _pdf_erzeugen(self, von, bis, gewuenscht=None, mit_zeiten=True):
        mit_links = bool(self.optionen.get("karten_links", True))
        personen, zonen = await self._personen_daten(von, bis, gewuenscht, mit_links)
        if mit_links:
            for person in personen:
                person["zonen"] = zonen
                person["link"] = (lambda von, bis, name, _p=person["punkte"]:
                                  bericht.maps_link(von, bis, name, _p, zonen))

        eigene = {f["ort"]: f["farbe"] for f in self.optionen.get("farben") or []}
        alle_orte = {s[2] for p in personen for s in p["segmente"]}
        farben = bericht.farben_zuordnen(alle_orte, eigene)

        pfad = os.path.join(ORDNER, dateiname(von, bis))
        tmp = pfad + ".tmp"
        if von == bis:
            await asyncio.to_thread(bericht.pdf_erzeugen, tmp, von, self.tz,
                                    personen, farben, None, mit_zeiten)
        else:
            await asyncio.to_thread(bericht.pdf_zeitraum_erzeugen, tmp, von, bis,
                                    self.tz, personen, farben, None, 5, mit_zeiten)
        os.replace(tmp, pfad)
        _LOGGER.info("Bericht erstellt: %s", pfad)
        return pfad

    async def drucken(self, datei):
        pfad = self.pfad(datei)
        if not os.path.exists(pfad):
            raise FileNotFoundError(f"Bericht {datei} nicht vorhanden")
        von, bis = zeitraum_aus_dateiname(datei)
        return await drucken.drucken(self.session, self.optionen, pfad,
                                     f"Statusbericht {zeitraum_bezeichnung(von, bis)}")

    async def mailen(self, datei):
        pfad = self.pfad(datei)
        if not os.path.exists(pfad):
            raise FileNotFoundError(f"Bericht {datei} nicht vorhanden")
        von, bis = zeitraum_aus_dateiname(datei)
        if von == bis:
            betreff = f"Statusbericht {von.strftime('%d.%m.%Y')}"
            text = (f"Hallo,\n\nanbei der Statusbericht für "
                    f"{zeitraum_bezeichnung(von, bis)}.\n\n– Home Assistant")
        else:
            betreff = f"Statusbericht {bericht.zeitraum_text(von, bis)}"
            text = (f"Hallo,\n\nanbei der Statusbericht für den Zeitraum "
                    f"{bericht.zeitraum_text(von, bis)}.\n\n– Home Assistant")
        return await mail.senden(self.optionen, betreff, text, pfad)

    # --- Unbekannte Orte als Zonen anlegen --------------------------------

    async def unbekannte_orte(self, von, bis, gewuenscht=None):
        """Orte im Zeitraum ohne HA-Zone, mit Position aus den GPS-Daten."""
        self.zeitraum_pruefen(von, bis)
        personen, zonen = await self._personen_daten(von, bis, gewuenscht, True)
        gesammelt = {}
        for person in personen:
            for name, info in bericht.unbekannte_orte(person["roh"], person["punkte"],
                                                      zonen).items():
                eintrag = gesammelt.setdefault(name, {"sekunden": 0.0, "punkte": [],
                                                      "personen": []})
                eintrag["sekunden"] += info["sekunden"]
                eintrag["punkte"] += info["punkte"]
                if person["name"] not in eintrag["personen"]:
                    eintrag["personen"].append(person["name"])

        ergebnis = []
        for name, info in gesammelt.items():
            if ZONEN_VORSATZ + name in zonen:
                continue              # schon als „Neu: …“ angelegt, noch nicht umbenannt
            punkt = bericht.mittelpunkt(info["punkte"])
            zone, abstand = bericht.naechste_zone(punkt, zonen)
            ergebnis.append({
                "name": name,
                "vorschlag": ZONEN_VORSATZ + name,
                "latitude": round(punkt[0], 6) if punkt else None,
                "longitude": round(punkt[1], 6) if punkt else None,
                "dauer": bericht.dauer_text(info["sekunden"]),
                "sekunden": info["sekunden"],
                "personen": info["personen"],
                "naechste_zone": zone,
                "abstand_m": round(abstand) if abstand is not None else None,
                "karte": (bericht.MAPS_SUCHE + f"{punkt[0]:.6f}%2C{punkt[1]:.6f}") if punkt else None,
            })
        return sorted(ergebnis, key=lambda o: -o["sekunden"])

    async def zonen_anlegen(self, orte, radius=100):
        """
        Legt Zonen an. orte: [{"name", "latitude", "longitude"}]. Die Oberfläche
        schlägt den Namen mit Vorsatz „Neu: “ vor; als Symbol bekommt jede neue
        Zone einen Fragezeichen-Marker. Vorhandene Zonen gleichen Namens werden
        übersprungen.
        """
        vorhanden = {z.get("name") for z in await self.ha.zonen_liste()}
        ergebnis, neue = [], []          # neue: (Index im Ergebnis, Zone)
        for ort in orte:
            name = str(ort.get("name") or "").strip()
            if not name:
                continue
            try:
                lat, lon = float(ort["latitude"]), float(ort["longitude"])
            except (KeyError, TypeError, ValueError):
                ergebnis.append({"name": name, "ok": False, "meldung": "keine Position"})
                continue
            if name in vorhanden:
                ergebnis.append({"name": name, "ok": False, "meldung": "gibt es schon"})
                continue
            vorhanden.add(name)
            ergebnis.append({"name": name, "ok": False, "meldung": "…"})
            neue.append((len(ergebnis) - 1, {"name": name, "latitude": lat, "longitude": lon,
                                             "radius": int(radius), "icon": ZONEN_SYMBOL}))
        if neue:
            antworten = await self.ha.zonen_anlegen([z for _, z in neue])
            for (index, zone), antwort in zip(neue, antworten):
                if isinstance(antwort, dict) and "fehler" in antwort:
                    ergebnis[index].update(meldung=antwort["fehler"])
                else:
                    _LOGGER.info("Zone angelegt: %s (%.5f, %.5f)", zone["name"],
                                 zone["latitude"], zone["longitude"])
                    ergebnis[index].update(ok=True, meldung="angelegt")
        return ergebnis

    async def ablegen(self, datei):
        """Kopiert den Bericht auf die SMB-Freigabe, gibt den Zielpfad zurück."""
        pfad = self.pfad(datei)
        if not os.path.exists(pfad):
            raise FileNotFoundError(f"Bericht {datei} nicht vorhanden")
        von, _ = zeitraum_aus_dateiname(datei)
        return await smb.hochladen(self.optionen, pfad, von)

    async def smb_pruefen(self):
        return await smb.pruefen(self.optionen)

    async def drucker_pruefen(self):
        return await drucken.drucker_info(self.session, self.optionen)

    def aufraeumen(self):
        tage = int(self.optionen.get("aufbewahrung_tage") or 0)
        if tage <= 0:
            return 0
        grenze = (self.heute() - timedelta(days=tage)).isoformat()
        geloescht = 0
        for b in self.berichte():
            if b["bis"] < grenze:
                os.remove(os.path.join(ORDNER, b["datei"]))
                geloescht += 1
        if geloescht:
            _LOGGER.info("%d alte Berichte gelöscht", geloescht)
        return geloescht

    # --- Zeitplan ---------------------------------------------------------

    async def zeitplan(self):
        stunde, minute = (int(x) for x in self.optionen.get("uhrzeit", "05:30").split(":"))
        while True:
            jetzt = datetime.now(self.tz)
            naechster = jetzt.replace(hour=stunde, minute=minute, second=0, microsecond=0)
            if naechster <= jetzt:
                naechster += timedelta(days=1)
                # bei Zeitumstellung neu auf Ortszeit setzen
                naechster = naechster.replace(hour=stunde, minute=minute)
            warten = (naechster.astimezone(bericht.UTC) - jetzt.astimezone(bericht.UTC)).total_seconds()
            _LOGGER.info("Nächster Bericht: %s", naechster.strftime("%d.%m.%Y %H:%M"))
            await asyncio.sleep(max(warten, 1))
            try:
                await self.erstellen(self.gestern())
                self.aufraeumen()
            except Exception:
                _LOGGER.exception("Fehler im Zeitplan")
            await asyncio.sleep(61)


# --------------------------------------------------------------------------
# Automation erstellen
# --------------------------------------------------------------------------

WOCHENTAGE_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
RHYTHMEN = {"taeglich": "täglich", "woechentlich": "wöchentlich", "monatlich": "monatlich"}


def automation_bauen(slug, automation_id, name, zeitraum, rhythmus, uhrzeit,
                     wochentag=0, monatstag=1, drucken_an=True, mailen_an=False,
                     personen=None, personen_namen=None, mit_zeiten=True, smb_an=False):
    """Baut die Konfiguration einer HA-Automation, die den Bericht erstellt."""
    if zeitraum not in RELATIVE_ZEITRAEUME:
        raise ValueError(f"Unbekannter Zeitraum: {zeitraum}")
    if rhythmus not in RHYTHMEN:
        raise ValueError(f"Unbekannter Rhythmus: {rhythmus}")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", uhrzeit or ""):
        raise ValueError("Uhrzeit bitte als HH:MM")
    if not (drucken_an or mailen_an or smb_an):
        raise ValueError("Bitte „drucken“, „mailen“ und/oder „auf SMB ablegen“ auswählen")

    bedingungen = []
    if rhythmus == "woechentlich":
        wochentag = int(wochentag)
        if not 0 <= wochentag <= 6:
            raise ValueError("Ungültiger Wochentag")
        bedingungen.append({"condition": "time", "weekday": [WOCHENTAGE_KEYS[wochentag]]})
        wann = f"jeden {bericht.WOCHENTAGE[wochentag]}"
    elif rhythmus == "monatlich":
        monatstag = int(monatstag)
        if not 1 <= monatstag <= 28:
            raise ValueError("Monatstag bitte zwischen 1 und 28")
        bedingungen.append({"condition": "template",
                            "value_template": f"{{{{ now().day == {monatstag} }}}}"})
        wann = f"am {monatstag}. jedes Monats"
    else:
        wann = "täglich"

    aktionen = [w for w, an in (("drucken", drucken_an), ("mailen", mailen_an),
                                ("auf SMB ablegen", smb_an)) if an]
    wer = ", ".join(personen_namen or personen or []) or "alle Personen der Standardauswahl"
    beschreibung = (f"Erstellt vom Add-on Statusbericht: {wann} um {uhrzeit} Uhr – "
                    f"{RELATIVE_ZEITRAEUME[zeitraum]} für {wer}"
                    f"{', mit genauen Uhrzeiten' if mit_zeiten else ''}, "
                    f"{', '.join(aktionen[:-1]) + ' und ' if len(aktionen) > 1 else ''}{aktionen[-1]}.")
    eingabe = {
        "aktion": "erstellen",
        "zeitraum": zeitraum,
        "drucken": bool(drucken_an),
        "mailen": bool(mailen_an),
        "smb": bool(smb_an),
        "mit_zeiten": bool(mit_zeiten),
    }
    if personen:
        eingabe["personen"] = list(personen)
    return {
        "id": automation_id,
        "alias": name.strip() or f"Statusbericht {RELATIVE_ZEITRAEUME[zeitraum]}",
        "description": beschreibung,
        "triggers": [{"trigger": "time", "at": f"{uhrzeit}:00"}],
        "conditions": bedingungen,
        "actions": [{
            "action": "hassio.addon_stdin",
            "data": {
                "addon": slug,
                "input": eingabe,
            },
        }],
        "mode": "single",
    }
