"""Arzttermine in einen CalDAV-Kalender eintragen (z. B. Tobit David, Nextcloud, iCloud).

Einweg-Abgleich: Die App ist führend. Jeder Termin wird als eigenes Ereignis mit
fester UID abgelegt (PUT), geänderte Termine werden überschrieben, gelöschte im
Kalender wieder gelöscht. Was im Kalender selbst geändert wird, holt die App nicht
zurück – beim nächsten Abgleich gilt wieder der Stand der App.
"""
import base64
import hashlib
import logging
import os
import re
import ssl
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET

import aiohttp

_LOGGER = logging.getLogger(__name__)

NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav", "cs": "http://calendarserver.org/ns/",
      "a": "http://apple.com/ns/ical/"}
PRINCIPAL = ('<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:">'
             '<d:prop><d:current-user-principal/></d:prop></d:propfind>')
HOME = ('<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:" '
        'xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-home-set/></d:prop></d:propfind>')
LISTE = ('<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:" '
         'xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:resourcetype/><d:displayname/>'
         '<c:supported-calendar-component-set/></d:prop></d:propfind>')


class KalenderFehler(Exception):
    pass


def esc_ics(x):
    return str(x).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _falten(zeile):
    """RFC 5545: Zeilen über 75 Byte umbrechen (Fortsetzung beginnt mit Leerzeichen)."""
    b = zeile.encode("utf-8")
    if len(b) <= 75:
        return zeile
    teile, aktuell = [], ""
    for z in zeile:
        if len((aktuell + z).encode("utf-8")) > (75 if not teile else 74):
            teile.append(aktuell)
            aktuell = ""
        aktuell += z
    teile.append(aktuell)
    return "\r\n ".join(teile)


def uid(pers, tid):
    return f"medikamente-{pers}-{tid}@home-assistant"


def ics(pers, t, titel, hinweise, alarm_minuten=60, jetzt=None):
    """Ein Termin als VCALENDAR mit genau einem VEVENT. ``t["beginn_utc"]`` ist ein datetime in UTC."""
    f = "%Y%m%dT%H%M%SZ"
    beginn = t["beginn_utc"]
    ende = beginn + timedelta(minutes=t["dauer"] or 30)
    zeilen = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Medikamente//Home Assistant//DE",
              "BEGIN:VEVENT", f"UID:{uid(pers, t['id'])}",
              f"DTSTAMP:{(jetzt or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime(f)}",
              f"DTSTART:{beginn.strftime(f)}", f"DTEND:{ende.strftime(f)}",
              f"SUMMARY:{esc_ics(titel)}"]
    if t.get("ort"):
        zeilen.append(f"LOCATION:{esc_ics(t['ort'])}")
    if hinweise:
        zeilen.append(f"DESCRIPTION:{esc_ics(chr(10).join(hinweise))}")
    if alarm_minuten:
        zeilen += ["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:-PT{int(alarm_minuten)}M",
                   "DESCRIPTION:Arzttermin", "END:VALARM"]
    zeilen += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_falten(z) for z in zeilen) + "\r\n"


def stand(text):
    """Prüfsumme ohne DTSTAMP – ändert sich nur, wenn sich der Termin wirklich ändert."""
    ohne = "\n".join(z for z in text.splitlines() if not z.startswith("DTSTAMP:"))
    return hashlib.sha1(ohne.encode()).hexdigest()


def _url_pruefen(url):
    url = (url or "").strip()
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    teile = urlparse(url)
    if teile.scheme not in ("http", "https") or not teile.hostname:
        raise KalenderFehler("Bitte die Adresse des Kalender-Servers angeben, z. B. https://david.example.de:8443/")
    return url


