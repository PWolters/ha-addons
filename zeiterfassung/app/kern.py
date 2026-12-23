"""
Fachlogik: Stempeln, Korrekturen, Abwesenheiten und die Berechnung von
Soll, Ist, Überstunden, Urlaub und Vergütung.
"""

import calendar
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import holidays

ARTEN = {"minijob": "Minijob / Aushilfe", "uebungsleiter": "Übungsleiter / Trainer",
         "ehrenamt": "Ehrenamt", "angestellt": "Angestellt"}
ARBEITNEHMER = ("minijob", "angestellt")
ABWESEND = {"urlaub": "Urlaub", "krank": "Krank", "frei": "Freizeitausgleich", "unbezahlt": "Unbezahlt frei"}
MONATSNAMEN = ["", "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
               "Oktober", "November", "Dezember"]


def tag(text):
    try:
        return date.fromisoformat(str(text))
    except ValueError:
        raise ValueError("Ungültiges Datum")


def monat_grenzen(monat):
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", str(monat)):
        raise ValueError("Ungültiger Monat")
    j, m = map(int, monat.split("-"))
    return date(j, m, 1), date(j, m, calendar.monthrange(j, m)[1])


def monate(von, bis):
    j, m = von.year, von.month
    while (j, m) <= (bis.year, bis.month):
        yield f"{j}-{m:02d}"
        j, m = (j + 1, 1) if m == 12 else (j, m + 1)


def hm(minuten, vorzeichen=False):
    minuten = int(round(minuten))
    v = "−" if minuten < 0 else ("+" if vorzeichen and minuten > 0 else "")
    return f"{v}{abs(minuten) // 60}:{abs(minuten) % 60:02d}"


def cent(minuten_mal_satz):
    """Summe aus Minuten × Cent je Stunde kaufmännisch auf ganze Cent runden."""
    return int((minuten_mal_satz + 30) // 60)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def hash_pin(pin, salz=None):
    salz = salz or secrets.token_hex(16)
    return salz + "$" + hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salz), n=2**14, r=8, p=1).hex()


def pin_passt(pin, gespeichert):
    return bool(gespeichert) and hmac.compare_digest(hash_pin(str(pin), gespeichert.split("$")[0]), gespeichert)


def karten_nr(roh):
    nr = re.sub(r"[^0-9A-Za-z]", "", str(roh or "")).upper()
    return nr if 4 <= len(nr) <= 64 else ""


