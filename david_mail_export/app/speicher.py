"""Merkt sich in /data, welche Mail schon exportiert ist."""
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS mails (
  id INTEGER PRIMARY KEY, quelle TEXT NOT NULL, kennung TEXT NOT NULL,
  betreff TEXT, absender TEXT, datum TEXT,
  status TEXT NOT NULL DEFAULT 'neu', task_id TEXT, dokument INTEGER,
  versuche INTEGER NOT NULL DEFAULT 0, naechster REAL NOT NULL DEFAULT 0,
  meldung TEXT, loeschen INTEGER NOT NULL DEFAULT 0, geaendert REAL NOT NULL,
  UNIQUE (quelle, kennung));
CREATE TABLE IF NOT EXISTS uids (
  quelle TEXT NOT NULL, uidvalidity TEXT NOT NULL, uid INTEGER NOT NULL,
  mail INTEGER NOT NULL, PRIMARY KEY (quelle, uidvalidity, uid));
"""
# Spalte loeschen, die Nacharbeit in David: 0 nichts, 1 löschen, 2 verschieben,
# 3 schon kopiert und nur noch zu löschen, 4 Verschieben aufgegeben
# neu → hochgeladen → fertig | dublette;  sonst fehler | uebersprungen | unklar


class Speicher:
    def __init__(self, pfad: str):
        self.db = sqlite3.connect(pfad, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.sperre = threading.RLock()

    def _x(self, sql, *werte):
        with self.sperre:
            return self.db.execute(sql, werte).fetchall()

    def bekannte(self, quelle, uidvalidity, vorhanden: list[int]) -> dict:
        """uid → Mail. Verschwundene UIDs werden vergessen, falls David sie neu vergibt."""
        zeilen = self._x("SELECT uid, uidvalidity, mail FROM uids WHERE quelle=?", quelle)
        da = set(vorhanden)
        for z in zeilen:
            if z["uidvalidity"] != uidvalidity or z["uid"] not in da:
                self._x("DELETE FROM uids WHERE quelle=? AND uidvalidity=? AND uid=?",
                        quelle, z["uidvalidity"], z["uid"])
        return {z["uid"]: z for z in self._x(
            "SELECT u.uid, m.* FROM uids u JOIN mails m ON m.id=u.mail WHERE u.quelle=?", quelle)}

    def merken(self, quelle, uidvalidity, uid, n) -> sqlite3.Row:
        self._x("INSERT OR IGNORE INTO mails (quelle, kennung, betreff, absender, datum, geaendert)"
                " VALUES (?,?,?,?,?,?)", quelle, n.kennung, n.betreff, n.von,
                n.datum.isoformat() if n.datum else None, time.time())
        m = self._x("SELECT * FROM mails WHERE quelle=? AND kennung=?", quelle, n.kennung)[0]
        self._x("INSERT OR REPLACE INTO uids VALUES (?,?,?,?)", quelle, uidvalidity, uid, m["id"])
        return m

    def setzen(self, mail_id, **werte):
        werte["geaendert"] = time.time()
        self._x(f"UPDATE mails SET {', '.join(k + '=?' for k in werte)} WHERE id=?",
                *werte.values(), mail_id)

    def offene(self):
        return self._x("SELECT * FROM mails WHERE status='hochgeladen'")

    def nacharbeit(self, quelle, uidvalidity, *arten) -> list:
        return self._x(
            "SELECT u.uid, m.* FROM uids u JOIN mails m ON m.id=u.mail WHERE u.quelle=? AND"
            " u.uidvalidity=? AND m.status IN ('fertig','dublette')"
            f" AND m.loeschen IN ({','.join('?' * len(arten))})", quelle, uidvalidity, *arten)

    def vergessen(self, quelle, uidvalidity, uid):
        self._x("DELETE FROM uids WHERE quelle=? AND uidvalidity=? AND uid=?",
                quelle, uidvalidity, uid)

    def letzte(self, anzahl=100):
        return self._x("SELECT * FROM mails ORDER BY geaendert DESC LIMIT ?", anzahl)

    def nochmal(self, mail_id):
        self._x("UPDATE mails SET status='neu', versuche=0, naechster=0, meldung=NULL"
                " WHERE id=? AND status IN ('fehler','unklar','uebersprungen')", mail_id)
