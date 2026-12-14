"""
Analyse der Recorder-Datenbank von Home Assistant.

Ermittelt, welche Tabellen, Entitäten, Statistiken und Ereignistypen wie viel
Platz belegen. Unterstützt SQLite (Standard) und MariaDB/MySQL.

Die Datenbank wird nur gelesen: SQLite wird mit mode=ro und query_only geöffnet,
bei MariaDB genügt ein Benutzer mit SELECT-Rechten.
"""

import logging
import os
import re
import sqlite3
import time
from urllib.parse import unquote, urlparse

_LOGGER = logging.getLogger("datenbankbericht.analyse")

CONFIG_ORDNER = os.environ.get("HA_CONFIG_ORDNER", "/homeassistant")
STANDARD_SQLITE = os.path.join(CONFIG_ORDNER, "home-assistant_v2.db")


# --------------------------------------------------------------------------
# Datenbank-URL ermitteln
# --------------------------------------------------------------------------

def _secret(name):
    try:
        with open(os.path.join(CONFIG_ORDNER, "secrets.yaml"), encoding="utf-8") as f:
            for zeile in f:
                m = re.match(rf"^{re.escape(name)}\s*:\s*(.+?)\s*$", zeile)
                if m:
                    return m.group(1).strip().strip("'\"")
    except OSError:
        pass
    return None


AUSGESCHLOSSEN = {".storage", "custom_components", "www", "node_modules", "deps",
                  "tts", "backups", ".cloud", "blueprints", "esphome", ".git"}
DB_SCHEMATA = ("mysql://", "mysql+pymysql://", "mariadb://", "postgresql://", "sqlite://")


def _yaml_dateien():
    """configuration.yaml zuerst, dann alle übrigen YAML-Dateien (Packages, !include …)."""
    erste = os.path.join(CONFIG_ORDNER, "configuration.yaml")
    dateien = [erste]
    for wurzel, ordner, namen in os.walk(CONFIG_ORDNER):
        ordner[:] = sorted(o for o in ordner if o not in AUSGESCHLOSSEN)
        if wurzel.count(os.sep) - CONFIG_ORDNER.count(os.sep) > 4:
            ordner[:] = []
        for n in sorted(namen):
            pfad = os.path.join(wurzel, n)
            if n.endswith((".yaml", ".yml")) and n != "secrets.yaml" and pfad != erste:
                dateien.append(pfad)
    return dateien


def _wert(roh):
    wert = roh.split(" #")[0].strip()
    if wert.startswith("!secret"):
        return _secret(wert.split(None, 1)[1].strip())
    return wert.strip("'\"")


def db_url_aus_konfiguration():
    """
    Sucht die Recorder-Datenbank in der YAML-Konfiguration. Liefert (url, quelle)
    oder (None, None). Reihenfolge:
      1. `db_url:` in einem `recorder:`-Abschnitt (configuration.yaml, Packages)
      2. `db_url:` in irgendeiner YAML-Datei (z. B. per `recorder: !include …`)
      3. ein Eintrag in secrets.yaml, dessen Wert eine Datenbank-URL ist
    Jeweils auch mit !secret.
    """
    texte = []
    for datei in _yaml_dateien():
        try:
            with open(datei, encoding="utf-8") as f:
                texte.append((datei, f.read()))
        except (OSError, UnicodeDecodeError):
            continue

    for datei, text in texte:
        for m in re.finditer(r"^([ \t]*)recorder:[ \t]*\n((?:\1[ \t]+.*\n|[ \t]*\n)*)",
                             text, re.MULTILINE):
            zeile = re.search(r"^\s+db_url\s*:\s*(.+?)\s*$", m.group(2), re.MULTILINE)
            if zeile and _wert(zeile.group(1)):
                return _wert(zeile.group(1)), os.path.relpath(datei, CONFIG_ORDNER)

    for datei, text in texte:
        zeile = re.search(r"^\s*db_url\s*:\s*(.+?)\s*$", text, re.MULTILINE)
        if zeile and _wert(zeile.group(1)):
            return _wert(zeile.group(1)), os.path.relpath(datei, CONFIG_ORDNER)

    try:
        with open(os.path.join(CONFIG_ORDNER, "secrets.yaml"), encoding="utf-8") as f:
            for zeile in f:
                m = re.match(r"^([\w-]+)\s*:\s*['\"]?([a-z+]+://\S+?)['\"]?\s*$", zeile)
                if m and m.group(2).startswith(DB_SCHEMATA):
                    return m.group(2), f"secrets.yaml ({m.group(1)})"
    except OSError:
        pass
    return None, None


