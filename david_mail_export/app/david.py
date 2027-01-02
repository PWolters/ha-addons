"""IMAP-Zugriff auf den David Mail Access Server.

David beherrscht nur einen Teil von IMAP. Deshalb gilt hier:
- SEARCH immer ohne CHARSET (mit CHARSET liefert David leere Treffer)
- nur UID-Befehle (FETCH/STORE ohne UID beantwortet David mit BAD)
- nach dem Löschen nachsehen, ob die Mail wirklich weg ist
"""
import base64
import imaplib
import re
import ssl
import time
from datetime import date

# Lange Trefferlisten passen sonst nicht in eine Antwortzeile
imaplib._MAXLINE = 10_000_000

MONATE = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class DavidFehler(Exception):
    """Verbindung, Anmeldung oder Ordner – betrifft die ganze Quelle."""


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def utf7_kodieren(name: str) -> str:
    """Ordnername in „modified UTF-7“ (RFC 3501), nötig für Umlaute."""
    aus, puffer = [], ""

    def leeren():
        nonlocal puffer
        if puffer:
            b = base64.b64encode(puffer.encode("utf-16-be")).decode().rstrip("=")
            aus.append("&" + b.replace("/", ",") + "-")
            puffer = ""

    for z in name:
        if 0x20 <= ord(z) <= 0x7E:
            leeren()
            aus.append("&-" if z == "&" else z)
        else:
            puffer += z
    leeren()
    return "".join(aus)


def utf7_dekodieren(name: str) -> str:
    def ersatz(m):
        if not m.group(1):
            return "&"
        b = m.group(1).replace(",", "/")
        return base64.b64decode(b + "=" * (-len(b) % 4)).decode("utf-16-be", "replace")

    return re.sub(r"&([A-Za-z0-9+,]*)-", ersatz, name)