class Kern:

    def __init__(self, db, zone="Europe/Berlin", bundesland="NW", max_schicht=14):
        self.db = db
        self.zone = ZoneInfo(zone)
        self.max = max_schicht * 3600
        self.feiertage = holidays.country_holidays("DE", subdiv=bundesland, language="de")
        self.anlernen = None            # (Person, gültig bis)

    # --- Zeit -------------------------------------------------------------

    def jetzt(self):
        return int(time.time()) // 60 * 60

    def lokal(self, ts):
        return datetime.fromtimestamp(ts, self.zone)

    def heute(self):
        return self.lokal(self.jetzt()).date()

    def ts(self, text):
        """„2026-12-23T09:30“ (Ortszeit) → UTC-Sekunden."""
        try:
            d = datetime.fromisoformat(str(text))
        except ValueError:
            raise ValueError("Ungültige Uhrzeit")
        return int(d.replace(tzinfo=self.zone, second=0, microsecond=0).timestamp())

    def tagbeginn(self, d):
        return int(datetime(d.year, d.month, d.day, tzinfo=self.zone).timestamp())

    # --- Personen ---------------------------------------------------------

    def person(self, pid):
        p = self.db.eine("SELECT * FROM person WHERE id=?", pid)
        if not p:
            raise ValueError("Person nicht gefunden")
        return p

    def vertraege(self, pid):
        v = self.db.alle("SELECT * FROM vertrag WHERE person=? ORDER BY ab", pid)
        for x in v:
            x["tage"] = json.loads(x["tage"])
        return v

    @staticmethod
    def vertrag_am(vertraege, d):
        gilt = None
        for v in vertraege:
            if v["ab"] <= d.isoformat():
                gilt = v
        return gilt

    def offen_pruefen(self, *tage):
        """Abgeschlossene Monate sind gesperrt."""
        for t in tage:
            if self.db.eine("SELECT monat FROM abschluss WHERE monat=?", str(t)[:7]):
                raise ValueError(f"Der Monat {str(t)[5:7]}/{str(t)[:4]} ist abgeschlossen")

    def zeitraum_offen(self, von, bis):
        for m in self.db.alle("SELECT monat FROM abschluss WHERE monat BETWEEN ? AND ?",
                              str(von)[:7], str(bis)[:7]):
            self.offen_pruefen(m["monat"])

    # --- Stempeln ---------------------------------------------------------

    def vergessen(self, z):
        return z["ende"] is None and z["start"] < self.jetzt() - self.max

    def laufend(self, pid):
        z = self.db.eine("SELECT * FROM zeit WHERE person=? AND ende IS NULL AND geloescht=0 "
                         "ORDER BY start DESC LIMIT 1", pid)
        return None if not z or self.vergessen(z) else z

    def status(self, pid):
        z = self.laufend(pid)
        heute = self.heute()
        segmente = self.segmente(pid, heute, heute)
        return {"zustand": z["art"] if z else "aus", "seit": self.lokal(z["start"]).strftime("%H:%M") if z else None,
                "taetigkeit": z["taetigkeit"] if z else None,
                "heute_min": sum(s["netto"] for s in segmente)}

    def taetigkeit_pruefen(self, t):
        if t in (None, "", 0, "0"):
            return None
        z = self.db.eine("SELECT id FROM taetigkeit WHERE id=? AND aktiv=1", t)
        if not z:
            raise ValueError("Tätigkeit nicht gefunden")
        return z["id"]

    def stempeln(self, pid, aktion, taetigkeit=None, quelle="", wer=""):
        p = self.person(pid)
        heute = self.heute().isoformat()
        if not p["aktiv"] or p["eintritt"] > heute or (p["austritt"] and p["austritt"] < heute):
            raise ValueError("Diese Person ist nicht (mehr) aktiv")
        self.offen_pruefen(heute)
        t = self.taetigkeit_pruefen(taetigkeit)
        jetzt = self.jetzt()
        z = self.laufend(pid)
        if aktion == "wechsel":          # NFC-Leser ohne Bildschirm: Kommen, Weiter oder Gehen
            aktion = "kommen" if not z else ("weiter" if z["art"] == "pause" else "gehen")
        erlaubt = {"kommen": (None,), "pause": ("arbeit",), "weiter": ("pause",), "taetigkeit": ("arbeit",),
                   "gehen": ("arbeit", "pause")}
        if aktion not in erlaubt:
            raise ValueError("Unbekannte Aktion")
        if (z["art"] if z else None) not in erlaubt[aktion]:
            raise ValueError("Das passt nicht zum aktuellen Stand – bitte neu laden")
        if aktion == "taetigkeit" and t == z["taetigkeit"]:
            return aktion
        with self.db:
            if z:
                self.db.setzen("zeit", z["id"], ende=jetzt)
            if aktion != "gehen":
                self.db.neu("zeit", person=pid, art="pause" if aktion == "pause" else "arbeit", start=jetzt,
                            taetigkeit=t if aktion in ("kommen", "taetigkeit") else z["taetigkeit"],
                            quelle=quelle)
            self.db.protokoll(wer or p["name"], pid, "Stempel: " + aktion,
                              nachher={"zeit": self.lokal(jetzt).strftime("%d.%m.%Y %H:%M"), "quelle": quelle})
        return aktion

    # --- Karten -----------------------------------------------------------

    def karte(self, roh, wer=""):
        """Person zur Karte. Läuft gerade „Anlernen“, wird die Karte zugeordnet."""
        nr = karten_nr(roh)
        if not nr:
            return None, False
        k = self.db.eine("SELECT person FROM karte WHERE nr=?", nr)
        if k:
            return k["person"], False
        if self.anlernen and self.anlernen[1] > time.time():
            pid = self.anlernen[0]
            self.anlernen = None
            with self.db:
                self.db.neu("karte", nr=nr, person=pid)
                self.db.protokoll(wer or "Leitung", pid, "NFC-Chip zugeordnet", nachher={"nr": "…" + nr[-4:]})
            return pid, True
        return None, False

    # --- Korrekturen ------------------------------------------------------

    def zeit_text(self, z):
        t = self.db.eine("SELECT name FROM taetigkeit WHERE id=?", z["taetigkeit"]) if z["taetigkeit"] else None
        return {"von": self.lokal(z["start"]).strftime("%d.%m.%Y %H:%M"),
                "bis": self.lokal(z["ende"]).strftime("%d.%m.%Y %H:%M") if z["ende"] else "offen",
                "pause": z["pause"], "taetigkeit": t["name"] if t else "–"}

    def zeit_pruefen(self, pid, start, ende, pause, ausser=None):
        p = self.person(pid)
        if ende is None or ende <= start:
            raise ValueError("Das Ende muss nach dem Beginn liegen")
        if ende - start > 24 * 3600:
            raise ValueError("Eine Buchung darf höchstens 24 Stunden dauern")
        if ende > self.jetzt() + 60:
            raise ValueError("Zeiten in der Zukunft sind nicht möglich")
        if not 0 <= pause < (ende - start) / 60:
            raise ValueError("Die Pause ist länger als die Arbeitszeit")
        d = self.lokal(start).date().isoformat()
        if d < p["eintritt"] or (p["austritt"] and d > p["austritt"]):
            raise ValueError("Der Tag liegt außerhalb der Beschäftigung")
        self.offen_pruefen(d)
        for z in self.db.alle("SELECT * FROM zeit WHERE person=? AND geloescht=0 AND start<? "
                              "AND (ende IS NULL OR ende>?)", pid, ende, start):
            if z["id"] != ausser and not self.vergessen(z):
                raise ValueError("Überschneidet sich mit " + self.zeit_text(z)["von"] + " bis "
                                 + self.zeit_text(z)["bis"])

    def zeit_speichern(self, pid, zid, start, ende, pause, taetigkeit, notiz, grund, wer):
        if not grund.strip():
            raise ValueError("Bitte einen Grund angeben")
        t = taetigkeit or None
        if t and not self.db.eine("SELECT id FROM taetigkeit WHERE id=?", t):
            raise ValueError("Tätigkeit nicht gefunden")
        alt = None
        if zid:
            alt = self.db.eine("SELECT * FROM zeit WHERE id=? AND person=? AND geloescht=0", zid, pid)
            if not alt:
                raise ValueError("Buchung nicht gefunden")
            self.offen_pruefen(self.lokal(alt["start"]).date())
        self.zeit_pruefen(pid, start, ende, pause, zid)
        neu = {"start": start, "ende": ende, "pause": pause, "taetigkeit": t, "notiz": notiz.strip()}
        if zid:
            self.db.setzen("zeit", zid, geaendert=1, **neu)
        else:
            self.db.neu("zeit", person=pid, quelle="Nachtrag", geaendert=1, **neu)
        self.db.protokoll(wer, pid, "Zeit geändert" if zid else "Zeit nachgetragen",
                          self.zeit_text(alt) if alt else None, self.zeit_text(neu), grund.strip())

    def zeit_loeschen(self, zid, grund, wer):
        z = self.db.eine("SELECT * FROM zeit WHERE id=? AND geloescht=0", zid)
        if not z:
            raise ValueError("Buchung nicht gefunden")
        if not grund.strip():
            raise ValueError("Bitte einen Grund angeben")
        self.offen_pruefen(self.lokal(z["start"]).date())
        with self.db:
            self.db.setzen("zeit", zid, geloescht=1)
            self.db.protokoll(wer, z["person"], "Zeit gelöscht", self.zeit_text(z), None, grund.strip())

    # --- Abwesenheiten ----------------------------------------------------

    def abwesenheit_neu(self, pid, von, bis, art, halb, notiz, status, wer):
        von, bis = tag(von), tag(bis)
        if art not in ABWESEND:
            raise ValueError("Unbekannte Art")
        if bis < von or (bis - von).days > 366:
            raise ValueError("Der Zeitraum ist ungültig")
        if halb and von != bis:
            raise ValueError("Halbe Tage bitte einzeln eintragen")
        p = self.person(pid)
        if von.isoformat() < p["eintritt"] or (p["austritt"] and bis.isoformat() > p["austritt"]):
            raise ValueError("Der Zeitraum liegt außerhalb der Beschäftigung")
        self.zeitraum_offen(von, bis)
        if self.db.eine("SELECT id FROM abwesenheit WHERE person=? AND status!='abgelehnt' AND von<=? AND bis>=?",
                        pid, bis.isoformat(), von.isoformat()):
            raise ValueError("In diesem Zeitraum ist schon eine Abwesenheit eingetragen")
        with self.db:
            self.db.neu("abwesenheit", person=pid, von=von.isoformat(), bis=bis.isoformat(), art=art,
                        halb=int(bool(halb)), status=status, notiz=notiz.strip())
            self.db.protokoll(wer, pid, f"Abwesenheit eingetragen ({status})",
                              nachher={"art": ABWESEND[art], "von": von.isoformat(), "bis": bis.isoformat()})

    # --- Auswertung -------------------------------------------------------

    def segmente(self, pid, von, bis):
        """Buchungen, die an den Tagen von…bis beginnen (Schichten über Mitternacht zählen zum Starttag)."""
        a, b = self.tagbeginn(von), self.tagbeginn(bis + timedelta(days=1))
        liste = self.db.alle("SELECT z.*, t.name AS taetigkeit_name FROM zeit z LEFT JOIN taetigkeit t "
                             "ON t.id=z.taetigkeit WHERE z.person=? AND z.geloescht=0 AND z.start>=? AND z.start<? "
                             "ORDER BY z.start, z.id", pid, a, b)
        jetzt = self.jetzt()
        for z in liste:
            z["vergessen"] = self.vergessen(z)
            z["laeuft"] = z["ende"] is None and not z["vergessen"]
            ende = z["ende"] or (jetzt if z["laeuft"] else z["start"])
            z["dauer"] = max(0, (ende - z["start"]) // 60)
            z["netto"] = max(0, z["dauer"] - z["pause"]) if z["art"] == "arbeit" else 0
            z["tag"] = self.lokal(z["start"]).date().isoformat()
            z["von_text"] = self.lokal(z["start"]).strftime("%H:%M")
            z["bis_text"] = self.lokal(z["ende"]).strftime("%H:%M") if z["ende"] else ""
            z["von_iso"] = self.lokal(z["start"]).strftime("%Y-%m-%dT%H:%M")
            z["bis_iso"] = self.lokal(z["ende"]).strftime("%Y-%m-%dT%H:%M") if z["ende"] else ""
        return liste

    def tage(self, pid, von, bis):
        p = self.person(pid)
        vertraege = self.vertraege(pid)
        je_tag = {}
        for z in self.segmente(pid, von, bis):
            je_tag.setdefault(z["tag"], []).append(z)
        abw = self.db.alle("SELECT * FROM abwesenheit WHERE person=? AND status='genehmigt' AND von<=? AND bis>=?",
                           pid, bis.isoformat(), von.isoformat())
        ergebnis = []
        d = von
        while d <= bis:
            iso = d.isoformat()
            drin = p["eintritt"] <= iso and not (p["austritt"] and iso > p["austritt"])
            v = self.vertrag_am(vertraege, d) if drin else None
            segm = je_tag.get(iso, [])
            ist = sum(z["netto"] for z in segm)
            a = next((x for x in abw if x["von"] <= iso <= x["bis"]), None)
            feiertag = self.feiertage.get(d)
            regel = v["tage"][d.weekday()] if v and v["soll_art"] != "keine" else 0
            soll = regel if v and v["soll_art"] == "woche" else 0
            anteil = .5 if a and a["halb"] else 1
            gut = abzug = 0
            urlaubstag = 0
            if regel and feiertag:
                gut = max(0, regel - ist)
            elif regel and a:
                teil = int(regel * anteil)
                if a["art"] in ("urlaub", "krank"):
                    gut = max(0, min(teil, regel - ist))
                elif a["art"] == "unbezahlt":
                    abzug = teil
            if a and a["art"] == "urlaub" and regel and not feiertag:
                urlaubstag = anteil
            hinweise = []
            if any(z["vergessen"] for z in segm):
                hinweise.append("Gehen vergessen")
            if v and v["art"] in ARBEITNEHMER and ist:
                arbeit = [z for z in segm if z["art"] == "arbeit"]
                pause = sum(z["pause"] for z in arbeit)
                for x, y in zip(arbeit, arbeit[1:]):
                    if x["ende"]:
                        luecke = (y["start"] - x["ende"]) // 60
                        pause += luecke if luecke >= 15 else 0
                noetig = 45 if ist > 540 else 30 if ist > 360 else 0
                if pause < noetig:
                    hinweise.append(f"Pause unter {noetig} min")
                if ist > 600:
                    hinweise.append("über 10 Std.")
            ergebnis.append({"tag": iso, "wt": d.weekday(), "ist": ist, "soll": soll, "gut": gut, "abzug": abzug,
                             "feiertag": feiertag, "abwesend": a["art"] if a else None, "urlaubstag": urlaubstag,
                             "hinweise": hinweise, "segmente": segm, "vertrag": v})
            d += timedelta(days=1)
        return ergebnis

    def monat(self, pid, monat):
        von, bis = monat_grenzen(monat)
        heute = self.heute()
        tage = self.tage(pid, von, bis)
        laufend = von <= heute <= bis
        ist = sum(t["ist"] for t in tage)
        gut = sum(t["gut"] for t in tage)
        soll = sum(t["soll"] - (t["abzug"] if t["soll"] else 0) for t in tage)
        diff = 0
        anteile = {}
        hat_soll = False
        for t in tage:
            v = t["vertrag"]
            if not v or v["soll_art"] == "keine":
                continue
            hat_soll = True
            if v["soll_art"] == "monat":
                a = anteile.setdefault(v["id"], [v["monat_min"], 0, 0])
                a[1] += 1
                a[2] += t["abzug"]
            # Der laufende Monat zählt bis gestern, das Monats-Soll erst am Monatsende
            if t["tag"] < heute.isoformat() and (v["soll_art"] == "woche" or not laufend):
                diff += t["ist"] + t["gut"] - (t["soll"] - t["abzug"] if t["soll"] else 0)
        monats_soll = sum(round(m * n / len(tage)) - ab for m, n, ab in anteile.values())
        soll += monats_soll
        if bis < heute:
            diff -= monats_soll
        roh = sum((t["ist"] + t["gut"]) * t["vertrag"]["satz"] for t in tage if t["vertrag"])
        letzter = next((t["vertrag"] for t in reversed(tage) if t["vertrag"]), None)
        taet = {}
        for t in tage:
            for z in t["segmente"]:
                if z["netto"]:
                    n = z["taetigkeit_name"] or "Ohne Angabe"
                    taet[n] = taet.get(n, 0) + z["netto"]
        return {"monat": monat, "tage": tage, "ist": ist, "gut": gut, "soll": soll, "diff": diff,
                "hat_soll": hat_soll, "verguetung": cent(roh), "art": letzter["art"] if letzter else None,
                "satz": letzter["satz"] if letzter else 0, "laufend": laufend,
                "urlaubstage": sum(t["urlaubstag"] for t in tage),
                "krankheitstage": sum(1 for t in tage if t["abwesend"] == "krank"),
                "taetigkeiten": sorted(taet.items(), key=lambda x: -x[1]),
                "offen": sum("Gehen vergessen" in t["hinweise"] for t in tage),
                "abgeschlossen": bool(self.db.eine("SELECT monat FROM abschluss WHERE monat=?", monat))}

    def saldo(self, pid, bis_monat=None):
        """Überstundenkonto bis einschließlich bis_monat (Vorgabe: heute)."""
        p = self.person(pid)
        heute = self.heute()
        ende = min(heute, monat_grenzen(bis_monat)[1]) if bis_monat else heute
        summe = self.db.eine("SELECT COALESCE(SUM(wert),0) AS s FROM konto WHERE person=? AND art='stunden' "
                             "AND datum<=?", pid, ende.isoformat())["s"]
        if any(v["soll_art"] != "keine" for v in self.vertraege(pid)):
            summe += sum(self.monat(pid, m)["diff"] for m in monate(tag(p["eintritt"]), ende))
        return int(summe)

    def urlaub(self, pid, jahr):
        vertraege = self.vertraege(pid)
        v = self.vertrag_am(vertraege, date(jahr, 12, 31))
        genommen = sum(t["urlaubstag"] for t in self.tage(pid, date(jahr, 1, 1), date(jahr, 12, 31)))
        extra = self.db.eine("SELECT COALESCE(SUM(wert),0) AS s FROM konto WHERE person=? AND art='urlaub' "
                             "AND datum LIKE ?", pid, f"{jahr}-%")["s"]
        anspruch = (v["urlaub"] if v else 0) + extra
        return {"anspruch": anspruch, "verplant": genommen, "rest": anspruch - genommen}

    def grenzen(self, jahr):
        return self.db.eine("SELECT * FROM grenze WHERE jahr<=? ORDER BY jahr DESC LIMIT 1", jahr) \
            or self.db.eine("SELECT * FROM grenze ORDER BY jahr LIMIT 1")

    def grenzwert(self, pid, monat):
        """Hinweis zu Minijob-Grenze, Freibetrag und Mindestlohn (nur hier erfasste Beträge)."""
        m = self.monat(pid, monat)
        g = self.grenzen(int(monat[:4]))
        art = m["art"]
        erg = {"text": "", "stufe": ""}
        if art == "minijob":
            wert, grenze, name = m["verguetung"], g["minijob"], "Minijob-Grenze (Monat)"
        elif art in ("uebungsleiter", "ehrenamt"):
            wert, grenze = 0, g[art]
            name = "Freibetrag (Jahr)"
            for x in monate(date(int(monat[:4]), 1, 1), monat_grenzen(monat)[0]):
                y = m if x == monat else self.monat(pid, x)
                wert += y["verguetung"] if y["art"] == art else 0
        else:
            wert = grenze = 0
        if grenze and wert:
            erg["text"] = f"{euro(wert)} von {euro(grenze)} {name}"
            erg["stufe"] = "ueber" if wert > grenze else "nah" if wert > grenze * .85 else ""
        if art in ARBEITNEHMER and 0 < m["satz"] < g["mindestlohn"]:
            erg["text"] += (" · " if erg["text"] else "") + f"Stundensatz unter Mindestlohn ({euro(g['mindestlohn'])})"
            erg["stufe"] = "ueber"
        return erg


def euro(c):
    return f"{c // 100:,}".replace(",", ".") + f",{c % 100:02d} €"