def db_url_ermitteln(option):
    """Option > configuration.yaml > Standard-SQLite."""
    if option and option.strip():
        return option.strip(), "Option"
    url, datei = db_url_aus_konfiguration()
    if url:
        return url, datei
    return f"sqlite:///{STANDARD_SQLITE}", "Standard"


def diagnose():
    """
    Datenbankdateien im Konfigurationsordner (*.db*, *corrupt*) mit Größe,
    Änderungszeit und Dateikopf – zum Aufspüren alter oder umbenannter Dateien.
    """
    eintraege = []
    try:
        namen = sorted(os.listdir(CONFIG_ORDNER))
    except OSError as e:
        return {"fehler": str(e), "dateien": [], "sqlite": sqlite3.sqlite_version}
    for name in namen:
        if not (".db" in name or "corrupt" in name):
            continue
        pfad = os.path.join(CONFIG_ORDNER, name)
        if not os.path.isfile(pfad):
            continue
        st = os.stat(pfad)
        kopf = ""
        try:
            with open(pfad, "rb") as f:
                roh = f.read(16)
            kopf = "SQLite" if roh.startswith(b"SQLite format 3") else (
                "leer" if not roh else ("Nullen" if not roh.strip(b"\0") else roh[:8].hex()))
        except OSError as e:
            kopf = str(e)
        eintraege.append({"name": name, "bytes": st.st_size, "geaendert": st.st_mtime,
                          "kopf": kopf})
    return {"dateien": eintraege, "sqlite": sqlite3.sqlite_version}


def url_ohne_passwort(url):
    return re.sub(r"(://[^:/@]+):[^@]*@", r"\1:***@", url)


# --------------------------------------------------------------------------
# Verbindung
# --------------------------------------------------------------------------

class Verbindung:

    def __init__(self, url):
        self.url = url
        teile = urlparse(url)
        schema = teile.scheme.split("+")[0].lower()
        if schema == "sqlite":
            pfad = unquote(url.split("://", 1)[1])
            if pfad.startswith("/"):
                pfad = pfad[1:] if pfad.startswith("//") else pfad
            # /config ist im Add-on unter /homeassistant eingebunden
            if pfad.startswith("/config/"):
                pfad = os.path.join(CONFIG_ORDNER, pfad[len("/config/"):])
            if not os.path.exists(pfad):
                raise RuntimeError(f"SQLite-Datenbank nicht gefunden: {pfad}")
            self.typ = "sqlite"
            self.pfad = pfad
            self._con = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=60)
            self._con.execute("PRAGMA query_only = 1")
        elif schema in ("mysql", "mariadb"):
            import pymysql
            self.typ = "mysql"
            self.pfad = None
            self._con = pymysql.connect(
                host=teile.hostname or "localhost",
                port=teile.port or 3306,
                user=unquote(teile.username or ""),
                password=unquote(teile.password or ""),
                database=(teile.path or "/").lstrip("/"),
                charset="utf8mb4",
                read_timeout=1800,
            )
        else:
            raise RuntimeError(f"Datenbanktyp „{schema}“ wird nicht unterstützt "
                               "(nur SQLite und MariaDB/MySQL)")

    def abfrage(self, sql, params=()):
        if self.typ == "mysql":
            sql = sql.replace("?", "%s")
        cur = self._con.cursor()
        try:
            cur.execute(sql, params)
            return cur.fetchall()
        finally:
            cur.close()

    def wert(self, sql, params=()):
        zeilen = self.abfrage(sql, params)
        return zeilen[0][0] if zeilen else None

    def schliessen(self):
        try:
            self._con.close()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Einzelne Auswertungen