class CalDav:
    """Kleiner CalDAV-Client: Basic- oder Digest-Anmeldung, Kalender suchen, Ereignisse ablegen/löschen."""

    def __init__(self, url, benutzer, passwort, ssl_pruefen=True, zeitlimit=20):
        self.url = _url_pruefen(url)
        self.benutzer, self.passwort = benutzer or "", passwort or ""
        self.ssl = None if ssl_pruefen else False
        self.zeitlimit = aiohttp.ClientTimeout(total=zeitlimit)
        self._digest = None          # Parameter der Digest-Anmeldung, sobald der Server sie verlangt
        self._nc = 0

    # --- Anmeldung -----------------------------------------------------------

    def _basic(self):
        return "Basic " + base64.b64encode(f"{self.benutzer}:{self.passwort}".encode()).decode()

    def _digest_kopf(self, methode, url):
        p = self._digest
        pfad = urlparse(url).path or "/"
        if urlparse(url).query:
            pfad += "?" + urlparse(url).query
        algo = p.get("algorithm", "MD5").upper()
        h = (lambda s: hashlib.sha256(s.encode()).hexdigest()) if algo.startswith("SHA-256") \
            else (lambda s: hashlib.md5(s.encode()).hexdigest())
        ha1 = h(f"{self.benutzer}:{p.get('realm', '')}:{self.passwort}")
        ha2 = h(f"{methode}:{pfad}")
        self._nc += 1
        nc = f"{self._nc:08x}"
        cnonce = os.urandom(8).hex()
        if "auth" in [q.strip() for q in p.get("qop", "").split(",")]:
            antwort = h(f"{ha1}:{p['nonce']}:{nc}:{cnonce}:auth:{ha2}")
            extra = f', qop=auth, nc={nc}, cnonce="{cnonce}"'
        else:
            antwort = h(f"{ha1}:{p['nonce']}:{ha2}")
            extra = ""
        kopf = (f'Digest username="{self.benutzer}", realm="{p.get("realm", "")}", nonce="{p["nonce"]}", '
                f'uri="{pfad}", response="{antwort}", algorithm={p.get("algorithm", "MD5")}{extra}')
        if "opaque" in p:
            kopf += f', opaque="{p["opaque"]}"'
        return kopf

    @staticmethod
    def _digest_lesen(kopf):
        return {k.lower(): v1 or v2 for k, v1, v2 in
                re.findall(r'(\w+)=(?:"([^"]*)"|([^\s,]+))', kopf[len("Digest"):])}

    async def anfrage(self, methode, url, daten=None, kopf=None, ok=(200, 201, 204, 207)):
        kopf = dict(kopf or {})
        if isinstance(daten, str):
            daten = daten.encode("utf-8")
        async with aiohttp.ClientSession(timeout=self.zeitlimit) as s:
            for versuch in range(3):
                k = dict(kopf)
                if self.benutzer:
                    k["Authorization"] = self._digest_kopf(methode, url) if self._digest else self._basic()
                try:
                    async with s.request(methode, url, data=daten, headers=k, ssl=self.ssl,
                                         allow_redirects=False) as r:
                        text = await r.text(errors="replace")
                        if r.status in (301, 302, 307, 308) and r.headers.get("Location") and versuch < 2:
                            url = urljoin(url, r.headers["Location"])
                            continue
                        if r.status == 401:
                            angebot = r.headers.get("WWW-Authenticate", "")
                            neu = None
                            for teil in r.headers.getall("WWW-Authenticate", []):
                                if teil.lower().startswith("digest"):
                                    neu = self._digest_lesen(teil)
                            if neu and versuch < 2 and (not self._digest or neu.get("stale", "").lower() == "true"
                                                        or neu.get("nonce") != self._digest.get("nonce")):
                                self._digest, self._nc = neu, 0
                                continue
                            raise KalenderFehler("Anmeldung abgelehnt – Benutzer oder Passwort stimmen nicht"
                                                 + (f" ({angebot.split(' ')[0]})" if angebot else ""))
                        if r.status not in ok:
                            raise KalenderFehler(f"{methode} {urlparse(url).path}: HTTP {r.status}")
                        return r.status, text, url, r.headers
                except aiohttp.ClientConnectorCertificateError:
                    raise KalenderFehler("Zertifikat des Servers wird nicht anerkannt – bei einem eigenen "
                                         "(selbst signierten) Zertifikat „Zertifikat prüfen“ ausschalten")
                except aiohttp.ClientConnectorError as e:
                    raise KalenderFehler(f"Server {e.host}:{e.port} nicht erreichbar – Adresse und Port prüfen")
                except aiohttp.ClientError as e:
                    raise KalenderFehler(f"Verbindung zum Server fehlgeschlagen: {e}")
                except TimeoutError:
                    raise KalenderFehler("Server antwortet nicht (Zeitüberschreitung)")
        raise KalenderFehler("Zu viele Umleitungen oder Anmeldeversuche")

    async def _propfind(self, url, xml, tiefe="0"):
        _, text, url, _ = await self.anfrage("PROPFIND", url, xml, {"Depth": tiefe,
                                             "Content-Type": "application/xml; charset=utf-8"}, ok=(207,))
        try:
            return ET.fromstring(text.encode()), url
        except ET.ParseError:
            raise KalenderFehler("Antwort des Servers ist kein gültiges WebDAV-XML – ist das die CalDAV-Adresse?")

    @staticmethod
    def _href(wurzel, pfad):
        el = wurzel.find(f".//{pfad}/d:href", NS)
        return el.text.strip() if el is not None and el.text else None

    # --- Kalender finden -----------------------------------------------------

    async def kalender_suchen(self):
        """Liste [{url, name}] der Kalender, in die Termine eingetragen werden können."""
        kandidaten = [self.url]
        p = urlparse(self.url)
        if p.path in ("", "/"):
            kandidaten.append(urljoin(self.url, "/.well-known/caldav"))
        letzter = None
        for start in kandidaten:
            try:
                return await self._suchen_ab(start)
            except KalenderFehler as e:
                if "Anmeldung" in str(e) or "Zertifikat" in str(e) or "erreichbar" in str(e):
                    raise
                letzter = e
        raise letzter or KalenderFehler("Kein Kalender gefunden")

    async def _suchen_ab(self, start):
        # 1. Ist die Adresse selbst schon ein Kalender?
        liste = await self._kalender_in(start, "0")
        if liste:
            return liste
        # 2. Principal → calendar-home-set → Kalender darin
        wurzel, basis = await self._propfind(start, PRINCIPAL)
        principal = self._href(wurzel, "d:current-user-principal")
        home = None
        if principal:
            wurzel, basis2 = await self._propfind(urljoin(basis, principal), HOME)
            home = self._href(wurzel, "c:calendar-home-set")
            if home:
                home = urljoin(basis2, home)
        if not home:
            wurzel, basis2 = await self._propfind(start, HOME)
            home = self._href(wurzel, "c:calendar-home-set")
            home = urljoin(basis2, home) if home else start
        liste = await self._kalender_in(home, "1")
        if not liste:
            raise KalenderFehler("Verbunden, aber keinen Kalender gefunden – ist für den Benutzer ein Kalender freigegeben?")
        return liste

    async def _kalender_in(self, url, tiefe):
        wurzel, basis = await self._propfind(url, LISTE, tiefe)
        ergebnis = []
        for antwort in wurzel.findall("d:response", NS):
            href = antwort.findtext("d:href", namespaces=NS)
            for ps in antwort.findall("d:propstat", NS):
                if "200" not in (ps.findtext("d:status", namespaces=NS) or ""):
                    continue
                prop = ps.find("d:prop", NS)
                if prop is None or prop.find("d:resourcetype/c:calendar", NS) is None:
                    continue
                arten = [c.get("name") for c in prop.findall("c:supported-calendar-component-set/c:comp", NS)]
                if arten and "VEVENT" not in arten:
                    continue                     # reine Aufgabenliste
                name = (prop.findtext("d:displayname", namespaces=NS) or "").strip()
                voll = urljoin(basis, href.strip())
                if not voll.endswith("/"):
                    voll += "/"
                ergebnis.append({"url": voll, "name": name or urlparse(voll).path.rstrip("/").rsplit("/", 1)[-1]})
        return ergebnis

    # --- Ereignisse ------------------------------------------------------------

    @staticmethod
    def ereignis_url(kalender, u):
        return urljoin(kalender if kalender.endswith("/") else kalender + "/",
                       re.sub(r"[^A-Za-z0-9._-]", "_", u) + ".ics")

    async def ablegen(self, kalender, u, text):
        await self.anfrage("PUT", self.ereignis_url(kalender, u), text,
                           {"Content-Type": "text/calendar; charset=utf-8"}, ok=(200, 201, 204))

    async def loeschen(self, kalender, u):
        await self.anfrage("DELETE", self.ereignis_url(kalender, u), ok=(200, 204, 404, 410))
