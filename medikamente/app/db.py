"""
Datenhaltung in SQLite (/data/medikamente.db).

Zeiten werden als lokale Ortszeit im Format "YYYY-MM-DDTHH:MM[:SS]" gespeichert.
Alle Daten gehören zu einer Person (Profil); jede Person ist einem
Home-Assistant-Benutzer zugeordnet.
"""

import json
import os
import shutil
import sqlite3
import threading

DB_DATEI = os.environ.get("DB_DATEI", "/data/medikamente.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS personen (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    ha_user_id TEXT UNIQUE,            -- NULL = noch keinem HA-Benutzer zugeordnet
    ha_user_name TEXT NOT NULL DEFAULT '',
    einstellungen TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS medikamente (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    staerke TEXT NOT NULL DEFAULT '',
    einheit TEXT NOT NULL DEFAULT 'Tablette',
    vorrat REAL,                       -- NULL = Vorrat wird nicht gezählt
    packung REAL,                      -- Stück pro Packung
    essen_vorher_min INTEGER NOT NULL DEFAULT 0,
    essen_nachher_min INTEGER NOT NULL DEFAULT 0,
    hinweis TEXT NOT NULL DEFAULT '',
    aktiv INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS plan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    medikament_id INTEGER NOT NULL REFERENCES medikamente(id),
    uhrzeit TEXT NOT NULL,             -- HH:MM
    menge REAL NOT NULL DEFAULT 1,
    wochentage TEXT NOT NULL DEFAULT '0123456',   -- 0 = Montag
    erstellt TEXT NOT NULL,            -- erst Einnahmen nach diesem Zeitpunkt anlegen
    aktiv INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS einnahmen (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    geplant TEXT,                      -- NULL bei zusätzlicher Einnahme
    plan_id INTEGER,
    medikament_id INTEGER NOT NULL,
    name TEXT NOT NULL,                -- Name + Stärke zum Zeitpunkt der Einnahme
    menge REAL NOT NULL,
    einheit TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'offen',   -- offen | genommen | ausgelassen | verpasst
    zeitpunkt TEXT,                    -- wann genommen / ausgelassen
    quelle TEXT,                       -- push | web | anruf | kontakt | whatsapp | automation
    stufe INTEGER NOT NULL DEFAULT 0,  -- höchste bereits ausgelöste Eskalationsstufe
    letzte_meldung TEXT,               -- Zeitpunkt der letzten Erinnerung
    start TEXT,                        -- Bezugszeit für die Eskalation (nach „Später“)
    UNIQUE (geplant, plan_id)
);

CREATE INDEX IF NOT EXISTS einnahmen_geplant ON einnahmen (geplant);
CREATE INDEX IF NOT EXISTS einnahmen_status ON einnahmen (status);

CREATE TABLE IF NOT EXISTS tagebuch (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zeit TEXT NOT NULL,
    zustand TEXT NOT NULL,             -- on | off | dyskinesie | notiz | sturz (Schlaf: Tabelle schlaf)
    notiz TEXT NOT NULL DEFAULT '',
    umstand TEXT NOT NULL DEFAULT '',    -- nur bei Sturz: STURZ_UMSTAENDE
    verletzung TEXT NOT NULL DEFAULT ''  -- nur bei Sturz: STURZ_VERLETZUNG
);

CREATE INDEX IF NOT EXISTS tagebuch_zeit ON tagebuch (zeit);

CREATE TABLE IF NOT EXISTS schlaf (     -- Schlafphasen: eingeschlafen → aufgewacht
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER,
    von TEXT NOT NULL,
    bis TEXT                           -- NULL = schläft noch
);

CREATE INDEX IF NOT EXISTS schlaf_person ON schlaf (person_id, von);

CREATE TABLE IF NOT EXISTS termine (    -- einmalige spätere Mitteilungen
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zeit TEXT NOT NULL,
    art TEXT NOT NULL,
    titel TEXT NOT NULL,
    text TEXT NOT NULL,
    erledigt INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pzn (        -- gescannte Packungen → Medikament
    pzn TEXT NOT NULL,
    person_id INTEGER NOT NULL,
    medikament_id INTEGER NOT NULL,
    packung REAL,                      -- Stück in dieser Packung
    PRIMARY KEY (pzn, person_id)
);

CREATE TABLE IF NOT EXISTS aerzte (     -- verschreibende Ärzte je Person
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    name TEXT NOT NULL,                -- z. B. Dr. med. Anna Schmitz
    praxis TEXT NOT NULL DEFAULT '',   -- Praxis / Fachrichtung
    email TEXT NOT NULL DEFAULT '',
    telefon TEXT NOT NULL DEFAULT '',
    anrede TEXT NOT NULL DEFAULT '',   -- Briefanrede, leer = „Guten Tag,“
    hinweis TEXT NOT NULL DEFAULT ''   -- Zusatz in der Mail, z. B. „Bitte als E-Rezept“
);

CREATE TABLE IF NOT EXISTS arzt_urlaub (  -- Praxis geschlossen (von/bis einschließlich)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arzt_id INTEGER NOT NULL,
    von TEXT NOT NULL,                 -- JJJJ-MM-TT
    bis TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reisen (  -- eigener Urlaub: Vorrat muss bis zum Ende reichen
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    von TEXT NOT NULL,                 -- JJJJ-MM-TT (Abreise)
    bis TEXT NOT NULL,                 -- JJJJ-MM-TT (Rückkehr, einschließlich)
    ziel TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS bestellungen (   -- verschickte Rezeptanforderungen
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    arzt_id INTEGER,
    zeit TEXT NOT NULL,
    art TEXT NOT NULL,                 -- automatisch | manuell
    empfaenger TEXT NOT NULL DEFAULT '',
    medikamente TEXT NOT NULL,         -- JSON-Liste
    ok INTEGER NOT NULL DEFAULT 1,
    meldung TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS gesundheit (    -- Messwerte aus Apple Health (Health Auto Export)
    person_id INTEGER NOT NULL,
    metrik TEXT NOT NULL,                    -- gehtempo, schrittlaenge, doppelschritt, …
    zeit TEXT NOT NULL,                      -- lokale Zeit JJJJ-MM-TTTHH:MM:SS
    wert REAL NOT NULL,
    quelle TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (person_id, metrik, zeit, quelle)
);

CREATE TABLE IF NOT EXISTS gesundheit_zugang (  -- Schlüssel, mit dem Health Auto Export sendet
    person_id INTEGER PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    angelegt TEXT NOT NULL,
    zuletzt TEXT,
    zuletzt_neu INTEGER NOT NULL DEFAULT 0,
    unbekannt TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS arzttermine (   -- Arzttermine mit Erinnerung
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    arzt_id INTEGER,                         -- aus dem Ärzte-Stamm (oder NULL)
    titel TEXT NOT NULL DEFAULT '',          -- z. B. Kontrolle, MRT, Blutabnahme
    beginn TEXT NOT NULL,                    -- JJJJ-MM-TTTHH:MM
    dauer INTEGER NOT NULL DEFAULT 30,       -- Minuten
    ort TEXT NOT NULL DEFAULT '',
    notiz TEXT NOT NULL DEFAULT '',
    nuechtern INTEGER NOT NULL DEFAULT 0,    -- nüchtern erscheinen
    plan_mit INTEGER NOT NULL DEFAULT 1,     -- Medikationsplan mitnehmen
    angelegt TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS arzttermine_person ON arzttermine (person_id, beginn);

CREATE TABLE IF NOT EXISTS kalender_sync (  -- was schon im CalDAV-Kalender steht
    person_id INTEGER NOT NULL,
    termin_id INTEGER NOT NULL,
    kalender TEXT NOT NULL,                  -- URL des Kalenders
    uid TEXT NOT NULL,
    stand TEXT NOT NULL,                     -- Prüfsumme des eingetragenen Inhalts
    zeit TEXT NOT NULL,
    PRIMARY KEY (person_id, termin_id)
);

CREATE TABLE IF NOT EXISTS unterlagen (    -- Dokumente: Arztbriefe, Entlassberichte, Befunde …
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    titel TEXT NOT NULL,
    art TEXT NOT NULL DEFAULT 'Sonstiges',
    datum TEXT NOT NULL,                     -- Datum des Dokuments JJJJ-MM-TT
    quelle TEXT NOT NULL DEFAULT '',         -- von wem, z. B. Krankenhaus Krefeld
    seiten INTEGER NOT NULL DEFAULT 1,
    groesse INTEGER NOT NULL DEFAULT 0,
    angelegt TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS unterlagen_versand (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unterlage_id INTEGER NOT NULL,
    person_id INTEGER NOT NULL,
    zeit TEXT NOT NULL,
    an_name TEXT NOT NULL DEFAULT '',
    an_email TEXT NOT NULL,
    ok INTEGER NOT NULL DEFAULT 1,
    fehler TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS freigaben (    -- Medikation für andere HA-Benutzer freigeben
    person_id INTEGER NOT NULL,              -- wessen Medikation
    an_person_id INTEGER NOT NULL,           -- wer sie sehen darf
    recht TEXT NOT NULL,                     -- lesen | bestaetigen | bearbeiten
    seit TEXT,
    PRIMARY KEY (person_id, an_person_id)
);

CREATE TABLE IF NOT EXISTS mahlzeiten (   -- außerplanmäßig gegessen → Einnahmen verschieben
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL,
    zeit TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS mahlzeiten_person ON mahlzeiten (person_id, zeit);

CREATE TABLE IF NOT EXISTS gesendet (   -- verhindert doppelte Mitteilungen
    schluessel TEXT PRIMARY KEY,
    zeit TEXT NOT NULL
);
"""

# Tabellen, die einer Person gehören (Spalte person_id, ab Version 1.4)
PERSONEN_TABELLEN = ("medikamente", "einnahmen", "tagebuch", "termine", "schlaf")

ZUSTAENDE = {
    "on": "ON – gut beweglich",
    "off": "OFF – unbeweglich",
    "dyskinesie": "ON mit Überbewegungen",
}
# Ereignisse im Tagebuch, die keinen Zustand beschreiben (zählen nicht für ON/OFF-Zeiten)
EREIGNISSE = {"sturz": "Sturz"}
STURZ_UMSTAENDE = {
    "gehen": "beim Gehen",
    "aufstehen": "beim Aufstehen / Hinsetzen",
    "umdrehen": "beim Umdrehen",
    "treppe": "auf der Treppe",
    "stolpern": "gestolpert",
    "freezing": "Festfrieren (Freezing)",
    "schwindel": "Schwindel / Kreislauf",
    "nachts": "nachts (z. B. Weg zur Toilette)",
    "sonst": "sonstiges",
}
STURZ_VERLETZUNG = {
    "keine": "keine Verletzung",
    "leicht": "leicht (Prellung, Schürfwunde)",
    "arzt": "ärztlich behandelt",
    "klinik": "Krankenhaus",
}


class Datenbank:

    def __init__(self, pfad=DB_DATEI):
        os.makedirs(os.path.dirname(pfad) or ".", exist_ok=True)
        self._con = sqlite3.connect(pfad, check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA foreign_keys=ON")
        self._sperre = threading.RLock()
        with self._sperre:
            self._con.executescript(SCHEMA)
            self._migrieren()

    def _migrieren(self):
        """Ergänzt person_id in Datenbanken aus Versionen vor 1.4."""
        for tabelle in PERSONEN_TABELLEN:
            spalten = {z["name"] for z in self._con.execute(f"PRAGMA table_info({tabelle})")}
            if "person_id" not in spalten:
                self._con.execute(f"ALTER TABLE {tabelle} ADD COLUMN person_id INTEGER")
        spalten = {z["name"] for z in self._con.execute("PRAGMA table_info(medikamente)")}
        for spalte, typ in (("foto", "TEXT"),            # Version des Fotos
                            ("arzt_id", "INTEGER"),      # wer verschreibt
                            ("mindestbestand", "REAL"),  # Stück; leer = nur nach Reichweite
                            ("angefordert_am", "TEXT"),  # Rezept angefordert, Antwort offen
                            ("aut_idem", "INTEGER NOT NULL DEFAULT 0")):  # Austausch ausgeschlossen
            if spalte not in spalten:
                self._con.execute(f"ALTER TABLE medikamente ADD COLUMN {spalte} {typ}")
        spalten = {z["name"] for z in self._con.execute("PRAGMA table_info(aerzte)")}
        for spalte in ("vertretung_name", "vertretung_email", "vertretung_telefon",
                       "karte_am",             # Versichertenkarte zuletzt eingelesen (JJJJ-MM-TT)
                       "zone"):                # HA-Zone der Praxis (Besuch = Karte eingelesen)
            if spalte not in spalten:
                self._con.execute(f"ALTER TABLE aerzte ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
        if "karte_noetig" not in spalten:   # gesetzlich versichert: Karte einmal im Quartal
            self._con.execute("ALTER TABLE aerzte ADD COLUMN karte_noetig INTEGER NOT NULL DEFAULT 1")
        if "duzen" not in spalten:          # Mail per Du statt per Sie
            self._con.execute("ALTER TABLE aerzte ADD COLUMN duzen INTEGER NOT NULL DEFAULT 0")
        if "adresse" not in spalten:        # Praxisadresse (Vorschlag für Termine)
            self._con.execute("ALTER TABLE aerzte ADD COLUMN adresse TEXT NOT NULL DEFAULT ''")
        if "website" not in spalten:        # Praxis-Website (Online-Termine, Öffnungszeiten)
            self._con.execute("ALTER TABLE aerzte ADD COLUMN website TEXT NOT NULL DEFAULT ''")
        spalten = {z["name"] for z in self._con.execute("PRAGMA table_info(arzttermine)")}
        if "serie" not in spalten:          # regelmäßige Termine (Physio …): gemeinsame Kennung
            self._con.execute("ALTER TABLE arzttermine ADD COLUMN serie TEXT NOT NULL DEFAULT ''")
            self._con.execute("ALTER TABLE arzttermine ADD COLUMN serie_nr INTEGER NOT NULL DEFAULT 0")
            self._con.execute("ALTER TABLE arzttermine ADD COLUMN serie_anzahl INTEGER NOT NULL DEFAULT 0")
        spalten = {z["name"] for z in self._con.execute("PRAGMA table_info(einnahmen)")}
        if "soll" not in spalten:   # nach einer Mahlzeit verschobene Einnahmezeit (NULL = geplant)
            self._con.execute("ALTER TABLE einnahmen ADD COLUMN soll TEXT")
        self._con.execute("CREATE INDEX IF NOT EXISTS einnahmen_person ON einnahmen (person_id)")
        self._con.execute("CREATE INDEX IF NOT EXISTS tagebuch_person ON tagebuch (person_id)")
        spalten = {z["name"] for z in self._con.execute("PRAGMA table_info(tagebuch)")}
        if "umstand" not in spalten:   # Stürze (1.41)
            self._con.execute("ALTER TABLE tagebuch ADD COLUMN umstand TEXT NOT NULL DEFAULT ''")
            self._con.execute("ALTER TABLE tagebuch ADD COLUMN verletzung TEXT NOT NULL DEFAULT ''")
        self._schlaf_migrieren()

    def _schlaf_migrieren(self):
        """Bis 1.9 war „Schlaf“ ein Tagebuchzustand. Jetzt eigene Schlafphasen:
        ein alter Eintrag wird zu einer Phase bis zum nächsten Tagebucheintrag
        (höchstens 12 Stunden). Ohne Folgeeintrag ist das Ende unbekannt – dann
        entfällt der Eintrag."""
        alte = self._con.execute("SELECT * FROM tagebuch WHERE zustand = 'schlaf' "
                                 "ORDER BY person_id, zeit").fetchall()
        for e in alte:
            naechster = self._con.execute(
                "SELECT zeit FROM tagebuch WHERE person_id IS ? AND zeit > ? "
                "AND replace(zeit, 'T', ' ') <= datetime(?, '+12 hours') ORDER BY zeit LIMIT 1",
                (e["person_id"], e["zeit"], e["zeit"].replace("T", " "))).fetchone()
            if naechster:
                self._con.execute("INSERT INTO schlaf (person_id, von, bis) VALUES (?, ?, ?)",
                                  (e["person_id"], e["zeit"], naechster["zeit"]))
            self._con.execute("DELETE FROM tagebuch WHERE id = ?", (e["id"],))

    def ohne_person(self):
        """Gibt es Daten, die noch keiner Person gehören (alte Version)?"""
        for tabelle in PERSONEN_TABELLEN:
            if self.eine(f"SELECT 1 AS x FROM {tabelle} WHERE person_id IS NULL LIMIT 1"):
                return True
        return False

    def person_zuordnen_alle(self, pers):
        for tabelle in PERSONEN_TABELLEN:
            self.ausfuehren(f"UPDATE {tabelle} SET person_id = ? WHERE person_id IS NULL", pers)

    # --- Grundfunktionen --------------------------------------------------

    def alle(self, sql, *werte):
        with self._sperre:
            return [dict(z) for z in self._con.execute(sql, werte).fetchall()]

    def eine(self, sql, *werte):
        with self._sperre:
            z = self._con.execute(sql, werte).fetchone()
            return dict(z) if z else None

    def ausfuehren(self, sql, *werte):
        with self._sperre:
            cur = self._con.execute(sql, werte)
            # INSERT → neue ID, sonst Anzahl betroffener Zeilen (lastrowid wäre
            # bei UPDATE/DELETE die ID des letzten INSERT der Verbindung)
            return cur.lastrowid if sql.lstrip().upper().startswith("INSERT") else cur.rowcount

    # --- Personen ---------------------------------------------------------

    @staticmethod
    def _person(z):
        if not z:
            return None
        z = dict(z)
        try:
            z["einstellungen"] = json.loads(z.get("einstellungen") or "{}")
        except ValueError:
            z["einstellungen"] = {}
        return z

    def personen(self):
        return [self._person(z) for z in self.alle("SELECT * FROM personen ORDER BY id")]

    def person(self, pers):
        return self._person(self.eine("SELECT * FROM personen WHERE id = ?", pers))

    def person_fuer_benutzer(self, ha_user_id):
        return self._person(self.eine("SELECT * FROM personen WHERE ha_user_id = ?", ha_user_id))

    def person_anlegen(self, name, einstellungen=None, ha_user_id=None, ha_user_name=""):
        return self.ausfuehren(
            "INSERT INTO personen (name, ha_user_id, ha_user_name, einstellungen) VALUES (?, ?, ?, ?)",
            name, ha_user_id, ha_user_name or "", json.dumps(einstellungen or {}, ensure_ascii=False))

    def person_benutzer_setzen(self, pers, ha_user_id, ha_user_name=""):
        self.ausfuehren("UPDATE personen SET ha_user_id = ?, ha_user_name = ? WHERE id = ?",
                        ha_user_id, ha_user_name or "", pers)

    def person_speichern(self, pers, name=None, einstellungen=None):
        if name is not None:
            self.ausfuehren("UPDATE personen SET name = ? WHERE id = ?", name, pers)
        if einstellungen is not None:
            self.ausfuehren("UPDATE personen SET einstellungen = ? WHERE id = ?",
                            json.dumps(einstellungen, ensure_ascii=False), pers)

    # --- Medikamente ------------------------------------------------------

    def medikamente(self, pers, nur_aktive=False):
        sql = "SELECT * FROM medikamente WHERE person_id = ?"
        if nur_aktive:
            sql += " AND aktiv = 1"
        return self.alle(sql + " ORDER BY name COLLATE NOCASE", pers)

    def medikament(self, mid, pers=None):
        if pers is None:
            return self.eine("SELECT * FROM medikamente WHERE id = ?", mid)
        return self.eine("SELECT * FROM medikamente WHERE id = ? AND person_id = ?", mid, pers)

    FELDER_MEDIKAMENT = ("name", "staerke", "einheit", "vorrat", "packung",
                         "essen_vorher_min", "essen_nachher_min", "hinweis", "aktiv",
                         "arzt_id", "mindestbestand", "aut_idem")
    FELDER_ARZT = ("name", "praxis", "email", "telefon", "anrede", "hinweis",
                   "vertretung_name", "vertretung_email", "vertretung_telefon",
                   "karte_am", "karte_noetig", "zone", "duzen", "adresse", "website")

    def karte_eingelesen(self, pers, aid, datum):
        self.ausfuehren("UPDATE aerzte SET karte_am = ? WHERE id = ? AND person_id = ?", datum, aid, pers)

    def urlaube(self, arzt_id, ab=None):
        sql = "SELECT von, bis FROM arzt_urlaub WHERE arzt_id = ?"
        werte = [arzt_id]
        if ab:
            sql += " AND bis >= ?"
            werte.append(ab)
        return self.alle(sql + " ORDER BY von", *werte)

    def reisen(self, pers, ab=None):
        sql = "SELECT * FROM reisen WHERE person_id = ?"
        werte = [pers]
        if ab:
            sql += " AND bis >= ?"
            werte.append(ab)
        return self.alle(sql + " ORDER BY von", *werte)

    def reise_speichern(self, pers, daten, rid=None):
        if rid:
            n = self.ausfuehren("UPDATE reisen SET von = ?, bis = ?, ziel = ? WHERE id = ? AND person_id = ?",
                                daten["von"], daten["bis"], daten["ziel"], rid, pers)
            if not n:
                raise ValueError("Urlaub nicht gefunden")
            return rid
        return self.ausfuehren("INSERT INTO reisen (person_id, von, bis, ziel) VALUES (?, ?, ?, ?)",
                              pers, daten["von"], daten["bis"], daten["ziel"])

    def urlaube_setzen(self, arzt_id, liste):
        self.ausfuehren("DELETE FROM arzt_urlaub WHERE arzt_id = ?", arzt_id)
        for u in liste:
            self.ausfuehren("INSERT INTO arzt_urlaub (arzt_id, von, bis) VALUES (?, ?, ?)",
                            arzt_id, u["von"], u["bis"])

    # --- Ärzte ------------------------------------------------------------
    def aerzte(self, pers):
        return self.alle("SELECT * FROM aerzte WHERE person_id = ? ORDER BY name", pers)

    def arzt(self, aid, pers):
        return self.eine("SELECT * FROM aerzte WHERE id = ? AND person_id = ?", aid, pers)

    def arzt_speichern(self, pers, daten, aid=None):
        felder = {k: daten[k] for k in self.FELDER_ARZT if k in daten}
        if aid:
            zuweisung = ", ".join(f"{k} = ?" for k in felder)
            self.ausfuehren(f"UPDATE aerzte SET {zuweisung} WHERE id = ? AND person_id = ?",
                            *felder.values(), aid, pers)
            return aid
        felder["person_id"] = pers
        return self.ausfuehren(f"INSERT INTO aerzte ({', '.join(felder)}) VALUES "
                               f"({', '.join('?' for _ in felder)})", *felder.values())

    def arzt_loeschen(self, pers, aid):
        if not self.arzt(aid, pers):
            raise ValueError("Arzt nicht gefunden")
        self.ausfuehren("UPDATE medikamente SET arzt_id = NULL WHERE arzt_id = ? AND person_id = ?",
                        aid, pers)
        # Termine bleiben – ohne Arzt, aber mit seinem Namen als Titel
        self.ausfuehren("UPDATE arzttermine SET titel = CASE WHEN titel = '' THEN "
                        "(SELECT name FROM aerzte WHERE id = ?) ELSE titel || ' – ' || "
                        "(SELECT name FROM aerzte WHERE id = ?) END, arzt_id = NULL "
                        "WHERE arzt_id = ? AND person_id = ?", aid, aid, aid, pers)
        self.ausfuehren("DELETE FROM arzt_urlaub WHERE arzt_id = ?", aid)
        self.ausfuehren("DELETE FROM aerzte WHERE id = ? AND person_id = ?", aid, pers)

    def angefordert(self, mids, zeit):
        for mid in mids:
            self.ausfuehren("UPDATE medikamente SET angefordert_am = ? WHERE id = ?", zeit, mid)

    def bestellung_merken(self, pers, arzt_id, zeit, art, empfaenger, medikamente, ok, meldung=""):
        return self.ausfuehren(
            "INSERT INTO bestellungen (person_id, arzt_id, zeit, art, empfaenger, medikamente, ok, meldung) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", pers, arzt_id, zeit, art, empfaenger,
            json.dumps(medikamente, ensure_ascii=False), 1 if ok else 0, meldung[:300])

    def bestellungen(self, pers, anzahl=10):
        zeilen = self.alle("SELECT b.*, a.name AS arzt FROM bestellungen b LEFT JOIN aerzte a "
                           "ON a.id = b.arzt_id WHERE b.person_id = ? ORDER BY b.zeit DESC LIMIT ?",
                           pers, anzahl)
        for z in zeilen:
            z["medikamente"] = json.loads(z["medikamente"])
        return zeilen

    def medikament_speichern(self, pers, daten, mid=None):
        felder = {k: daten[k] for k in self.FELDER_MEDIKAMENT + ("angefordert_am",) if k in daten}
        if mid:
            if felder:
                zuweisung = ", ".join(f"{k} = ?" for k in felder)
                self.ausfuehren(f"UPDATE medikamente SET {zuweisung} WHERE id = ? AND person_id = ?",
                                *felder.values(), mid, pers)
            return mid
        felder["person_id"] = pers
        spalten = ", ".join(felder)
        platzhalter = ", ".join("?" for _ in felder)
        return self.ausfuehren(f"INSERT INTO medikamente ({spalten}) VALUES ({platzhalter})",
                               *felder.values())

    # --- Fotos der Tabletten/Kapseln (Dateien neben der Datenbank) ---------
    @staticmethod
    def foto_pfad(mid):
        return os.path.join(os.path.dirname(os.path.abspath(DB_DATEI)), "fotos", f"{int(mid)}.jpg")

    def foto_speichern(self, pers, mid, daten, version):
        if not self.medikament(mid, pers):
            raise ValueError("Medikament nicht gefunden")
        pfad = self.foto_pfad(mid)
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad + ".neu", "wb") as f:
            f.write(daten)
        os.replace(pfad + ".neu", pfad)
        self.ausfuehren("UPDATE medikamente SET foto = ? WHERE id = ? AND person_id = ?", version, mid, pers)

    def foto_loeschen(self, mid):
        try:
            os.remove(self.foto_pfad(mid))
        except FileNotFoundError:
            pass
        self.ausfuehren("UPDATE medikamente SET foto = NULL WHERE id = ?", mid)

    def medikament_loeschen(self, pers, mid):
        """Löscht ein Medikament samt Plan. Gibt es bereits Einnahmen, wird es nur
        deaktiviert, damit Berichte vollständig bleiben."""
        with self._sperre:
            if not self.medikament(mid, pers):
                raise ValueError("Medikament nicht gefunden")
            self.ausfuehren("DELETE FROM einnahmen WHERE medikament_id = ? AND status = 'offen'", mid)
            self.ausfuehren("DELETE FROM plan WHERE medikament_id = ?", mid)
            if self.eine("SELECT 1 AS x FROM einnahmen WHERE medikament_id = ? LIMIT 1", mid):
                self.ausfuehren("UPDATE medikamente SET aktiv = 0 WHERE id = ?", mid)
                return "deaktiviert"
            self.ausfuehren("DELETE FROM pzn WHERE medikament_id = ?", mid)
            self.foto_loeschen(mid)
            self.ausfuehren("DELETE FROM medikamente WHERE id = ?", mid)
            return "geloescht"

    # --- PZN (gescannte Packungen) -----------------------------------------

    def pzn_suchen(self, pers, pzn):
        return self.eine("SELECT z.pzn, z.packung AS pzn_packung, m.* FROM pzn z "
                         "JOIN medikamente m ON m.id = z.medikament_id "
                         "WHERE z.pzn = ? AND z.person_id = ?", pzn, pers)

    def pzn_zuordnen(self, pers, pzn, mid, packung=None):
        self.ausfuehren("INSERT OR REPLACE INTO pzn (pzn, person_id, medikament_id, packung) "
                        "VALUES (?, ?, ?, ?)", pzn, pers, mid, packung)

    def pzn_je_medikament(self, pers):
        ergebnis = {}
        for z in self.alle("SELECT * FROM pzn WHERE person_id = ? ORDER BY pzn", pers):
            ergebnis.setdefault(z["medikament_id"], []).append(
                {"pzn": z["pzn"], "packung": z["packung"]})
        return ergebnis

    def pzn_loeschen(self, pers, pzn):
        return self.ausfuehren("DELETE FROM pzn WHERE pzn = ? AND person_id = ?", pzn, pers)

    def vorrat_aendern(self, mid, differenz):
        self.ausfuehren("UPDATE medikamente SET vorrat = MAX(0, vorrat + ?) "
                        "WHERE id = ? AND vorrat IS NOT NULL", differenz, mid)

    # --- Plan -------------------------------------------------------------

    def plan(self, pers=None, nur_aktive=True):
        """Planeinträge einer Person – ohne Person die aller Personen."""
        sql = ("SELECT p.*, m.name, m.staerke, m.einheit, m.person_id, "
               "m.aktiv AS medikament_aktiv FROM plan p JOIN medikamente m ON m.id = p.medikament_id "
               "WHERE 1 = 1")
        werte = []
        if pers is not None:
            sql += " AND m.person_id = ?"
            werte.append(pers)
        if nur_aktive:
            sql += " AND p.aktiv = 1 AND m.aktiv = 1"
        return self.alle(sql + " ORDER BY p.uhrzeit, m.name COLLATE NOCASE", *werte)

    def plan_eintrag(self, plan_id, pers):
        return self.eine("SELECT p.* FROM plan p JOIN medikamente m ON m.id = p.medikament_id "
                         "WHERE p.id = ? AND m.person_id = ?", plan_id, pers)

    def plan_speichern(self, daten, plan_id=None, jetzt=None):
        if plan_id:
            self.ausfuehren("UPDATE plan SET medikament_id = ?, uhrzeit = ?, menge = ?, "
                            "wochentage = ? WHERE id = ?",
                            daten["medikament_id"], daten["uhrzeit"], daten["menge"],
                            daten["wochentage"], plan_id)
            # noch offene, künftige Einnahmen dieses Eintrags neu anlegen lassen
            self.ausfuehren("DELETE FROM einnahmen WHERE plan_id = ? AND status = 'offen' "
                            "AND stufe = 0 AND geplant > ?", plan_id, jetzt)
            self.ausfuehren("UPDATE plan SET erstellt = ? WHERE id = ?", jetzt, plan_id)
            return plan_id
        return self.ausfuehren("INSERT INTO plan (medikament_id, uhrzeit, menge, wochentage, "
                               "erstellt) VALUES (?, ?, ?, ?, ?)",
                               daten["medikament_id"], daten["uhrzeit"], daten["menge"],
                               daten["wochentage"], jetzt)

    def plan_loeschen(self, plan_id, jetzt):
        self.ausfuehren("DELETE FROM einnahmen WHERE plan_id = ? AND status = 'offen' "
                        "AND geplant > ?", plan_id, jetzt)
        self.ausfuehren("DELETE FROM plan WHERE id = ?", plan_id)

    # --- Einnahmen --------------------------------------------------------

    def einnahme_anlegen(self, geplant, eintrag):
        self.ausfuehren(
            "INSERT OR IGNORE INTO einnahmen (geplant, plan_id, medikament_id, name, menge, "
            "einheit, start, person_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            geplant, eintrag["id"], eintrag["medikament_id"],
            (eintrag["name"] + " " + eintrag["staerke"]).strip(),
            eintrag["menge"], eintrag["einheit"], geplant, eintrag["person_id"])

    def einnahme(self, eid, pers):
        return self.eine("SELECT * FROM einnahmen WHERE id = ? AND person_id = ?", eid, pers)

    def einnahmen_zeitraum(self, pers, von, bis):
        """Geplante und zusätzliche Einnahmen einer Person zwischen von und bis (Text)."""
        return self.alle(
            "SELECT * FROM einnahmen WHERE person_id = ? AND ((geplant >= ? AND geplant < ?) "
            "OR (geplant IS NULL AND zeitpunkt >= ? AND zeitpunkt < ?)) "
            "ORDER BY COALESCE(geplant, zeitpunkt), name", pers, von, bis, von, bis)

    def offene_bis(self, zeit, pers=None):
        """Offene Einnahmen, die bis „zeit“ dran sind (nach einer Mahlzeit: verschobene Zeit)."""
        if pers is None:
            return self.alle("SELECT * FROM einnahmen WHERE status = 'offen' "
                             "AND COALESCE(soll, geplant) <= ? ORDER BY geplant", zeit)
        return self.alle("SELECT * FROM einnahmen WHERE status = 'offen' "
                         "AND COALESCE(soll, geplant) <= ? AND person_id = ? ORDER BY geplant",
                         zeit, pers)

    def termin_offen(self, pers, geplant):
        return self.alle("SELECT * FROM einnahmen WHERE status = 'offen' AND geplant = ? "
                         "AND person_id = ?", geplant, pers)

    # --- Gesundheit (Apple Health) ----------------------------------------

    def gesundheit_zugang(self, pers):
        return self.eine("SELECT * FROM gesundheit_zugang WHERE person_id = ?", pers)

    def gesundheit_person(self, token):
        z = self.eine("SELECT person_id FROM gesundheit_zugang WHERE token = ?", token)
        return z["person_id"] if z else None

    def gesundheit_token_setzen(self, pers, token, jetzt):
        self.ausfuehren("INSERT INTO gesundheit_zugang (person_id, token, angelegt) VALUES (?, ?, ?) "
                        "ON CONFLICT (person_id) DO UPDATE SET token = excluded.token, angelegt = excluded.angelegt",
                        pers, token, jetzt)

    def gesundheit_speichern(self, pers, werte, jetzt, unbekannt=""):
        """Messwerte übernehmen – doppelte (gleiche Metrik, Zeit, Quelle) werden übersprungen."""
        with self._sperre:
            vorher = self._con.total_changes
            self._con.execute("BEGIN")
            try:
                self._con.executemany("INSERT OR IGNORE INTO gesundheit (person_id, metrik, zeit, wert, quelle) "
                                      "VALUES (?, ?, ?, ?, ?)", [(pers, *w) for w in werte])
                self._con.execute("COMMIT")
            except Exception:
                self._con.execute("ROLLBACK")
                raise
            neu = self._con.total_changes - vorher
        self.ausfuehren("UPDATE gesundheit_zugang SET zuletzt = ?, zuletzt_neu = ?, unbekannt = ? "
                        "WHERE person_id = ?", jetzt, neu, unbekannt[:500], pers)
        return neu

    def gesundheit_werte(self, pers, von, bis, metriken=None):
        sql = "SELECT metrik, zeit, wert FROM gesundheit WHERE person_id = ? AND zeit >= ? AND zeit < ?"
        werte = [pers, von, bis]
        if metriken:
            sql += " AND metrik IN (" + ",".join("?" * len(metriken)) + ")"
            werte += list(metriken)
        return self.alle(sql + " ORDER BY zeit", *werte)

    def gesundheit_bestand(self, pers):
        return self.alle("SELECT metrik, COUNT(*) AS n, MIN(zeit) AS von, MAX(zeit) AS bis FROM gesundheit "
                         "WHERE person_id = ? GROUP BY metrik ORDER BY metrik", pers)

    # --- Arzttermine -------------------------------------------------------

    FELDER_TERMIN = ("arzt_id", "titel", "beginn", "dauer", "ort", "notiz", "nuechtern", "plan_mit",
                     "serie", "serie_nr", "serie_anzahl")

    def arzttermine(self, pers, ab=None, bis=None):
        return self.alle("SELECT t.*, a.name AS arzt_name, a.praxis AS arzt_praxis, a.telefon AS arzt_telefon, "
                         "a.adresse AS arzt_adresse, a.website AS arzt_website "
                         "FROM arzttermine t LEFT JOIN aerzte a ON a.id = t.arzt_id "
                         "WHERE t.person_id = ? AND t.beginn >= ? AND t.beginn < ? ORDER BY t.beginn",
                         pers, ab or "0000", bis or "9999")

    def arzttermin(self, pers, tid):
        return self.eine("SELECT t.*, a.name AS arzt_name, a.praxis AS arzt_praxis, a.telefon AS arzt_telefon, "
                         "a.adresse AS arzt_adresse, a.website AS arzt_website FROM arzttermine t LEFT JOIN aerzte a ON a.id = t.arzt_id "
                         "WHERE t.id = ? AND t.person_id = ?", tid, pers)

    def arzttermin_speichern(self, pers, daten, jetzt, tid=None):
        felder = {k: daten[k] for k in self.FELDER_TERMIN if k in daten}
        if tid:
            for k, v in felder.items():
                self.ausfuehren(f"UPDATE arzttermine SET {k} = ? WHERE id = ? AND person_id = ?", v, tid, pers)
            return tid
        spalten = ", ".join(felder)
        return self.ausfuehren(f"INSERT INTO arzttermine (person_id, angelegt, {spalten}) VALUES (?, ?, "
                               + ", ".join("?" * len(felder)) + ")", pers, jetzt, *felder.values())

    def arzttermin_loeschen(self, pers, tid, folgende=False):
        """Einen Termin löschen – oder ihn und alle folgenden seiner Serie."""
        t = self.arzttermin(pers, tid)
        if not t:
            return 0
        if folgende and t["serie"]:
            n = self.ausfuehren("DELETE FROM arzttermine WHERE person_id = ? AND serie = ? AND beginn >= ?",
                                pers, t["serie"], t["beginn"])
        else:
            n = self.ausfuehren("DELETE FROM arzttermine WHERE id = ? AND person_id = ?", tid, pers)
        if t["serie"]:
            self._serie_nummerieren(pers, t["serie"])
        return n

    def _serie_nummerieren(self, pers, serie):
        """Nach Löschen/Ergänzen: „Termin 3 von 10“ wieder stimmig machen."""
        liste = self.alle("SELECT id FROM arzttermine WHERE person_id = ? AND serie = ? ORDER BY beginn", pers, serie)
        for nr, t in enumerate(liste, 1):
            self.ausfuehren("UPDATE arzttermine SET serie_nr = ?, serie_anzahl = ? WHERE id = ?", nr, len(liste), t["id"])

    def serie_folgende(self, pers, serie, ab):
        return self.alle("SELECT * FROM arzttermine WHERE person_id = ? AND serie = ? AND beginn >= ? ORDER BY beginn",
                         pers, serie, ab)

    # --- Dokumente (Unterlagen) -------------------------------------------

    def unterlagen(self, pers):
        liste = self.alle("SELECT * FROM unterlagen WHERE person_id = ? ORDER BY datum DESC, id DESC", pers)
        versand = {}
        for v in self.alle("SELECT * FROM unterlagen_versand WHERE person_id = ? ORDER BY zeit", pers):
            versand.setdefault(v["unterlage_id"], []).append(v)
        for u in liste:
            u["versand"] = versand.get(u["id"], [])
        return liste

    def unterlage(self, pers, uid):
        return self.eine("SELECT * FROM unterlagen WHERE id = ? AND person_id = ?", uid, pers)

    def unterlage_anlegen(self, pers, daten, jetzt):
        return self.ausfuehren(
            "INSERT INTO unterlagen (person_id, titel, art, datum, quelle, seiten, groesse, angelegt) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", pers, daten["titel"], daten["art"], daten["datum"],
            daten["quelle"], daten.get("seiten", 1), daten.get("groesse", 0), jetzt)

    def unterlage_setzen(self, pers, uid, **felder):
        for k, v in felder.items():
            if k in ("titel", "art", "datum", "quelle", "seiten", "groesse"):
                self.ausfuehren(f"UPDATE unterlagen SET {k} = ? WHERE id = ? AND person_id = ?", v, uid, pers)

    def unterlage_loeschen(self, pers, uid):
        self.ausfuehren("DELETE FROM unterlagen_versand WHERE unterlage_id = ? AND person_id = ?", uid, pers)
        return self.ausfuehren("DELETE FROM unterlagen WHERE id = ? AND person_id = ?", uid, pers)

    def versand_merken(self, pers, uid, zeit, an_name, an_email, ok=True, fehler=""):
        self.ausfuehren("INSERT INTO unterlagen_versand (unterlage_id, person_id, zeit, an_name, an_email, ok, "
                        "fehler) VALUES (?, ?, ?, ?, ?, ?, ?)", uid, pers, zeit, an_name, an_email,
                        1 if ok else 0, fehler[:300])

    # --- Freigaben --------------------------------------------------------

    def freigaben(self, pers):
        """Wem diese Person ihre Medikation freigegeben hat."""
        return self.alle("SELECT f.*, p.name FROM freigaben f JOIN personen p ON p.id = f.an_person_id "
                         "WHERE f.person_id = ? ORDER BY p.name", pers)

    def freigaben_an(self, pers):
        """Welche Medikationen dieser Person freigegeben wurden."""
        return self.alle("SELECT f.*, p.name FROM freigaben f JOIN personen p ON p.id = f.person_id "
                         "WHERE f.an_person_id = ? ORDER BY p.name", pers)

    def freigabe(self, pers, an):
        return self.eine("SELECT * FROM freigaben WHERE person_id = ? AND an_person_id = ?", pers, an)

    def freigabe_setzen(self, pers, an, recht, jetzt):
        self.ausfuehren("INSERT INTO freigaben (person_id, an_person_id, recht, seit) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT (person_id, an_person_id) DO UPDATE SET recht = excluded.recht",
                        pers, an, recht, jetzt)

    def freigabe_loeschen(self, pers, an):
        return self.ausfuehren("DELETE FROM freigaben WHERE person_id = ? AND an_person_id = ?", pers, an)

    # --- Mahlzeiten -------------------------------------------------------

    def mahlzeit_eintragen(self, pers, zeit):
        return self.ausfuehren("INSERT INTO mahlzeiten (person_id, zeit) VALUES (?, ?)", pers, zeit)

    def mahlzeiten(self, pers, von, bis):
        return self.alle("SELECT * FROM mahlzeiten WHERE person_id = ? AND zeit >= ? AND zeit < ? "
                         "ORDER BY zeit", pers, von, bis)

    def mahlzeit_loeschen(self, pers, mid):
        return self.ausfuehren("DELETE FROM mahlzeiten WHERE id = ? AND person_id = ?", mid, pers)

    # --- Tagebuch ---------------------------------------------------------

    def tagebuch(self, pers, von, bis):
        return self.alle("SELECT * FROM tagebuch WHERE person_id = ? AND zeit >= ? AND zeit < ? "
                         "ORDER BY zeit", pers, von, bis)

    def tagebuch_eintragen(self, pers, zeit, zustand, notiz="", umstand="", verletzung=""):
        return self.ausfuehren("INSERT INTO tagebuch (zeit, zustand, notiz, person_id, umstand, verletzung) "
                               "VALUES (?, ?, ?, ?, ?, ?)", zeit, zustand, notiz or "", pers,
                               umstand or "", verletzung or "")

    def stuerze(self, pers, ab):
        return self.alle("SELECT * FROM tagebuch WHERE person_id = ? AND zustand = 'sturz' AND zeit >= ? "
                         "ORDER BY zeit", pers, ab)

    def tagebuch_loeschen(self, pers, tid):
        return self.ausfuehren("DELETE FROM tagebuch WHERE id = ? AND person_id = ?", tid, pers)

    def letzter_tagebucheintrag(self, pers):
        return self.eine("SELECT * FROM tagebuch WHERE person_id = ? AND zustand NOT IN ('notiz', 'sturz') "
                         "ORDER BY zeit DESC LIMIT 1", pers)

    # --- Schlaf -----------------------------------------------------------

    def schlaf_offen(self, pers):
        return self.eine("SELECT * FROM schlaf WHERE person_id = ? AND bis IS NULL "
                         "ORDER BY von DESC LIMIT 1", pers)

    def schlafphasen(self, pers, von, bis):
        """Phasen, die den Zeitraum [von, bis) berühren (auch über Mitternacht)."""
        return self.alle("SELECT * FROM schlaf WHERE person_id = ? AND von < ? "
                         "AND (bis IS NULL OR bis > ?) ORDER BY von", pers, bis, von)

    def schlaf_phase(self, pers, sid):
        return self.eine("SELECT * FROM schlaf WHERE id = ? AND person_id = ?", sid, pers)

    def schlaf_ueberschneidung(self, pers, von, bis, ohne_id=None):
        """Gibt eine andere Phase zurück, die sich mit [von, bis] überschneidet."""
        return self.eine("SELECT * FROM schlaf WHERE person_id = ? AND id IS NOT ? "
                         "AND von < ? AND (bis IS NULL OR bis > ?) LIMIT 1",
                         pers, ohne_id, bis or "9999", von)

    # --- Termine & Merker -------------------------------------------------

    def termin_anlegen(self, pers, zeit, art, titel, text):
        return self.ausfuehren("INSERT INTO termine (zeit, art, titel, text, person_id) "
                               "VALUES (?, ?, ?, ?, ?)", zeit, art, titel, text, pers)

    def faellige_termine(self, jetzt):
        return self.alle("SELECT * FROM termine WHERE erledigt = 0 AND zeit <= ? ORDER BY zeit",
                         jetzt)

    def termin_erledigt(self, tid):
        self.ausfuehren("UPDATE termine SET erledigt = 1 WHERE id = ?", tid)

    def schon_gesendet(self, schluessel):
        return self.eine("SELECT 1 AS x FROM gesendet WHERE schluessel = ?", schluessel) is not None

    def als_gesendet(self, schluessel, zeit):
        self.ausfuehren("INSERT OR REPLACE INTO gesendet (schluessel, zeit) VALUES (?, ?)",
                        schluessel, zeit)

    def aufraeumen(self, grenze):
        self.ausfuehren("DELETE FROM gesendet WHERE zeit < ?", grenze)
        self.ausfuehren("DELETE FROM termine WHERE erledigt = 1 AND zeit < ?", grenze)

    # --- Zurücksetzen -----------------------------------------------------

    def person_zuruecksetzen(self, pers, alles, jetzt):
        anzahl = {
            "einnahmen": self.ausfuehren("DELETE FROM einnahmen WHERE person_id = ?", pers),
            "tagebuch": self.ausfuehren("DELETE FROM tagebuch WHERE person_id = ?", pers)
                        + self.ausfuehren("DELETE FROM schlaf WHERE person_id = ?", pers),
        }
        self.ausfuehren("DELETE FROM termine WHERE person_id = ?", pers)
        self.ausfuehren("DELETE FROM mahlzeiten WHERE person_id = ?", pers)
        self.ausfuehren("DELETE FROM gesendet WHERE schluessel LIKE ?", f"p{pers}_%")
        plan_ids = "SELECT p.id FROM plan p JOIN medikamente m ON m.id = p.medikament_id " \
                   "WHERE m.person_id = ?"
        anzahl["bestellungen"] = self.ausfuehren("DELETE FROM bestellungen WHERE person_id = ?", pers)
        self.ausfuehren("UPDATE medikamente SET angefordert_am = NULL WHERE person_id = ?", pers)
        if alles:
            self.ausfuehren("DELETE FROM arzt_urlaub WHERE arzt_id IN "
                            "(SELECT id FROM aerzte WHERE person_id = ?)", pers)
            self.ausfuehren("DELETE FROM aerzte WHERE person_id = ?", pers)
            self.ausfuehren("DELETE FROM pzn WHERE person_id = ?", pers)
            self.ausfuehren("DELETE FROM unterlagen_versand WHERE person_id = ?", pers)
            anzahl["termine"] = self.ausfuehren("DELETE FROM arzttermine WHERE person_id = ?", pers)
            self.ausfuehren("DELETE FROM reisen WHERE person_id = ?", pers)
            # kalender_sync bleibt: beim nächsten Abgleich werden die Termine auch im Kalender gelöscht
            anzahl["messwerte"] = self.ausfuehren("DELETE FROM gesundheit WHERE person_id = ?", pers)
            anzahl["dokumente"] = self.ausfuehren("DELETE FROM unterlagen WHERE person_id = ?", pers)
            shutil.rmtree(os.path.join(os.path.dirname(os.path.abspath(DB_DATEI)), "unterlagen", f"p{int(pers)}"),
                          ignore_errors=True)
            anzahl["plan"] = self.ausfuehren(f"DELETE FROM plan WHERE id IN ({plan_ids})", pers)
            for m in self.alle("SELECT id FROM medikamente WHERE person_id = ? AND foto IS NOT NULL", pers):
                self.foto_loeschen(m["id"])
            anzahl["medikamente"] = self.ausfuehren("DELETE FROM medikamente WHERE person_id = ?",
                                                    pers)
        else:
            # Sonst würden die heutigen, schon vergangenen Zeiten sofort neu erinnert
            self.ausfuehren(f"UPDATE plan SET erstellt = ? WHERE id IN ({plan_ids})", jetzt, pers)
        return anzahl