# --------------------------------------------------------------------------

def _text(e):
    return str(e) or type(e).__name__


def _tabellen_namen(v):
    if v.typ == "sqlite":
        return [r[0] for r in v.abfrage(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return [r[0] for r in v.abfrage(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE()")]


def _tabellen_groessen(v):
    """{tabelle: bytes inkl. Indizes} oder {} wenn nicht ermittelbar."""
    if v.typ == "mysql":
        return {r[0]: int(r[1] or 0) for r in v.abfrage(
            "SELECT table_name, data_length + index_length FROM information_schema.tables "
            "WHERE table_schema = DATABASE()")}
    try:
        zuordnung = {r[0]: r[1] for r in v.abfrage(
            "SELECT name, tbl_name FROM sqlite_master WHERE type IN ('table', 'index')")}
        groessen = {}
        for name, byte in v.abfrage("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name"):
            tabelle = zuordnung.get(name, name)
            groessen[tabelle] = groessen.get(tabelle, 0) + int(byte or 0)
        return groessen
    except sqlite3.Error as e:
        _LOGGER.warning("dbstat nicht verfügbar (%s) – Größen werden geschätzt", e)
        return {}


def _gesamtgroesse(v):
    if v.typ == "mysql":
        return int(v.wert("SELECT SUM(data_length + index_length) FROM information_schema.tables "
                          "WHERE table_schema = DATABASE()") or 0), {}
    dateien = {}
    for endung in ("", "-wal", "-shm"):
        pfad = v.pfad + endung
        if os.path.exists(pfad):
            dateien[os.path.basename(pfad)] = os.path.getsize(pfad)
    return sum(dateien.values()), dateien


def _anteil(byte_tabelle, teil, summe):
    if not byte_tabelle or not summe:
        return None
    return int(byte_tabelle * teil / summe)


def _entitaeten_einzeln(v, seit):
    """
    Ersatz bei beschädigter Datenbank: jede Entität einzeln zählen (über den
    Index auf metadata_id). Nur Entitäten in beschädigten Bereichen fehlen.
    """
    zeilen, unlesbar = [], []
    for mid, eid in v.abfrage("SELECT metadata_id, entity_id FROM states_meta"):
        try:
            anzahl, anzahl_24h = v.abfrage(
                "SELECT COUNT(*), SUM(CASE WHEN last_updated_ts >= ? THEN 1 ELSE 0 END) "
                "FROM states WHERE metadata_id = ?", (seit, mid))[0]
            if anzahl:
                zeilen.append((mid, eid, anzahl, anzahl_24h))
        except Exception:
            unlesbar.append(eid)
    return zeilen, unlesbar


def _entitaeten(v, groessen, seit, fehler=None):
    try:
        zeilen = v.abfrage(
            "SELECT m.metadata_id, m.entity_id, COUNT(*), "
            "SUM(CASE WHEN s.last_updated_ts >= ? THEN 1 ELSE 0 END) "
            "FROM states s JOIN states_meta m ON s.metadata_id = m.metadata_id "
            "GROUP BY m.metadata_id, m.entity_id", (seit,))
    except Exception as e:
        _LOGGER.warning("Entitäten gesamt nicht lesbar (%s) – zähle einzeln", e)
        zeilen, unlesbar = _entitaeten_einzeln(v, seit)
        if fehler is not None:
            fehler.append(f"Entitäten: {_text(e)} – einzeln gezählt, {len(unlesbar)} nicht lesbar"
                          + (f" (z. B. {', '.join(unlesbar[:5])})" if unlesbar else ""))
    attr = {}
    try:
        attr = {r[0]: int(r[1] or 0) for r in v.abfrage(
            "SELECT x.metadata_id, SUM(LENGTH(a.shared_attrs)) FROM "
            "(SELECT DISTINCT metadata_id, attributes_id FROM states "
            " WHERE attributes_id IS NOT NULL) x "
            "JOIN state_attributes a ON a.attributes_id = x.attributes_id "
            "GROUP BY x.metadata_id")}
    except Exception as e:
        _LOGGER.warning("Attributgrößen nicht ermittelbar: %s", e)
        if fehler is not None:
            fehler.append(f"Attributgrößen: {_text(e)}")

    summe_zeilen = sum(int(r[2]) for r in zeilen) or 1
    summe_attr = sum(attr.values()) or 1
    b_states = groessen.get("states")
    b_attr = groessen.get("state_attributes")

    ergebnis = []
    for mid, eid, anzahl, anzahl_24h in zeilen:
        anzahl = int(anzahl)
        teil_states = _anteil(b_states, anzahl, summe_zeilen)
        teil_attr = _anteil(b_attr, attr.get(mid, 0), summe_attr)
        byte = None
        if teil_states is not None or teil_attr is not None:
            byte = (teil_states or 0) + (teil_attr or 0)
        ergebnis.append({
            "entity_id": eid,
            "zeilen": anzahl,
            "zeilen_24h": int(anzahl_24h or 0),
            "attribut_bytes": attr.get(mid, 0),
            "bytes": byte,
        })
    ergebnis.sort(key=lambda e: (e["bytes"] or 0, e["zeilen"]), reverse=True)
    return ergebnis


def _statistiken(v, groessen):
    lang = {r[0]: int(r[1]) for r in v.abfrage(
        "SELECT metadata_id, COUNT(*) FROM statistics GROUP BY metadata_id")}
    kurz = {r[0]: int(r[1]) for r in v.abfrage(
        "SELECT metadata_id, COUNT(*) FROM statistics_short_term GROUP BY metadata_id")}
    meta = v.abfrage("SELECT id, statistic_id, name, unit_of_measurement FROM statistics_meta")
    s_lang = sum(lang.values()) or 1
    s_kurz = sum(kurz.values()) or 1
    ergebnis = []
    for mid, sid, name, einheit in meta:
        l, k = lang.get(mid, 0), kurz.get(mid, 0)
        if not (l or k):
            continue
        b1 = _anteil(groessen.get("statistics"), l, s_lang)
        b2 = _anteil(groessen.get("statistics_short_term"), k, s_kurz)
        byte = None if b1 is None and b2 is None else (b1 or 0) + (b2 or 0)
        ergebnis.append({"statistic_id": sid, "name": name, "einheit": einheit,
                         "zeilen_stunde": l, "zeilen_5min": k, "bytes": byte})
    ergebnis.sort(key=lambda e: (e["bytes"] or 0, e["zeilen_stunde"] + e["zeilen_5min"]),
                  reverse=True)
    return ergebnis


def _ereignisse(v, groessen, seit):
    zeilen = v.abfrage(
        "SELECT t.event_type, COUNT(*), "
        "SUM(CASE WHEN e.time_fired_ts >= ? THEN 1 ELSE 0 END) "
        "FROM events e JOIN event_types t ON e.event_type_id = t.event_type_id "
        "GROUP BY t.event_type", (seit,))
    summe = sum(int(r[1]) for r in zeilen) or 1
    b_events = (groessen.get("events") or 0) + (groessen.get("event_data") or 0) or None
    ergebnis = [{"event_type": t, "zeilen": int(n), "zeilen_24h": int(n24 or 0),
                 "bytes": _anteil(b_events, int(n), summe)} for t, n, n24 in zeilen]
    ergebnis.sort(key=lambda e: e["zeilen"], reverse=True)
    return ergebnis


# --------------------------------------------------------------------------
# Zustand der Datenbank
# --------------------------------------------------------------------------

def _zustand(v):
    """
    SQLite: PRAGMA quick_check (liest jede Seite, prüft die Struktur).
    Rückgabe: {"geprueft": bool, "intakt": bool|None, "meldungen": [...]}
    """
    if v.typ != "sqlite":
        return {"geprueft": False, "intakt": None, "meldungen": []}
    try:
        zeilen = [r[0] for r in v.abfrage("PRAGMA quick_check(20)")]
    except Exception as e:
        return {"geprueft": True, "intakt": False, "meldungen": [_text(e)]}
    intakt = zeilen == ["ok"]
    return {"geprueft": True, "intakt": intakt, "meldungen": [] if intakt else zeilen}


# --------------------------------------------------------------------------
# Gesamtanalyse
# --------------------------------------------------------------------------

def analysieren(url, pruefen=True):
    """
    Führt alle Auswertungen aus. Läuft synchron (im Thread aufrufen).

    Jede Auswertung läuft für sich: Ist die Datenbank beschädigt, fehlen nur
    die betroffenen Teile, der Bericht entsteht trotzdem und nennt die Fehler.
    """
    beginn = time.monotonic()
    v = Verbindung(url)
    fehler = []

    def schritt(name, funktion, *args, standard=None):
        t0 = time.monotonic()
        try:
            return funktion(*args)
        except Exception as e:
            _LOGGER.error("Auswertung %s fehlgeschlagen: %s", name, e)
            fehler.append(f"{name}: {_text(e)}")
            return standard
        finally:
            _LOGGER.debug("%s: %.1f s", name, time.monotonic() - t0)

    try:
        jetzt = time.time()
        seit = jetzt - 86400

        if v.typ == "sqlite":
            letzte = max(os.path.getmtime(v.pfad + e) for e in ("", "-wal")
                         if os.path.exists(v.pfad + e) and
                         (e == "" or os.path.getsize(v.pfad + e) > 0))
            if jetzt - letzte > 86400:
                stand = time.strftime("%d.%m.%Y", time.localtime(letzte))
                fehler.append(
                    f"Hinweis: {os.path.basename(v.pfad)} wird seit {stand} nicht mehr "
                    "beschrieben – der Recorder nutzt vermutlich eine andere Datenbank "
                    "(z. B. MariaDB). Dann in den Optionen db_url eintragen.")

        zustand = (schritt("Integritätsprüfung", _zustand, v,
                           standard={"geprueft": True, "intakt": False, "meldungen": []})
                   if pruefen else {"geprueft": False, "intakt": None, "meldungen": []})
        if zustand.get("intakt") is False:
            _LOGGER.error("Datenbank ist beschädigt: %s", "; ".join(zustand["meldungen"][:5]))

        gesamt, dateien = schritt("Gesamtgröße", _gesamtgroesse, v, standard=(0, {}))
        groessen = schritt("Tabellengrößen", _tabellen_groessen, v, standard={})

        tabellen = []
        for name in schritt("Tabellenliste", _tabellen_namen, v, standard=[]):
            anzahl = schritt(f"Zeilen {name}",
                             lambda n=name: int(v.wert(f"SELECT COUNT(*) FROM {n}") or 0))
            tabellen.append({"name": name, "zeilen": anzahl, "bytes": groessen.get(name)})
        tabellen.sort(key=lambda t: (t["bytes"] or 0, t["zeilen"] or 0), reverse=True)

        aeltester = schritt("Ältester Zustand",
                            v.wert, "SELECT MIN(last_updated_ts) FROM states")
        schema = schritt("Schema-Version",
                         v.wert, "SELECT MAX(schema_version) FROM schema_changes")

        ergebnis = {
            "zeitpunkt": jetzt,
            "typ": v.typ,
            "url": url_ohne_passwort(url),
            "pfad": v.pfad,
            "schema": schema,
            "zustand": zustand,
            "gesamt_bytes": gesamt,
            "dateien": dateien,
            "groessen_bekannt": bool(groessen),
            "tabellen": tabellen,
            "aeltester_ts": aeltester,
            "entitaeten": schritt("Entitäten", _entitaeten, v, groessen, seit, fehler,
                                 standard=[]),
            "statistiken": schritt("Statistiken", _statistiken, v, groessen, standard=[]),
            "ereignisse": schritt("Ereignisse", _ereignisse, v, groessen, seit, standard=[]),
            "fehler": fehler,
        }
        ergebnis["dauer_s"] = round(time.monotonic() - beginn, 1)
        _LOGGER.info("Analyse fertig in %.1f s (%s, %.1f MB, %d Fehler)", ergebnis["dauer_s"],
                     v.typ, gesamt / 1e6, len(fehler))
        return ergebnis
    finally:
        v.schliessen()
