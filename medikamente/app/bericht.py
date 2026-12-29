"""
PDF-Bericht für den Arzt: Einnahmeplan, Einnahmetreue, Tagesübersicht mit
Beweglichkeit (On/Off-Tagebuch) und Einnahmezeiten, Einzelaufstellung.
"""

import io
from datetime import date, datetime, timedelta

import schriften  # noqa: F401  – bettet die Schrift ein, vor allen reportlab-Ausgaben
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Flowable, KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from db import STURZ_UMSTAENDE, STURZ_VERLETZUNG, ZUSTAENDE
from dienst import mahlzeit_text, menge_text

WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

FARBEN = {
    "on": colors.HexColor("#43a047"),
    "off": colors.HexColor("#e53935"),
    "dyskinesie": colors.HexColor("#fb8c00"),
    "schlaf": colors.HexColor("#90a4ae"),
}

STATUS = {"genommen": "genommen", "ausgelassen": "ausgelassen",
          "verpasst": "verpasst", "offen": "offen"}

# Wie lange ein Tagebucheintrag ohne neuen Eintrag als gültig gilt
GUELTIG_STUNDEN = 3
TAG_VON, TAG_BIS = 5, 24          # dargestellter Bereich der Tagesübersicht

_styles = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_styles["Heading1"], fontSize=16, spaceAfter=2)
H2 = ParagraphStyle("h2", parent=_styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)
TEXT = ParagraphStyle("t", parent=_styles["Normal"], fontSize=9, leading=12)
KLEIN = ParagraphStyle("k", parent=TEXT, fontSize=8, leading=10, textColor=colors.HexColor("#555555"))


def _dt(text):
    return datetime.fromisoformat(text) if text else None


def _min(td):
    return int(round(td.total_seconds() / 60))


