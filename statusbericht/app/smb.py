"""
Ablage auf einer SMB-Freigabe (Windows-Freigabe, NAS, Samba).

Nutzt smbprotocol (SMB 2/3). Der Zielordner kann die Platzhalter {jahr} und
{monat} enthalten; sie werden mit dem Beginn des Berichtszeitraums gefüllt,
z. B.  Statusberichte\\{jahr}\\{monat}.

Jeder SMB-Vorgang läuft in einem eigenen Python-Prozess (dieses Modul als
Skript). Stürzt dabei eine native Bibliothek ab (Kryptografie, Netzwerk), bleibt
das Add-on am Leben; der Absturzgrund samt C-Stack (faulthandler) landet im
Protokoll und als Fehlermeldung in der Oberfläche.
"""

import asyncio
import json
import logging
import os
import shutil
import signal
import sys
from datetime import date

_LOGGER = logging.getLogger("statusbericht.smb")

# Häufige SMB-Fehler in verständlicher Form
FEHLERTEXTE = {
    "STATUS_LOGON_FAILURE": "Anmeldung abgelehnt – Benutzername oder Passwort falsch",
    "STATUS_ACCESS_DENIED": "Zugriff verweigert – der Benutzer darf in diese Freigabe bzw. diesen Ordner nicht schreiben",
    "STATUS_BAD_NETWORK_NAME": "Freigabe nicht gefunden – bitte den Namen der Freigabe prüfen",
    "STATUS_ACCOUNT_DISABLED": "Das Benutzerkonto ist deaktiviert",
    "STATUS_PASSWORD_EXPIRED": "Das Passwort des Benutzers ist abgelaufen",
    "STATUS_ACCOUNT_LOCKED_OUT": "Das Benutzerkonto ist gesperrt",
    "STATUS_OBJECT_PATH_NOT_FOUND": "Ordner nicht gefunden",
    "STATUS_NOT_FOUND": "Freigabe nicht gefunden – bitte den Namen der Freigabe prüfen",
    "STATUS_DISK_FULL": "Auf der Freigabe ist kein Platz mehr",
    "socket was closed": "Der Server hat die Verbindung sofort beendet – häufig eine "
                         "Zugriffsbeschränkung des Servers (z. B. allow_hosts im Samba-Add-on), "
                         "verlangte Verschlüsselung/Signierung oder nur SMB1",
}


def fehlertext(e):
    text = str(e)
    for code, klartext in FEHLERTEXTE.items():
        if code in text:
            return klartext
    if "Connection refused" in text or "Errno 111" in text:
        return "Keine Verbindung – Server nicht erreichbar oder SMB-Port falsch"
    if "timed out" in text.lower() or "timeout" in text.lower():
        return "Zeitüberschreitung – Server nicht erreichbar"
    if "Name or service not known" in text or "Errno -2" in text or "Errno -3" in text:
        return "Servername unbekannt – bitte Hostname oder IP prüfen"
    return text