class David:
    def __init__(self, optionen: dict, ordner: dict):
        self.o = optionen
        self.ordner = ordner
        self.imap = None
        self.uidvalidity = ""

    def __enter__(self):
        o = self.o
        art = o["david_verschluesselung"]
        kontext = ssl.create_default_context()
        if not o["zertifikat_pruefen"]:
            kontext.check_hostname = False
            kontext.verify_mode = ssl.CERT_NONE
        try:
            if art == "ssl":
                self.imap = imaplib.IMAP4_SSL(o["david_server"], o["david_port"],
                                              ssl_context=kontext, timeout=60)
            else:
                self.imap = imaplib.IMAP4(o["david_server"], o["david_port"], timeout=60)
                if art == "starttls":
                    self.imap.starttls(kontext)
        except (OSError, imaplib.IMAP4.error) as e:
            self._ende()
            raise DavidFehler(f"David-Server {o['david_server']}:{o['david_port']} "
                              f"nicht erreichbar: {e}") from e
        self.imap._encoding = "utf-8"
        try:
            # imaplib setzt nur das Passwort in Anführungszeichen, nicht den Benutzer
            self.imap.login(_quote(self.ordner["benutzer"]), self.ordner["passwort"])
        except (OSError, imaplib.IMAP4.error) as e:
            self._ende()
            raise DavidFehler(f"Anmeldung als „{self.ordner['benutzer']}“ "
                              f"abgelehnt: {e}") from e
        return self

    def __exit__(self, *_):
        self._ende()

    def _ende(self):
        if self.imap is not None:
            try:
                self.imap.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
            self.imap = None

    def verfuegbare_ordner(self) -> list[str]:
        try:
            typ, daten = self.imap.list()
        except (OSError, imaplib.IMAP4.error):
            return []
        namen = []
        for zeile in daten or []:
            if isinstance(zeile, tuple):       # Name kam als Literal
                namen.append(utf7_dekodieren(zeile[1].decode("utf-8", "replace")))
                continue
            if not zeile:
                continue
            m = re.match(rb'\(.*?\)\s+(?:"(?:\\.|[^"])*"|NIL)\s+(.+)$', zeile)
            if m:
                n = m.group(1).decode("utf-8", "replace").strip()
                if n.startswith('"') and n.endswith('"'):
                    n = re.sub(r"\\(.)", r"\1", n[1:-1])
                namen.append(utf7_dekodieren(n))
        return namen

    def oeffnen(self, schreibend: bool):
        name = self.ordner.get("imap_ordner") or "INBOX"
        try:
            kodiert = _quote(utf7_kodieren(name))
            try:
                typ, daten = self.imap.select(kodiert, readonly=not schreibend)
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error:
                if schreibend:
                    raise
                typ, daten = self.imap.select(kodiert)     # falls David EXAMINE nicht kennt
        except (OSError, imaplib.IMAP4.error) as e:
            raise DavidFehler(f"Ordner „{name}“ lässt sich nicht öffnen: {e}") from e
        if typ != "OK":
            vorhanden = ", ".join(self.verfuegbare_ordner()) or "keine Angabe von David"
            raise DavidFehler(f"Ordner „{name}“ gibt es für diesen Login nicht. "
                              f"Vorhanden: {vorhanden}")
        _, uv = self.imap.response("UIDVALIDITY")
        self.uidvalidity = uv[0].decode() if uv and uv[0] else "0"

    def uids(self, ab: date | None = None) -> list[int]:
        kriterium = "ALL"
        if ab:
            kriterium = f"SINCE {ab.day}-{MONATE[ab.month - 1]}-{ab.year}"
        try:
            typ, daten = self.imap.uid("SEARCH", kriterium)
        except (OSError, imaplib.IMAP4.error) as e:
            raise DavidFehler(f"Suche fehlgeschlagen: {e}") from e
        if typ != "OK":
            raise DavidFehler(f"Suche fehlgeschlagen: {daten}")
        return sorted({int(u) for z in daten if z for u in z.split()})

    def holen(self, uid: int) -> bytes | None:
        """Komplette Mail, ohne sie als gelesen zu markieren."""
        try:
            typ, daten = self.imap.uid("FETCH", str(uid), "(BODY.PEEK[])")
        except (OSError, imaplib.IMAP4.error) as e:
            raise DavidFehler(f"Mail {uid} nicht abrufbar: {e}") from e
        for teil in daten or []:
            if isinstance(teil, tuple) and teil[1]:
                return teil[1]
        return None

    def kopieren(self, uid: int, roh: bytes, datum, ziel: "David") -> list[int]:
        """Kopiert eine Mail in den in `ziel` geöffneten Ordner. Gibt die dort neu
        aufgetauchten Nummern zurück – leer, wenn David zugestimmt hat, aber nichts ankam."""
        vorher = set(ziel.uids())
        name = _quote(utf7_kodieren(ziel.ordner.get("imap_ordner") or "INBOX"))
        antwort = "COPY nicht möglich"
        ok = False
        if ziel.ordner["benutzer"] == self.ordner["benutzer"]:
            try:
                typ, daten = self.imap.uid("COPY", str(uid), name)
                ok, antwort = typ == "OK", daten
            except imaplib.IMAP4.abort as e:
                raise DavidFehler(f"Verbindung beim Kopieren verloren: {e}") from e
            except (OSError, imaplib.IMAP4.error) as e:
                antwort = e
        if not ok:                 # anderer Login oder COPY unbekannt: Mail dort neu ablegen
            zeit = imaplib.Time2Internaldate(datum) if datum else None
            try:
                typ, daten = ziel.imap.append(name, None, zeit, roh)
                ok, antwort = typ == "OK", daten
            except (OSError, imaplib.IMAP4.error) as e:
                antwort = e
        # Nachsehen statt glauben – auch nach einem Fehler kann die Mail angekommen sein
        for versuch in range(3):
            try:
                ziel.oeffnen(schreibend=False)
                neu = set(ziel.uids()) - vorher
            except DavidFehler:
                if ok:
                    return []
                raise
            if neu:
                return sorted(neu, reverse=True)
            if not ok:
                raise DavidFehler(f"David lehnt das Verschieben ab: {antwort}")
            time.sleep(1)
        return []

    def loeschen(self, uids: list[int]) -> list[int]:
        """Löscht die Mails und gibt die zurück, die danach noch da sind."""
        try:
            for uid in uids:
                self.imap.uid("STORE", str(uid), "+FLAGS", r"(\Deleted)")
            self.imap.expunge()
        except (OSError, imaplib.IMAP4.error) as e:
            raise DavidFehler(f"Löschen abgelehnt: {e}") from e
        rest = set(self.uids())
        return [u for u in uids if u in rest]
