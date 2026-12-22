"""Der eigentliche Ablauf: Ordner lesen, PDF bauen, ablegen, bestätigen lassen, aufräumen."""
import logging
import os
import threading
import time
from datetime import date

import requests

import nachricht
import pdf
from david import David, DavidFehler
from paperless import Paperless, PaperlessWeg

log = logging.getLogger("dienst")
MAX_VERSUCHE = 3
PRO_LAUF = 20
TASK_FRIST = 6 * 3600


class Dienst:
    def __init__(self, optionen: dict, speicher):
        self.o = optionen
        self.sp = speicher
        self.paperless = Paperless(optionen["paperless_url"], optionen["paperless_token"])
        self.wecker = threading.Event()
        self.zustand = {"lauf": None, "paperless": "", "quellen": {}}
        self._ordner_gezeigt = set()

    # ---------------------------------------------------------------- Hilfen
    def melden(self, titel: str, text: str, kennung: str):
        token = os.environ.get("SUPERVISOR_TOKEN")
        if not token:
            return
        try:
            requests.post("http://supervisor/core/api/services/persistent_notification/create",
                          headers={"Authorization": f"Bearer {token}"}, timeout=10,
                          json={"title": titel, "message": text,
                                "notification_id": f"david_mail_export_{kennung}"})
        except requests.RequestException as e:
            log.warning("Benachrichtigung nicht zugestellt: %s", e)

    def _fehlversuch(self, m, text: str):
        n = m["versuche"] + 1
        if n >= MAX_VERSUCHE:
            log.error("„%s“ endgültig gescheitert: %s", m["betreff"], text)
            self.sp.setzen(m["id"], status="fehler", versuche=n, meldung=text)
            self.melden("David Mail-Export", f"Die Mail „{m['betreff']}“ konnte nicht exportiert "
                        f"werden und bleibt in David liegen.\n\n{text}", str(m["id"]))
        else:
            log.warning("„%s“ fehlgeschlagen (Versuch %d von %d): %s",
                        m["betreff"], n, MAX_VERSUCHE, text)
            self.sp.setzen(m["id"], status="neu", versuche=n, meldung=text,
                           naechster=time.time() + 300 * n)

    # ---------------------------------------------------------------- Schritte
    def offene_pruefen(self):
        for m in self.sp.offene():
            art, doc, meldung = self.paperless.ergebnis(m["task_id"])
            if art in ("fertig", "dublette"):
                log.info("„%s“ ist in Paperless%s%s", m["betreff"],
                         f" (Dokument {doc})" if doc else "",
                         " – war dort schon vorhanden" if art == "dublette" else "")
                self.sp.setzen(m["id"], status=art, dokument=doc, meldung=None)
            elif art == "fehler":
                self._fehlversuch(m, f"Paperless konnte das Dokument nicht verarbeiten: {meldung}")
            elif time.time() - m["geaendert"] > TASK_FRIST:
                text = "Paperless hat die Ablage nicht bestätigt. Bitte dort nachsehen."
                self.sp.setzen(m["id"], status="unklar", meldung=text)
                self.melden("David Mail-Export", f"„{m['betreff']}“: {text}", str(m["id"]))

    def exportieren(self, m, n, ordner: dict):
        if n.html is None:
            log.warning("„%s“ ist verschlüsselt und wird übersprungen", n.betreff)
            self.sp.setzen(m["id"], status="uebersprungen",
                           meldung="Verschlüsselte Mail, bleibt in David")
            return
        try:
            daten, vollstaendig = pdf.bauen(n, self.o)
            task = self.paperless.hochladen(daten, pdf.dateiname(n), n.betreff or "E-Mail",
                                            n.datum, ordner)
        except (pdf.GotenbergWeg, PaperlessWeg):
            raise
        except Exception as e:
            log.debug("Einzelheiten", exc_info=True)
            self._fehlversuch(m, str(e))
            return
        loeschen = self.o["nach_export"] == "loeschen"
        if loeschen and not vollstaendig:
            log.warning("„%s“ bleibt in David: nicht alle Anhänge stecken in der PDF", n.betreff)
            loeschen = False
        self.sp.setzen(m["id"], status="hochgeladen", task_id=task, loeschen=int(loeschen),
                       meldung=None)
        log.info("„%s“ an Paperless übergeben (%d KB, %d Anhänge)", n.betreff,
                 len(daten) // 1024, sum(not a.im_text for a in n.anhaenge))

    def quelle_pruefen(self, ordner: dict) -> str:
        name = ordner["name"]
        loeschen = self.o["nach_export"] == "loeschen"
        ab = date.fromisoformat(self.o["nur_ab"]) if self.o.get("nur_ab") else None
        with David(self.o, ordner) as d:
            if name not in self._ordner_gezeigt:
                log.info("[%s] Ordner für diesen Login: %s", name,
                         ", ".join(d.verfuegbare_ordner()) or "keine Angabe von David")
                self._ordner_gezeigt.add(name)
            d.oeffnen(schreibend=loeschen)
            uids = d.uids(ab)
            # Zum Vergessen alter UIDs zählt der ganze Ordner, nicht nur der Zeitraum
            bekannt = self.sp.bekannte(name, d.uidvalidity, d.uids() if ab else uids)
            neu = 0
            for uid in uids:
                m = bekannt.get(uid)
                if m and (m["status"] != "neu" or m["naechster"] > time.time()):
                    continue
                if neu >= PRO_LAUF:
                    self.wecker.set()      # gleich weitermachen
                    break
                roh = d.holen(uid)
                if not roh:
                    log.warning("[%s] Mail %d kam leer zurück", name, uid)
                    continue
                n = nachricht.lesen(roh, self.o["externe_bilder"])
                m = self.sp.merken(name, d.uidvalidity, uid, n)
                if m["status"] == "neu" and m["naechster"] <= time.time():
                    neu += 1
                    self.exportieren(m, n, ordner)
            weg = []
            for uid, kennung in (self.sp.zu_loeschen(name, d.uidvalidity) if loeschen else []):
                # Vor dem Löschen vergewissern, dass hinter der Nummer noch dieselbe Mail steckt
                roh = d.holen(uid)
                if roh and nachricht.lesen(roh).kennung == kennung:
                    weg.append(uid)
                else:
                    log.warning("[%s] Mail %d hat sich geändert, wird nicht gelöscht", name, uid)
                    self.sp.vergessen(name, d.uidvalidity, uid)
            if weg:
                rest = d.loeschen(weg)
                if len(rest) < len(weg):
                    log.info("[%s] %d Mail(s) in David gelöscht", name, len(weg) - len(rest))
                if rest:
                    return f"David hat {len(rest)} Mail(s) trotz Löschbefehl behalten"
        return ""

    def lauf(self):
        self.zustand["lauf"] = time.time()
        try:
            self.paperless.pruefen()
            self.offene_pruefen()
        except (PaperlessWeg, RuntimeError) as e:
            self._neuer_zustand(self.zustand, "paperless", "Paperless", str(e))
            return
        self._neuer_zustand(self.zustand, "paperless", "Paperless", "")
        for ordner in self.o["ordner"]:
            try:
                fehler = self.quelle_pruefen(ordner)
            except (DavidFehler, PaperlessWeg, pdf.GotenbergWeg) as e:
                fehler = str(e)
            except Exception as e:
                log.exception("[%s] Unerwarteter Fehler", ordner["name"])
                fehler = f"Unerwarteter Fehler: {e}"
            self._neuer_zustand(self.zustand["quellen"], ordner["name"],
                                f"Ordner {ordner['name']}", fehler)

    @staticmethod
    def _neuer_zustand(ziel: dict, schluessel: str, name: str, fehler: str):
        """Fehler nur beim ersten Auftreten protokollieren, nicht jede Minute."""
        if fehler and ziel.get(schluessel) != fehler:
            log.error("[%s] %s", name, fehler)
        elif not fehler and ziel.get(schluessel):
            log.info("[%s] wieder in Ordnung", name)
        ziel[schluessel] = fehler

    def dauerlauf(self):
        while True:
            self.wecker.clear()
            try:
                self.lauf()
            except Exception:
                log.exception("Unerwarteter Fehler im Durchlauf")
            pause = self.o["intervall_sekunden"]
            if self.sp.offene():           # auf die Bestätigung aus Paperless nicht lange warten
                pause = min(pause, 20)
            self.wecker.wait(pause)
