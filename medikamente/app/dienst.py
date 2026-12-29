"""
Medikamente-Dienst: Einnahmen anlegen, erinnern, eskalieren, bestätigen,
Vorrat zählen, Tagebuch abfragen und Sensoren in Home Assistant pflegen –
für mehrere Personen, jede mit eigenen Einstellungen.
"""

import asyncio
import math
import json
import logging
import os
import re

import bmp
import feiertage
import gesundheit
import kalender
import mail
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

from db import EREIGNISSE, STURZ_UMSTAENDE, STURZ_VERLETZUNG, ZUSTAENDE

_LOGGER = logging.getLogger("medikamente")

# Aktionskennungen in den Mitteilungen der Companion-App:
#   MEDI_OK_<person>_<geplant>   (ältere Mitteilungen ohne <person>_)
AKTION = re.compile(r"^MEDI_(OK|OKK|SPAETER|SKIP)_(?:(\d+)_)?(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})$")
AKTION_TAGEBUCH = re.compile(r"^MEDI_TB_(?:(\d+)_)?(on|off|dyskinesie)$")
AKTION_APOTHEKE = re.compile(r"^MEDI_(APO|BERATUNG)_(\d+)$")   # Plan an Apotheke / Beratung erledigt
AKTION_ESSEN = re.compile(r"^MEDI_ESSEN_(\d+)$")   # „Habe gerade gegessen“
AKTION_KARTE = re.compile(r"^MEDI_(KARTE|KARTEMIT|KARTEBEI)_(\d+)_(\d+)$")   # Person, Arzt

STUFEN = {
    1: "Erinnerung",
    2: "Kritische Erinnerung",
    3: "Durchsage",
    4: "Anruf",
    5: "Kontakte benachrichtigt",
}

TAKT_SEKUNDEN = 20

# Einstellungen je Person (in der Weboberfläche gepflegt) mit Standardwerten
PERSON_STANDARD = {
    # Für den Code auf dem Medikationsplan (Format bundeseinheitlicher Medikationsplan)
    "nachname": "",
    "geburtsdatum": "",            # JJJJ-MM-TT
    "eigene_email": "",            # Kopie der Rezeptanforderungen, Antworten der Praxis gehen hierhin
    # Stammapotheke (Prüfung auf Wechselwirkungen, Medikationsberatung)
    "apotheke_name": "",
    "apotheke_email": "",
    "apotheke_telefon": "",
    "beratung_am": "",             # letzte Medikationsberatung / Prüfung (JJJJ-MM-TT)
    "beratung_erinnern": True,     # jährlich an die kostenlose Medikationsberatung erinnern
    # Rezepte beim Arzt anfordern (E-Mail)
    "rezept_aktiv": True,
    "rezept_ab_tage": 7,           # auslösen, wenn ein Medikament nur noch so lange reicht …
    "rezept_vorlauf_tage": 10,     # … und dann alles mit anfordern, was in so vielen Tagen ausläuft
    # Ziele
    "benachrichtigen": "",
    "person": "",                  # person-Entität für „Durchsage nur zu Hause“
    "durchsage_lautsprecher": [],
    "tts_entity": "",
    "kontakte": [],
    "whatsapp_konto": "",          # entry_id, falls mehrere WhatsApp-Konten eingerichtet sind
    "whatsapp_ich": "",            # eigene Nummer, z. B. +49171…
    "whatsapp_ich_stufe": 0,       # 0 = aus, 1 = mit der Erinnerung, 2 = ab kritisch
    "whatsapp_kontakte": [],       # [{"name": "Barra", "nummer": "+49…"}]
    "whatsapp_knoepfe": False,     # Knöpfe statt Antwort-Text (nicht jede WhatsApp-Version)
    "mail_empfaenger": [],         # [{"name": "Praxis Dr. X", "adresse": "praxis@…"}]
    # Eskalation
    "vorab_erinnerung": True,
    "stufe_kritisch_minuten": 10,
    "erinnerung_ton": "default",   # Ton der ersten (normalen) Erinnerung
    "kritisch_ton": "default",     # Tondatei der Companion-App, z. B. „US-EN-Alexa-…wav“
    "kritisch_lautstaerke": 100,   # Prozent
    "wiederholen_minuten": 10,
    "stufe_durchsage_minuten": 20,
    "durchsage_nur_zuhause": True,
    "stufe_anruf_minuten": 30,
    "anruf_modus": "aus",          # aus | ha_sip | skript
    "anruf_nummer": "",
    "anruf_skript": "",
    "stufe_kontakte_minuten": 45,
    "verpasst_nach_minuten": 120,
    "schlummern_minuten": 10,
    "ankuendigung_minuten": 5,      # so viele Min. vorher lautlos auf den Sperrbildschirm (0 = aus)
    # Vorrat & Tagebuch
    "vorrat_warnung_tage": 7,
    "vorrat_uhrzeit": "09:00",
    "tagebuch_abfrage_stunden": 0,
    "tagebuch_von": "08:00",
    "tagebuch_bis": "21:00",
    "termin_vorabend_aktiv": True,   # Arzttermin: am Vorabend erinnern …
    "termin_vorabend": "19:00",
    "termin_vorher_minuten": 90,     # … und so lange vorher (0 = aus)
    "ausschlafen_aktiv": False,      # an Sonn-/Feiertagen alle Einnahmen später
    "ausschlafen_minuten": 60,
    "ausschlafen_sonntag": True,
    "ausschlafen_feiertag": True,
    "ausschlafen_samstag": False,
    "bundesland": "NW",
    # Arzttermine in einen CalDAV-Kalender eintragen (z. B. Tobit David)
    "kalender_aktiv": False,
    "kalender_server": "",           # Adresse wie eingegeben
    "kalender_url": "",              # gefundener Kalender
    "kalender_name": "",
    "kalender_benutzer": "",
    "kalender_passwort": "",         # wird nie an die Oberfläche zurückgegeben
    "kalender_ssl": True,            # Zertifikat prüfen
    "kalender_alarm": 0,             # Erinnerung im Kalender (Minuten vorher, 0 = keine – die App erinnert selbst)
}

# Zahlenbereiche der Einstellungen
BEREICHE = {
    "whatsapp_ich_stufe": (0, 2), "stufe_kritisch_minuten": (0, 240),
    "kritisch_lautstaerke": (10, 100), "rezept_ab_tage": (1, 60), "rezept_vorlauf_tage": (1, 90),
    "wiederholen_minuten": (0, 120), "stufe_durchsage_minuten": (0, 240),
    "stufe_anruf_minuten": (0, 240), "stufe_kontakte_minuten": (0, 240),
    "verpasst_nach_minuten": (15, 720), "schlummern_minuten": (1, 120), "ankuendigung_minuten": (0, 60),
    "vorrat_warnung_tage": (0, 60), "tagebuch_abfrage_stunden": (0, 12),
    "termin_vorher_minuten": (0, 1440), "ausschlafen_minuten": (15, 180),
    "kalender_alarm": (0, 2880),
}
REISE_RESERVE = 2   # Tage Reserve beim eigenen Urlaub (Verspätung, verlorene Tablette)
KALENDER_FELDER = ("kalender_aktiv", "kalender_url", "kalender_benutzer", "kalender_passwort",
                   "kalender_ssl", "kalender_alarm")
class VersetzterPlan:
    """Datenbank-Hülle für den Medikationsplan an Ausschlaftagen: plan() liefert alle
    Uhrzeiten um ``minuten`` später (höchstens 23:59), alles andere wie die Datenbank."""

    def __init__(self, db, minuten):
        self._db, self._minuten = db, minuten

    def __getattr__(self, name):
        return getattr(self._db, name)

    def plan(self, *args, **kwargs):
        ergebnis = []
        for e in self._db.plan(*args, **kwargs):
            h, m = map(int, e["uhrzeit"].split(":"))
            t = min(h * 60 + m + self._minuten, 23 * 60 + 59)
            ergebnis.append({**e, "uhrzeit": f"{t // 60:02d}:{t % 60:02d}"})
        return ergebnis


AUSSCHLAF_FELDER = ("ausschlafen_aktiv", "ausschlafen_minuten", "ausschlafen_sonntag",
                    "ausschlafen_feiertag", "ausschlafen_samstag", "bundesland")
UHRZEIT_FELDER = ("vorrat_uhrzeit", "tagebuch_von", "tagebuch_bis", "termin_vorabend")
UHRZEIT = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# Bis Version 1.3 lagen die Einstellungen hier bzw. in den Add-on-Optionen
ALTE_EINSTELLUNGEN = os.environ.get("EINSTELLUNGEN_DATEI", "/data/einstellungen.json")

# Antworten per WhatsApp, die als Bestätigung bzw. „später“ gelten
WA_GENOMMEN = {"genommen", "erledigt", "eingenommen"}
WA_SPAETER = {"später", "spaeter"}
WA_FENSTER_STUNDEN = 4


def wa_nummer(text):
    """Telefonnummer oder WhatsApp-ID → nur Ziffern mit Ländervorwahl."""
    t = str(text or "").split("@")[0].split(":")[0].strip()
    ziffern = re.sub(r"\D", "", t)
    if t.startswith("00"):
        ziffern = ziffern[2:]
    return ziffern


def zahl(wert):
    """1.0 → "1", 0.5 → "½", 1.5 → "1½" """
    wert = float(wert)
    ganz = int(wert)
    rest = round(wert - ganz, 2)
    brueche = {0.25: "¼", 0.5: "½", 0.75: "¾"}
    if rest == 0:
        return str(ganz)
    if rest in brueche:
        return (str(ganz) if ganz else "") + brueche[rest]
    return f"{wert:g}".replace(".", ",")


def einheit_plural(einheit, menge):
    if float(menge) <= 1:
        return einheit
    plural = {"Tablette": "Tabletten", "Kapsel": "Kapseln", "Tropfen": "Tropfen",
              "Hub": "Hübe", "Pflaster": "Pflaster", "Beutel": "Beutel",
              "Ampulle": "Ampullen", "Zäpfchen": "Zäpfchen"}
    return plural.get(einheit, einheit)


def menge_text(menge, einheit):
    return f"{zahl(menge)} {einheit_plural(einheit, menge)}".strip()


def dauer_text(minuten):
    """30 → „30 Min.“, 60 → „1 Std.“, 90 → „1½ Std.“"""
    m = int(minuten)
    if m >= 60 and m % 30 == 0:
        return f"{zahl(m / 60)} Std."
    return f"{m} Min."


def mahlzeit_text(essen_vorher_min, essen_nachher_min):
    """Abstand zur Mahlzeit in der Sprache des Beipackzettels.

    Gespeichert wird, wie lange vor bzw. nach der Einnahme nicht gegessen
    werden soll. Das entspricht „Y nach der Mahlzeit“ (vorher nichts essen)
    bzw. „X vor der Mahlzeit“ (danach nichts essen). Beides zusammen heißt
    im Beipackzettel „X vor oder Y nach der Mahlzeit“.
    """
    vor_mahlzeit = int(essen_nachher_min or 0)
    nach_mahlzeit = int(essen_vorher_min or 0)
    if vor_mahlzeit and nach_mahlzeit:
        return f"{dauer_text(vor_mahlzeit)} vor oder {dauer_text(nach_mahlzeit)} nach der Mahlzeit"
    if vor_mahlzeit:
        return f"{dauer_text(vor_mahlzeit)} vor der Mahlzeit"
    if nach_mahlzeit:
        return f"{dauer_text(nach_mahlzeit)} nach der Mahlzeit"
    return ""


def menge_gesprochen(menge, einheit):
    """Menge für die Sprachausgabe, z. B. „eine halbe Tablette“."""
    m = round(float(menge), 2)
    weiblich = einheit in ("Tablette", "Kapsel", "Ampulle")
    woerter = {0.25: "ein Viertel", 0.5: "eine halbe" if weiblich else "ein halb",
               0.75: "drei Viertel", 1: "eine" if weiblich else "ein", 1.5: "eineinhalb",
               2: "zwei", 2.5: "zweieinhalb", 3: "drei", 4: "vier"}
    wort = woerter.get(m, f"{m:g}".replace(".", ","))
    return f"{wort} {einheit_plural(einheit, menge)}"


def slug(text):
    t = str(text).lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "x"


