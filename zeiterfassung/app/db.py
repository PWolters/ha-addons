"""
Datenbank der Zeiterfassung (SQLite, liegt in /data und damit im HA-Backup).

Zeitpunkte sind UTC-Sekunden auf volle Minuten, Kalendertage ISO-Text,
Dauern Minuten und Geldbeträge Cent.
"""

import json
import os
import sqlite3
import time

DB_DATEI = os.environ.get("DB_DATEI", "/data/zeiterfassung.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS person (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, aktiv INTEGER NOT NULL DEFAULT 1,
  eintritt TEXT NOT NULL, austritt TEXT, ha_user TEXT UNIQUE,
  pin TEXT, link TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS vertrag (
  id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES person(id), ab TEXT NOT NULL,
  art TEXT NOT NULL, soll_art TEXT NOT NULL, monat_min INTEGER NOT NULL DEFAULT 0,
  tage TEXT NOT NULL, satz INTEGER NOT NULL DEFAULT 0, urlaub REAL NOT NULL DEFAULT 0,
  UNIQUE(person, ab));
CREATE TABLE IF NOT EXISTS taetigkeit (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, aktiv INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS zeit (
  id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES person(id),
  art TEXT NOT NULL DEFAULT 'arbeit', start INTEGER NOT NULL, ende INTEGER,
  pause INTEGER NOT NULL DEFAULT 0, taetigkeit INTEGER REFERENCES taetigkeit(id),
  notiz TEXT NOT NULL DEFAULT '', quelle TEXT NOT NULL, geaendert INTEGER NOT NULL DEFAULT 0,
  geloescht INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS zeit_person ON zeit(person, start);
CREATE TABLE IF NOT EXISTS antrag (
  id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES person(id), zeit INTEGER REFERENCES zeit(id),
  start INTEGER NOT NULL, ende INTEGER NOT NULL, pause INTEGER NOT NULL DEFAULT 0,
  taetigkeit INTEGER, grund TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'offen',
  antwort TEXT NOT NULL DEFAULT '', erstellt INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS abwesenheit (
  id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES person(id), von TEXT NOT NULL,
  bis TEXT NOT NULL, art TEXT NOT NULL, halb INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'offen', notiz TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS konto (
  id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES person(id), datum TEXT NOT NULL,
  art TEXT NOT NULL, wert REAL NOT NULL, grund TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS karte (nr TEXT PRIMARY KEY, person INTEGER NOT NULL REFERENCES person(id));
CREATE TABLE IF NOT EXISTS terminal (id INTEGER PRIMARY KEY, name TEXT NOT NULL, schluessel TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS leitung (ha_user TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS abschluss (monat TEXT PRIMARY KEY, wer TEXT NOT NULL, zeit INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS grenze (
  jahr INTEGER PRIMARY KEY, minijob INTEGER NOT NULL, mindestlohn INTEGER NOT NULL,
  uebungsleiter INTEGER NOT NULL, ehrenamt INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS protokoll (
  id INTEGER PRIMARY KEY, zeit INTEGER NOT NULL, wer TEXT NOT NULL, person INTEGER,
  aktion TEXT NOT NULL, vorher TEXT, nachher TEXT, grund TEXT NOT NULL DEFAULT '');
CREATE TRIGGER IF NOT EXISTS protokoll_fest_u BEFORE UPDATE ON protokoll
  BEGIN SELECT RAISE(ABORT, 'Das Protokoll ist unveränderlich'); END;
CREATE TRIGGER IF NOT EXISTS protokoll_fest_d BEFORE DELETE ON protokoll
  BEGIN SELECT RAISE(ABORT, 'Das Protokoll ist unveränderlich'); END;
"""

# Beträge in Cent: Minijob je Monat, Mindestlohn je Stunde, Pauschalen je Jahr
GRENZEN = [(2026, 60300, 1390, 330000, 96000), (2027, 63300, 1460, 330000, 96000)]
TAETIGKEITEN = ["Training / Kurs", "Platz und Gebäude", "Büro und Verwaltung", "Veranstaltung"]


class Datenbank:

    def __init__(self, datei=DB_DATEI):
        self.c = sqlite3.connect(datei, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)
        self.c.executemany("INSERT OR IGNORE INTO grenze VALUES (?,?,?,?,?)", GRENZEN)
        if not self.eine("SELECT id FROM taetigkeit LIMIT 1"):
            self.c.executemany("INSERT INTO taetigkeit(name) VALUES (?)", [(t,) for t in TAETIGKEITEN])

    # Alles oder nichts: with db: …
    def __enter__(self):
        self.c.execute("BEGIN IMMEDIATE")
        return self

    def __exit__(self, typ, *_):
        self.c.execute("ROLLBACK" if typ else "COMMIT")

    def alle(self, sql, *w):
        return [dict(z) for z in self.c.execute(sql, w)]

    def eine(self, sql, *w):
        z = self.c.execute(sql, w).fetchone()
        return dict(z) if z else None

    def tun(self, sql, *w):
        return self.c.execute(sql, w).lastrowid

    def neu(self, tabelle, **w):
        return self.tun(f"INSERT INTO {tabelle}({','.join(w)}) VALUES ({','.join('?' * len(w))})", *w.values())

    def setzen(self, tabelle, id_, **w):
        self.tun(f"UPDATE {tabelle} SET {','.join(k + '=?' for k in w)} WHERE id=?", *w.values(), id_)

    def protokoll(self, wer, person, aktion, vorher=None, nachher=None, grund=""):
        def js(x):
            return None if x is None else json.dumps(x, ensure_ascii=False)
        self.neu("protokoll", zeit=int(time.time()), wer=wer, person=person, aktion=aktion,
                 vorher=js(vorher), nachher=js(nachher), grund=grund)
