"""
Ablage auf einer SMB-Freigabe (Windows-Freigabe, NAS, Samba).

Nutzt smbprotocol (SMB 2/3, reines Python). Der Zielordner kann die
Platzhalter {jahr} und {monat} enthalten; sie werden mit dem Beginn des
Berichtszeitraums gefüllt, z. B.  Statusberichte\\{jahr}\\{monat}.
"""

import asyncio
import logging
import os
import shutil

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
    """Zielangabe für die Anzeige, z. B. \\\\nas\\daten\\Statusberichte"""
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
    _LOGGER.info("Auf SMB abgelegt: %s", ziel)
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


async def hochladen(optionen, pfad, von=None):
    return await asyncio.to_thread(_hochladen, optionen, pfad, von)


async def pruefen(optionen):
    """Meldet sich an und liest die Freigabe – zum Testen der Einstellungen."""
    return await asyncio.to_thread(_pruefen, optionen)