class Dienst:

    def __init__(self, optionen, ha, db):
        self.o = dict(optionen)            # globale Add-on-Optionen
        self.ha = ha
        self.db = db
        self.tz = ZoneInfo("Europe/Berlin")
        self.sperre = asyncio.Lock()
        self.addon_slug = "local_medikamente"
        self.ha_url = ""
        self.master_ids, self.master_bekannt = set(), False
        self._beim_arzt = {}      # (person, arzt) → seit wann in der Zone der Praxis
        self.kalender_status = {}  # Person → {zeit, ok, meldung, eingetragen, geloescht}
        self._kalender_laeuft = {}  # Person → asyncio.Lock
        self._kalender_aufgaben = set()
        self._zonen_namen = {}    # zone.xyz → Anzeigename (so steht er im Zustand der person)
        self._sensor_auffrischen = datetime.min
        self._wa_wartet = {}       # Nummer → {person: {geplant, rolle, ziel, zeit}}
        self._migrieren()

    def _migrieren(self):
        """Daten und Einstellungen aus Versionen vor 1.4 (eine Person) übernehmen."""
        if self.db.personen():
            if self.db.ohne_person():
                self.db.person_zuordnen_alle(self.db.personen()[0]["id"])
            return
        alt = {k: self.o[k] for k in PERSON_STANDARD if k in self.o}
        try:
            with open(ALTE_EINSTELLUNGEN, encoding="utf-8") as f:
                alt.update({k: v for k, v in json.load(f).items() if k in PERSON_STANDARD})
        except FileNotFoundError:
            pass
        except Exception as e:
            _LOGGER.warning("Alte Einstellungen nicht lesbar: %s", e)
        if not alt and not self.db.ohne_person():
            return
        name = (self.o.get("name") or "").strip() or "Ich"
        pers = self.db.person_anlegen(name, {**PERSON_STANDARD, **alt})
        self.db.person_zuordnen_alle(pers)
        _LOGGER.info("Bestehende Daten als Profil „%s“ übernommen – wird dem ersten "
                     "HA-Benutzer angeboten, der die App öffnet", name)

    async def starten(self):
        try:
            cfg = await self.ha.konfiguration()
            self.tz = ZoneInfo(cfg.get("time_zone") or "Europe/Berlin")
            self.ha_url = (cfg.get("external_url") or cfg.get("internal_url") or "").rstrip("/")
        except Exception as e:
            _LOGGER.warning("Zeitzone aus HA nicht lesbar, nutze Europe/Berlin: %s", e)
        self.addon_slug = await self.ha.addon_slug()
        await self.master_laden()
        personen = self.db.personen()
        _LOGGER.info("Zeitzone: %s, Add-on: %s, Personen: %s", self.tz, self.addon_slug,
                     ", ".join(f"{p['name']} ({p['ha_user_name'] or 'ohne Benutzer'})"
                               for p in personen) or "noch keine")

    # --- Personen & Einstellungen -----------------------------------------

    def konfig(self, pers):
        """Einstellungen einer Person (mit Standardwerten) plus id und name."""
        person = self.db.person(pers)
        if not person:
            raise ValueError("Person nicht gefunden")
        return {**PERSON_STANDARD, **person["einstellungen"],
                "id": person["id"], "name": person["name"]}

    def alle_konfig(self):
        return [self.konfig(p["id"]) for p in self.db.personen()]

    def person_finden(self, angabe=None):
        """Person aus Name oder ID (für Befehle per stdin); ohne Angabe die einzige."""
        personen = self.db.personen()
        if angabe in (None, ""):
            if len(personen) == 1:
                return personen[0]["id"]
            raise ValueError("Mehrere Personen – bitte „person“ angeben")
        for p in personen:
            if str(p["id"]) == str(angabe) or p["name"].lower() == str(angabe).lower():
                return p["id"]
        raise ValueError(f"Person „{angabe}“ nicht gefunden")

    def einstellungen(self, pers, verdeckt=True):
        k = self.konfig(pers)
        werte = {"name": k["name"], **{f: k[f] for f in PERSON_STANDARD}}
        if verdeckt:
            werte["kalender_passwort_gesetzt"] = bool(werte["kalender_passwort"])
            werte["kalender_passwort"] = ""
        return werte

    def einstellungen_speichern(self, pers, werte):
        werte = dict(werte)
        if not werte.get("kalender_passwort"):
            werte.pop("kalender_passwort", None)       # leer = bisheriges Passwort behalten
        neu = self.einstellungen(pers, verdeckt=False)
        name = str(werte.get("name", neu["name"]) or "").strip()[:40]
        if not name:
            raise ValueError("Name fehlt")
        for k, standard in PERSON_STANDARD.items():
            if k not in werte:
                continue
            wert = werte[k]
            if k == "whatsapp_kontakte":
                if not isinstance(wert, list):
                    raise ValueError("WhatsApp-Kontakte müssen eine Liste sein")
                liste = []
                for eintrag in wert:
                    nummer = str((eintrag or {}).get("nummer") or "").strip()
                    if not nummer:
                        continue
                    if not _wa_gueltig(nummer):
                        raise ValueError(f"WhatsApp-Nummer bitte international, z. B. +49171…: {nummer}")
                    liste.append({"name": str(eintrag.get("name") or "").strip()[:40],
                                  "nummer": nummer})
                neu[k] = liste
            elif k == "mail_empfaenger":
                if not isinstance(wert, list):
                    raise ValueError("E-Mail-Empfänger müssen eine Liste sein")
                liste = []
                for eintrag in wert:
                    adresse = str((eintrag or {}).get("adresse") or "").strip()
                    if not adresse:
                        continue
                    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", adresse):
                        raise ValueError(f"Ungültige E-Mail-Adresse: {adresse}")
                    liste.append({"name": str(eintrag.get("name") or "").strip()[:60],
                                  "adresse": adresse})
                neu[k] = liste
            elif isinstance(standard, bool):
                neu[k] = bool(wert)
            elif isinstance(standard, int):
                try:
                    neu[k] = int(wert or 0)
                except (TypeError, ValueError):
                    raise ValueError(f"{k}: keine Zahl")
                lo, hi = BEREICHE.get(k, (0, 10000))
                if not lo <= neu[k] <= hi:
                    raise ValueError(f"{k}: zwischen {lo} und {hi}")
            elif isinstance(standard, list):
                if not isinstance(wert, list):
                    raise ValueError(f"{k} muss eine Liste sein")
                neu[k] = [str(x) for x in wert if str(x).strip()]
            else:
                neu[k] = str(wert or "").strip()
        neu["nachname"] = str(neu.get("nachname") or "").strip()[:45]
        neu["eigene_email"] = str(neu.get("eigene_email") or "").strip()[:120]
        for feld, laenge in (("apotheke_name", 80), ("apotheke_email", 120), ("apotheke_telefon", 40)):
            neu[feld] = str(neu.get(feld) or "").strip()[:laenge]
        if neu["apotheke_email"] and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", neu["apotheke_email"]):
            raise ValueError("E-Mail-Adresse der Apotheke ist ungültig")
        neu["beratung_am"] = bmp.geburtsdatum_pruefen(neu.get("beratung_am"))
        neu["beratung_erinnern"] = bool(neu.get("beratung_erinnern"))
        if neu["eigene_email"] and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", neu["eigene_email"]):
            raise ValueError("Eigene E-Mail-Adresse ist ungültig")
        neu["rezept_aktiv"] = bool(neu.get("rezept_aktiv"))
        neu["termin_vorabend_aktiv"] = bool(neu.get("termin_vorabend_aktiv"))
        for f in ("ausschlafen_aktiv", "ausschlafen_sonntag", "ausschlafen_feiertag", "ausschlafen_samstag"):
            neu[f] = bool(neu.get(f))
        neu["kalender_aktiv"] = bool(neu.get("kalender_aktiv"))
        neu["kalender_ssl"] = bool(neu.get("kalender_ssl"))
        neu["kalender_name"] = str(neu.get("kalender_name") or "")[:80]
        if neu["kalender_url"] and not re.match(r"^https?://[^\s/]+", neu["kalender_url"]):
            raise ValueError("Kalender-Adresse bitte mit http:// oder https://")
        if neu["kalender_aktiv"] and not neu["kalender_url"]:
            raise ValueError("Bitte zuerst „Kalender suchen“ und einen Kalender auswählen")
        if neu.get("bundesland") not in feiertage.BUNDESLAENDER:
            raise ValueError("Ungültiges Bundesland")
        if int(neu.get("rezept_vorlauf_tage") or 10) < int(neu.get("rezept_ab_tage") or 7):
            raise ValueError("„Mit anfordern, was ausläuft in“ muss mindestens so lang sein wie „Anfordern ab“")
        neu["geburtsdatum"] = bmp.geburtsdatum_pruefen(neu.get("geburtsdatum"))
        neu["erinnerung_ton"] = neu.get("erinnerung_ton") or "default"
        if not re.fullmatch(r"[\w .()+-]{1,120}", neu["erinnerung_ton"]):
            raise ValueError("Ton: bitte nur den Dateinamen, z. B. default")
        neu["kritisch_ton"] = neu.get("kritisch_ton") or "default"
        if not re.fullmatch(r"[\w .()+-]{1,120}", neu["kritisch_ton"]):
            raise ValueError("Ton: bitte nur den Dateinamen, z. B. default oder Alarm.caf")
        # mehrere Geräte möglich – als Liste oder durch Komma getrennt; gespeichert als „a,b“
        ziele = neu["benachrichtigen"]
        ziele = ziele if isinstance(ziele, list) else str(ziele or "").split(",")
        ziele = list(dict.fromkeys(z.strip() for z in ziele if z and z.strip()))
        if any(not z.startswith("notify.") for z in ziele):
            raise ValueError("Ungültiger Benachrichtigungsdienst")
        neu["benachrichtigen"] = ",".join(ziele)
        if any(not k.startswith("notify.") for k in neu["kontakte"]):
            raise ValueError("Ungültiger Kontakt")
        if any(not m.startswith("media_player.") for m in neu["durchsage_lautsprecher"]):
            raise ValueError("Ungültiger Lautsprecher")
        if neu["whatsapp_ich"] and not _wa_gueltig(neu["whatsapp_ich"]):
            raise ValueError("Eigene WhatsApp-Nummer bitte international, z. B. +49171…")
        if neu["anruf_modus"] not in ("aus", "ha_sip", "skript"):
            raise ValueError("Ungültiger Anruf-Modus")
        for f in UHRZEIT_FELDER:
            if not UHRZEIT.match(neu[f]):
                raise ValueError(f"{f}: Uhrzeit bitte als HH:MM")
        del neu["name"]
        alt = self.konfig(pers)
        self.db.person_speichern(pers, name=name, einstellungen=neu)
        if any(alt.get(k) != neu.get(k) for k in AUSSCHLAF_FELDER):
            # Ausschlafen geändert: noch nicht fällige Einnahmen heute neu anlegen
            jetzt = self.jetzt()
            self.db.ausfuehren("DELETE FROM einnahmen WHERE person_id = ? AND status = 'offen' AND stufe = 0 "
                               "AND plan_id IS NOT NULL AND geplant > ? AND geplant < ?",
                               pers, self.text(jetzt)[:16], (jetzt.date() + timedelta(days=1)).isoformat())
            self.einnahmen_erzeugen(jetzt)
        self.ha._zustaende_cache.clear()
        _LOGGER.info("Einstellungen von %s gespeichert", name)
        if any(alt.get(k) != neu.get(k) for k in KALENDER_FELDER):
            if alt.get("kalender_url") != neu.get("kalender_url"):
                self.kalender_status.pop(pers, None)
            self.kalender_anstossen(pers)
        return {**self.einstellungen(pers), "name": name}

    async def auswahllisten(self):
        """Notify-Dienste, Lautsprecher, Personen und TTS-Dienste aus Home Assistant."""
        zustaende = await self.ha.zustaende()
        namen = {z["entity_id"]: z.get("attributes", {}).get("friendly_name") or z["entity_id"]
                 for z in zustaende}

        sonos = set()
        try:
            # Kompakte Liste (ei = entity_id, pl = platform, lb = labels) – das volle
            # Register kann viele MB groß sein.
            antwort = await self.ha.ws_befehl("config/entity_registry/list_for_display")
            eintraege = antwort.get("entities", []) if isinstance(antwort, dict) else antwort or []
            for e in eintraege:
                eid = e.get("ei") or e.get("entity_id")
                plattform = e.get("pl") or e.get("platform")
                labels = [str(x).lower() for x in (e.get("lb") or e.get("labels") or [])]
                if eid and (plattform == "sonos" or "sonos" in labels):
                    sonos.add(eid)
        except Exception as e:
            _LOGGER.warning("Entitätsregister nicht lesbar (Sonos-Erkennung): %s", e)

        lautsprecher = sorted(
            ({"id": eid, "name": namen[eid], "sonos": eid in sonos}
             for eid in namen if eid.startswith("media_player.")),
            key=lambda x: (not x["sonos"], x["name"].lower()))

        notify = []
        whatsapp = False
        skripte = sorted(({"id": e, "name": n} for e, n in namen.items()
                          if e.startswith("script.")), key=lambda x: x["name"].lower())
        for domain in await self.ha.dienste():
            if domain.get("domain") == "whatsapp":
                whatsapp = "send_message" in (domain.get("services") or {})
            if domain.get("domain") != "notify":
                continue
            for dienst in sorted(domain.get("services") or {}):
                if dienst in ("notify", "persistent_notification", "send_message"):
                    continue
                notify.append({"id": f"notify.{dienst}", "name": _notify_name(dienst),
                               "app": dienst.startswith("mobile_app_")})
        notify.sort(key=lambda x: (not x["app"], x["name"].lower()))

        konten = []
        if whatsapp:
            try:
                for e in await self.ha.ws_befehl("config_entries/get", domain="whatsapp"):
                    konten.append({"id": e.get("entry_id"), "name": e.get("title") or e.get("entry_id"),
                                   "aktiv": e.get("state") == "loaded"})
            except Exception as e:
                _LOGGER.warning("WhatsApp-Konten nicht lesbar: %s", e)

        return {
            "notify": notify,
            "whatsapp": whatsapp,
            "whatsapp_konten": konten,
            "lautsprecher": lautsprecher,
            "skripte": skripte,
            "personen": sorted(({"id": e, "name": n} for e, n in namen.items()
                                if e.startswith("person.")), key=lambda x: x["name"].lower()),
            "tts": sorted(({"id": e, "name": n} for e, n in namen.items()
                           if e.startswith("tts.")), key=lambda x: x["name"].lower()),
            "zonen": sorted(({"id": e, "name": n} for e, n in namen.items()
                             if e.startswith("zone.") and e != "zone.home"), key=lambda x: x["name"].lower()),
        }

    # --- Zeit -------------------------------------------------------------

    def jetzt(self):
        return datetime.now(self.tz).replace(microsecond=0)

    def text(self, dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%S")

    def lokal(self, text):
        return datetime.fromisoformat(text).replace(tzinfo=self.tz)

    @staticmethod
    def uhr(text):
        return text[11:16]

    # --- Einnahmen anlegen ------------------------------------------------

    def ausschlaftag(self, p, tag):
        """(Minuten, Grund), wenn an diesem Tag alles später genommen wird – sonst (0, None)."""
        if not p.get("ausschlafen_aktiv"):
            return 0, None
        name = feiertage.feiertag(tag, p.get("bundesland") or "NW") if p.get("ausschlafen_feiertag", True) else None
        if name:
            grund = name
        elif tag.weekday() == 6 and p.get("ausschlafen_sonntag", True):
            grund = "Sonntag"
        elif tag.weekday() == 5 and p.get("ausschlafen_samstag"):
            grund = "Samstag"
        else:
            return 0, None
        return int(p.get("ausschlafen_minuten") or 60), grund

    def einnahmen_erzeugen(self, jetzt):
        heute = jetzt.date()
        tag = str(heute.weekday())
        versatz = {}
        for eintrag in self.db.plan():
            if tag not in eintrag["wochentage"] or eintrag["person_id"] is None:
                continue
            pers = eintrag["person_id"]
            if pers not in versatz:
                try:
                    versatz[pers] = self.ausschlaftag(self.konfig(pers), heute)[0]
                except ValueError:
                    versatz[pers] = 0
            zeit = datetime.combine(heute, datetime.strptime(eintrag["uhrzeit"], "%H:%M").time())
            if versatz[pers]:
                # Ausschlafen: alles gleich weit nach hinten – höchstens bis 23:59, am selben Tag
                zeit = min(zeit + timedelta(minutes=versatz[pers]), datetime.combine(heute, datetime.max.time()))
            geplant = zeit.strftime("%Y-%m-%dT%H:%M")
            # Nur Einnahmen nach dem Anlegen/Ändern des Planeintrags erinnern
            if geplant + ":00" <= eintrag["erstellt"]:
                continue
            # schon angelegt (auch mit anderer Uhrzeit, z. B. vor dem Umschalten aufs Ausschlafen)?
            if self.db.eine("SELECT 1 FROM einnahmen WHERE plan_id = ? AND geplant >= ? AND geplant < ?",
                            eintrag["id"], heute.isoformat(), (heute + timedelta(days=1)).isoformat()):
                continue
            self.db.einnahme_anlegen(geplant, eintrag)

    # --- Texte ------------------------------------------------------------

    def _medikamentliste(self, zeilen):
        return [f"{menge_text(z['menge'], z['einheit'])} {z['name']}" for z in zeilen]

    def _essen_hinweise(self, zeilen):
        nachher = vorher = 0
        hinweise = []
        for z in zeilen:
            m = self.db.medikament(z["medikament_id"]) or {}
            nachher = max(nachher, int(m.get("essen_nachher_min") or 0))
            vorher = max(vorher, int(m.get("essen_vorher_min") or 0))
            if m.get("hinweis"):
                hinweise.append(f"{m['name']}: {m['hinweis']}")
        return vorher, nachher, hinweise

    def _mahlzeit_zeile(self, zeilen, ab=None):
        """„🍽️ Einnahme 30 Min. vor oder 1 Std. nach der Mahlzeit – nächste Mahlzeit ab 08:30“"""
        vorher, nachher, _ = self._essen_hinweise(zeilen)
        text = mahlzeit_text(vorher, nachher)
        if not text:
            return ""
        zeile = f"🍽️ Einnahme {text}"
        if nachher:
            ab = ab or self.jetzt()
            zeile += f" – nächste Mahlzeit ab {(ab + timedelta(minutes=nachher)).strftime('%H:%M')} Uhr"
        return zeile

    def _erinnerungstext(self, zeilen):
        teile = self._medikamentliste(zeilen)
        mahlzeit = self._mahlzeit_zeile(zeilen)
        if mahlzeit:
            teile.append(mahlzeit)
        _, _, hinweise = self._essen_hinweise(zeilen)
        teile.extend(hinweise)
        return "\n".join(teile)

    def _gesprochen(self, zeilen):
        liste = [f"{menge_gesprochen(z['menge'], z['einheit'])} {z['name']}" for z in zeilen]
        if len(liste) > 1:
            return ", ".join(liste[:-1]) + " und " + liste[-1]
        return liste[0]

    async def master_laden(self):
        """Master = Eigentümer der Home-Assistant-Installation (sieht und ändert alle Profile)."""
        try:
            benutzer = await self.ha.ws_befehl("config/auth/list")
            self.master_ids = {b["id"] for b in benutzer if b.get("is_owner")}
            self.master_bekannt = True
            _LOGGER.info("Master (HA-Eigentümer): %s", ", ".join(
                b.get("name") or b["id"] for b in benutzer if b.get("is_owner")) or "keiner")
        except Exception as e:
            _LOGGER.warning("HA-Eigentümer nicht ermittelbar (%s) – Master ist das erste Profil", e)
            self.master_bekannt = False

    def ist_master(self, uid, pers):
        if self.master_bekannt:
            return bool(uid) and uid in self.master_ids
        personen = self.db.personen()
        return bool(personen) and min(p["id"] for p in personen) == pers

    def app_url(self):
        """Volle Adresse der App in Home Assistant (für den QR-Code) – oder leer."""
        return f"{self.ha_url}/{self.addon_slug}" if self.ha_url else ""

    def _panel_url(self):
        # Seitenleisten-Eintrag des Add-ons: Pfad = Slug (z. B. /abc123_medikamente).
        return f"/{self.addon_slug}"

    def _titel(self, p, geplant, mehrere=None):
        """Titel der Erinnerung – mit Namen, wenn mehrere Personen eingerichtet sind."""
        if mehrere is None:
            mehrere = len(self.db.personen()) > 1
        z = self.db.eine("SELECT MAX(soll) AS soll FROM einnahmen WHERE geplant = ? AND person_id = ?",
                         geplant, p["id"])
        zeit = f"{self.uhr(z['soll'])} (statt {self.uhr(geplant)})" if z and z["soll"] else self.uhr(geplant)
        return f"💊 Medikamente {zeit}" + (f" – {p['name']}" if mehrere else "")

    # --- Mitteilungen -----------------------------------------------------

    def _notify_dienst(self, ziel):
        domain, _, dienst = ziel.partition(".")
        return dienst if domain == "notify" else ziel

    @staticmethod
    def _ton(p):
        return {"ton": p.get("kritisch_ton") or "default",
                "lautstaerke": p.get("kritisch_lautstaerke") or 100,
                "hinweiston": p.get("erinnerung_ton") or "default"}

    @staticmethod
    def _ziele(ziel):
        """„notify.a,notify.b“ (oder Liste) → [notify.a, notify.b]"""
        if isinstance(ziel, (list, tuple)):
            return [z for z in ziel if z]
        return [z.strip() for z in str(ziel or "").split(",") if z.strip()]

    async def push(self, ziel, titel, text, tag, aktionen=None, kritisch=False,
                   zeitkritisch=True, ton="default", lautstaerke=100, hinweiston="default",
                   lautlos=False):
        """Mitteilung an ein oder mehrere Geräte (z. B. iPhone und iPad)."""
        if not self._ziele(ziel):
            _LOGGER.warning("Keine Mitteilung gesendet – kein Benachrichtigungsdienst gewählt (%s)",
                            titel)
            return False
        daten = {"tag": tag, "group": "medikamente", "url": self._panel_url(),
                 "clickAction": self._panel_url()}
        if aktionen:
            daten["actions"] = [{"action": a, "title": t} for a, t in aktionen]
        if kritisch:
            daten["push"] = {"sound": {"name": ton or "default", "critical": 1,
                                       "volume": round(max(10, min(100, int(lautstaerke or 100))) / 100, 2)},
                             "interruption-level": "critical"}
            daten["ttl"] = 0
            daten["priority"] = "high"
            daten["channel"] = "alarm_stream"
        elif lautlos:
            # ohne „sound“ erscheint sie lautlos auf dem Sperrbildschirm (auch im Fokus)
            daten["push"] = {"interruption-level": "time-sensitive"}
            daten["priority"] = "high"
        elif zeitkritisch:
            # Mit Ton: ohne „sound“ stellt iOS die Mitteilung lautlos zu – dann klingelt weder
            # das iPhone noch tippt die Apple Watch an.
            daten["push"] = {"sound": hinweiston or "default", "interruption-level": "time-sensitive"}
            daten["ttl"] = 0
            daten["priority"] = "high"
        else:
            daten["push"] = {"sound": "default"}
        ergebnisse = [await self.ha.dienst_sicher("notify", self._notify_dienst(z),
                                                  {"title": titel, "message": text, "data": daten})
                      for z in self._ziele(ziel)]
        return any(ergebnisse)

    async def push_loeschen(self, ziel, tag):
        for z in self._ziele(ziel):
            await self.ha.dienst_sicher("notify", self._notify_dienst(z),
                                        {"message": "clear_notification", "data": {"tag": tag}})

    def _aktionen(self, p, geplant, kontakt=False):
        k = f"{p['id']}_{geplant}"
        if kontakt:
            return [(f"MEDI_OKK_{k}", f"Für {p['name']} bestätigen")]
        return [(f"MEDI_OK_{k}", "✅ Genommen"),
                (f"MEDI_SPAETER_{k}", f"⏰ In {p['schlummern_minuten']} Min."),
                (f"MEDI_SKIP_{k}", "Auslassen")]

    # --- Eskalationsstufen ------------------------------------------------

    @staticmethod
    def _stufen(p):
        """Aktive Stufen einer Person als Liste (nummer, minuten)."""
        stufen = [(1, 0)]
        if p["stufe_kritisch_minuten"]:
            stufen.append((2, int(p["stufe_kritisch_minuten"])))
        if p["stufe_durchsage_minuten"] and p["durchsage_lautsprecher"] and p["tts_entity"]:
            stufen.append((3, int(p["stufe_durchsage_minuten"])))
        if p["stufe_anruf_minuten"] and p["anruf_modus"] != "aus":
            stufen.append((4, int(p["stufe_anruf_minuten"])))
        if p["stufe_kontakte_minuten"] and (p["kontakte"] or p["whatsapp_kontakte"]):
            stufen.append((5, int(p["stufe_kontakte_minuten"])))
        return stufen

    async def _stufe_ausfuehren(self, p, nr, geplant, zeilen):
        titel = self._titel(p, geplant)
        text = self._erinnerungstext(zeilen)
        tag = f"medi_{p['id']}_{geplant}"
        if nr == 1:
            await self.push(p["benachrichtigen"], titel, text, tag, self._aktionen(p, geplant),
                            **self._ton(p))
        elif nr == 2:
            await self.push(p["benachrichtigen"], titel, "Noch nicht bestätigt!\n" + text, tag,
                            self._aktionen(p, geplant), kritisch=True, **self._ton(p))
        elif nr == 3:
            await self._durchsage(p, geplant, zeilen)
        elif nr == 4:
            await self._anruf(p, geplant, zeilen)
        elif nr == 5:
            await self._kontakte(p, geplant, zeilen)
        if nr == int(p["whatsapp_ich_stufe"] or 0) and p["whatsapp_ich"]:
            await self._whatsapp_ich(p, geplant, zeilen)
        await self.ha.event_ausloesen("medikamente_erinnerung", {
            "person": p["name"], "geplant": geplant, "stufe": nr, "stufe_name": STUFEN[nr],
            "medikamente": self._medikamentliste(zeilen)})
        _LOGGER.info("%s, Einnahme %s: %s", p["name"], geplant, STUFEN[nr])

    async def _durchsage(self, p, geplant, zeilen):
        person = (p["person"] or "").strip()
        if p["durchsage_nur_zuhause"] and person:
            try:
                if (await self.ha.zustand(person)).get("state") != "home":
                    _LOGGER.info("Durchsage übersprungen – %s ist nicht zu Hause", person)
                    return
            except Exception as e:
                _LOGGER.warning("Zustand von %s nicht lesbar: %s", person, e)
        satz = (f"{p['name']}, es ist Zeit für deine Medikamente von "
                f"{self.uhr(geplant)} Uhr: {self._gesprochen(zeilen)}. "
                f"Bitte bestätige die Einnahme.")
        sprache = self.o.get("tts_sprache") or "de-DE"
        medium = (f"media-source://tts/{p['tts_entity']}?message={quote(satz)}"
                  f"&language={quote(sprache)}")
        await self.ha.dienst_sicher("media_player", "play_media", {
            "entity_id": p["durchsage_lautsprecher"],
            "media_content_id": medium,
            "media_content_type": "music",
            "announce": True,
        })

    async def _anruf(self, p, geplant, zeilen):
        satz = (f"Hallo {p['name']}. Hier ist Home Assistant. Deine Medikamente von "
                f"{self.uhr(geplant)} Uhr sind noch nicht bestätigt: "
                f"{self._gesprochen(zeilen)}. Drücke die 1, wenn du sie genommen hast. "
                f"Drücke die 2, wenn ich dich in {p['schlummern_minuten']} "
                f"Minuten noch einmal erinnern soll.")
        if p["anruf_modus"] == "skript":
            skript = (p["anruf_skript"] or "").strip()
            if not skript:
                _LOGGER.error("Anruf: kein Skript eingetragen (%s)", p["name"])
                return
            await self.ha.dienst_sicher("script", "turn_on", {
                "entity_id": skript,
                "variables": {"nachricht": satz, "prioritaet": "critical",
                              "person": p["name"], "geplant": geplant,
                              "medikamente": self._medikamentliste(zeilen)}})
            return
        nummer = (p["anruf_nummer"] or "").strip()
        if not nummer:
            _LOGGER.error("Anruf: keine Nummer eingetragen (%s)", p["name"])
            return

        def stdin(aktion):
            return {"domain": "hassio", "service": "addon_stdin",
                    "service_data": {"addon": self.addon_slug,
                                     "input": {"aktion": aktion, "geplant": geplant,
                                               "person": p["id"], "quelle": "anruf"}}}

        await self.ha.dienst_sicher("hassio", "addon_stdin", {
            "addon": self.o.get("ha_sip_addon") or "c7744bff_ha-sip",
            "input": {
                "command": "dial",
                "number": nummer,
                "ring_timeout": 45,
                "menu": {
                    "message": satz,
                    "language": (self.o.get("tts_sprache") or "de-DE")[:2],
                    "timeout": 30,
                    "choices": {
                        "1": {"message": "Danke. Die Einnahme ist bestätigt. Tschüss.",
                              "action": stdin("genommen"), "post_action": "hangup"},
                        "2": {"message": "Alles klar, ich erinnere dich gleich noch einmal.",
                              "action": stdin("spaeter"), "post_action": "hangup"},
                    },
                },
            },
        })

    async def _kontakte(self, p, geplant, zeilen):
        minuten = int((self.jetzt() - self.lokal(geplant)).total_seconds() // 60)
        text = (f"{p['name']} hat die Medikamente von {self.uhr(geplant)} Uhr seit {minuten} Min. "
                f"nicht bestätigt:\n" + "\n".join(self._medikamentliste(zeilen)))
        for kontakt in p["kontakte"]:
            await self.push(kontakt, "⚠️ Medikamente nicht bestätigt", text,
                            f"medi_k_{p['id']}_{geplant}", self._aktionen(p, geplant, kontakt=True),
                            kritisch=True)
        for k in p["whatsapp_kontakte"]:
            anrede = f"Hallo {k['name']}, " if k.get("name") else ""
            await self.whatsapp(p, k["nummer"], f"⚠️ {anrede}{text}", geplant, rolle="kontakt",
                                hinweis="Antworte mit *genommen*, sobald die Medikamente "
                                        "genommen sind.",
                                knoepfe=[(f"MEDI_OKK_{p['id']}_{geplant}", "✅ Genommen")])

    # --- WhatsApp ---------------------------------------------------------

    async def whatsapp(self, p, nummer, text, geplant=None, rolle=None, hinweis="", knoepfe=None):
        """Sendet über die WhatsApp-Integration (FaserF/ha-whatsapp).
        Mit geplant/rolle wird gemerkt, dass von dieser Nummer eine Antwort kommen darf."""
        nummer = str(nummer).strip()
        if "@g.us" not in nummer:
            nummer = "+" + wa_nummer(nummer)      # „+49 171 …“ → „+49171…“
        konto = {"account": p["whatsapp_konto"]} if p.get("whatsapp_konto") else {}
        if knoepfe and p.get("whatsapp_knoepfe"):
            ok = await self.ha.dienst_sicher("whatsapp", "send_buttons", {
                **konto, "target": nummer, "message": text, "footer": "Medikamente",
                "buttons": [{"id": i, "displayText": t} for i, t in knoepfe]})
            if not ok:       # Knöpfe nicht unterstützt → normale Nachricht
                ok = await self.ha.dienst_sicher("whatsapp", "send_message", {
                    **konto, "target": nummer, "message": text + (f"\n\n{hinweis}" if hinweis else "")})
        else:
            ok = await self.ha.dienst_sicher("whatsapp", "send_message", {
                **konto, "target": nummer, "message": text + (f"\n\n{hinweis}" if hinweis else "")})
        if ok and geplant and rolle:
            self._wa_wartet.setdefault(wa_nummer(nummer), {})[p["id"]] = {
                "geplant": geplant, "rolle": rolle, "ziel": nummer, "zeit": self.jetzt()}
        return ok

    async def _whatsapp_ich(self, p, geplant, zeilen):
        mahlzeit = self._mahlzeit_zeile(zeilen)
        text = (f"💊 *Medikamente {self.uhr(geplant)} Uhr*\n"
                + "\n".join(self._medikamentliste(zeilen))
                + (f"\n{mahlzeit}" if mahlzeit else ""))
        k = f"{p['id']}_{geplant}"
        await self.whatsapp(p, p["whatsapp_ich"], text, geplant, rolle="ich",
                            hinweis="Antworte mit *genommen* oder *später*.",
                            knoepfe=[(f"MEDI_OK_{k}", "✅ Genommen"),
                                     (f"MEDI_SPAETER_{k}", "⏰ Später")])

    async def _whatsapp_kontakte_info(self, p, text):
        for k in p["whatsapp_kontakte"]:
            await self.whatsapp(p, k["nummer"], text)

    async def whatsapp_antwort(self, daten):
        """Antwort aus whatsapp_message_received auswerten."""
        nummer = wa_nummer(daten.get("from"))
        wartend = self._wa_wartet.get(nummer) or {}
        jetzt = self.jetzt()
        for pers in [k for k, w in wartend.items()
                     if jetzt - w["zeit"] > timedelta(hours=WA_FENSTER_STUNDEN)]:
            wartend.pop(pers)
        if not wartend:
            return
        befehl = None
        pers, wartet = max(wartend.items(), key=lambda x: x[1]["zeit"])   # jüngste Erinnerung
        geplant = wartet["geplant"]
        knopf = str(daten.get("buttonId") or daten.get("selectedId") or "")
        m = AKTION.match(knopf)
        if m:
            art, k_pers, k_geplant = m.groups()
            befehl = "genommen" if art in ("OK", "OKK") else "spaeter" if art == "SPAETER" else None
            if k_pers and int(k_pers) in wartend:
                pers, wartet = int(k_pers), wartend[int(k_pers)]
            geplant = k_geplant
        else:
            inhalt = re.sub(r"[^\wäöüß]", " ", str(daten.get("content") or "").lower()).split()
            if len(inhalt) <= 3:
                if WA_GENOMMEN & set(inhalt):
                    befehl = "genommen"
                elif WA_SPAETER & set(inhalt) and wartet["rolle"] == "ich":
                    befehl = "spaeter"
        if not befehl:
            return
        p = self.konfig(pers)
        if not self.db.termin_offen(pers, geplant):
            await self.whatsapp(p, wartet["ziel"], f"Die Medikamente von {self.uhr(geplant)} Uhr "
                                                   f"sind bereits erledigt.")
            wartend.pop(pers, None)
            return
        quelle = "whatsapp" if wartet["rolle"] == "ich" else "kontakt"
        if befehl == "genommen":
            await self.genommen(pers, geplant, quelle)
            await self.whatsapp(p, wartet["ziel"], f"✅ Bestätigt: Medikamente von {p['name']}, "
                                                   f"{self.uhr(geplant)} Uhr.")
            for w in self._wa_wartet.values():
                if w.get(pers, {}).get("geplant") == geplant:
                    w.pop(pers, None)
        else:
            await self.spaeter(pers, geplant, quelle)
            await self.whatsapp(p, wartet["ziel"], f"⏰ Ok, ich erinnere in "
                                                   f"{p['schlummern_minuten']} Min. noch einmal.")

    # --- Takt -------------------------------------------------------------

    async def takt(self):
        while True:
            try:
                async with self.sperre:
                    await self._takt_einmal()
            except Exception:
                _LOGGER.exception("Fehler im Takt")
            await asyncio.sleep(TAKT_SEKUNDEN)

    async def _takt_einmal(self):
        jetzt = self.jetzt()
        jetzt_t = self.text(jetzt)
        self.einnahmen_erzeugen(jetzt)
        konfig = {p["id"]: p for p in self.alle_konfig()}

        for p in konfig.values():
            await self._vorab(p, jetzt)
            # neu angelegte Einnahmen (Mitternacht, Planänderung) nach einer Mahlzeit verschieben
            await self._soll_anpassen(p, jetzt)
            await self._ankuendigen(p, jetzt)

        # Fällige, offene Einnahmen je Person und Zeitpunkt eskalieren
        gruppen = {}
        for z in self.db.offene_bis(jetzt_t):
            gruppen.setdefault((z["person_id"], z["geplant"]), []).append(z)
        for (pers, geplant), zeilen in gruppen.items():
            if pers in konfig:
                await self._eskalieren(konfig[pers], jetzt, geplant, zeilen)

        for t in self.db.faellige_termine(jetzt_t):
            self.db.termin_erledigt(t["id"])
            p = konfig.get(t["person_id"])
            if p and self.lokal(t["zeit"]) > jetzt - timedelta(minutes=30):
                await self.push(p["benachrichtigen"], t["titel"], t["text"],
                                f"medi_termin_{t['id']}", zeitkritisch=False)

        for p in konfig.values():
            await self._beratung_pruefen(p, jetzt)
            await self._arztbesuch_pruefen(p, jetzt)
            await self._arzttermine_pruefen(p, jetzt)
            if p.get("kalender_aktiv") and jetzt.minute % 15 == 7:
                self.kalender_anstossen(p["id"])
            await self._vorrat_pruefen(p, jetzt)
            await self._rezepte_pruefen(p, jetzt)
            await self._tagebuch_abfragen(p, jetzt)
        if jetzt.hour == 3 and jetzt.minute == 0:
            self.db.aufraeumen(self.text(jetzt - timedelta(days=14)))
        await self.sensoren(jetzt)

    async def _eskalieren(self, p, jetzt, geplant, zeilen):
        # Nach einer Mahlzeit verschoben: alles zählt ab der neuen Zeit
        soll = self.lokal(max(z["soll"] or geplant for z in zeilen))
        # Nach der Höchstdauer als verpasst abschließen
        if jetzt - soll >= timedelta(minutes=int(p["verpasst_nach_minuten"])):
            await self._verpasst(p, geplant, zeilen)
            return

        start = max(soll, self.lokal(max(z["start"] or geplant for z in zeilen)))
        if jetzt < start:
            return                      # „Später“ läuft noch
        vergangen = (jetzt - start).total_seconds() / 60
        stufe = min(z["stufe"] for z in zeilen)
        neu = [nr for nr, minuten in self._stufen(p) if nr > stufe and vergangen >= minuten]
        jetzt_t = self.text(jetzt)
        for nr in neu:
            await self._stufe_ausfuehren(p, nr, geplant, zeilen)
        if neu:
            self.db.ausfuehren("UPDATE einnahmen SET stufe = ?, letzte_meldung = ? "
                               "WHERE geplant = ? AND person_id = ? AND status = 'offen'",
                               max(neu), jetzt_t, geplant, p["id"])
            return

        # Erinnerung wiederholen, solange nichts bestätigt ist
        wdh = int(p["wiederholen_minuten"] or 0)
        letzte = max((z["letzte_meldung"] for z in zeilen if z["letzte_meldung"]), default=None)
        if wdh and letzte and jetzt - self.lokal(letzte) >= timedelta(minutes=wdh):
            kritisch = stufe >= 2
            text = self._erinnerungstext(zeilen)
            if kritisch:
                text = "Noch nicht bestätigt!\n" + text
            await self.push(p["benachrichtigen"], self._titel(p, geplant), text,
                            f"medi_{p['id']}_{geplant}", self._aktionen(p, geplant),
                            kritisch=kritisch, **self._ton(p))
            self.db.ausfuehren("UPDATE einnahmen SET letzte_meldung = ? "
                               "WHERE geplant = ? AND person_id = ? AND status = 'offen'",
                               jetzt_t, geplant, p["id"])

    async def _verpasst(self, p, geplant, zeilen):
        self.db.ausfuehren("UPDATE einnahmen SET status = 'verpasst' "
                           "WHERE geplant = ? AND person_id = ? AND status = 'offen'",
                           geplant, p["id"])
        await self._mitteilungen_loeschen(p, geplant, zeilen)
        await self.push(p["benachrichtigen"],
                        self._titel(p, geplant).replace("💊 ", "") + " verpasst",
                        "Nicht bestätigt – als verpasst eingetragen. Bei Unsicherheit, ob "
                        "nachgenommen werden soll, bitte an den ärztlichen Plan halten.\n"
                        + "\n".join(self._medikamentliste(zeilen)),
                        f"medi_{p['id']}_{geplant}", zeitkritisch=False)
        if max(z["stufe"] for z in zeilen) >= 5:
            await self._whatsapp_kontakte_info(
                p, f"❌ {p['name']}: Medikamente von {self.uhr(geplant)} Uhr wurden nicht "
                   f"bestätigt und sind als verpasst eingetragen.")
        await self.ha.event_ausloesen("medikamente_verpasst", {
            "person": p["name"], "geplant": geplant, "medikamente": self._medikamentliste(zeilen)})
        _LOGGER.warning("%s: Einnahme %s als verpasst eingetragen", p["name"], geplant)

    async def _mitteilungen_loeschen(self, p, geplant, zeilen):
        await self.push_loeschen(p["benachrichtigen"], f"medi_{p['id']}_{geplant}")
        if max(z["stufe"] for z in zeilen) >= 5:
            for kontakt in p["kontakte"]:
                await self.push_loeschen(kontakt, f"medi_k_{p['id']}_{geplant}")

    async def _ankuendigen(self, p, jetzt):
        """Ein paar Minuten vor der Einnahme lautlos auf den Sperrbildschirm.

        Gleicher Tag wie die Erinnerung – die ersetzt die Ankündigung dann einfach.
        """
        minuten = int(p.get("ankuendigung_minuten") or 0)
        if not minuten:
            return
        gruppen = {}
        for z in self.db.alle("SELECT * FROM einnahmen WHERE status = 'offen' AND person_id = ? "
                              "AND COALESCE(soll, geplant) > ? AND COALESCE(soll, geplant) <= ?",
                              p["id"], self.text(jetzt), self.text(jetzt + timedelta(minutes=minuten))):
            gruppen.setdefault(z["geplant"], []).append(z)
        for geplant, zeilen in gruppen.items():
            soll = max(z["soll"] or geplant for z in zeilen)
            schluessel = f"p{p['id']}_ankuendigung_{geplant}_{soll}"
            if self.db.schon_gesendet(schluessel) or max(z["stufe"] for z in zeilen):
                continue
            self.db.als_gesendet(schluessel, self.text(jetzt))
            await self.push(p["benachrichtigen"], self._titel(p, geplant).replace("💊", "⏳", 1),
                            f"Gleich dran (um {self.uhr(soll)} Uhr):\n" + self._erinnerungstext(zeilen),
                            f"medi_{p['id']}_{geplant}", self._aktionen(p, geplant), lautlos=True)

    async def _vorab(self, p, jetzt):
        """Hinweis vor der Einnahme, ab wann nichts mehr gegessen werden soll."""
        if not p["vorab_erinnerung"]:
            return
        bis = self.text(jetzt + timedelta(hours=3))
        gruppen = {}
        for z in self.db.alle("SELECT * FROM einnahmen WHERE status = 'offen' AND person_id = ? "
                              "AND geplant > ? AND geplant <= ?", p["id"], self.text(jetzt), bis):
            gruppen.setdefault(z["geplant"], []).append(z)
        for geplant, zeilen in gruppen.items():
            vorher, _, _ = self._essen_hinweise(zeilen)
            if not vorher:
                continue
            zeitpunkt = self.lokal(geplant) - timedelta(minutes=vorher)
            schluessel = f"p{p['id']}_vorab_{geplant}"
            if zeitpunkt <= jetzt < zeitpunkt + timedelta(minutes=10) \
                    and not self.db.schon_gesendet(schluessel):
                self.db.als_gesendet(schluessel, self.text(jetzt))
                await self.push(p["benachrichtigen"], "🍽️ Jetzt nichts mehr essen",
                                f"Um {self.uhr(geplant)} Uhr sind die Medikamente dran – Einnahme "
                                f"{mahlzeit_text(vorher, 0)}:\n"
                                + "\n".join(self._medikamentliste(zeilen)),
                                f"medi_vorab_{p['id']}_{geplant}",
                                [(f"MEDI_ESSEN_{p['id']}", "🍽️ Habe gerade gegessen")],
                                zeitkritisch=False)

    # --- Bestätigen -------------------------------------------------------

    async def genommen(self, pers, geplant=None, quelle="web"):
        """Bestätigt die Einnahme zu einem Zeitpunkt – ohne Angabe alle fälligen."""
        async with self.sperre:
            p = self.konfig(pers)
            jetzt = self.jetzt()
            jetzt_t = self.text(jetzt)
            if geplant:
                zeilen = self.db.termin_offen(pers, geplant)
            else:
                # alles Fällige plus das, was in den nächsten 30 Minuten ansteht –
                # außer Einnahmen, die wegen einer Mahlzeit verschoben sind
                zeilen = [z for z in self.db.offene_bis(self.text(jetzt + timedelta(minutes=30)), pers)
                          if not z["soll"] or z["soll"] <= jetzt_t]
            if not zeilen:
                return 0
            gruppen = {}
            for z in zeilen:
                gruppen.setdefault(z["geplant"], []).append(z)
            for g, gz in gruppen.items():
                for z in gz:
                    self.db.ausfuehren("UPDATE einnahmen SET status = 'genommen', zeitpunkt = ?, "
                                       "quelle = ? WHERE id = ?", jetzt_t, quelle, z["id"])
                    self.db.vorrat_aendern(z["medikament_id"], -float(z["menge"]))
                await self._mitteilungen_loeschen(p, g, gz)
                _, nachher, _ = self._essen_hinweise(gz)
                if nachher:
                    self.db.termin_anlegen(pers, self.text(jetzt + timedelta(minutes=nachher)),
                                           "essen", "🍽️ Essen wieder möglich",
                                           f"Die Medikamente von {self.uhr(g)} Uhr hast du vor "
                                           f"{nachher} Min. genommen.")
                if max(z["stufe"] for z in gz) >= 5:
                    for kontakt in p["kontakte"]:
                        await self.push(kontakt, "✅ Medikamente genommen",
                                        f"{p['name']}: Medikamente von {self.uhr(g)} Uhr bestätigt.",
                                        f"medi_k_ok_{pers}_{g}", zeitkritisch=False)
                    if quelle != "kontakt":
                        await self._whatsapp_kontakte_info(
                            p, f"✅ {p['name']}: Medikamente von {self.uhr(g)} Uhr bestätigt.")
                await self.ha.event_ausloesen("medikamente_genommen", {
                    "person": p["name"], "geplant": g, "quelle": quelle,
                    "verspaetung_minuten": int((jetzt - self.lokal(g)).total_seconds() // 60),
                    "medikamente": self._medikamentliste(gz)})
                _LOGGER.info("%s: Einnahme %s bestätigt (%s)", p["name"], g, quelle)
            await self.sensoren(jetzt, erzwingen=True)
            return len(zeilen)

    async def einzeln(self, pers, einnahme_id, status, quelle="web"):
        """Status einer einzelnen Einnahme setzen (genommen / ausgelassen / offen)."""
        async with self.sperre:
            z = self.db.einnahme(einnahme_id, pers)
            if not z:
                raise ValueError("Einnahme nicht gefunden")
            p = self.konfig(pers)
            jetzt = self.jetzt()
            alt = z["status"]
            if status == alt:
                return
            if alt == "genommen":
                self.db.vorrat_aendern(z["medikament_id"], float(z["menge"]))
            if status == "genommen":
                self.db.vorrat_aendern(z["medikament_id"], -float(z["menge"]))
            if status == "offen":
                # Wieder offen: Erinnerung beginnt neu bei Stufe 1 statt sofort
                # mit der nächsten Eskalationsstufe weiterzumachen.
                self.db.ausfuehren("UPDATE einnahmen SET status = 'offen', zeitpunkt = NULL, "
                                   "quelle = ?, stufe = 0, letzte_meldung = NULL, start = ? "
                                   "WHERE id = ?", quelle, self.text(jetzt), einnahme_id)
            else:
                self.db.ausfuehren("UPDATE einnahmen SET status = ?, zeitpunkt = ?, quelle = ? "
                                   "WHERE id = ?", status, self.text(jetzt), quelle, einnahme_id)
            _LOGGER.info("%s: Einnahme %s (%s) → %s (%s)", p["name"], z["geplant"], z["name"],
                         status, quelle)
            if z["geplant"] and not self.db.termin_offen(pers, z["geplant"]):
                await self._mitteilungen_loeschen(p, z["geplant"], [z])
            await self.sensoren(jetzt, erzwingen=True)

    async def zeit_korrigieren(self, pers, einnahme_id, zeit, gruppe=False, quelle="web"):
        """Uhrzeit einer genommenen Einnahme nachträglich ändern (gruppe: alle genommenen
        Einnahmen derselben geplanten Zeit mit)."""
        async with self.sperre:
            z = self.db.einnahme(einnahme_id, pers)
            if not z or z["status"] != "genommen":
                raise ValueError("Nur genommene Einnahmen haben eine Uhrzeit")
            jetzt = self.jetzt()
            neu = self._zeit_pruefen(zeit, "Uhrzeit")[:16] + ":00"
            neu_dt = self.lokal(neu)
            if neu_dt > jetzt + timedelta(minutes=1):
                raise ValueError("Die Uhrzeit liegt in der Zukunft")
            bezug = self.lokal(z["geplant"]) if z["geplant"] else self.lokal(z["zeitpunkt"])
            if abs(neu_dt - bezug) > timedelta(hours=12):
                raise ValueError(f"Die Uhrzeit liegt zu weit von {self.uhr(z['geplant'] or z['zeitpunkt'])} Uhr entfernt")
            if gruppe and z["geplant"]:
                ids = [e["id"] for e in self.db.alle(
                    "SELECT id FROM einnahmen WHERE person_id = ? AND geplant = ? AND status = 'genommen'",
                    pers, z["geplant"])]
            else:
                ids = [einnahme_id]
            for i in ids:
                self.db.ausfuehren("UPDATE einnahmen SET zeitpunkt = ? WHERE id = ?", neu, i)
            p = self.konfig(pers)
            _LOGGER.info("%s: Einnahmezeit %s (%s) korrigiert: %s → %s (%d Einträge)", p["name"],
                         z["geplant"] or "zusätzlich", z["name"], self.uhr(z["zeitpunkt"]), self.uhr(neu), len(ids))
        await self.ha.event_ausloesen("medikamente_zeit_korrigiert", {
            "person": p["name"], "geplant": z["geplant"], "alt": z["zeitpunkt"], "neu": neu,
            "anzahl": len(ids), "quelle": quelle})
        await self.sensoren(jetzt, erzwingen=True)
        return len(ids)

    async def spaeter(self, pers, geplant=None, quelle="web"):
        async with self.sperre:
            p = self.konfig(pers)
            jetzt = self.jetzt()
            minuten = int(p["schlummern_minuten"])
            start = self.text(jetzt + timedelta(minutes=minuten))
            if geplant:
                zeilen = self.db.termin_offen(pers, geplant)
            else:
                zeilen = self.db.offene_bis(self.text(jetzt), pers)
            for g in {z["geplant"] for z in zeilen}:
                self.db.ausfuehren("UPDATE einnahmen SET start = ?, stufe = 0, "
                                   "letzte_meldung = NULL WHERE geplant = ? AND person_id = ? "
                                   "AND status = 'offen'", start, g, pers)
                await self._mitteilungen_loeschen(p, g, [z for z in zeilen if z["geplant"] == g])
                _LOGGER.info("%s: Einnahme %s später erinnern (%d Min., %s)",
                             p["name"], g, minuten, quelle)
            return len(zeilen)

    async def auslassen(self, pers, geplant, quelle="web"):
        async with self.sperre:
            p = self.konfig(pers)
            zeilen = self.db.termin_offen(pers, geplant)
            self.db.ausfuehren("UPDATE einnahmen SET status = 'ausgelassen', zeitpunkt = ?, "
                               "quelle = ? WHERE geplant = ? AND person_id = ? AND status = 'offen'",
                               self.text(self.jetzt()), quelle, geplant, pers)
            if zeilen:
                await self._mitteilungen_loeschen(p, geplant, zeilen)
                await self.ha.event_ausloesen("medikamente_ausgelassen", {
                    "person": p["name"], "geplant": geplant,
                    "medikamente": self._medikamentliste(zeilen)})
            return len(zeilen)

    async def zusaetzlich(self, pers, medikament_id, menge, notiz="", quelle="web"):
        """Einnahme außerhalb des Plans (z. B. Bedarfsdosis)."""
        m = self.db.medikament(medikament_id, pers)
        if not m:
            raise ValueError("Medikament nicht gefunden")
        p = self.konfig(pers)
        async with self.sperre:
            jetzt = self.text(self.jetzt())
            self.db.ausfuehren(
                "INSERT INTO einnahmen (geplant, plan_id, medikament_id, name, menge, einheit, "
                "status, zeitpunkt, quelle, person_id) "
                "VALUES (NULL, NULL, ?, ?, ?, ?, 'genommen', ?, ?, ?)",
                medikament_id, (m["name"] + " " + m["staerke"]).strip(), menge, m["einheit"],
                jetzt, quelle, pers)
            self.db.vorrat_aendern(medikament_id, -float(menge))
            if notiz:
                self.db.tagebuch_eintragen(pers, jetzt, "notiz", f"Zusätzlich {m['name']}: {notiz}")
        await self.ha.event_ausloesen("medikamente_genommen", {
            "person": p["name"], "geplant": None, "quelle": quelle, "zusaetzlich": True,
            "medikamente": [f"{menge_text(menge, m['einheit'])} {m['name']}"]})

    # --- Außerplanmäßig gegessen --------------------------------------------

    def _soll_berechnen(self, pers, jetzt):
        """Sollzeiten offener Einnahmen nach eingetragenen Mahlzeiten.

        Soll vor der Einnahme eine Weile nichts gegessen werden („vorher“), schiebt
        eine Mahlzeit in dieser Pause – oder nach der noch nicht genommenen
        Einnahme – sie auf Mahlzeit + Pause. Gibt {geplant: (alt, neu, zeilen)}.
        """
        von = jetzt - timedelta(hours=24)
        mahlzeiten = [self.lokal(m["zeit"]) for m in self.db.mahlzeiten(
            pers, self.text(von), self.text(jetzt + timedelta(minutes=2)))]
        gruppen = {}
        for z in self.db.alle("SELECT * FROM einnahmen WHERE person_id = ? AND status = 'offen' "
                              "AND geplant >= ?", pers, self.text(von)[:16]):
            gruppen.setdefault(z["geplant"], []).append(z)
        ergebnis = {}
        for geplant, zeilen in gruppen.items():
            vorher, _, _ = self._essen_hinweise(zeilen)
            soll = self.lokal(geplant)
            if vorher:
                pause = timedelta(minutes=vorher)
                for m in mahlzeiten:
                    if m > soll - pause:
                        soll = max(soll, m + pause)
            neu = None if soll == self.lokal(geplant) else self.text(soll)
            ergebnis[geplant] = (zeilen[0]["soll"], neu, zeilen)
        return ergebnis

    async def _soll_anpassen(self, p, jetzt):
        """Verschobene Zeiten speichern; laufende Erinnerungen beginnen neu."""
        geaendert = []
        for geplant, (alt, neu, zeilen) in sorted(self._soll_berechnen(p["id"], jetzt).items()):
            if alt == neu:
                continue
            self.db.ausfuehren("UPDATE einnahmen SET soll = ?, stufe = 0, letzte_meldung = NULL "
                               "WHERE geplant = ? AND person_id = ? AND status = 'offen'",
                               neu, geplant, p["id"])
            if any(z["stufe"] for z in zeilen):
                await self._mitteilungen_loeschen(p, geplant, zeilen)
            geaendert.append({"geplant": geplant, "soll": neu or geplant,
                              "medikamente": self._medikamentliste(zeilen)})
            _LOGGER.info("%s: Einnahme %s wegen Mahlzeit → %s", p["name"], geplant,
                         self.uhr(neu or geplant))
        return geaendert

    async def gegessen(self, pers, zeit=None, quelle="web"):
        """Außerplanmäßige Mahlzeit eintragen; betroffene Einnahmen rücken nach hinten."""
        async with self.sperre:
            p = self.konfig(pers)
            jetzt = self.jetzt()
            zeit = self._zeit_pruefen(zeit, "Uhrzeit")[:16] + ":00"
            if self.lokal(zeit) < jetzt - timedelta(hours=12):
                raise ValueError("Die Mahlzeit liegt zu weit zurück")
            mid = self.db.mahlzeit_eintragen(pers, zeit)
            geaendert = await self._soll_anpassen(p, jetzt)
        await self.ha.event_ausloesen("medikamente_gegessen", {
            "person": p["name"], "zeit": zeit, "quelle": quelle, "verschoben": geaendert})
        if quelle != "web":
            text = "\n".join(f"{self.uhr(g['geplant'])} → {self.uhr(g['soll'])} Uhr: "
                             + ", ".join(g["medikamente"]) for g in geaendert) \
                or "Keine Einnahme musste verschoben werden."
            await self.push(p["benachrichtigen"], f"🍽️ Gegessen um {self.uhr(zeit)} Uhr", text,
                            f"medi_essen_{pers}", zeitkritisch=False)
        await self.sensoren(jetzt, erzwingen=True)
        return {"id": mid, "zeit": zeit, "verschoben": geaendert}

    async def mahlzeit_loeschen(self, pers, mid):
        async with self.sperre:
            p = self.konfig(pers)
            jetzt = self.jetzt()
            if not self.db.mahlzeit_loeschen(pers, mid):
                raise ValueError("Mahlzeit nicht gefunden")
            geaendert = await self._soll_anpassen(p, jetzt)
        await self.sensoren(jetzt, erzwingen=True)
        return geaendert

    @staticmethod
    def _sturz_pruefen(zustand, umstand, verletzung):
        if zustand != "sturz":
            return "", ""
        umstand, verletzung = (umstand or "").strip(), (verletzung or "").strip()
        if umstand and umstand not in STURZ_UMSTAENDE:
            raise ValueError(f"Unbekannter Umstand: {umstand}")
        if verletzung and verletzung not in STURZ_VERLETZUNG:
            raise ValueError(f"Unbekannte Verletzung: {verletzung}")
        return umstand, verletzung

    async def tagebuch(self, pers, zustand, notiz="", quelle="web", zeit=None, umstand="", verletzung=""):
        """Befinden oder Ereignis (Sturz) eintragen – jetzt oder (zeit) nachträglich."""
        # Ältere Befehle/Automationen: „schlaf“ = eingeschlafen, „wach“ = aufgewacht
        if zustand in ("schlaf", "eingeschlafen"):
            return await self.schlaf(pers, "eingeschlafen", quelle=quelle)
        if zustand in ("wach", "aufgewacht"):
            return await self.schlaf(pers, "aufgewacht", quelle=quelle)
        if zustand not in ZUSTAENDE and zustand not in EREIGNISSE and zustand != "notiz":
            raise ValueError(f"Unbekannter Zustand: {zustand}")
        umstand, verletzung = self._sturz_pruefen(zustand, umstand, verletzung)
        p = self.konfig(pers)
        jetzt = self.jetzt()
        zeit_t = self._zeit_pruefen(zeit, "Zeit") if zeit else self.text(jetzt)
        nachtrag = self.lokal(zeit_t) < jetzt - timedelta(minutes=5)
        # Wer seine Beweglichkeit einträgt, ist wach – offenen Schlaf beenden (nicht beim Nachtragen)
        offen = self.db.schlaf_offen(pers)
        if offen and zustand in ZUSTAENDE and not nachtrag:
            self.db.ausfuehren("UPDATE schlaf SET bis = ? WHERE id = ?", self.text(jetzt), offen["id"])
        self.db.tagebuch_eintragen(pers, zeit_t, zustand, notiz, umstand, verletzung)
        daten = {"person": p["name"], "zustand": zustand, "notiz": notiz, "quelle": quelle,
                 "zeit": zeit_t, "nachgetragen": nachtrag}
        if zustand == "sturz":
            daten.update({"umstand": STURZ_UMSTAENDE.get(umstand, ""),
                          "verletzung": STURZ_VERLETZUNG.get(verletzung, ""), "verletzung_kurz": verletzung})
            _LOGGER.info("Sturz von %s eingetragen (%s)", p["name"], zeit_t)
        await self.ha.event_ausloesen("medikamente_tagebuch", daten)
        await self.push_loeschen(p["benachrichtigen"], f"medi_tagebuch_{pers}")
        await self.sensoren(jetzt, erzwingen=True)

    async def tagebuch_aendern(self, pers, tid, zeit, zustand, notiz, umstand="", verletzung=""):
        """Zeit, Zustand oder Notiz eines Tagebucheintrags korrigieren."""
        alt = self.db.eine("SELECT * FROM tagebuch WHERE id = ? AND person_id = ?", tid, pers)
        if not alt:
            raise ValueError("Eintrag nicht gefunden")
        zustand = zustand or alt["zustand"]
        if zustand not in ZUSTAENDE and zustand not in EREIGNISSE and zustand != "notiz":
            raise ValueError(f"Unbekannter Zustand: {zustand}")
        umstand, verletzung = self._sturz_pruefen(zustand, umstand, verletzung)
        zeit_t = self._zeit_pruefen(zeit, "Zeit") if zeit else alt["zeit"]
        if zustand == "notiz" and not notiz:
            raise ValueError("Eine Notiz braucht einen Text")
        self.db.ausfuehren("UPDATE tagebuch SET zeit = ?, zustand = ?, notiz = ?, umstand = ?, verletzung = ? "
                           "WHERE id = ?", zeit_t, zustand, notiz, umstand, verletzung, tid)
        await self.sensoren(self.jetzt(), erzwingen=True)

    # --- Schlaf -----------------------------------------------------------

    def _zeit_pruefen(self, text, name):
        """„YYYY-MM-DDTHH:MM[:SS]“ → normierter Text; nicht in der Zukunft."""
        if not text:
            return self.text(self.jetzt())
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?", str(text)):
            raise ValueError(f"{name}: ungültige Zeit")
        zeit = self.lokal(str(text)[:16])
        if zeit > self.jetzt() + timedelta(minutes=1):
            raise ValueError(f"{name} liegt in der Zukunft")
        return self.text(zeit)

    async def schlaf(self, pers, aktion, zeit=None, quelle="web"):
        """„eingeschlafen“ beginnt eine Schlafphase, „aufgewacht“ beendet die offene."""
        p = self.konfig(pers)
        zeit = self._zeit_pruefen(zeit, "Uhrzeit")
        offen = self.db.schlaf_offen(pers)
        if aktion == "eingeschlafen":
            if offen:
                raise ValueError(f"Schläft bereits seit {self.uhr(offen['von'])} Uhr")
            if self.db.schlaf_ueberschneidung(pers, zeit, None):
                raise ValueError("Überschneidet sich mit einer eingetragenen Schlafphase")
            self.db.ausfuehren("INSERT INTO schlaf (person_id, von) VALUES (?, ?)", pers, zeit)
            await self.push_loeschen(p["benachrichtigen"], f"medi_tagebuch_{pers}")
        elif aktion == "aufgewacht":
            if not offen:
                raise ValueError("Es ist keine Schlafphase offen")
            if zeit <= offen["von"]:
                raise ValueError(f"Aufwachen muss nach dem Einschlafen "
                                 f"({self.uhr(offen['von'])} Uhr) liegen")
            self.db.ausfuehren("UPDATE schlaf SET bis = ? WHERE id = ?", zeit, offen["id"])
        else:
            raise ValueError("Unbekannte Aktion")
        _LOGGER.info("%s: %s um %s (%s)", p["name"], aktion, zeit[:16], quelle)
        await self.ha.event_ausloesen("medikamente_schlaf", {
            "person": p["name"], "aktion": aktion, "zeit": zeit, "quelle": quelle})
        await self.sensoren(self.jetzt(), erzwingen=True)

    async def schlaf_aendern(self, pers, sid, von, bis):
        phase = self.db.schlaf_phase(pers, sid)
        if not phase:
            raise ValueError("Schlafphase nicht gefunden")
        von = self._zeit_pruefen(von, "Eingeschlafen")
        bis = self._zeit_pruefen(bis, "Aufgewacht") if bis else None
        if bis and bis <= von:
            raise ValueError("„Aufgewacht“ muss nach „Eingeschlafen“ liegen")
        if not bis and self.db.eine("SELECT 1 AS x FROM schlaf WHERE person_id = ? AND bis IS NULL "
                                    "AND id != ?", pers, sid):
            raise ValueError("Es ist schon eine andere Schlafphase offen")
        if self.db.schlaf_ueberschneidung(pers, von, bis, ohne_id=sid):
            raise ValueError("Überschneidet sich mit einer anderen Schlafphase")
        self.db.ausfuehren("UPDATE schlaf SET von = ?, bis = ? WHERE id = ?", von, bis, sid)
        await self.sensoren(self.jetzt(), erzwingen=True)

    # --- Zurücksetzen -----------------------------------------------------

    async def zuruecksetzen(self, pers, alles=False, vorrat_zurueck=True):
        """Löscht Einnahmen, Tagebuch und Merker einer Person (z. B. nach Tests).
        alles=True löscht zusätzlich ihre Medikamente und ihren Plan."""
        async with self.sperre:
            p = self.konfig(pers)
            jetzt = self.jetzt()
            gruppen = {}
            for z in self.db.offene_bis(self.text(jetzt), pers):
                gruppen.setdefault(z["geplant"], []).append(z)
            for g, zeilen in gruppen.items():
                await self._mitteilungen_loeschen(p, g, zeilen)
            if vorrat_zurueck and not alles:
                for z in self.db.alle("SELECT medikament_id, SUM(menge) AS summe FROM einnahmen "
                                      "WHERE status = 'genommen' AND person_id = ? "
                                      "GROUP BY medikament_id", pers):
                    self.db.vorrat_aendern(z["medikament_id"], float(z["summe"]))
            anzahl = self.db.person_zuruecksetzen(pers, alles, self.text(jetzt))
            for w in self._wa_wartet.values():
                w.pop(pers, None)
            self.ha._zustaende_cache.clear()
            _LOGGER.warning("%s: Daten zurückgesetzt (%s): %s", p["name"],
                            "alles" if alles else "Verlauf", anzahl)
        await self.sensoren(erzwingen=True)
        return anzahl

    # --- Ereignisse aus HA ------------------------------------------------

    def _person_aus_aktion(self, kennung):
        if kennung:
            return int(kennung)
        personen = self.db.personen()            # ältere Mitteilung ohne Person
        return personen[0]["id"] if personen else None

    async def ereignis(self, typ, daten):
        if typ == "whatsapp_message_received":
            await self.whatsapp_antwort(daten)
            return
        if typ != "mobile_app_notification_action":
            return
        aktion = str(daten.get("action") or "")
        m = AKTION.match(aktion)
        if m:
            art, kennung, geplant = m.groups()
            pers = self._person_aus_aktion(kennung)
            if pers is None or not self.db.person(pers):
                return
            if art in ("OK", "OKK"):
                await self.genommen(pers, geplant, "push" if art == "OK" else "kontakt")
            elif art == "SPAETER":
                await self.spaeter(pers, geplant, "push")
            elif art == "SKIP":
                await self.auslassen(pers, geplant, "push")
            return
        m = AKTION_APOTHEKE.match(aktion)
        if m:
            pers = int(m.group(2))
            if self.db.person(pers):
                if m.group(1) == "APO":
                    try:
                        await self.apotheke_pruefen_lassen(pers)
                    except Exception as e:
                        p = self.konfig(pers)
                        await self.push(p["benachrichtigen"], "⚠️ Plan nicht an die Apotheke geschickt", str(e),
                                        f"medi_apo_{pers}", zeitkritisch=False)
                else:
                    self.beratung_erledigt(pers)
            return
        m = AKTION_KARTE.match(aktion)
        if m:
            pers, aid = int(m.group(2)), int(m.group(3))
            arzt = self.db.arzt(aid, pers) if self.db.person(pers) else None
            if arzt and m.group(1) == "KARTEBEI":
                await self._karte_vermerken(self.konfig(pers), arzt)
            elif arzt:
                await self.karte_eingelesen(pers, aid, mitgenommen=m.group(1) == "KARTEMIT")
            return
        m = AKTION_ESSEN.match(aktion)
        if m:
            pers = int(m.group(1))
            if self.db.person(pers):
                await self.gegessen(pers, quelle="push")
            return
        m = AKTION_TAGEBUCH.match(aktion)
        if m:
            pers = self._person_aus_aktion(m.group(1))
            if pers is not None and self.db.person(pers):
                await self.tagebuch(pers, m.group(2), quelle="push")

    # --- Vorrat -----------------------------------------------------------

    def verbrauch_pro_tag(self, pers):
        verbrauch = {}
        for p in self.db.plan(pers):
            tage = len(set(p["wochentage"]) & set("0123456"))
            verbrauch[p["medikament_id"]] = verbrauch.get(p["medikament_id"], 0) \
                + float(p["menge"]) * tage / 7
        return verbrauch

    def vorrat_uebersicht(self, pers):
        verbrauch = self.verbrauch_pro_tag(pers)
        liste = []
        for m in self.db.medikamente(pers, nur_aktive=True):
            pro_tag = verbrauch.get(m["id"], 0)
            reichweite = None
            if m["vorrat"] is not None and pro_tag > 0:
                reichweite = round(float(m["vorrat"]) / pro_tag, 1)
            liste.append({**m, "pro_tag": round(pro_tag, 2), "reichweite": reichweite,
                          "leer_am": (self.jetzt().date() + timedelta(days=int(reichweite))).isoformat()
                          if reichweite is not None else None})
        return liste

    async def _vorrat_pruefen(self, p, jetzt):
        grenze = int(p["vorrat_warnung_tage"] or 0)
        if not grenze:
            return
        uhrzeit = p["vorrat_uhrzeit"] or "09:00"
        schluessel = f"p{p['id']}_vorrat_{jetzt.date().isoformat()}"
        if jetzt.strftime("%H:%M") < uhrzeit or self.db.schon_gesendet(schluessel):
            return
        reise = self.reise_lage(p["id"], jetzt.date(), max(grenze, int(p["rezept_vorlauf_tage"] or 10)))
        noetig = grenze if not reise["modus"] else max(grenze, reise["extra"] + REISE_RESERVE)
        knapp = [v for v in self.vorrat_uebersicht(p["id"])
                 if v["reichweite"] is not None
                 and (v["reichweite"] <= grenze or (reise["modus"] and v["reichweite"] < noetig))]
        self.db.als_gesendet(schluessel, self.text(jetzt))
        # Nur innerhalb einer Stunde nach der Uhrzeit melden (nicht nach Neustart am Abend)
        if not knapp or jetzt.strftime("%H:%M") > _plus_stunde(uhrzeit):
            return
        zeilen = [f"{v['name']} {v['staerke']}".strip()
                  + f": noch {zahl(v['vorrat'])} {einheit_plural(v['einheit'], v['vorrat'])}"
                  f" (≈ {int(v['reichweite'])} Tage)" for v in knapp]
        if reise["modus"] and any(v["reichweite"] > grenze for v in knapp):
            zeilen.append(f"🧳 Muss bis zum Urlaubsende am {self._datum(reise['bis'])} reichen"
                          f" (+{REISE_RESERVE} Tage Reserve)")
        await self.push(p["benachrichtigen"], "📦 Medikamente nachbestellen",
                        "\n".join(zeilen), f"medi_vorrat_{p['id']}", zeitkritisch=False)
        await self.ha.event_ausloesen("medikamente_vorrat_niedrig", {
            "person": p["name"],
            "medikamente": [{"name": v["name"], "vorrat": v["vorrat"],
                             "reichweite_tage": v["reichweite"]} for v in knapp]})

    # --- Rezepte beim Arzt anfordern -------------------------------------

    def urlaub_lage(self, arzt, heute, vorab_tage):
        """Urlaub des Arztes aus Sicht von heute.

        modus „im_urlaub“: Praxis gerade zu → an die Vertretung.
        modus „vorab“: Urlaub beginnt innerhalb von vorab_tage → jetzt schon für die ganze
        Urlaubszeit anfordern (extra = Tage bis Urlaubsende, kommt auf die Grenzen drauf).
        """
        for u in self.db.urlaube(arzt["id"], heute.isoformat()):
            von = datetime.strptime(u["von"], "%Y-%m-%d").date()
            bis = datetime.strptime(u["bis"], "%Y-%m-%d").date()
            if von <= heute <= bis:
                return {"modus": "im_urlaub", "von": u["von"], "bis": u["bis"], "extra": 0}
            if heute < von and (von - heute).days <= vorab_tage:
                return {"modus": "vorab", "von": u["von"], "bis": u["bis"], "extra": (bis - heute).days + 1}
        return {"modus": None, "extra": 0}

    def reise_lage(self, pers, heute, vorab_tage):
        """Eigener Urlaub aus Sicht von heute: beginnt er innerhalb von vorab_tage (oder läuft er
        schon), muss der Vorrat bis zum Ende reichen – extra = Tage bis zur Rückkehr."""
        for r in self.db.reisen(pers, heute.isoformat()):
            von = datetime.strptime(r["von"], "%Y-%m-%d").date()
            bis = datetime.strptime(r["bis"], "%Y-%m-%d").date()
            if von <= heute <= bis or (von - heute).days <= vorab_tage:
                return {"modus": "unterwegs" if von <= heute else "vorab", "von": r["von"], "bis": r["bis"],
                        "ziel": r["ziel"], "extra": (bis - heute).days + 1}
        return {"modus": None, "extra": 0}

    def reisen_check(self, pers, tage=30):
        """Kommende Urlaube mit Prüfung je Medikament: reicht der Vorrat bis zur Rückkehr,
        wie viel fehlt, wie viel mitnehmen (Bedarf der Reisetage plus REISE_RESERVE Tage).
        Geprüft wird erst ab „tage“ vor der Abreise – vorher kommt ohnehin noch Nachschub."""
        heute = self.jetzt().date()
        vorrat = [v for v in self.vorrat_uebersicht(pers) if v["pro_tag"] > 0]
        ergebnis = []
        for r in self.db.reisen(pers, heute.isoformat()):
            von = datetime.strptime(r["von"], "%Y-%m-%d").date()
            bis = datetime.strptime(r["bis"], "%Y-%m-%d").date()
            fern = (von - heute).days > tage
            meds = []
            for v in vorrat:
                ab = max(von, heute)
                mitnehmen = math.ceil(v["pro_tag"] * ((bis - ab).days + 1 + REISE_RESERVE) - 1e-9)
                eintrag = {"id": v["id"], "name": f"{v['name']} {v['staerke'] or ''}".strip(),
                           "einheit": v["einheit"], "mitnehmen": mitnehmen, "pro_tag": v["pro_tag"],
                           "leer_am": v["leer_am"], "angefordert_am": v.get("angefordert_am"),
                           "arzt_id": v.get("arzt_id"), "reicht": True, "fehlt": 0}
                if v["vorrat"] is not None and not fern:
                    bedarf = v["pro_tag"] * ((bis - heute).days + 1 + REISE_RESERVE)
                    if float(v["vorrat"]) < bedarf - 1e-9:
                        eintrag["reicht"] = False
                        eintrag["fehlt"] = math.ceil(bedarf - float(v["vorrat"]) - 1e-9)
                meds.append(eintrag)
            ergebnis.append({**r, "tage": (bis - von).days + 1, "laeuft": von <= heute, "fern": fern,
                             "pruefung_ab": (von - timedelta(days=tage)).isoformat(),
                             "noch_tage": (von - heute).days, "medikamente": meds,
                             "alles_ok": all(m["reicht"] for m in meds)})
        return ergebnis

    @staticmethod
    def quartal(datum):
        return (datum.year, (datum.month - 1) // 3 + 1)

    def karte_lage(self, arzt, heute):
        """Versichertenkarte in diesem Quartal schon eingelesen? (gesetzlich Versicherte:
        ohne Karte im Quartal stellt die Praxis meist kein Rezept aus)"""
        if not arzt.get("karte_noetig"):
            return {"ok": True, "noetig": False, "am": arzt.get("karte_am") or ""}
        am = arzt.get("karte_am") or ""
        ok = bool(am) and self.quartal(datetime.strptime(am, "%Y-%m-%d").date()) == self.quartal(heute)
        return {"ok": ok, "noetig": True, "am": am, "quartal": "Q{1}/{0}".format(*self.quartal(heute))}

    async def karte_eingelesen(self, pers, aid, datum=None, mitgenommen=False):
        """Karte eingelesen → offene Anforderung für diesen Arzt gleich verschicken –
        oder, wenn das Rezept gleich in der Praxis mitgenommen wurde, nur als erledigt merken."""
        heute = self.jetzt().date()
        self.db.karte_eingelesen(pers, aid, datum or heute.isoformat())
        _LOGGER.info("Versichertenkarte bei Arzt %s eingelesen (%s)%s", aid, datum or heute,
                     " – Rezept mitgenommen" if mitgenommen else "")
        p = self.konfig(pers)
        if mitgenommen:
            lage = self.rezept_lage(pers, p).get(aid, {"faellig": []})
            meds = [m for m in lage["faellig"] if not m.get("angefordert_am")]
            if meds:
                self.db.angefordert([m["id"] for m in meds], self.text(self.jetzt()))
                self.db.bestellung_merken(pers, aid, self.text(self.jetzt()), "in der Praxis", "",
                                          [f"{m['name']} {m['staerke'] or ''}".strip() for m in meds], True)
            return
        if p.get("rezept_aktiv") and mail.eingerichtet(self.o):
            await self._rezepte_pruefen(p, self.jetzt(), nur_arzt=aid, sofort=True)

    # --- Stammapotheke: Wechselwirkungen und Medikationsberatung ----------

    async def plan_pdf(self, pers, jetzt=None, ausnahme=False):
        """Aktueller Medikationsplan als PDF (wie unter Bericht).

        ausnahme: Fassung für Ausschlaftage – alle Uhrzeiten um die eingestellte Zeit später."""
        import medikationsplan
        p = self.konfig(pers)
        versatz = int(p.get("ausschlafen_minuten") or 60) if ausnahme and p.get("ausschlafen_aktiv") else 0
        jetzt = jetzt or self.jetzt().replace(tzinfo=None)
        try:     # HA-Adresse kann sich ändern – beim Erstellen frisch holen
            cfg = await self.ha.konfiguration()
            self.ha_url = (cfg.get("external_url") or cfg.get("internal_url") or "").rstrip("/")
        except Exception:
            pass
        pdf = medikationsplan.erstellen(VersetzterPlan(self.db, versatz) if versatz else self.db,
                                        pers, p["name"], jetzt, {
            "vorrat": {v["id"]: v for v in self.vorrat_uebersicht(pers)},
            "pzn": self.db.pzn_je_medikament(pers), "warnung_tage": p["vorrat_warnung_tage"],
            "app_url": self.app_url(), "vorname": p["name"], "nachname": p["nachname"],
            "geburtsdatum": p["geburtsdatum"],
            "ausschlafen": self.ausschlafen_text(p, fassung=bool(versatz)),
            "variante": self.ausschlaf_tage(p) if versatz else ""})
        return pdf, medikationsplan.dateiname(p["name"], jetzt, "sonn-feiertage" if versatz else "")

    @staticmethod
    def ausschlaf_tage(p):
        """„Sonn- und Feiertage“, „Samstage, Sonn- und Feiertage“ … – oder ''."""
        teile = ["Samstage"] if p.get("ausschlafen_samstag") else []
        if p.get("ausschlafen_sonntag") and p.get("ausschlafen_feiertag"):
            teile.append("Sonn- und Feiertage")
        else:
            teile += [t for t, an in (("Sonntage", p.get("ausschlafen_sonntag")),
                                      ("Feiertage", p.get("ausschlafen_feiertag"))) if an]
        if len(teile) > 1 and "Sonn- und" not in teile[-1]:
            return ", ".join(teile[:-1]) + " und " + teile[-1]
        return ", ".join(teile)

    def ausschlafen_text(self, p, fassung=False):
        """Satz für den Medikationsplan – normal: „An Sonn- und Feiertagen (…) alle Einnahmen 60 Min.
        später …“; fassung: „Gilt an Sonn- und Feiertagen (…): alle Zeiten 60 Min. später als …“."""
        if not p.get("ausschlafen_aktiv"):
            return ""
        tage = self.ausschlaf_tage(p)
        if not tage:
            return ""
        # Dativ: Samstage → Samstagen, Sonntage → Sonntagen, Feiertage → Feiertagen
        dativ = re.sub(r"(Samstage|Sonntage|Feiertage)\b", r"\1n", tage)
        land = feiertage.BUNDESLAENDER.get(p.get("bundesland") or "NW", "")
        wo = f" ({land})" if p.get("ausschlafen_feiertag") else ""
        minuten = int(p.get("ausschlafen_minuten") or 60)
        if fassung:
            return (f"Gilt an {dativ}{wo}: alle Zeiten {minuten} Min. später als im normalen Plan – "
                    "die Abstände bleiben gleich")
        return f"An {dativ}{wo} alle Einnahmen {minuten} Min. später – die Abstände bleiben gleich"

    def dauermedikamente(self, pers):
        geplant = {z["medikament_id"] for z in self.db.plan(pers)}
        return [m for m in self.db.medikamente(pers, nur_aktive=True) if m["id"] in geplant]

    def apotheke_mail(self, pers, neu_ids=None):
        p = self.konfig(pers)
        name = f"{p['name']} {p.get('nachname') or ''}".strip()
        geb = self._datum(p["geburtsdatum"]) if p.get("geburtsdatum") else ""
        meds = self.db.medikamente(pers, nur_aktive=True)
        neu = [m for m in meds if neu_ids and m["id"] in neu_ids]
        dauer = {m["id"] for m in self.dauermedikamente(pers)}

        def zeile(m):
            return f"• {m['name']} {m['staerke'] or ''}".rstrip() + ("" if m["id"] in dauer else " (bei Bedarf)")
        betreff = f"Bitte um Prüfung auf Wechselwirkungen – {name}" + (f", geb. {geb}" if geb else "")
        text = ("Guten Tag,\n\n"
                + (("ich bekomme neu: " + ", ".join(f"{m['name']} {m['staerke'] or ''}".strip() for m in neu)
                    + ".\n\n") if neu else "")
                + "anbei mein aktueller Medikationsplan. Könnten Sie bitte prüfen, ob es zwischen meinen "
                  "Medikamenten Wechselwirkungen gibt, auf die ich achten muss?"
                + (" Gern auch im Rahmen der erweiterten Medikationsberatung bei Polymedikation."
                   if len(dauer) >= 5 else "")
                + "\n\nMeine Medikamente:\n" + "\n".join(zeile(m) for m in meds)
                + "\n\nIm Plan ist ein Code im Format des bundeseinheitlichen Medikationsplans, den Sie "
                  "einscannen können.\n\nVielen Dank!\n\nMit freundlichen Grüßen\n" + name
                + (f"\ngeb. {geb}" if geb else "") + (f"\n{p['eigene_email']}" if p.get("eigene_email") else ""))
        return betreff, text

    async def apotheke_pruefen_lassen(self, pers, neu_ids=None, nur_vorschau=False):
        p = self.konfig(pers)
        an = (p.get("apotheke_email") or "").strip()
        betreff, text = self.apotheke_mail(pers, neu_ids)
        if nur_vorschau:
            return {"an": an, "betreff": betreff, "text": text, "kopie": p.get("eigene_email") or ""}
        if not an:
            raise ValueError("Für die Stammapotheke ist keine E-Mail-Adresse eingetragen")
        pdf, dateiname = await self.plan_pdf(pers)
        await mail.senden(self.o, [an], betreff, text, pdf, dateiname,
                          bcc=[p["eigene_email"]] if p.get("eigene_email") else None,
                          antwort_an=p.get("eigene_email") or None)
        _LOGGER.info("%s: Medikationsplan zur Prüfung an %s geschickt", p["name"], an)
        await self.push(p["benachrichtigen"], "📧 Plan an die Apotheke geschickt",
                        f"{p['apotheke_name'] or an} prüft auf Wechselwirkungen – die Antwort kommt an deine E-Mail.",
                        f"medi_apo_{pers}", zeitkritisch=False)
        return {"an": an}

    def beratung_erledigt(self, pers, datum=None):
        self.einstellungen_speichern(pers, {"beratung_am": datum or self.jetzt().date().isoformat()})

    async def _beratung_pruefen(self, p, jetzt):
        """Einmal im Jahr an die kostenlose Medikationsberatung (ab 5 Dauermedikamenten) erinnern."""
        if not p.get("beratung_erinnern") or jetzt.strftime("%H:%M") < (p["vorrat_uhrzeit"] or "09:00"):
            return
        if len(self.dauermedikamente(p["id"])) < 5:
            return
        if p.get("beratung_am"):
            letzte = datetime.strptime(p["beratung_am"], "%Y-%m-%d").date()
            if (jetzt.date() - letzte).days < 365:
                return
        schluessel = f"p{p['id']}_beratung_{jetzt.strftime('%Y-%m')}"     # höchstens einmal im Monat
        if self.db.schon_gesendet(schluessel):
            return
        self.db.als_gesendet(schluessel, self.text(jetzt))
        knoepfe = [(f"MEDI_BERATUNG_{p['id']}", "✅ Schon gemacht")]
        if p.get("apotheke_email"):
            knoepfe.insert(0, (f"MEDI_APO_{p['id']}", "📧 Plan an die Apotheke"))
        apo = ""
        if p.get("apotheke_name"):
            apo = "\n" + p["apotheke_name"] + (f", Tel. {p['apotheke_telefon']}" if p.get("apotheke_telefon") else "")
        await self.push(p["benachrichtigen"], "💊 Kostenlose Medikationsberatung",
                        f"Mit {len(self.dauermedikamente(p['id']))} Dauermedikamenten zahlt die Krankenkasse einmal "
                        "im Jahr eine Prüfung aller Medikamente auf Wechselwirkungen in der Apotheke "
                        "(„erweiterte Medikationsberatung bei Polymedikation“)." + apo,
                        f"medi_beratung_{p['id']}", knoepfe, zeitkritisch=False)

    ARZTBESUCH_MINUTEN = 2

    # --- Bewegung aus Apple Health -------------------------------------------

    async def gesundheit_annehmen(self, token, payload):
        """Daten von Health Auto Export übernehmen. Gibt (person, neu, gesamt) zurück."""
        pers = self.db.gesundheit_person(token) if token else None
        if not pers:
            raise PermissionError("Unbekannter Schlüssel")
        werte, unbekannt = gesundheit.auslesen(payload, self.tz)
        neu = self.db.gesundheit_speichern(pers, werte, self.text(self.jetzt()), ", ".join(unbekannt))
        _LOGGER.info("Apple Health für %s: %d Werte, davon %d neu%s", self.db.person(pers)["name"],
                     len(werte), neu, f" (nicht ausgewertet: {', '.join(unbekannt)[:200]})" if unbekannt else "")
        if neu:
            await self.sensoren(erzwingen=True)
        return pers, neu, len(werte)

    def bezugsmedikament(self, pers):
        """Standard für die Wirkkurve: das Medikament mit den meisten Einnahmezeiten am Tag."""
        zaehler = {}
        for e in self.db.plan(pers):
            zaehler[e["medikament_id"]] = zaehler.get(e["medikament_id"], 0) + 1
        return max(zaehler, key=lambda k: (zaehler[k], -k)) if zaehler else None

    def gesundheit_auswertung(self, pers, tage=30, medikament_id=None, bis=None):
        """Wirkkurve, Tagesprofil, On/Off-Vergleich und Verspätung für die letzten Tage."""
        bis = bis or self.jetzt()
        von = bis - timedelta(days=tage)
        von_t, bis_t = self.text(von), self.text(bis)
        messwerte = {}
        for z in self.db.gesundheit_werte(pers, von_t, bis_t):
            messwerte.setdefault(z["metrik"], []).append((datetime.fromisoformat(z["zeit"]), z["wert"]))
        medikament_id = medikament_id or self.bezugsmedikament(pers)
        med = self.db.medikament(medikament_id, pers) if medikament_id else None
        einnahmen, gruppen = [], []
        for e in self.db.einnahmen_zeitraum(pers, self.text(von - timedelta(hours=12)), bis_t):
            if e["status"] != "genommen" or not e["zeitpunkt"]:
                continue
            if medikament_id and e["medikament_id"] != medikament_id:
                continue
            genommen = datetime.fromisoformat(e["zeitpunkt"][:19])
            einnahmen.append(genommen)
            if e["geplant"]:
                gruppen.append((datetime.fromisoformat(e["geplant"][:16]), genommen))
        einnahmen = sorted(set(einnahmen))
        gang = {m: l for m, l in messwerte.items() if m in gesundheit.GANG}
        tagebuch = [{"zeit": datetime.fromisoformat(t["zeit"][:19]), "zustand": t["zustand"]}
                    for t in self.db.tagebuch(pers, von_t, bis_t) if t["zustand"] in ("on", "off", "dyskinesie")]
        return {
            "von": von_t, "bis": bis_t, "tage": tage,
            "medikament": {"id": med["id"], "name": f"{med['name']} {med['staerke'] or ''}".strip()} if med else None,
            "einnahmen": len(einnahmen),
            "metriken": {k: {"name": v[0], "einheit": v[1], "stellen": v[2], "hoeher_besser": v[3]}
                         for k, v in gesundheit.METRIKEN.items()},
            "kennzahlen": gesundheit.kennzahlen(messwerte),
            "wirkkurve": gesundheit.wirkkurve(gang, einnahmen),
            "tagesprofil": gesundheit.tagesprofil({m: l for m, l in messwerte.items()
                                                   if m in ("schritte", "gehtempo")}),
            "zustand": gesundheit.zustand_vergleich(gang, tagebuch),
            "tagebuch_eintraege": len(tagebuch),
            "verspaetung": gesundheit.verspaetung(gang, gruppen),
        }

    # --- Arzttermine --------------------------------------------------------

    def termin_hinweise(self, p, t, heute=None):
        """Was zum Termin wichtig ist: Ort, Notiz, nüchtern, Karte, Plan, fällige Rezepte."""
        heute = heute or self.jetzt().date()
        hinweise = []
        ort = t.get("ort") or t.get("arzt_adresse")
        if ort:
            hinweise.append(f"📍 {ort}")
        if t.get("nuechtern"):
            hinweise.append("🍽️ Nüchtern erscheinen")
        if t.get("arzt_id"):
            a = self.db.arzt(t["arzt_id"], p["id"])
            if a:
                k = self.karte_lage(a, datetime.strptime(t["beginn"][:10], "%Y-%m-%d").date())
                if k["noetig"] and not k["ok"]:
                    hinweise.append(f"💳 Versichertenkarte mitnehmen – in {k['quartal']} noch nicht eingelesen")
                faellig = self.rezept_lage(p["id"], p).get(a["id"], {}).get("faellig", [])
                if faellig:
                    hinweise.append("💊 Rezept gleich mitnehmen: "
                                    + ", ".join(f"{m['name']} {m['staerke'] or ''}".strip() for m in faellig))
        if t.get("plan_mit"):
            hinweise.append("📄 Medikationsplan mitnehmen")
        if t.get("notiz"):
            hinweise.append(f"📝 {t['notiz']}")
        if t.get("serie") and t.get("serie_anzahl", 0) > 1 and t.get("serie_nr") == t.get("serie_anzahl"):
            hinweise.append("🔁 Letzter Termin der Serie – an eine neue Verordnung denken")
        return hinweise

    # --- Kalender (CalDAV) ------------------------------------------------------

    def kalender_anstossen(self, pers):
        """Abgleich im Hintergrund – Änderungen an Terminen sollen nicht auf den Server warten."""
        aufgabe = asyncio.get_running_loop().create_task(self.kalender_abgleichen(pers))
        self._kalender_aufgaben.add(aufgabe)
        aufgabe.add_done_callback(self._kalender_aufgaben.discard)

    def _kalender_client(self, p, server=None, benutzer=None, passwort=None, ssl_pruefen=None):
        return kalender.CalDav(server or p.get("kalender_url"),
                               p.get("kalender_benutzer") if benutzer is None else benutzer,
                               passwort or p.get("kalender_passwort"),
                               p.get("kalender_ssl", True) if ssl_pruefen is None else ssl_pruefen)

    def kalender_ics(self, p, t):
        return kalender.ics(p["id"], {**t, "beginn_utc": self.lokal(t["beginn"]).astimezone(timezone.utc)},
                            "🩺 " + self.termin_wer(t),
                            [h for h in self.termin_hinweise(p, t) if not h.startswith("📍")],
                            int(p.get("kalender_alarm") or 0), self.jetzt())

    async def kalender_abgleichen(self, pers):
        """Termine ab 30 Tagen vor heute eintragen oder ändern, gelöschte im Kalender löschen.
        Wurde der Kalender gewechselt oder der Abgleich ausgeschaltet, wird im alten aufgeräumt."""
        sperre = self._kalender_laeuft.setdefault(pers, asyncio.Lock())
        async with sperre:
            p = self.konfig(pers)
            jetzt = self.jetzt()
            ziel = p.get("kalender_url") if p.get("kalender_aktiv") else ""
            bekannt = {z["termin_id"]: z for z in self.db.alle("SELECT * FROM kalender_sync WHERE person_id = ?", pers)}
            if not ziel and not bekannt:
                return self.kalender_status.get(pers)
            termine = {t["id"]: t for t in self.db.arzttermine(pers)} if ziel else {}
            ab = self.text(jetzt - timedelta(days=30))[:16]
            eingetragen = geloescht = 0
            fehler = []
            # 1. Weg damit: gelöschte Termine, Einträge im alten Kalender, alles beim Ausschalten
            for tid, z in bekannt.items():
                if tid in termine and z["kalender"] == ziel:
                    continue
                try:
                    k = self._kalender_client(p, server=z["kalender"])
                    await k.loeschen(z["kalender"], z["uid"])
                    self.db.ausfuehren("DELETE FROM kalender_sync WHERE person_id = ? AND termin_id = ?", pers, tid)
                    geloescht += 1
                except kalender.KalenderFehler as e:
                    fehler.append(str(e))
                    if not ziel:
                        break
            # 2. Eintragen oder ändern
            if ziel and not fehler:
                k = self._kalender_client(p)
                for tid, t in termine.items():
                    if t["beginn"] < ab:
                        continue
                    text = self.kalender_ics(p, t)
                    st = kalender.stand(text)
                    z = bekannt.get(tid)
                    if z and z["kalender"] == ziel and z["stand"] == st:
                        continue
                    try:
                        u = kalender.uid(pers, tid)
                        await k.ablegen(ziel, u, text)
                        self.db.ausfuehren("INSERT OR REPLACE INTO kalender_sync (person_id, termin_id, kalender, uid, "
                                           "stand, zeit) VALUES (?, ?, ?, ?, ?, ?)", pers, tid, ziel, u, st,
                                           self.text(jetzt))
                        eingetragen += 1
                    except kalender.KalenderFehler as e:
                        fehler.append(str(e))
                        break                 # Server-Problem: beim nächsten Abgleich weiter
            alt = self.kalender_status.get(pers) or {}
            status = {"zeit": self.text(jetzt)[:16], "ok": not fehler, "meldung": fehler[0] if fehler else "",
                      "eingetragen": eingetragen, "geloescht": geloescht,
                      "im_kalender": self.db.eine("SELECT COUNT(*) AS n FROM kalender_sync WHERE person_id = ?",
                                                  pers)["n"]}
            if fehler and alt.get("ok", True):
                _LOGGER.warning("Kalender-Abgleich für %s: %s", p["name"], fehler[0])
            elif eingetragen or geloescht:
                _LOGGER.info("Kalender-Abgleich für %s: %d eingetragen/geändert, %d gelöscht",
                             p["name"], eingetragen, geloescht)
            self.kalender_status[pers] = status
            return status

    @staticmethod
    def termin_wer(t):
        teile = [x for x in (t.get("arzt_name"), t.get("titel")) if x]
        wer = " – ".join(teile) or "Arzttermin"
        if t.get("serie") and t.get("serie_anzahl", 0) > 1:
            wer += f" ({t['serie_nr']}/{t['serie_anzahl']})"
        return wer

    @staticmethod
    def serie_zeiten(beginn, art, intervall=1, tage=None, anzahl=1):
        """Zeitpunkte einer Terminserie.

        art „woche“: an den Wochentagen ``tage`` (0 = Mo) jede ``intervall``-te Woche,
        art „monat“: jeden Monat am selben Tag (bei kürzeren Monaten am letzten Tag).
        """
        anzahl = max(1, min(int(anzahl), 104))
        zeiten = []
        if art == "monat":
            for i in range(anzahl):
                monat = beginn.month - 1 + i
                jahr, monat = beginn.year + monat // 12, monat % 12 + 1
                letzter = (datetime(jahr + (monat == 12), monat % 12 + 1, 1) - timedelta(days=1)).day
                zeiten.append(beginn.replace(year=jahr, month=monat, day=min(beginn.day, letzter)))
            return zeiten
        tage = sorted({int(x) for x in (tage or [beginn.weekday()]) if 0 <= int(x) <= 6}) or [beginn.weekday()]
        intervall = max(1, min(int(intervall), 8))
        montag = beginn.date() - timedelta(days=beginn.weekday())
        tag = beginn.date()
        while len(zeiten) < anzahl and tag < beginn.date() + timedelta(days=3 * 366):
            if tag.weekday() in tage and ((tag - montag).days // 7) % intervall == 0:
                zeiten.append(beginn.replace(year=tag.year, month=tag.month, day=tag.day))
            tag += timedelta(days=1)
        return zeiten

    async def _arzttermine_pruefen(self, p, jetzt):
        """Erinnerung am Vorabend und kurz vorher (Zeiten in den Einstellungen)."""
        vorher = int(p.get("termin_vorher_minuten") or 0)
        for t in self.db.arzttermine(p["id"], self.text(jetzt)[:16], self.text(jetzt + timedelta(days=2))[:16]):
            beginn = self.lokal(t["beginn"])
            if beginn <= jetzt:
                continue
            if p.get("termin_vorabend_aktiv", True) and beginn.date() > jetzt.date():
                h, m = map(int, (p.get("termin_vorabend") or "19:00").split(":"))
                vorabend = (beginn - timedelta(days=1)).replace(hour=h, minute=m, second=0, microsecond=0)
                if vorabend <= jetzt < vorabend + timedelta(hours=12):
                    await self._termin_melden(p, t, "vorabend", jetzt)
            if vorher and beginn - timedelta(minutes=vorher) <= jetzt:
                await self._termin_melden(p, t, "vorher", jetzt)

    async def _termin_melden(self, p, t, art, jetzt):
        schluessel = f"p{p['id']}_atermin_{t['id']}_{t['beginn']}_{art}"
        if self.db.schon_gesendet(schluessel):
            return
        self.db.als_gesendet(schluessel, self.text(jetzt))
        uhr = self.uhr(t["beginn"])
        if art == "vorabend":
            titel = f"🩺 Morgen {uhr} Uhr: {self.termin_wer(t)}"
        else:
            minuten = max(1, round((self.lokal(t["beginn"]) - jetzt).total_seconds() / 60))
            bis = f"in {minuten} Min." if minuten < 60 else \
                f"in {minuten // 60}:{minuten % 60:02d} Std." if minuten % 60 else f"in {minuten // 60} Std."
            titel = f"🩺 {uhr} Uhr ({bis}): {self.termin_wer(t)}"
        hinweise = self.termin_hinweise(p, t, jetzt.date())
        await self.push(p["benachrichtigen"], titel, "\n".join(hinweise) or "Arzttermin",
                        f"medi_atermin_{t['id']}", zeitkritisch=(art == "vorher"))
        await self.ha.event_ausloesen("medikamente_arzttermin", {
            "person": p["name"], "art": art, "beginn": t["beginn"], "arzt": t.get("arzt_name"),
            "titel": t.get("titel"), "ort": t.get("ort")})

    async def _arztbesuch_pruefen(self, p, jetzt):
        """Mindestens 2 Minuten in der Zone einer Praxis → Versichertenkarte gilt als eingelesen.

        Teilen sich mehrere Ärzte eine Zone (Ärztehaus), fragt eine Mitteilung, bei wem man war.
        """
        if not p.get("person"):
            return
        aerzte = [a for a in self.db.aerzte(p["id"]) if a.get("zone") and a.get("karte_noetig")]
        if not aerzte:
            return
        try:
            ort = (await self.ha.zustand(p["person"])).get("state")
        except Exception as e:
            _LOGGER.debug("Standort von %s nicht lesbar: %s", p["person"], e)
            return
        zonen = {}
        for a in aerzte:
            zonen.setdefault(a["zone"], []).append(a)
        for zone, liste in zonen.items():
            if zone not in self._zonen_namen:
                try:
                    attr = (await self.ha.zustand(zone)).get("attributes") or {}
                    self._zonen_namen[zone] = attr.get("friendly_name") or zone.split(".", 1)[1]
                except Exception:
                    continue
            schluessel = (p["id"], zone)
            if ort not in (self._zonen_namen[zone], zone.split(".", 1)[1]):
                self._beim_arzt.pop(schluessel, None)
                continue
            seit = self._beim_arzt.setdefault(schluessel, jetzt)
            if seit is None or jetzt - seit < timedelta(minutes=self.ARZTBESUCH_MINUTEN):
                continue
            self._beim_arzt[schluessel] = None          # für diesen Besuch erledigt
            offen = [a for a in liste if not self.karte_lage(a, jetzt.date())["ok"]]
            if not offen:
                continue
            if len(liste) == 1:
                await self._karte_vermerken(p, offen[0], seit)
                continue
            # Ärztehaus: steht heute ein Termin bei genau einem dieser Ärzte an, war man dort
            ids = {a["id"] for a in offen}
            termin = [t for t in self.db.arzttermine(p["id"], self.text(seit - timedelta(hours=4))[:16],
                                                     self.text(seit + timedelta(hours=4))[:16])
                      if t["arzt_id"] in ids]
            if len({t["arzt_id"] for t in termin}) == 1:
                await self._karte_vermerken(p, next(a for a in offen if a["id"] == termin[0]["arzt_id"]), seit)
                continue
            # Ärztehaus: nicht raten – fragen. Bis dahin heute keine Mails/Karten-Erinnerungen dieser Ärzte.
            for a in offen:
                for art in ("rezept", "karte"):
                    self.db.als_gesendet(f"p{p['id']}_{art}_{a['id']}_{jetzt.date().isoformat()}",
                                         self.text(jetzt))
            knoepfe = [(f"MEDI_KARTEBEI_{p['id']}_{a['id']}", f"💳 {a['name']}") for a in offen[:3]]
            if len(offen) > 3:
                _LOGGER.info("Mehr als drei Ärzte in %s – nur die ersten drei als Knopf", zone)
            await self.push(p["benachrichtigen"], f"💳 Bei welchem Arzt warst du?",
                            f"Du bist seit {seit.strftime('%H:%M')} in „{self._zonen_namen[zone]}“. "
                            "Bei wem wurde die Versichertenkarte eingelesen? (In der App unter Vorrat → Ärzte "
                            "geht es auch mit „💳 Heute eingelesen“.)",
                            f"medi_karte_{p['id']}_{zone}", knoepfe, zeitkritisch=False)

    async def _karte_vermerken(self, p, a, seit=None):
        """Karte bei Arzt a vermerken und – falls ein Rezept fällig ist – fragen, wie es weitergeht."""
        jetzt = self.jetzt()
        self.db.karte_eingelesen(p["id"], a["id"], jetzt.date().isoformat())
        _LOGGER.info("%s: Versichertenkarte bei %s gilt als eingelesen", p["name"], a["name"])
        lage = self.rezept_lage(p["id"], p).get(a["id"], {"faellig": []})
        offen = [m for m in lage["faellig"] if not m.get("angefordert_am")]
        text = ((f"Du bist seit {seit.strftime('%H:%M')} in der Praxis – " if seit else "")
                + f"die Versichertenkarte gilt für {self.karte_lage(a, jetzt.date())['quartal']} als eingelesen.")
        knoepfe = None
        if offen:
            # Heute keine automatische Mail – vielleicht gibt es das Rezept gleich vor Ort
            self.db.als_gesendet(f"p{p['id']}_rezept_{a['id']}_{jetzt.date().isoformat()}", self.text(jetzt))
            text += ("\nRezept fällig für: " + ", ".join(m["name"] for m in offen)
                     + "\nGleich mitnehmen – oder hier per Mail anfordern.")
            knoepfe = [(f"MEDI_KARTEMIT_{p['id']}_{a['id']}", "✅ Rezept mitgenommen"),
                       (f"MEDI_KARTE_{p['id']}_{a['id']}", "📧 Per Mail anfordern")]
        await self.push(p["benachrichtigen"], f"💳 Karte bei {a['name']} vermerkt", text,
                        f"medi_karte_{p['id']}_{a['id']}", knoepfe, zeitkritisch=False)

    def rezept_lage(self, pers, p=None):
        """Je Arzt: welche Medikamente knapp sind (lösen aus) und welche im Vorlauf liegen."""
        p = p or self.konfig(pers)
        ab, vorlauf = int(p["rezept_ab_tage"] or 7), int(p["rezept_vorlauf_tage"] or 10)
        heute = self.jetzt().date()
        urlaub = {a["id"]: self.urlaub_lage(a, heute, vorlauf) for a in self.db.aerzte(pers)}
        reise = self.reise_lage(pers, heute, vorlauf)
        lage = {a["id"]: {"ausloeser": [], "faellig": [], "urlaub": urlaub[a["id"]], "reise": reise,
                          "karte": self.karte_lage(a, heute)} for a in self.db.aerzte(pers)}
        for v in self.vorrat_uebersicht(pers):
            if v["vorrat"] is None:
                continue
            extra = max(urlaub.get(v.get("arzt_id"), {"extra": 0})["extra"],
                        reise["extra"] + (REISE_RESERVE if reise["modus"] else 0))
            reicht = v["reichweite"]
            unter = ((v.get("mindestbestand") is not None and v["vorrat"] <= v["mindestbestand"])
                     or (reicht is not None and reicht <= ab + extra))
            faellig = unter or (reicht is not None and reicht <= vorlauf + extra)
            if not faellig and v.get("angefordert_am"):
                # Vorrat wieder aufgefüllt → Anforderung erledigt
                self.db.ausfuehren("UPDATE medikamente SET angefordert_am = NULL WHERE id = ?", v["id"])
                v["angefordert_am"] = None
            if v.get("arzt_id") in lage:
                eintrag = lage[v["arzt_id"]]
                if faellig:
                    eintrag["faellig"].append({**v, "unter": unter})
                    if unter and not v.get("angefordert_am"):
                        eintrag["ausloeser"].append(v)
        return lage

    @staticmethod
    def _datum(iso):
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d.%m.%Y")

    # --- Bausteine für Mails an Ärzte ---------------------------------------

    @staticmethod
    def _name_geb(p):
        name = f"{p['name']} {p.get('nachname') or ''}".strip()
        geb = datetime.strptime(p["geburtsdatum"], "%Y-%m-%d").strftime("%d.%m.%Y") \
            if p.get("geburtsdatum") else ""
        return name, geb

    @staticmethod
    def _anrede(arzt, du):
        """Anrede wie eingetragen; das Komma setzt die App („Hallo Johannes!“ → „Hallo Johannes,“)."""
        anrede = ((arzt or {}).get("anrede") or "").strip() or ("Hallo" if du else "Guten Tag")
        return anrede.rstrip(" ,.;:!") + ","

    def _gruss(self, p, du, dank=True):
        """Grußformel mit Unterschrift – per du nur der Vorname (Name und Geburtsdatum
        stehen ohnehin im Betreff)."""
        name, geb = self._name_geb(p)
        if du:
            return ("Danke dir!\n\n" if dank else "") + "Viele Grüße\n" + p["name"]
        return (("Vielen Dank!\n\n" if dank else "") + "Mit freundlichen Grüßen\n" + name
                + (f"\ngeb. {geb}" if geb else "")
                + (f"\n{p['eigene_email']}" if p.get("eigene_email") else ""))

    def rezept_mail(self, p, arzt, meds, urlaub=None, reise=None):
        """Betreff und Text der Rezeptanforderung (urlaub: Ergebnis von urlaub_lage,
        reise: eigener Urlaub aus reise_lage)."""
        urlaub = urlaub or {"modus": None}
        reise = reise or {"modus": None}
        pzn = self.db.pzn_je_medikament(p["id"])
        name, geb = self._name_geb(p)
        betreff = f"Rezeptanforderung – {name}" + (f", geb. {geb}" if geb else "")
        zeilen = []
        for m in meds:
            teile = [f"{m['name']} {m['staerke'] or ''}".strip()]
            packung = m.get("packung")
            codes = pzn.get(m["id"]) or []
            if codes and codes[0].get("packung"):
                packung = codes[0]["packung"]
            teile.append(f"{einheit_plural(m['einheit'], 2)}"
                         + (f", {zahl(packung)} Stück" if packung else ""))
            if codes:
                teile.append(f"PZN {codes[0]['pzn']}")
            stand = f"noch {zahl(m['vorrat'])} {einheit_plural(m['einheit'], m['vorrat'])}"
            if m.get("leer_am"):
                stand += f", reicht voraussichtlich bis {datetime.strptime(m['leer_am'], '%Y-%m-%d').strftime('%d.%m.%Y')}"
            if m.get("aut_idem"):
                teile.append("aut idem – bitte nicht austauschen")
            zeilen.append("• " + ", ".join(teile) + f" ({stand})")
        if urlaub["modus"] == "im_urlaub":
            anrede = "Guten Tag,"
            einleitung = (f"meine behandelnde Ärztin bzw. mein behandelnder Arzt, {arzt['name']}"
                          + (f" ({arzt['praxis']})" if arzt.get("praxis") else "")
                          + f", ist bis {self._datum(urlaub['bis'])} im Urlaub; Sie sind als Vertretung "
                          "angegeben. Bitte stellen Sie mir für folgende Medikamente ein neues Rezept aus:\n\n")
        else:
            du = bool(arzt.get("duzen"))
            anrede = self._anrede(arzt, du)
            einleitung = ("bitte stell mir für folgende Medikamente ein neues Rezept aus:\n\n" if du else
                          "bitte stellen Sie mir für folgende Medikamente ein neues Rezept aus:\n\n")
            if urlaub["modus"] == "vorab":
                einleitung = (f"da {'deine' if du else 'Ihre'} Praxis vom {self._datum(urlaub['von'])} bis "
                              f"{self._datum(urlaub['bis'])} geschlossen ist, bitte ich schon jetzt um ein neues "
                              "Rezept, damit der Vorrat über diese Zeit reicht – für folgende Medikamente:\n\n")
            elif reise["modus"]:
                einleitung = ((f"da ich bis {self._datum(reise['bis'])} im Urlaub bin" if reise["modus"] == "unterwegs"
                               else f"da ich vom {self._datum(reise['von'])} bis {self._datum(reise['bis'])} "
                                    "im Urlaub bin")
                              + (", bitte ich dich" if du else ", bitte ich Sie")
                              + " schon jetzt um ein neues Rezept, damit mein Vorrat bis zur Rückkehr reicht"
                              " – für folgende Medikamente:\n\n")
        if urlaub["modus"] == "im_urlaub" and reise["modus"]:
            einleitung = einleitung.replace("Bitte stellen Sie mir",
                                            ("Ich bin bis " if reise["modus"] == "unterwegs" else
                                             f"Ich bin vom {self._datum(reise['von'])} bis ")
                                            + f"{self._datum(reise['bis'])} selbst im Urlaub. Bitte stellen Sie mir")
        du = urlaub["modus"] != "im_urlaub" and bool(arzt.get("duzen"))
        text = (f"{anrede}\n\n" + einleitung
                + "\n".join(zeilen) + "\n\n"
                + (arzt["hinweis"].strip() + "\n\n" if (arzt.get("hinweis") or "").strip() else "")
                + self._gruss(p, du)
                + "\n\n–\nDiese Anforderung wurde von meiner Medikamenten-App (Home Assistant) "
                  "aus dem aktuellen Vorrat erstellt.")
        return betreff, text

    # --- Dokumente verschicken ------------------------------------------------

    def unterlage_mail(self, p, u, arzt=None, nachricht=""):
        """Betreff und Text, wenn ein Dokument an einen Arzt (oder eine freie Adresse) geht."""
        name, geb = self._name_geb(p)
        du = bool(arzt and arzt.get("duzen"))
        betreff = f"{u['titel']} – {name}" + (f", geb. {geb}" if geb else "")
        # „den Entlassbericht vom …“ – bei eigenem Titel „das Dokument „…“ vom …“
        artikel = {"Entlassbericht": "den Entlassbericht", "Arztbrief": "den Arztbrief", "Befund": "den Befund",
                   "Laborwerte": "die Laborwerte", "Bildgebung": "den Befund der Bildgebung",
                   "Rezept": "das Rezept", "Überweisung": "die Überweisung"}
        titel = artikel.get(u["titel"]) or f"das Dokument „{u['titel']}“"
        was = f"{titel} vom {self._datum(u['datum'])}" + (f" ({u['quelle']})" if u.get("quelle") else "")
        if du:
            einleitung = f"anbei schicke ich dir {was} zur Kenntnis."
            fragen = "Wenn du Fragen hast, melde dich gern."
        else:
            einleitung = f"anbei sende ich Ihnen {was} zur Kenntnis."
            fragen = "Bei Fragen melden Sie sich gern."
        nachricht = (nachricht or "").strip()
        text = (f"{self._anrede(arzt, du)}\n\n{einleitung}\n\n"
                + (nachricht + "\n\n" if nachricht else "")
                + fragen + "\n\n" + self._gruss(p, du, dank=False))
        return betreff, text

    async def unterlage_senden(self, pers, uid, pdf, dateiname, aerzte=(), weitere="", nachricht="",
                               nur_vorschau=False, test=False):
        """Ein Dokument an mehrere Ärzte schicken – je Empfänger eine eigene Mail mit
        passender Anrede (du/Sie). Gibt je Empfänger das Ergebnis zurück."""
        p = self.konfig(pers)
        u = self.db.unterlage(pers, uid)
        if not u:
            raise ValueError("Dokument nicht gefunden")
        ziele = []
        for aid in aerzte:
            a = self.db.arzt(int(aid), pers)
            if not a:
                raise ValueError("Arzt nicht gefunden")
            if not (a.get("email") or "").strip():
                raise ValueError(f"Für {a['name']} ist keine E-Mail-Adresse eingetragen")
            ziele.append((a["name"], a["email"].strip(), a))
        for adr in re.split(r"[,;\s]+", weitere or ""):
            if adr:
                if not mail.ADRESSE.match(adr):
                    raise ValueError(f"Ungültige E-Mail-Adresse: {adr}")
                ziele.append(("", adr, None))
        if not ziele:
            raise ValueError("Bitte mindestens einen Empfänger wählen")
        if nur_vorschau:
            betreff, text = self.unterlage_mail(p, u, ziele[0][2], nachricht)
            return {"betreff": betreff, "text": text, "an": ziele[0][1],
                    "weitere": [z[1] for z in ziele[1:]], "kopie": p.get("eigene_email") or ""}
        eigene = (p.get("eigene_email") or "").strip()
        if test:
            if not eigene:
                raise ValueError("Bitte zuerst unter Profil die eigene E-Mail eintragen")
            betreff, text = self.unterlage_mail(p, u, ziele[0][2], nachricht)
            await mail.senden(self.o, [eigene], "TEST – " + betreff,
                              text + f"\n\n────────────\nTEST: Diese Mail ginge an {ziele[0][1]}"
                              + (f" (und je eine an {', '.join(z[1] for z in ziele[1:])})" if len(ziele) > 1 else "")
                              + ". Es wurde nichts verschickt.", pdf=pdf, dateiname=dateiname)
            return [{"an": eigene, "ok": True, "test": True}]
        ergebnis = []
        for name, adr, arzt in ziele:
            betreff, text = self.unterlage_mail(p, u, arzt, nachricht)
            zeit = self.text(self.jetzt())
            try:
                await mail.senden(self.o, [adr], betreff, text, pdf=pdf, dateiname=dateiname,
                                  bcc=[eigene] if eigene else None, antwort_an=eigene or None)
                self.db.versand_merken(pers, uid, zeit, name, adr, True)
                ergebnis.append({"an": adr, "name": name, "ok": True})
            except Exception as e:
                fehler = mail.fehler_erklaeren(e)
                self.db.versand_merken(pers, uid, zeit, name, adr, False, fehler)
                ergebnis.append({"an": adr, "name": name, "ok": False, "fehler": fehler})
                _LOGGER.error("Dokument „%s“ an %s: %s", u["titel"], adr, fehler)
        return ergebnis

    async def rezept_test(self, pers):
        """Je Arzt eine Probe-Mail an die eigene Adresse – genau so, wie sie beim Arzt ankäme.

        Es wird nichts als angefordert markiert. Ohne fällige Medikamente werden alle
        Medikamente dieses Arztes genommen, damit man den Text sieht.
        """
        p = self.konfig(pers)
        an = (p.get("eigene_email") or "").strip()
        if not an:
            raise ValueError("Bitte zuerst unter Profil die eigene E-Mail eintragen")
        lage = self.rezept_lage(pers, p)
        alle = self.vorrat_uebersicht(pers)
        ergebnis = []
        for arzt in self.db.aerzte(pers):
            l = lage.get(arzt["id"], {"faellig": [], "urlaub": {"modus": None}})
            meds = l["faellig"] or [v for v in alle if v.get("arzt_id") == arzt["id"]]
            if not meds:
                continue
            betreff, text = self.rezept_mail(p, arzt, meds, l["urlaub"], l.get("reise"))
            ziel = ((arzt.get("vertretung_email") or "niemanden – Arzt im Urlaub, keine Vertretungs-E-Mail; es käme "
                     "eine Push-Nachricht zum Anrufen") if l["urlaub"]["modus"] == "im_urlaub"
                    else (arzt["email"] or "– keine E-Mail, es käme eine Push-Nachricht zum Anrufen –"))
            text += (f"\n\n────────────\nTEST: Diese Mail ginge an {ziel}. Es wurde nichts angefordert"
                     + ("" if l["faellig"] else " (zurzeit ist nichts fällig – Beispiel mit allen Medikamenten)")
                     + ".")
            await mail.senden(self.o, [an], "TEST – " + betreff, text)
            ergebnis.append({"arzt": arzt["name"], "ziel": ziel, "medikamente": len(meds)})
        if not ergebnis:
            raise ValueError("Noch kein Arzt mit zugeordneten Medikamenten")
        return {"an": an, "mails": ergebnis}

    async def rezept_anfordern(self, pers, arzt_id, mids=None, art="manuell", nur_vorschau=False,
                               test=False):
        """Rezept per Mail anfordern. mids=None → alle fälligen Medikamente dieses Arztes."""
        p = self.konfig(pers)
        arzt = self.db.arzt(arzt_id, pers)
        if not arzt:
            raise ValueError("Arzt nicht gefunden")
        lage = self.rezept_lage(pers, p).get(arzt_id, {"faellig": [], "urlaub": {"modus": None}})
        urlaub = lage["urlaub"]
        alle = {v["id"]: v for v in self.vorrat_uebersicht(pers) if v.get("arzt_id") == arzt_id}
        if mids is None:
            meds = lage["faellig"]
        else:
            meds = [alle[int(i)] for i in mids if int(i) in alle]
        if not meds:
            raise ValueError("Keine Medikamente ausgewählt")
        betreff, text = self.rezept_mail(p, arzt, meds, urlaub, lage.get("reise"))
        empfaenger = arzt["email"].strip()
        hinweis = ""
        if urlaub["modus"] == "im_urlaub":
            empfaenger = (arzt.get("vertretung_email") or "").strip()
            hinweis = (f"{arzt['name']} ist bis {self._datum(urlaub['bis'])} im Urlaub – die Mail geht an die "
                       f"Vertretung{' ' + arzt['vertretung_name'] if arzt.get('vertretung_name') else ''}.")
        if urlaub["modus"] != "im_urlaub" and not lage.get("karte", {"ok": True})["ok"]:
            hinweis = (f"💳 Die Versichertenkarte ist bei {arzt['name']} in diesem Quartal noch nicht eingelesen – "
                       "ohne Karte stellt die Praxis meist kein Rezept aus.")
        elif urlaub["modus"] == "vorab":
            hinweis = (f"Urlaub der Praxis {self._datum(urlaub['von'])}–{self._datum(urlaub['bis'])}: "
                       "es wird schon jetzt für die ganze Zeit angefordert.")
        if nur_vorschau:
            return {"betreff": betreff, "text": text, "an": empfaenger, "hinweis": hinweis,
                    "kopie": p.get("eigene_email") or ""}
        jetzt = self.jetzt()
        liste = [f"{m['name']} {m['staerke'] or ''}".strip() for m in meds]
        if test:
            an = (p.get("eigene_email") or "").strip()
            if not an:
                raise ValueError("Bitte zuerst unter Profil die eigene E-Mail eintragen")
            await mail.senden(self.o, [an], "TEST – " + betreff,
                              text + f"\n\n────────────\nTEST: Diese Mail ginge an {empfaenger or '–'}. "
                                     "Es wurde nichts angefordert.")
            return {"an": an, "medikamente": liste, "hinweis": hinweis}
        if not empfaenger:
            if urlaub["modus"] == "im_urlaub":
                raise ValueError(f"{arzt['name']} ist im Urlaub und für die Vertretung ist keine "
                                 "E-Mail-Adresse eingetragen – bitte anrufen"
                                 + (f" ({arzt['vertretung_telefon']})" if arzt.get("vertretung_telefon")
                                    else " oder den Bereitschaftsdienst 116 117"))
            raise ValueError(f"Für {arzt['name']} ist keine E-Mail-Adresse eingetragen")
        try:
            await mail.senden(self.o, [empfaenger], betreff, text,
                              bcc=[p["eigene_email"]] if p.get("eigene_email") else None,
                              antwort_an=p.get("eigene_email") or None)
        except Exception as e:
            self.db.bestellung_merken(pers, arzt_id, self.text(jetzt), art, empfaenger, liste, False, str(e))
            raise
        self.db.angefordert([m["id"] for m in meds], self.text(jetzt))
        self.db.bestellung_merken(pers, arzt_id, self.text(jetzt), art, empfaenger, liste, True)
        _LOGGER.info("Rezept bei %s angefordert (%s): %s", arzt["name"], art, ", ".join(liste))
        return {"an": empfaenger, "medikamente": liste, "hinweis": hinweis}

    async def _rezepte_pruefen(self, p, jetzt, nur_arzt=None, sofort=False):
        if not p.get("rezept_aktiv"):
            return
        uhrzeit = p["vorrat_uhrzeit"] or "09:00"
        if not sofort and not (uhrzeit <= jetzt.strftime("%H:%M") <= "20:00"):
            return
        for arzt_id, eintrag in self.rezept_lage(p["id"], p).items():
            if not eintrag["ausloeser"] or (nur_arzt and arzt_id != nur_arzt):
                continue
            karte_fehlt = (not eintrag["karte"]["ok"]) and eintrag["urlaub"]["modus"] != "im_urlaub"
            art = "karte" if karte_fehlt else "rezept"
            schluessel = f"p{p['id']}_{art}_{arzt_id}_{jetzt.date().isoformat()}"
            if self.db.schon_gesendet(schluessel) and not (sofort and not karte_fehlt):
                continue      # heute schon versucht/erinnert – morgen wieder
            self.db.als_gesendet(schluessel, self.text(jetzt))
            if karte_fehlt:
                # Ohne eingelesene Karte im Quartal hilft keine Mail – erst in die Praxis
                arzt = self.db.arzt(arzt_id, p["id"])
                meds = [m for m in eintrag["faellig"] if not m.get("angefordert_am")]
                liste = "\n".join(f"• {m['name']} {m['staerke'] or ''}".rstrip() for m in meds)
                await self.push(p["benachrichtigen"], f"💳 Karte bei {arzt['name']} einlesen lassen",
                                f"In diesem Quartal ({eintrag['karte']['quartal']}) noch nicht eingelesen – "
                                f"ohne Karte gibt es kein Rezept. Gebraucht wird:\n{liste}\n"
                                "Rezept gleich mitnehmen – oder nach dem Einlesen hier bestätigen, dann geht die "
                                "Anforderung per Mail raus.",
                                f"medi_karte_{p['id']}_{arzt_id}",
                                [(f"MEDI_KARTE_{p['id']}_{arzt_id}", "💳 Eingelesen – per Mail anfordern"),
                                 (f"MEDI_KARTEMIT_{p['id']}_{arzt_id}", "✅ Rezept gleich mitgenommen")],
                                zeitkritisch=False)
                continue
            arzt = self.db.arzt(arzt_id, p["id"])
            urlaub = eintrag["urlaub"]
            meds = [m for m in eintrag["faellig"] if not m.get("angefordert_am")]
            liste = "\n".join(f"• {m['name']} {m['staerke'] or ''}".rstrip() for m in meds)
            kennung = f"medi_rezept_{p['id']}_{arzt_id}"
            if urlaub["modus"] == "im_urlaub":
                ziel_mail = (arzt.get("vertretung_email") or "").strip()
                ziel_name = arzt.get("vertretung_name") or "Vertretung"
                ziel_tel = arzt.get("vertretung_telefon") or ""
                zusatz = f"{arzt['name']} im Urlaub bis {self._datum(urlaub['bis'])}\n"
            else:
                ziel_mail, ziel_name, ziel_tel = arzt["email"].strip(), arzt["name"], arzt["telefon"]
                zusatz = (f"Praxis zu {self._datum(urlaub['von'])}–{self._datum(urlaub['bis'])}, darum schon jetzt.\n"
                          if urlaub["modus"] == "vorab" else "")
            if not ziel_mail:
                self.db.angefordert([m["id"] for m in meds], self.text(jetzt))
                tel = (f"Tel. {ziel_tel}" if ziel_tel else
                       "Ärztlicher Bereitschaftsdienst 116 117" if urlaub["modus"] == "im_urlaub" else "")
                titel = (f"📞 Rezept bei {ziel_name} anfordern" if urlaub["modus"] != "im_urlaub"
                         or arzt.get("vertretung_name") else f"📞 Rezept anfordern – {arzt['name']} im Urlaub")
                await self.push(p["benachrichtigen"], titel,
                                zusatz + (tel + "\n" if tel else "") + liste, kennung, zeitkritisch=False)
                continue
            try:
                await self.rezept_anfordern(p["id"], arzt_id, [m["id"] for m in meds], "automatisch")
                await self.push(p["benachrichtigen"], f"📧 Rezept bei {ziel_name} angefordert",
                                zusatz + liste, kennung, zeitkritisch=False)
            except Exception as e:
                _LOGGER.error("Rezeptanforderung an %s fehlgeschlagen: %s", ziel_name, e)
                await self.push(p["benachrichtigen"], f"⚠️ Rezeptanforderung an {ziel_name} fehlgeschlagen",
                                f"{e}\nBitte selbst anfordern:\n{liste}", kennung, zeitkritisch=False)

    # --- Tagebuch-Abfrage -------------------------------------------------

    async def _tagebuch_abfragen(self, p, jetzt):
        stunden = int(p["tagebuch_abfrage_stunden"] or 0)
        if not stunden or self.db.schlaf_offen(p["id"]):
            return
        h, m = (int(x) for x in (p["tagebuch_von"] or "08:00").split(":"))
        bis = p["tagebuch_bis"] or "21:00"
        zeit = jetzt.replace(hour=h, minute=m, second=0)
        while zeit.strftime("%H:%M") <= bis and zeit.date() == jetzt.date():
            if zeit <= jetzt < zeit + timedelta(minutes=5):
                schluessel = f"p{p['id']}_tb_{self.text(zeit)}"
                if not self.db.schon_gesendet(schluessel):
                    self.db.als_gesendet(schluessel, self.text(jetzt))
                    await self.push(p["benachrichtigen"], "Wie geht es dir gerade?",
                                    "Beweglichkeit fürs Tagebuch eintragen",
                                    f"medi_tagebuch_{p['id']}",
                                    [(f"MEDI_TB_{p['id']}_on", "🟢 ON – gut beweglich"),
                                     (f"MEDI_TB_{p['id']}_off", "🔴 OFF – unbeweglich"),
                                     (f"MEDI_TB_{p['id']}_dyskinesie", "🟠 Überbewegungen")],
                                    zeitkritisch=False)
                break
            zeit += timedelta(hours=stunden)

    # --- Übersicht & Sensoren ---------------------------------------------

    def heute(self, pers):
        jetzt = self.jetzt()
        tag = jetzt.date().isoformat()
        morgen = (jetzt.date() + timedelta(days=1)).isoformat()
        zeilen = self.db.einnahmen_zeitraum(pers, tag, morgen)
        gruppen = []
        for z in zeilen:
            schluessel = z["geplant"] or z["zeitpunkt"]
            if not gruppen or gruppen[-1]["zeit"] != schluessel or z["geplant"] is None:
                gruppen.append({"zeit": schluessel, "geplant": z["geplant"], "einnahmen": []})
            gruppen[-1]["einnahmen"].append(z)
        for g in gruppen:
            stati = {e["status"] for e in g["einnahmen"]}
            g["status"] = "offen" if "offen" in stati else \
                ("genommen" if stati == {"genommen"} else sorted(stati)[0])
            g["soll"] = max((e["soll"] for e in g["einnahmen"]
                             if e["soll"] and e["status"] == "offen"), default=None)
            g["faellig"] = g["geplant"] is not None and g["status"] == "offen" \
                and (g["soll"] or g["geplant"]) <= self.text(jetzt)
            if g["geplant"]:
                vorher, nachher, hinweise = self._essen_hinweise(g["einnahmen"])
                g["essen_vorher"], g["essen_nachher"], g["hinweise"] = vorher, nachher, hinweise
                g["mahlzeit"] = self._mahlzeit_zeile(g["einnahmen"])
        return gruppen

    def essfenster(self, sperren, jetzt):
        """Zeiten des Tages, in denen gegessen werden darf (Lücken zwischen den Sperrzeiten)."""
        tag = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
        ende = tag + timedelta(days=1)
        fenster, ab = [], tag
        for x in sorted(sperren, key=lambda x: x["von"]):
            von, bis = max(self.lokal(x["von"]), tag), min(self.lokal(x["bis"]), ende)
            if von - ab >= timedelta(minutes=1):
                fenster.append({"von": self.text(ab), "bis": self.text(von)})
            ab = max(ab, bis)
        if ende - ab >= timedelta(minutes=1):
            fenster.append({"von": self.text(ab), "bis": self.text(ende)})
        return fenster

    def essen_heute(self, pers, jetzt=None):
        """Essenszeiten des Tages nach den tatsächlichen Einnahmezeiten.

        Genommen → echte Uhrzeit; noch offen → geplante Zeit bzw. „Später“-Zeit,
        und ist die schon vorbei, gilt „jetzt“ (die Tablette kommt ja erst noch).
        Ausgelassene/verpasste Einnahmen sperren nichts.
        """
        jetzt = jetzt or self.jetzt()
        tag = jetzt.date()
        tag_start = datetime.combine(tag, datetime.min.time(), jetzt.tzinfo)
        tag_ende = tag_start + timedelta(days=1)
        zeilen = self.db.einnahmen_zeitraum(pers, (tag - timedelta(days=1)).isoformat(),
                                            (tag + timedelta(days=1)).isoformat() + "T99")
        gruppen = {}
        for z in zeilen:
            if z["status"] in ("ausgelassen", "verpasst"):
                continue
            if z["status"] == "genommen":
                zeit, fest = self.lokal(z["zeitpunkt"]), True
            else:
                zeit = max(self.lokal(z["geplant"]),
                           self.lokal(z["start"]) if z["start"] else self.lokal(z["geplant"]),
                           self.lokal(z["soll"]) if z["soll"] else self.lokal(z["geplant"]))
                if zeit < jetzt:
                    zeit = jetzt.replace(second=0, microsecond=0)
                fest = False
            schluessel = (z["geplant"] or z["zeitpunkt"], z["status"] == "genommen", zeit)
            gruppen.setdefault(schluessel, {"zeit": zeit, "fest": fest, "geplant": z["geplant"],
                                            "soll": z["soll"],
                                            "zeilen": []})["zeilen"].append(z)
        einnahmen, sperren = [], []
        for g in sorted(gruppen.values(), key=lambda g: g["zeit"]):
            vorher, nachher, _ = self._essen_hinweise(g["zeilen"])
            # Die Pause vorher beginnt nach Plan (die Tablette kam ja erst später); bei früherer Einnahme entsprechend früher
            # – nach einer Mahlzeit ab der verschobenen Zeit (die Pause beginnt mit dem Essen)
            bezug = g["soll"] or g["geplant"]
            beginn = min(g["zeit"], self.lokal(bezug)) if bezug else g["zeit"]
            von, bis = beginn - timedelta(minutes=vorher), g["zeit"] + timedelta(minutes=nachher)
            if bis <= tag_start or von >= tag_ende:
                continue
            einnahmen.append({"zeit": self.text(g["zeit"]), "fest": g["fest"],
                              "geplant": g["geplant"], "soll": g["soll"],
                              "verschoben": int((g["zeit"] - self.lokal(g["geplant"])).total_seconds() // 60)
                              if g["geplant"] else 0,
                              "medikamente": self._medikamentliste(g["zeilen"])})
            if vorher or nachher:
                sperren.append([von, bis, g["fest"]])
        # überlappende Sperrzeiten zusammenfassen
        zusammen = []
        for von, bis, fest in sorted(sperren):
            if zusammen and von <= zusammen[-1][1]:
                zusammen[-1][1] = max(zusammen[-1][1], bis)
                zusammen[-1][2] = zusammen[-1][2] and fest
            else:
                zusammen.append([von, bis, fest])
        jetzt_gesperrt = next((s for s in zusammen if s[0] <= jetzt < s[1]), None)
        naechste = next((s for s in zusammen if s[0] > jetzt), None)
        if jetzt_gesperrt:
            status = {"essen": False, "bis": self.text(jetzt_gesperrt[1]),
                      "fest": jetzt_gesperrt[2]}
        else:
            status = {"essen": True, "bis": self.text(naechste[0]) if naechste else None,
                      "fest": naechste[2] if naechste else True}
        mahlzeiten = [{"id": m["id"], "zeit": m["zeit"]} for m in self.db.mahlzeiten(
            pers, self.text(tag_start), self.text(tag_ende))]
        return {"status": status, "einnahmen": einnahmen, "mahlzeiten": mahlzeiten,
                "sperren": [{"von": self.text(max(v, tag_start)), "bis": self.text(min(b, tag_ende)),
                             "fest": f} for v, b, f in zusammen]}

    def naechste(self, pers, jetzt):
        z = self.db.eine("SELECT geplant FROM einnahmen WHERE status = 'offen' AND person_id = ? "
                         "ORDER BY COALESCE(soll, geplant) LIMIT 1", pers)
        if z:
            return z["geplant"], self.db.termin_offen(pers, z["geplant"])
        # nächster Planeintrag ab morgen (falls heute alles erledigt)
        plan = self.db.plan(pers)
        for tage in range(1, 8):
            tag = jetzt.date() + timedelta(days=tage)
            eintraege = [p for p in plan if str(tag.weekday()) in p["wochentage"]]
            if eintraege:
                erste = min(p["uhrzeit"] for p in eintraege)
                zeilen = [{"menge": p["menge"], "einheit": p["einheit"],
                           "name": (p["name"] + " " + p["staerke"]).strip()}
                          for p in eintraege if p["uhrzeit"] == erste]
                return f"{tag.isoformat()}T{erste}", zeilen
        return None, []

    async def sensoren(self, jetzt=None, erzwingen=False):
        jetzt = jetzt or self.jetzt()
        # Über die REST-API angelegte Entitäten überleben keinen HA-Neustart –
        # daher regelmäßig neu senden.
        if erzwingen or jetzt.replace(tzinfo=None) - self._sensor_auffrischen > timedelta(minutes=5):
            self.ha._zustaende_cache.clear()
            self._sensor_auffrischen = jetzt.replace(tzinfo=None)
        for person in self.db.personen():
            await self._sensoren_person(person, jetzt)

    async def _sensoren_person(self, person, jetzt):
        pers, name = person["id"], person["name"]
        ps = slug(name)
        if self.db.gesundheit_zugang(pers):
            heute = jetzt.strftime("%Y-%m-%d")
            werte = {}
            for z in self.db.gesundheit_werte(pers, heute, heute + "T99"):
                werte.setdefault(z["metrik"], []).append(z["wert"])
            tempo = werte.get("gehtempo")
            await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_gehtempo",
                                         round(sorted(tempo)[len(tempo) // 2], 2) if tempo else "unknown", {
                "friendly_name": f"{name}: Gehgeschwindigkeit heute (Median)", "unit_of_measurement": "km/h",
                "icon": "mdi:walk", "state_class": "measurement",
                "messungen": len(tempo or []),
                "schritte_heute": int(sum(werte.get("schritte", []))),
                "schrittlaenge_cm": round(sorted(werte["schrittlaenge"])[len(werte["schrittlaenge"]) // 2])
                if werte.get("schrittlaenge") else None,
                "doppelstandphase_prozent": round(sorted(werte["doppelschritt"])[len(werte["doppelschritt"]) // 2], 1)
                if werte.get("doppelschritt") else None,
                "zuletzt_empfangen": (self.db.gesundheit_zugang(pers) or {}).get("zuletzt")})
        t = next(iter(self.db.arzttermine(pers, self.text(jetzt)[:16])), None)
        await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_naechster_arzttermin",
                                     self.lokal(t["beginn"]).isoformat() if t else "unknown", {
            "friendly_name": f"{name}: nächster Arzttermin", "device_class": "timestamp",
            "icon": "mdi:stethoscope",
            "arzt": t.get("arzt_name") if t else None, "titel": t.get("titel") if t else None,
            "ort": t.get("ort") if t else None,
            "anzeige": f"{self.termin_wer(t)} – {self.lokal(t['beginn']).strftime('%d.%m. %H:%M')} Uhr" if t else ""})
        geplant, zeilen = self.naechste(pers, jetzt)
        soll = max((z.get("soll") or geplant for z in zeilen), default=geplant)
        await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_naechste_einnahme",
                                     self.lokal(soll).isoformat() if geplant else "unknown", {
            "geplant": self.lokal(geplant).isoformat() if geplant else None,
            "friendly_name": f"{name}: nächste Medikamenteneinnahme",
            "device_class": "timestamp", "icon": "mdi:pill-multiple",
            "medikamente": self._medikamentliste(zeilen) if zeilen else []})

        offen = self.db.offene_bis(self.text(jetzt), pers)
        await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_offen", len(offen), {
            "friendly_name": f"{name}: offene Medikamenteneinnahmen", "icon": "mdi:pill-off",
            "seit": self.lokal(offen[0]["geplant"]).isoformat() if offen else None,
            "stufe": STUFEN.get(max((z["stufe"] for z in offen), default=0), "–"),
            "medikamente": self._medikamentliste(offen)})

        essen = self.essen_heute(pers, jetzt)
        st = essen["status"]
        fenster = self.essfenster(essen["sperren"], jetzt)
        await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_essen",
                                     "möglich" if st["essen"] else "nicht essen", {
            "friendly_name": f"{name}: Essen", "icon": "mdi:silverware-fork-knife" if st["essen"]
            else "mdi:food-off",
            "bis": self.lokal(st["bis"]).isoformat() if st["bis"] else None,
            "voraussichtlich": not st["fest"],
            "sperrzeiten": [f"{self.uhr(x['von'])}–{self.uhr(x['bis'])}" for x in essen["sperren"]],
            "essfenster": [f"{self.uhr(x['von'])}–{'24:00' if x['bis'][11:16] == '00:00' else self.uhr(x['bis'])}"
                           for x in fenster],
            "essfenster_liste": [{"von": self.lokal(x["von"]).isoformat(),
                                  "bis": self.lokal(x["bis"]).isoformat()} for x in fenster],
            "sperrzeiten_liste": [{"von": self.lokal(x["von"]).isoformat(),
                                   "bis": self.lokal(x["bis"]).isoformat(), "fest": x["fest"]}
                                  for x in essen["sperren"]],
            "naechstes_essfenster": next((self.lokal(x["von"]).isoformat() for x in fenster
                                          if self.lokal(x["von"]) > jetzt), None)})

        tag = jetzt.date().isoformat()
        heute = [z for z in self.db.einnahmen_zeitraum(pers, tag, tag + "T99") if z["geplant"]]
        genommen = sum(1 for z in heute if z["status"] == "genommen")
        await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_heute", genommen, {
            "friendly_name": f"{name}: Medikamente heute genommen", "icon": "mdi:check-all",
            "geplant": len(heute), "unit_of_measurement": f"/ {len(heute)}",
            "ausgelassen": sum(1 for z in heute if z["status"] == "ausgelassen"),
            "verpasst": sum(1 for z in heute if z["status"] == "verpasst")})

        for v in self.vorrat_uebersicht(pers):
            if v["vorrat"] is None:
                continue
            await self.ha.zustand_setzen(
                f"sensor.medikament_{ps}_{slug(v['name'] + ' ' + v['staerke'])}_vorrat",
                f"{round(float(v['vorrat']), 2):g}", {
                    "friendly_name": f"{name}: Vorrat {v['name']} {v['staerke']}".strip(),
                    "icon": "mdi:pill", "unit_of_measurement": v["einheit"],
                    "state_class": "measurement",
                    "reichweite_tage": v["reichweite"], "leer_am": v["leer_am"]})

        stuerze = self.db.stuerze(pers, self.text(jetzt - timedelta(days=30)))
        alle_stuerze = self.db.stuerze(pers, "0000")
        await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_stuerze", str(len(stuerze)), {
            "friendly_name": f"{name}: Stürze (30 Tage)", "icon": "mdi:human-handsdown",
            "unit_of_measurement": "Stürze", "state_class": "measurement",
            "letzter": self.lokal(alle_stuerze[-1]["zeit"]).isoformat() if alle_stuerze else None,
            "letzter_umstand": STURZ_UMSTAENDE.get(alle_stuerze[-1]["umstand"], "") if alle_stuerze else "",
            "letzte_verletzung": STURZ_VERLETZUNG.get(alle_stuerze[-1]["verletzung"], "") if alle_stuerze else ""})

        letzter = self.db.letzter_tagebucheintrag(pers)
        schlaf = self.db.schlaf_offen(pers)
        if schlaf:
            await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_beweglichkeit", "schlaf", {
                "friendly_name": f"{name}: Beweglichkeit (Tagebuch)", "icon": "mdi:sleep",
                "bezeichnung": "Schlaf", "eingetragen": self.lokal(schlaf["von"]).isoformat()})
        elif letzter:
            await self.ha.zustand_setzen(f"sensor.medikamente_{ps}_beweglichkeit", letzter["zustand"], {
                "friendly_name": f"{name}: Beweglichkeit (Tagebuch)", "icon": "mdi:walk",
                "bezeichnung": ZUSTAENDE.get(letzter["zustand"]),
                "eingetragen": self.lokal(letzter["zeit"]).isoformat()})


def _wa_gueltig(nummer):
    t = str(nummer).strip()
    return (t.startswith("+") or t.startswith("00")) and 8 <= len(wa_nummer(t)) <= 15


def _notify_name(dienst):
    """mobile_app_peters_iphone_17 → „Peters Iphone 17 (Companion-App)“"""
    if dienst.startswith("mobile_app_"):
        return dienst[len("mobile_app_"):].replace("_", " ").title() + " (Companion-App)"
    return dienst.replace("_", " ").title()


def _plus_stunde(uhrzeit):
    h, m = (int(x) for x in uhrzeit.split(":"))
    return f"{min(h + 1, 23):02d}:{m:02d}"