class SmbFehler(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Lokale Ablage (Ordner unter /share, z. B. Paperless-Eingang)
# --------------------------------------------------------------------------

SHARE = os.environ.get("SHARE_ORDNER", "/share")


def _lokal_ordner(optionen, von=None):
    """Zielordner unter /share oder None, wenn keine lokale Ablage eingestellt ist."""
    ordner = (optionen.get("ablage_ordner") or "").strip().replace("\\", "/").strip("/")
    if not ordner:
        return None
    if ordner.startswith("share/"):
        ordner = ordner[len("share/"):]
    if von is not None:
        ordner = ordner.replace("{jahr}", f"{von:%Y}").replace("{monat}", f"{von:%m}")
    pfad = os.path.normpath(os.path.join(SHARE, ordner))
    if pfad != SHARE and not pfad.startswith(SHARE + os.sep):
        raise SmbFehler("Ablageordner muss unter /share liegen")
    return pfad


def _lokal_kopieren(optionen, quelle, von=None):
    ordner = _lokal_ordner(optionen, von)
    try:
        os.makedirs(ordner, exist_ok=True)
        ziel = os.path.join(ordner, os.path.basename(quelle))
        # Erst unter anderem Namen schreiben, damit z. B. Paperless keine halbe Datei liest
        teil = ziel + ".part"
        shutil.copyfile(quelle, teil)
        os.replace(teil, ziel)
    except OSError as e:
        raise SmbFehler(f"Ablage in {ordner} fehlgeschlagen: {e.strerror or e}") from e
    return ziel


def _lokal_pruefen(optionen):
    ordner = _lokal_ordner(optionen)
    # Ordner mit Platzhaltern entstehen erst beim Ablegen – den festen Teil davor prüfen
    if "{" in ordner:
        ordner = ordner[:ordner.index("{")].rstrip("/") or SHARE
    if not os.path.isdir(ordner):
        raise SmbFehler(f"Ordner {ordner} gibt es nicht – bitte Pfad prüfen")
    if not os.access(ordner, os.W_OK):
        raise SmbFehler(f"In {ordner} darf nicht geschrieben werden")
    return {"ziel": ordner, "eintraege": len(os.listdir(ordner))}


def _teile(optionen):
    server = (optionen.get("smb_server") or "").strip().strip("\\/")
    freigabe = (optionen.get("smb_freigabe") or "").strip().strip("\\/")
    if not server or not freigabe:
        raise SmbFehler("SMB-Server oder Freigabe nicht konfiguriert")
    return server, freigabe


def _ordner(optionen, von=None):
    ordner = (optionen.get("smb_ordner") or "").strip().replace("/", "\\").strip("\\")
    if von is not None:
        ordner = ordner.replace("{jahr}", f"{von:%Y}").replace("{monat}", f"{von:%m}")
    return ordner


def ziel_text(optionen):
    """Zielangabe für die Anzeige, z. B. \\\\nas\\daten\\Statusberichte oder /share/…"""
    try:
        lokal = _lokal_ordner(optionen)
        if lokal:
            return lokal
    except SmbFehler as e:
        return str(e)
    try:
        server, freigabe = _teile(optionen)
    except SmbFehler:
        return ""
    ordner = _ordner(optionen)
    return f"\\\\{server}\\{freigabe}" + (f"\\{ordner}" if ordner else "")


def _verbindung(optionen):
    """Gemeinsame Parameter für alle smbclient-Aufrufe (inkl. Port)."""
    return {
        "username": optionen.get("smb_benutzer") or None,
        "password": optionen.get("smb_passwort") or None,
        "port": int(optionen.get("smb_port") or 445),
        "connection_timeout": 30,
    }


def _hochladen(optionen, pfad, von=None):
    import smbclient

    server, freigabe = _teile(optionen)
    ordner = _ordner(optionen, von)
    ziel_ordner = f"\\\\{server}\\{freigabe}" + (f"\\{ordner}" if ordner else "")
    ziel = f"{ziel_ordner}\\{os.path.basename(pfad)}"
    verbindung = _verbindung(optionen)

    try:
        smbclient.register_session(server, **verbindung)
        if ordner:
            smbclient.makedirs(ziel_ordner, exist_ok=True, **verbindung)
        with open(pfad, "rb") as quelle, \
                smbclient.open_file(ziel, mode="wb", **verbindung) as datei:
            shutil.copyfileobj(quelle, datei)
    except SmbFehler:
        raise
    except Exception as e:
        raise SmbFehler(fehlertext(e)) from e
    finally:
        # Verbindungen nicht offen halten – der nächste Bericht kommt erst morgen
        smbclient.reset_connection_cache()
    return ziel


def _pruefen(optionen):
    import smbclient

    server, freigabe = _teile(optionen)
    wurzel = f"\\\\{server}\\{freigabe}"
    verbindung = _verbindung(optionen)
    try:
        smbclient.register_session(server, **verbindung)
        eintraege = smbclient.listdir(wurzel, **verbindung)
    except Exception as e:
        raise SmbFehler(fehlertext(e)) from e
    finally:
        smbclient.reset_connection_cache()
    return {"ziel": ziel_text(optionen), "eintraege": len(eintraege)}


# --------------------------------------------------------------------------
# Ausführung im eigenen Prozess
# --------------------------------------------------------------------------

ZEITLIMIT = 120


async def _im_prozess(auftrag):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-X", "faulthandler", os.path.abspath(__file__),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE)
    try:
        aus, err = await asyncio.wait_for(
            proc.communicate(json.dumps(auftrag).encode()), ZEITLIMIT)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise SmbFehler(f"Zeitüberschreitung nach {ZEITLIMIT} s – Server antwortet nicht")
    fehlerausgabe = err.decode("utf-8", "replace").strip()
    if proc.returncode != 0:
        if proc.returncode < 0:
            try:
                name = signal.Signals(-proc.returncode).name
            except ValueError:
                name = f"Signal {-proc.returncode}"
            grund = f"abgestürzt ({name})"
        else:
            grund = f"mit Code {proc.returncode} beendet"
        _LOGGER.error("SMB-Prozess %s. Ausgabe:\n%s", grund, fehlerausgabe[-4000:])
        letzte = fehlerausgabe.splitlines()[-1] if fehlerausgabe else ""
        raise SmbFehler(f"SMB-Modul {grund}" + (f": {letzte}" if letzte else "")
                        + " – Details im Protokoll")
    if fehlerausgabe:
        _LOGGER.debug("SMB-Prozess: %s", fehlerausgabe[-2000:])
    try:
        ergebnis = json.loads(aus.decode())
    except ValueError:
        raise SmbFehler("SMB-Modul lieferte keine gültige Antwort – Details im Protokoll")
    if "fehler" in ergebnis:
        raise SmbFehler(ergebnis["fehler"])
    return ergebnis["ergebnis"]


async def hochladen(optionen, pfad, von=None):
    if _lokal_ordner(optionen):
        ziel = await asyncio.to_thread(_lokal_kopieren, optionen, pfad, von)
        _LOGGER.info("Abgelegt: %s", ziel)
        return ziel
    ziel = await _im_prozess({"aktion": "hochladen", "optionen": optionen, "pfad": pfad,
                              "von": von.isoformat() if von else None})
    _LOGGER.info("Auf SMB abgelegt: %s", ziel)
    return ziel


async def pruefen(optionen):
    """Meldet sich an und liest die Freigabe – zum Testen der Einstellungen."""
    if _lokal_ordner(optionen):
        return _lokal_pruefen(optionen)
    return await _im_prozess({"aktion": "pruefen", "optionen": optionen})


def _hauptprogramm():
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format="%(levelname)s [%(name)s] %(message)s")
    auftrag = json.load(sys.stdin)
    try:
        if auftrag["aktion"] == "pruefen":
            ergebnis = _pruefen(auftrag["optionen"])
        else:
            von = date.fromisoformat(auftrag["von"][:10]) if auftrag.get("von") else None
            ergebnis = _hochladen(auftrag["optionen"], auftrag["pfad"], von)
        print(json.dumps({"ergebnis": ergebnis}))
    except SmbFehler as e:
        print(json.dumps({"fehler": str(e)}))
    except Exception as e:
        print(json.dumps({"fehler": fehlertext(e)}))


if __name__ == "__main__":
    _hauptprogramm()