def _dauer(minuten):
    h, m = divmod(int(minuten), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def _schlaf_intervalle(schlaf, jetzt):
    """Schlafphasen als (von, bis); eine noch offene Phase endet „jetzt“."""
    return [(_dt(p["von"]), _dt(p["bis"]) if p["bis"] else jetzt) for p in schlaf]


def tagebuch_abschnitte(eintraege, tag, schlaf=(), jetzt=None):
    """Zeitabschnitte (start, ende, zustand) eines Tages aus den Einträgen und
    Schlafphasen. Ein Beweglichkeits-Eintrag gilt bis zum nächsten Eintrag
    (höchstens GUELTIG_STUNDEN) und endet, sobald eine Schlafphase beginnt."""
    jetzt = jetzt or datetime.now()
    beginn = datetime.combine(tag, datetime.min.time())
    ende_tag = beginn + timedelta(days=1)
    schlafzeiten = [(max(v, beginn), min(b, ende_tag))
                    for v, b in _schlaf_intervalle(schlaf, jetzt) if v < ende_tag and b > beginn]
    punkte = [(_dt(e["zeit"]), e["zustand"]) for e in eintraege
              if e["zustand"] in ZUSTAENDE and _dt(e["zeit"]).date() == tag]
    abschnitte = []
    for i, (zeit, zustand) in enumerate(punkte):
        ende = min(zeit + timedelta(hours=GUELTIG_STUNDEN), ende_tag)
        if i + 1 < len(punkte):
            ende = min(ende, punkte[i + 1][0])
        # Schlaf schneidet den Zustand ab
        stuecke = [(zeit, ende)]
        for sv, sb in schlafzeiten:
            neu = []
            for a, b in stuecke:
                if sb <= a or sv >= b:
                    neu.append((a, b))
                    continue
                if a < sv:
                    neu.append((a, sv))
                if sb < b:
                    neu.append((sb, b))
            stuecke = neu
        abschnitte += [(a, b, zustand) for a, b in stuecke if b > a]
    abschnitte += [(v, b, "schlaf") for v, b in schlafzeiten if b > v]
    return sorted(abschnitte)


class TagesZeile(Flowable):
    """Eine Zeile der Tagesübersicht: Beweglichkeit als Balken, Einnahmen als Marken."""

    HOEHE = 9 * mm

    def __init__(self, tag, abschnitte, einnahmen, breite, kopf=False, stuerze=()):
        super().__init__()
        self.tag, self.abschnitte, self.einnahmen = tag, abschnitte, einnahmen
        self.stuerze = stuerze
        self.breite, self.kopf = breite, kopf
        self.height = 6 * mm if kopf else self.HOEHE

    def wrap(self, *args):
        return self.breite, self.height

    def _x(self, dt):
        links, rechts = 24 * mm, self.breite
        stunden = dt.hour + dt.minute / 60 + dt.second / 3600
        if dt.date() > self.tag:
            stunden = 24
        stunden = max(TAG_VON, min(TAG_BIS, stunden))
        return links + (stunden - TAG_VON) / (TAG_BIS - TAG_VON) * (rechts - links)

    def draw(self):
        c = self.canv
        links = 24 * mm
        if self.kopf:
            c.setFont("Helvetica", 7)
            c.setFillColor(colors.HexColor("#555555"))
            for h in range(TAG_VON, TAG_BIS + 1, 2):
                x = self._x(datetime.combine(self.tag, datetime.min.time()) + timedelta(hours=h))
                c.drawCentredString(x, 1.5 * mm, f"{h:02d}")
            return
        h = self.HOEHE
        balken_y, balken_h = 2.2 * mm, 3.6 * mm
        # Beschriftung
        c.setFont("Helvetica-Bold" if self.tag.weekday() >= 5 else "Helvetica", 8)
        c.setFillColor(colors.black)
        c.drawString(0, balken_y + 0.8 * mm,
                     f"{WOCHENTAGE[self.tag.weekday()]} {self.tag.strftime('%d.%m.')}")
        # Hintergrund und Raster
        c.setFillColor(colors.HexColor("#f4f4f4"))
        c.rect(links, balken_y, self.breite - links, balken_h, stroke=0, fill=1)
        c.setStrokeColor(colors.HexColor("#d0d0d0"))
        c.setLineWidth(0.3)
        for stunde in range(TAG_VON, TAG_BIS + 1, 2):
            x = self._x(datetime.combine(self.tag, datetime.min.time()) + timedelta(hours=stunde))
            c.line(x, balken_y - 0.6 * mm, x, h - 0.4 * mm)
        # Beweglichkeit
        for start, ende, zustand in self.abschnitte:
            x1, x2 = self._x(start), self._x(ende)
            if x2 > x1:
                c.setFillColor(FARBEN[zustand])
                c.rect(x1, balken_y, x2 - x1, balken_h, stroke=0, fill=1)
        # Einnahmen: geplant = grauer Strich, genommen = schwarzes Dreieck,
        # verpasst/ausgelassen = rotes Kreuz
        oben = balken_y + balken_h + 0.6 * mm
        for e in self.einnahmen:
            if e["geplant"]:
                xg = self._x(_dt(e["geplant"]))
                c.setStrokeColor(colors.HexColor("#9e9e9e"))
                c.setLineWidth(0.8)
                c.line(xg, balken_y, xg, balken_y + balken_h)
            if e["status"] == "genommen" and e["zeitpunkt"]:
                x = self._x(_dt(e["zeitpunkt"]))
                c.setFillColor(colors.black if e["geplant"] else colors.HexColor("#1e88e5"))
                p = c.beginPath()
                p.moveTo(x, oben)
                p.lineTo(x - 1.4 * mm, oben + 2.2 * mm)
                p.lineTo(x + 1.4 * mm, oben + 2.2 * mm)
                p.close()
                c.drawPath(p, stroke=0, fill=1)
            elif e["status"] in ("verpasst", "ausgelassen") and e["geplant"]:
                x = self._x(_dt(e["geplant"]))
                c.setStrokeColor(colors.HexColor("#c62828"))
                c.setLineWidth(1)
                c.line(x - 1.2 * mm, oben, x + 1.2 * mm, oben + 2.2 * mm)
                c.line(x - 1.2 * mm, oben + 2.2 * mm, x + 1.2 * mm, oben)
        # Stürze: dunkle Raute mit weißem Rand mitten auf dem Balken (auch auf Rot gut sichtbar)
        for st in self.stuerze:
            x, y, r = self._x(_dt(st["zeit"])), balken_y + balken_h / 2, 1.9 * mm
            c.setFillColor(colors.HexColor("#4a148c"))
            c.setStrokeColor(colors.white)
            c.setLineWidth(0.8)
            p = c.beginPath()
            p.moveTo(x, y + r); p.lineTo(x + r, y); p.lineTo(x, y - r); p.lineTo(x - r, y); p.close()
            c.drawPath(p, stroke=1, fill=1)


def sturz_umfeld(st, tagebuch, einnahmen, schlaf=()):
    """Was vor einem Sturz los war: letzter ON/OFF-Eintrag (höchstens GUELTIG_STUNDEN alt),
    Abstand zur letzten bestätigten Einnahme, ob er aus dem Schlaf heraus passierte."""
    zeit = _dt(st["zeit"])
    vorher = [t for t in tagebuch if t["zustand"] in ZUSTAENDE and _dt(t["zeit"]) <= zeit
              and zeit - _dt(t["zeit"]) <= timedelta(hours=GUELTIG_STUNDEN)]
    zustand = vorher[-1] if vorher else None
    genommen = [e for e in einnahmen if e["status"] == "genommen" and e["zeitpunkt"]
                and _dt(e["zeitpunkt"]) <= zeit]
    letzte = max((_dt(e["zeitpunkt"]) for e in genommen), default=None)
    # während einer Schlafphase oder bis 15 Minuten nach dem Aufwachen
    aus_schlaf = any(_dt(s["von"]) <= zeit and (not s["bis"] or zeit <= _dt(s["bis"]) + timedelta(minutes=15))
                     for s in schlaf)
    return {"zustand": zustand["zustand"] if zustand else None,
            "zustand_seit": int((zeit - _dt(zustand["zeit"])).total_seconds() // 60) if zustand else None,
            "seit_einnahme": int((zeit - letzte).total_seconds() // 60) if letzte and zeit - letzte < timedelta(hours=12) else None,
            "aus_schlaf": aus_schlaf}


def _dauer_text(minuten):
    if minuten is None:
        return "–"
    return f"{minuten} min" if minuten < 90 else f"{minuten // 60} h {minuten % 60:02d} min"


def _stuerze(stuerze, tagebuch, einnahmen, schlaf, breite):
    teile = [Paragraph(f"Stürze ({len(stuerze)})", H2)]
    zeilen = [["Zeit", "Umstand", "Verletzung", "Zustand vorher", "seit Einnahme", "Notiz"]]
    for st in stuerze:
        d = _dt(st["zeit"])
        u = sturz_umfeld(st, tagebuch, einnahmen, schlaf)
        zustand = ZUSTAENDE.get(u["zustand"], "nicht eingetragen").split(" – ")[0]
        if u["zustand"]:
            zustand += f" (seit {_dauer_text(u['zustand_seit'])})"
        if u["aus_schlaf"]:
            zustand = "aus dem Schlaf / nach dem Aufwachen" if not u["zustand"] else zustand + ", nach dem Aufwachen"
        zeilen.append([f"{WOCHENTAGE[d.weekday()]} {d.strftime('%d.%m. %H:%M')}",
                       Paragraph(STURZ_UMSTAENDE.get(st["umstand"], "–"), TEXT),
                       Paragraph(STURZ_VERLETZUNG.get(st["verletzung"], "–"), TEXT),
                       Paragraph(zustand, TEXT), _dauer_text(u["seit_einnahme"]),
                       Paragraph(st["notiz"] or "", TEXT)])
    t = Table(zeilen, colWidths=[24 * mm, 32 * mm, 30 * mm, 32 * mm, 24 * mm, breite - 142 * mm], repeatRows=1)
    stil = _tabellenstil()
    for i, st in enumerate(stuerze, start=1):
        if st["verletzung"] in ("arzt", "klinik"):
            stil.add("TEXTCOLOR", (2, i), (2, i), colors.HexColor("#c62828"))
    t.setStyle(stil)
    teile.append(KeepTogether(t) if len(zeilen) < 15 else t)
    teile.append(Paragraph("„Zustand vorher“ = letzter ON/OFF-Eintrag im Tagebuch vor dem Sturz (höchstens "
                           f"{GUELTIG_STUNDEN} Stunden alt). „seit Einnahme“ = Abstand zur letzten bestätigten "
                           "Einnahme.", KLEIN))
    return teile


def _legende(breite):
    eintraege = [(FARBEN["on"], "ON – gut beweglich"), (FARBEN["off"], "OFF – unbeweglich"),
                 (FARBEN["dyskinesie"], "ON mit Überbewegungen"), (FARBEN["schlaf"], "Schlaf")]
    zellen = []
    for farbe, text in eintraege:
        zellen += ["", text]
    t = Table([zellen], colWidths=[4 * mm, 36 * mm] * 4, rowHeights=[5 * mm])
    stil = [("FONTSIZE", (0, 0), (-1, -1), 7.5), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2)]
    for i, (farbe, _) in enumerate(eintraege):
        stil.append(("BACKGROUND", (i * 2, 0), (i * 2, 0), farbe))
    t.setStyle(TableStyle(stil))
    return [t, Paragraph(
        "Schwarzes Dreieck = Einnahme laut Plan (Zeitpunkt der Bestätigung), blaues Dreieck = "
        "zusätzliche Einnahme, grauer Strich = geplanter Zeitpunkt, rotes Kreuz = ausgelassen/verpasst, "
        "violette Raute = Sturz (vor 5 Uhr am linken Rand). "
        f"Ein Tagebucheintrag gilt bis zum nächsten Eintrag, höchstens {GUELTIG_STUNDEN} Stunden. "
        "Schlaf reicht von „eingeschlafen“ bis „aufgewacht“.",
        KLEIN)]


class Wirkkurve(Flowable):
    """Liniendiagramm: Messwert über Minuten seit der Einnahme (Achse um die Werte herum)."""

    def __init__(self, punkte, breite, einheit, stellen, hoehe=48 * mm, min_n=8):
        super().__init__()
        self.punkte, self.breite, self.hoehe = punkte, breite, hoehe
        self.einheit, self.stellen, self.min_n = einheit, stellen, min_n

    def wrap(self, *args):
        return self.breite, self.hoehe

    def draw(self):
        c = self.canv
        werte = [p["mittel"] for p in self.punkte if p["mittel"] is not None]
        if not werte:
            return
        lo, hi = min(werte), max(werte)
        spanne = (hi - lo) or hi * 0.1 or 1
        unten, oben = max(0, lo - spanne * 0.25), hi + spanne * 0.15
        links, rechts, fuss, kopf = 16 * mm, 4 * mm, 9 * mm, 3 * mm
        h = self.hoehe - fuss - kopf
        b = self.breite - links - rechts
        n = len(self.punkte)

        def xy(i, w):
            return links + (i + 0.5) * b / n, fuss + (w - unten) / (oben - unten) * h
        c.setFont("Helvetica", 7)
        c.setStrokeColor(colors.HexColor("#dddddd"))
        c.setLineWidth(0.5)
        for w in (lo, hi):
            y = xy(0, w)[1]
            c.line(links, y, links + b, y)
            c.setFillColor(colors.HexColor("#666666"))
            c.drawRightString(links - 2, y - 2.5, f"{w:.{self.stellen}f}".replace(".", ",") + f" {self.einheit}")
        for i, p in enumerate(self.punkte):
            if i % 2 == 0:
                c.drawCentredString(xy(i, lo)[0], fuss - 4 * mm, f"{p['von']}′")
        c.drawRightString(links + b, 1 * mm, "Minuten seit der Einnahme")
        blau = colors.HexColor("#0277bd")
        c.setStrokeColor(blau)
        c.setLineWidth(1.4)
        vorher = None
        for i, p in enumerate(self.punkte):
            if p["mittel"] is None:
                vorher = None
                continue
            pt = xy(i, p["mittel"])
            if vorher:
                c.line(*vorher, *pt)
            vorher = pt
        for i, p in enumerate(self.punkte):
            if p["mittel"] is None:
                continue
            x, y = xy(i, p["mittel"])
            c.setFillColor(blau if p["n"] >= self.min_n else colors.white)
            c.circle(x, y, 1.6 * mm, stroke=1, fill=1)


def _bewegung(bw, breite):
    """Abschnitt „Bewegung (Apple Health)“ für den Bericht."""
    teile = [Paragraph("Bewegung (Apple Health)", H2)]
    k = bw["kennzahlen"]
    if not any((k.get(m) or {}).get("n") for m in ("gehtempo", "schrittlaenge", "doppelschritt")):
        return []
    med = bw["medikament"]["name"] if bw.get("medikament") else "allen Medikamenten"
    teile.append(Paragraph(
        f"Gangwerte des iPhones (Gehgeschwindigkeit, Schrittlänge, Doppelstandphase, Asymmetrie) im Verhältnis "
        f"zur Einnahme von <b>{med}</b> ({bw['einnahmen']} Einnahmen) und zum Tagebuch. Selbst erfasste "
        "Messwerte im Alltag – Beobachtungen, keine Diagnose.", TEXT))
    m = bw["metriken"]["gehtempo"]
    wk = bw["wirkkurve"].get("gehtempo") or []
    if any(p["mittel"] is not None for p in wk):
        teile.append(Paragraph("Gehgeschwindigkeit nach Minuten seit der Einnahme "
                               "(leere Punkte: weniger als 8 Messungen)", KLEIN))
        teile.append(Wirkkurve(wk, breite, m["einheit"], m["stellen"]))

    def zahl(w, st):
        return "–" if w is None else f"{w:.{st}f}".replace(".", ",")
    zeilen = [["Messwert", "Median", "On", "Off", "pünktlich", "≥ 30 Min. spät"]]
    for key in ("gehtempo", "schrittlaenge", "doppelschritt", "asymmetrie"):
        info = bw["metriken"][key]
        if not (k.get(key) or {}).get("n"):
            continue
        z, v, st = bw["zustand"].get(key, {}), bw["verspaetung"].get(key, {}), info["stellen"]

        def zelle(x):
            return f"{zahl(x['mittel'], st)} ({x['n']})" if x and x.get("n") else "–"
        zeilen.append([f"{info['name']} ({info['einheit']})", zahl(k[key]["median"], st),
                       zelle(z.get("on")), zelle(z.get("off")), zelle(v.get("puenktlich")), zelle(v.get("spaet"))])
    t = Table(zeilen, colWidths=[48 * mm] + [(breite - 48 * mm) / 5] * 5, repeatRows=1)
    t.setStyle(_tabellenstil())
    teile.append(t)
    teile.append(Paragraph("On/Off: Mittelwert ± 30 Min. um die Tagebucheinträge. Pünktlich/spät: Mittelwert "
                           "in der Stunde vor der tatsächlichen Einnahme. In Klammern die Zahl der Messungen.",
                           KLEIN))
    return [KeepTogether(teile[:4])] + teile[4:] if len(teile) > 4 else teile


def erstellen(db, pers, von, bis, name="", puenktlich_minuten=5, jetzt=None, bewegung=None):
    """Erzeugt den Bericht einer Person für die Tage von..bis (date) als PDF-Bytes."""
    jetzt = jetzt or datetime.now()
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title="Medikamenten- und Beweglichkeitsprotokoll",
                            author=name or "Home Assistant")
    breite = A4[0] - 30 * mm
    teile = []

    von_t, bis_t = von.isoformat(), (bis + timedelta(days=1)).isoformat()
    einnahmen = db.einnahmen_zeitraum(pers, von_t, bis_t)
    tagebuch = db.tagebuch(pers, von_t, bis_t)
    schlaf = db.schlafphasen(pers, von_t, bis_t)
    tage = [von + timedelta(days=i) for i in range((bis - von).days + 1)]

    teile.append(Paragraph("Medikamenten- und Beweglichkeitsprotokoll", H1))
    kopf = f"{name} · " if name else ""
    teile.append(Paragraph(
        f"{kopf}Zeitraum {von.strftime('%d.%m.%Y')} – {bis.strftime('%d.%m.%Y')} "
        f"({len(tage)} Tage) · erstellt am {jetzt.strftime('%d.%m.%Y %H:%M')}", TEXT))

    # --- Aktueller Plan ---------------------------------------------------
    teile.append(Paragraph("Aktueller Einnahmeplan", H2))
    plan = db.plan(pers)
    if plan:
        je_medikament = {}
        for p in plan:
            je_medikament.setdefault(p["medikament_id"], []).append(p)
        zeilen = [["Medikament", "Einnahmezeiten", "Hinweise"]]
        for mid, eintraege in je_medikament.items():
            m = db.medikament(mid)
            zeiten = []
            for p in eintraege:
                t = f"{p['uhrzeit']}  {menge_text(p['menge'], p['einheit'])}"
                if set(p["wochentage"]) != set("0123456"):
                    t += " (" + ", ".join(WOCHENTAGE[int(w)] for w in sorted(p["wochentage"])) + ")"
                zeiten.append(t)
            hinweise = []
            mahlzeit = mahlzeit_text(m["essen_vorher_min"], m["essen_nachher_min"])
            if mahlzeit:
                hinweise.append(f"Einnahme {mahlzeit}")
            if m["hinweis"]:
                hinweise.append(m["hinweis"])
            zeilen.append([Paragraph(f"<b>{m['name']}</b> {m['staerke']}", TEXT),
                           Paragraph("<br/>".join(zeiten), TEXT),
                           Paragraph("<br/>".join(hinweise), TEXT)])
        t = Table(zeilen, colWidths=[55 * mm, 55 * mm, breite - 110 * mm], repeatRows=1)
        t.setStyle(_tabellenstil())
        teile.append(t)
    else:
        teile.append(Paragraph("Kein Plan hinterlegt.", TEXT))

    # --- Einnahmetreue ----------------------------------------------------
    teile.append(Paragraph("Einnahmetreue", H2))
    geplant = [e for e in einnahmen if e["geplant"] and e["status"] != "offen"]
    genommen = [e for e in geplant if e["status"] == "genommen"]
    abweichungen = [_min(_dt(e["zeitpunkt"]) - _dt(e["geplant"])) for e in genommen]
    puenktlich = sum(1 for a in abweichungen if abs(a) <= puenktlich_minuten)
    spaet = [a for a in abweichungen if a > puenktlich_minuten]
    frueh = [a for a in abweichungen if a < -puenktlich_minuten]
    zusaetzlich = [e for e in einnahmen if not e["geplant"]]

    def anteil(n):
        return f"{n} ({round(100 * n / len(geplant))} %)" if geplant else str(n)

    werte = [
        ["Geplante Einnahmen", str(len(geplant))],
        [f"Pünktlich (± {puenktlich_minuten} Min.)", anteil(puenktlich)],
        ["Verspätet", anteil(len(spaet)) + (f" · Ø {_dauer(sum(spaet) / len(spaet))} später"
                                             if spaet else "")],
        ["Zu früh", anteil(len(frueh))],
        ["Ausgelassen", anteil(sum(1 for e in geplant if e["status"] == "ausgelassen"))],
        ["Verpasst (nicht bestätigt)", anteil(sum(1 for e in geplant if e["status"] == "verpasst"))],
        ["Zusätzliche Einnahmen", str(len(zusaetzlich))],
    ]
    # Anteile der Beweglichkeit aus dem Tagebuch
    summen = {k: 0 for k in list(ZUSTAENDE) + ["schlaf"]}
    for tag in tage:
        for start, ende, zustand in tagebuch_abschnitte(tagebuch, tag, schlaf, jetzt):
            summen[zustand] += _min(ende - start)
    wach = summen["on"] + summen["off"] + summen["dyskinesie"]
    if wach:
        werte.append(["Tagebuch (erfasste Wachzeit)", _dauer(wach)])
        for k in ("on", "dyskinesie", "off"):
            werte.append([f"   {ZUSTAENDE[k]}",
                          f"{_dauer(summen[k])} ({round(100 * summen[k] / wach)} %)"])
    if summen["schlaf"]:
        werte.append(["Schlaf (erfasst)", f"{_dauer(summen['schlaf'])} in {len(schlaf)} "
                                          f"Schlafphase{'n' if len(schlaf) != 1 else ''}"])
    t = Table(werte, colWidths=[70 * mm, breite - 70 * mm])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#e0e0e0")),
                           ("TOPPADDING", (0, 0), (-1, -1), 2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    teile.append(t)

    # --- Tagesübersicht ---------------------------------------------------
    teile.append(Paragraph("Tagesübersicht", H2))
    teile.extend(_legende(breite))
    teile.append(Spacer(1, 2 * mm))
    teile.append(TagesZeile(tage[0], [], [], breite, kopf=True))
    for tag in tage:
        tag_t = tag.isoformat()
        e_tag = [e for e in einnahmen if (e["geplant"] or e["zeitpunkt"] or "").startswith(tag_t)]
        teile.append(TagesZeile(tag, tagebuch_abschnitte(tagebuch, tag, schlaf, jetzt), e_tag, breite,
                                stuerze=[t for t in tagebuch if t["zustand"] == "sturz" and t["zeit"].startswith(tag_t)]))

    # --- Stürze -------------------------------------------------------------
    stuerze = [t for t in tagebuch if t["zustand"] == "sturz"]
    if stuerze:
        teile += _stuerze(stuerze, tagebuch, einnahmen, schlaf, breite)

    # --- Bewegung aus Apple Health ------------------------------------------
    if bewegung:
        teile += _bewegung(bewegung, breite)

    # --- Einzelaufstellung ------------------------------------------------
    teile.append(Paragraph("Einzelaufstellung der Einnahmen", H2))
    zeilen = [["Datum", "Geplant", "Medikament", "Menge", "Bestätigt", "Abweichung", "Status"]]
    jetzt_t = jetzt.strftime("%Y-%m-%dT%H:%M")
    einzeln = [e for e in einnahmen if e["status"] != "offen" or (e["geplant"] or "") <= jetzt_t]
    for e in einzeln:
        bezug = e["geplant"] or e["zeitpunkt"]
        d = _dt(bezug)
        bestaetigt = _dt(e["zeitpunkt"]).strftime("%H:%M") if e["zeitpunkt"] else ""
        abw = ""
        if e["geplant"] and e["status"] == "genommen" and e["zeitpunkt"]:
            a = _min(_dt(e["zeitpunkt"]) - _dt(e["geplant"]))
            abw = f"{a:+d} Min." if a else "0"
        zeilen.append([f"{WOCHENTAGE[d.weekday()]} {d.strftime('%d.%m.')}",
                       d.strftime("%H:%M") if e["geplant"] else "–",
                       Paragraph(e["name"], TEXT), menge_text(e["menge"], e["einheit"]),
                       bestaetigt, abw,
                       STATUS.get(e["status"], e["status"]) if e["geplant"] else "zusätzlich"])
    if len(zeilen) == 1:
        teile.append(Paragraph("Keine Einnahmen im Zeitraum.", TEXT))
    else:
        t = Table(zeilen, colWidths=[18 * mm, 15 * mm, breite - 116 * mm, 22 * mm, 18 * mm,
                                     20 * mm, 23 * mm], repeatRows=1)
        stil = _tabellenstil()
        for i, e in enumerate(einzeln, start=1):
            if e["status"] in ("verpasst", "ausgelassen"):
                stil.add("TEXTCOLOR", (6, i), (6, i), colors.HexColor("#c62828"))
        t.setStyle(stil)
        teile.append(t)

    # --- Notizen ----------------------------------------------------------
    notizen = [e for e in tagebuch if e["notiz"] and e["zustand"] != "sturz"]
    if notizen:
        teile.append(Paragraph("Notizen aus dem Tagebuch", H2))
        zeilen = [["Zeit", "Zustand", "Notiz"]]
        for e in notizen:
            d = _dt(e["zeit"])
            zeilen.append([f"{WOCHENTAGE[d.weekday()]} {d.strftime('%d.%m. %H:%M')}",
                           ZUSTAENDE.get(e["zustand"], ""), Paragraph(e["notiz"], TEXT)])
        t = Table(zeilen, colWidths=[30 * mm, 40 * mm, breite - 70 * mm], repeatRows=1)
        t.setStyle(_tabellenstil())
        teile.append(KeepTogether(t) if len(zeilen) < 15 else t)

    def fusszeile(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(15 * mm, 8 * mm, "Selbst erfasste Daten (Home Assistant · Add-on Medikamente)")
        canvas.drawRightString(A4[0] - 15 * mm, 8 * mm, f"Seite {doc_.page}")
        canvas.restoreState()

    doc.build(teile, onFirstPage=fusszeile, onLaterPages=fusszeile)
    return puffer.getvalue()


def _tabellenstil():
    return TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#dddddd")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ])


def dateiname(von, bis):
    return f"medikamente_{von.isoformat()}_bis_{bis.isoformat()}.pdf"


def zeitraum_pruefen(von: date, bis: date):
    if bis < von:
        raise ValueError("„Bis“ liegt vor „Von“")
    if (bis - von).days > 366:
        raise ValueError("Höchstens 366 Tage")
