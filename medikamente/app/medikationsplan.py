"""
Medikationsplan als PDF: eine Zeile je Medikament, eine Spalte je Einnahmezeit,
in den Zellen die Menge. Dazu Hinweise (Abstand zum Essen, Wochentage) und
Medikamente ohne feste Zeit („bei Bedarf“). Querformat, große Schrift – zum
Ausdrucken, Mitnehmen und Weitergeben.
"""

import io
from datetime import datetime

import schriften  # noqa: F401  – bettet die Schrift ein, vor allen reportlab-Ausgaben
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from dienst import einheit_plural, mahlzeit_text, zahl

WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

_styles = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_styles["Heading1"], fontSize=18, spaceAfter=2)
H2 = ParagraphStyle("h2", parent=_styles["Heading2"], fontSize=13, spaceBefore=12, spaceAfter=4)
TEXT = ParagraphStyle("t", parent=_styles["Normal"], fontSize=11, leading=14)
KOPF_LINKS = ParagraphStyle("kl", parent=_styles["Normal"], fontName="Helvetica-Bold", fontSize=18, leading=22)
KOPF_RECHTS = ParagraphStyle("kr", parent=TEXT, alignment=2)
KLEIN = ParagraphStyle("k", parent=TEXT, fontSize=9, leading=11, textColor=colors.HexColor("#555555"))
ZELLE = ParagraphStyle("z", parent=TEXT, fontSize=11, leading=13)
MENGE = ParagraphStyle("m", parent=TEXT, fontSize=14, leading=16, alignment=1)
RECHTS = ParagraphStyle("r", parent=ZELLE, alignment=2)
EINHEIT_KURZ = {"Tablette": "Tbl.", "Kapsel": "Kps.", "Tropfen": "Tr.", "Hub": "Hübe",
                "Pflaster": "Pfl.", "Beutel": "Btl.", "Ampulle": "Amp.", "Zäpfchen": "Zpf."}
VORRAT = ParagraphStyle("vr", parent=TEXT, fontSize=9, leading=10.5, alignment=1)
HINWEIS = ParagraphStyle("hw", parent=TEXT, fontSize=9.5, leading=11)
ZENTRIERT_KLEIN = ParagraphStyle("zk", parent=TEXT, fontSize=7.5, leading=9, alignment=1,
                                 textColor=colors.HexColor("#555555"))


def _tage_text(tage):
    tage = "".join(sorted(set(tage)))
    if tage == "0123456":
        return ""
    if tage == "01234":
        return "nur Mo–Fr"
    if tage == "56":
        return "nur Sa und So"
    return "nur " + ", ".join(WOCHENTAGE[int(t)] for t in tage)


# --- Zeitachse „Wann darf gegessen werden?“ --------------------------------

GRUEN = colors.HexColor("#66bb6a")
ROT = colors.HexColor("#ef9a9a")


def _minuten(uhrzeit):
    h, m = uhrzeit.split(":")
    return int(h) * 60 + int(m)


def _uhr(minuten):
    return f"{minuten // 60:02d}:{minuten % 60:02d}"


BLAU = colors.HexColor("#1565c0")


class Nummer(Flowable):
    """Kleine Ziffer im Kreis – verbindet Tabelle und Zeitachse."""

    def __init__(self, n, d=5.4 * mm):
        super().__init__()
        self.n, self.d = n, d
        self.width = self.height = d

    def wrap(self, *args):
        return self.d, self.d

    def draw(self):
        kreis(self.canv, self.d / 2, self.d / 2, self.n, self.d / 2)


def kreis(c, x, y, n, r):
    c.setFillColor(BLAU)
    c.setStrokeColor(colors.white)
    c.setLineWidth(0.6)
    c.circle(x, y, r, stroke=1, fill=1)
    c.setFillColor(colors.white)
    groesse = r * (1.25 if n < 10 else 1.0)
    c.setFont("Helvetica-Bold", groesse)
    c.drawCentredString(x, y - groesse * 0.35, str(n))


def essenssperren(db, pers, nummern=None):
    """Je Wochentag-Gruppe: (Bezeichnung, Sperrzeiten [(von, bis)], Einnahmen {Minute: [Nummern]}).

    Eine Sperrzeit reicht von „Abstand nach der Mahlzeit“ vor der Einnahme bis
    „Abstand vor der Mahlzeit“ nach der Einnahme. Tage mit gleichem Ergebnis
    werden zusammengefasst. nummern: {(medikament_id, wochentage): Nummer}."""
    nummern = nummern or {}
    plan = db.plan(pers)
    medikamente = {}
    tage = {}
    for tag in range(7):
        sperren, einnahmen = [], {}
        for p in plan:
            if str(tag) not in p["wochentage"]:
                continue
            m = medikamente.setdefault(p["medikament_id"], db.medikament(p["medikament_id"]))
            t = _minuten(p["uhrzeit"])
            nr = nummern.get((p["medikament_id"], "".join(sorted(p["wochentage"]))))
            einnahmen.setdefault(t, set())
            if nr:
                einnahmen[t].add(nr)
            vorher, nachher = int(m["essen_vorher_min"] or 0), int(m["essen_nachher_min"] or 0)
            if vorher or nachher:
                sperren.append((max(0, t - vorher), min(24 * 60, t + nachher)))
        # überlappende Sperrzeiten zusammenfassen
        sperren.sort()
        zusammen = []
        for von, bis in sperren:
            if zusammen and von <= zusammen[-1][1]:
                zusammen[-1] = (zusammen[-1][0], max(zusammen[-1][1], bis))
            else:
                zusammen.append((von, bis))
        tage[tag] = (tuple(zusammen),
                     tuple(sorted((t, tuple(sorted(n))) for t, n in einnahmen.items())))
    gruppen = {}
    for tag, wert in tage.items():
        gruppen.setdefault(wert, []).append(tag)
    ergebnis = []
    for (sperren, einnahmen), liste in gruppen.items():
        if not einnahmen:
            continue
        ergebnis.append((_tage_bezeichnung(liste), list(sperren), dict(einnahmen)))
    ergebnis.sort(key=lambda x: x[0] != "täglich")
    return ergebnis


def _tage_bezeichnung(liste):
    t = "".join(str(x) for x in sorted(liste))
    if t == "0123456":
        return "täglich"
    if t == "01234":
        return "Mo–Fr"
    if t == "56":
        return "Sa, So"
    return ", ".join(WOCHENTAGE[x] for x in sorted(liste))


class Essenszeiten(Flowable):
    """Zeitachse eines Tages: grün = Essen möglich, rot = nicht essen,
    darüber je Einnahme die Nummern der Medikamente aus der Tabelle."""

    BALKEN = 7 * mm
    KREIS = 2.3 * mm          # Radius
    SKALA = 6 * mm

    def __init__(self, breite, zeilen, von, bis):
        super().__init__()
        self.breite, self.zeilen, self.von, self.bis = breite, zeilen, von, bis
        self.hoehen = []
        for _, _, einnahmen in zeilen:
            stapel = max((len(n) for n in einnahmen.values()), default=0)
            self.hoehen.append(self.BALKEN + stapel * (2 * self.KREIS + 0.6 * mm) + 5 * mm)
        self.height = self.SKALA + sum(self.hoehen)

    def wrap(self, *args):
        return self.breite, self.height

    def _x(self, minuten):
        links = 20 * mm
        return links + (minuten - self.von) / (self.bis - self.von) * (self.breite - links)

    def draw(self):
        c = self.canv
        # Stundenskala und Raster zuerst, damit Balken und Marken darüber liegen
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#555555"))
        c.setStrokeColor(colors.HexColor("#cccccc"))
        c.setLineWidth(0.3)
        oben = self.height - 4 * mm
        for h in range(self.von // 60, self.bis // 60 + 1):
            x = self._x(h * 60)
            c.drawCentredString(x, oben, f"{h:02d}")
            c.line(x, oben - 1.5 * mm, x, 0)
        y_oben = self.height - self.SKALA
        for (name, sperren, einnahmen), h in zip(self.zeilen, self.hoehen):
            y = y_oben - h + 2 * mm               # Unterkante des Balkens
            y_oben -= h
            c.setFillColor(colors.black)
            c.setFont("Helvetica-Bold", 10)
            c.drawString(0, y + self.BALKEN / 2 - 3, name)
            c.setFillColor(GRUEN)
            c.rect(self._x(self.von), y, self._x(self.bis) - self._x(self.von), self.BALKEN,
                   stroke=0, fill=1)
            c.setFillColor(ROT)
            for von, bis in sperren:
                von, bis = max(von, self.von), min(bis, self.bis)
                if bis > von:
                    c.rect(self._x(von), y, self._x(bis) - self._x(von), self.BALKEN, stroke=0, fill=1)
            # Einnahmen: Strich im Balken, darüber die Nummern gestapelt
            for t, nummern in sorted(einnahmen.items()):
                x = self._x(t)
                c.setStrokeColor(colors.black)
                c.setLineWidth(0.8)
                c.line(x, y, x, y + self.BALKEN)
                for k, nr in enumerate(nummern):
                    kreis(c, x, y + self.BALKEN + self.KREIS + 0.6 * mm
                          + k * (2 * self.KREIS + 0.6 * mm), nr, self.KREIS)


def essensfenster(sperren):
    """Freie Zeiten eines Tages als Text: „bis 06:15 · 07:45–08:15 · ab 21:45“"""
    teile, frei_ab = [], 0
    for von, bis in sperren:
        if von > frei_ab:
            teile.append(f"bis {_uhr(von)}" if frei_ab == 0 else f"{_uhr(frei_ab)}–{_uhr(von)}")
        frei_ab = max(frei_ab, bis)
    if frei_ab < 24 * 60:
        teile.append(f"ab {_uhr(frei_ab)}" if teile or frei_ab else "ganztägig")
    return " · ".join(teile) or "keine"


def zeitachse(db, pers, breite, nummern):
    zeilen = essenssperren(db, pers, nummern)
    if not zeilen:
        return []
    mit_sperren = any(sperren for _, sperren, _ in zeilen)
    frueh = min([von for _, sperren, _ in zeilen for von, _ in sperren] +
                [t - 30 for _, _, einnahmen in zeilen for t in einnahmen])
    von = max(0, min(6 * 60, (frueh // 60) * 60))
    legende = Table([["", "Essen möglich", "", "nicht essen", Nummer(1, 4.6 * mm),
                      "Nummer des Medikaments in der Tabelle"]],
                    colWidths=[5 * mm, 30 * mm, 5 * mm, 30 * mm, 7 * mm, 80 * mm],
                    rowHeights=[5.5 * mm])
    legende.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), GRUEN), ("BACKGROUND", (2, 0), (2, 0), ROT),
        ("FONTSIZE", (0, 0), (-1, -1), 9), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("ALIGN", (4, 0), (4, 0), "CENTER")]))
    teile = [
        Paragraph("Einnahmen und Essenszeiten" if mit_sperren else "Einnahmezeiten", H2),
        Essenszeiten(breite, zeilen, von, 24 * 60),
        Spacer(1, 2 * mm),
        legende,
        Spacer(1, 2 * mm),
    ]
    if mit_sperren:
        teile += [Paragraph(f"<b>Essen möglich{'' if len(zeilen) == 1 and name == 'täglich' else ' ' + name}:</b> "
                            f"{essensfenster(sperren)}", TEXT) for name, sperren, _ in zeilen]
        teile += [Spacer(1, 1 * mm),
                  Paragraph("Rot = Abstand zu einer Einnahme laut Plan (Einnahme vor bzw. nach der "
                            "Mahlzeit).", KLEIN)]
    return [KeepTogether(teile)]


FOTO_KANTE = 8.5 * mm      # so hoch wie Name + Einheit – die Zeile wird durch das Foto nicht höher


def freistellen(bild):
    """Auf die Tablette zuschneiden: Hintergrund an der Randfarbe erkennen, Ausschnitt
    um alles, was sich davon abhebt, quadratisch mit etwas Rand. Klappt das nicht
    (unruhiger Hintergrund), bleibt der mittige Ausschnitt."""
    from PIL import Image as PILImage, ImageChops, ImageFilter, ImageOps
    klein = bild.copy()
    klein.thumbnail((400, 400))
    w, h = klein.size
    rand = [klein.getpixel((x, y)) for x in range(0, w, 4) for y in (0, h - 1)] + \
           [klein.getpixel((x, y)) for y in range(0, h, 4) for x in (0, w - 1)]
    hintergrund = tuple(sorted(c[i] for c in rand)[len(rand) // 2] for i in range(3))
    diff = ImageChops.difference(klein, PILImage.new("RGB", klein.size, hintergrund)).convert("L")
    maske = diff.point(lambda v: 255 if v > 22 else 0).filter(ImageFilter.MedianFilter(3))
    box = maske.getbbox()
    flaeche_box = (box[2] - box[0]) * (box[3] - box[1]) if box else 0
    if not box or flaeche_box > 0.85 * w * h or flaeche_box < 0.002 * w * h:
        return ImageOps.fit(bild, (240, 240))
    f = bild.width / w
    cx, cy = (box[0] + box[2]) / 2 * f, (box[1] + box[3]) / 2 * f
    seite = max(box[2] - box[0], box[3] - box[1]) * f * 1.18
    seite = max(seite, min(bild.size) * 0.12)
    links, oben = cx - seite / 2, cy - seite / 2
    ausschnitt = bild.crop((int(links), int(oben), int(links + seite), int(oben + seite)))
    # Außerhalb des Fotos (Rand überschritten) mit Hintergrundfarbe füllen statt schwarz
    if links < 0 or oben < 0 or links + seite > bild.width or oben + seite > bild.height:
        flaeche = PILImage.new("RGB", ausschnitt.size, hintergrund)
        flaeche.paste(bild.crop((max(0, int(links)), max(0, int(oben)),
                                 min(bild.width, int(links + seite)), min(bild.height, int(oben + seite)))),
                      (max(0, -int(links)), max(0, -int(oben))))
        ausschnitt = flaeche
    return ausschnitt.resize((240, 240), PILImage.LANCZOS)


def pille(db, m, kante=FOTO_KANTE):
    """Foto der Tablette, freigestellt und quadratisch – oder None."""
    if not m.get("foto"):
        return None
    try:
        from PIL import Image as PILImage
        bild = freistellen(PILImage.open(db.foto_pfad(m["id"])).convert("RGB"))
        puffer = io.BytesIO()
        bild.save(puffer, "JPEG", quality=88)
        puffer.seek(0)
        return Image(puffer, width=kante, height=kante)
    except Exception:   # Foto fehlt oder ist kaputt – Plan trotzdem erstellen
        return None


def _name_zelle(db, m):
    bild = pille(db, m)
    name = m["name"]
    if bild and len(name) > 20:
        # Mit Foto ist die Spalte schmaler – lange Namen an „/“ bzw. „-“ umbrechen statt mitten im Wort
        name = name.replace("/", "/<br/>").replace("-", "-<br/>")
    zusatz = " · <font color='#b71c1c'><b>aut idem</b></font>" if m.get("aut_idem") else ""
    text = Paragraph(f"<b>{name}</b><br/><font size=9 color='#555555'>{m['einheit']}{zusatz}</font>", ZELLE)
    if not bild:
        return text
    t = Table([[bild, text]], colWidths=[FOTO_KANTE + 2 * mm, None])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def zeilen_und_zeiten(db, pers):
    """Zeilen (je Medikament und Wochentag-Muster) und die sortierten Einnahmezeiten."""
    plan = db.plan(pers)
    zeiten = sorted({p["uhrzeit"] for p in plan})
    zeilen = {}
    for p in plan:
        schluessel = (p["medikament_id"], "".join(sorted(p["wochentage"])))
        z = zeilen.setdefault(schluessel, {"medikament_id": p["medikament_id"],
                                           "tage": schluessel[1], "mengen": {}})
        z["mengen"][p["uhrzeit"]] = z["mengen"].get(p["uhrzeit"], 0) + float(p["menge"])
    ergebnis = []
    for z in zeilen.values():
        m = db.medikament(z["medikament_id"])
        ergebnis.append({**z, "medikament": m})
    ergebnis.sort(key=lambda z: (min(z["mengen"]), z["medikament"]["name"].lower()))
    return ergebnis, zeiten


def _code39_pzn(pzn, hoehe=9 * mm):
    """PZN-Strichcode wie auf der Packung (Code 39 mit „-“ vor der PZN)."""
    from reportlab.graphics.barcode.common import Barcode  # noqa: F401
    from reportlab.graphics.barcode.code39 import Standard39
    return Standard39("-" + pzn, barHeight=hoehe, barWidth=0.27 * mm, checksum=0, quiet=0,
                      lquiet=0, rquiet=0, humanReadable=False)


def _qr(url, kante):
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    w = QrCodeWidget(url, barLevel="M")
    x1, y1, x2, y2 = w.getBounds()
    d = Drawing(kante, kante, transform=[kante / (x2 - x1), 0, 0, kante / (y2 - y1), 0, 0])
    d.add(w)
    return d


def _kopf(name, jetzt, extra):
    """Eine Zeile: links Titel mit Name und Geburtsdatum, rechts bündig das Datum."""
    voll = f"{name} {extra.get('nachname') or ''}".strip()
    geb = ""
    if extra.get("geburtsdatum"):
        geb = datetime.strptime(extra["geburtsdatum"], "%Y-%m-%d").strftime("%d.%m.%Y")
    titel = (f"Medikationsplan{' – ' + voll if voll else ''}"
             + (f'<font name="Helvetica" size="12" color="#444444">  (geb. {geb})</font>' if geb else ""))
    rechts = f"Stand: {jetzt.strftime('%d.%m.%Y')}"
    if extra.get("variante"):     # Fassung für Ausschlaftage
        rechts = f'<font color="#c62828"><b>{extra["variante"]}</b></font> · {rechts}'
    t = Table([[Paragraph(titel, KOPF_LINKS), Paragraph(rechts, KOPF_RECHTS)]],
              colWidths=[None, 95 * mm if extra.get("variante") else 45 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return [t]


def _codes(extra):
    """App-Link (QR) und Code im Format des bundeseinheitlichen Medikationsplans."""
    zellen, breiten = [], []
    if extra.get("bmp_xml"):
        import bmp
        zellen += [bmp.datamatrix_zeichnung(extra["bmp_xml"], 40 * mm),
                   Paragraph("<b>Für Praxis und Apotheke</b><br/>Enthält diesen Plan im Format des "
                             "bundeseinheitlichen Medikationsplans – mit dem Medikationsplan-Modul der "
                             "Praxis- bzw. Apothekensoftware einscannen, statt abzutippen.", ZELLE)]
        breiten += [46 * mm, 85 * mm]
    if extra.get("app_url"):
        zellen += [_qr(extra["app_url"], 28 * mm),
                   Paragraph("<b>In Home Assistant öffnen</b><br/>Mit dem Handy scannen – öffnet die "
                             "Medikamenten-App (Anmeldung bei Home Assistant nötig).", ZELLE)]
        breiten += [34 * mm, 70 * mm]
    if not zellen:
        return []
    t = Table([zellen], colWidths=breiten)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
    return [Spacer(1, 6 * mm), t]


def _bmp_xml(zeilen, bedarf, extra, jetzt):
    """BMP-XML aus den Planzeilen – nur mit Nachname und Geburtsdatum (Pflicht im Format)."""
    import bmp
    if not (extra.get("nachname") and extra.get("geburtsdatum") and extra.get("vorname")):
        return None
    pzn = extra.get("pzn", {})
    regel = [bmp.medikament_xml(z["medikament"], z["mengen"], _tage_text(z["tage"]),
                                mahlzeit_text(z["medikament"]["essen_vorher_min"],
                                              z["medikament"]["essen_nachher_min"]),
                                (pzn.get(z["medikament_id"]) or [{}])[0].get("pzn"))
             for z in zeilen]
    ohne = [bmp.medikament_xml(m, {}, "", mahlzeit_text(m["essen_vorher_min"], m["essen_nachher_min"]),
                               (pzn.get(m["id"]) or [{}])[0].get("pzn")) for m in bedarf]
    return bmp.plan_xml(extra["vorname"], extra["nachname"], extra["geburtsdatum"],
                        f"{extra['vorname']} {extra['nachname']} (selbst geführt)", jetzt, regel, ohne)


def _vorrat_abschnitt(zeilen, bedarf, nummern, extra, jetzt):
    """Tabelle Restmenge, Reichweite und PZN-Code je Medikament."""
    vorrat = extra.get("vorrat", {})
    pzn = extra.get("pzn", {})
    grenze = extra.get("warnung_tage") or 0
    gesehen, eintraege = set(), []
    for z in zeilen:
        if z["medikament_id"] not in gesehen:
            gesehen.add(z["medikament_id"])
            eintraege.append((nummern.get((z["medikament_id"], z["tage"])), z["medikament"]))
    eintraege += [(None, m) for m in bedarf]
    if not eintraege:
        return []
    daten = [["", "Medikament", "Restmenge", "Reicht voraussichtlich", "PZN"]]
    knapp_zeilen = []
    for nr, m in eintraege:
        v = vorrat.get(m["id"], {})
        if m["vorrat"] is None:
            rest, reicht = Paragraph('<font color="#888888">wird nicht gezählt</font>', ZELLE), ""
        else:
            rest = Paragraph(f"{zahl(m['vorrat'])} {einheit_plural(m['einheit'], m['vorrat'])}", ZELLE)
            if v.get("reichweite") is not None:
                tage = int(v["reichweite"])
                bis = datetime.strptime(v["leer_am"], "%Y-%m-%d").strftime("%d.%m.%Y")
                reicht = Paragraph(f"<b>{tage} Tag{'' if tage == 1 else 'e'}</b> – bis {bis}", ZELLE)
                if grenze and v["reichweite"] <= grenze:
                    knapp_zeilen.append(len(daten))
            else:
                reicht = Paragraph('<font color="#888888">kein fester Verbrauch</font>', ZELLE)
        codes = (pzn.get(m["id"]) or [])
        if codes:
            code = Table([[_code39_pzn(codes[0]["pzn"])], [Paragraph(f"PZN {codes[0]['pzn']}", KLEIN)]])
            code.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        else:
            code = Paragraph('<font color="#888888">noch nicht gescannt</font>', ZELLE)
        daten.append([Nummer(nr) if nr else "",
                      Paragraph(f"<b>{m['name']}</b> {m['staerke'] or ''}", ZELLE), rest, reicht, code])
    t = Table(daten, colWidths=[9 * mm, 80 * mm, 45 * mm, 60 * mm, 75 * mm], repeatRows=1)
    stil = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, 0), 10),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e3f2fd")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#b0bec5")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 1), (0, -1), "CENTER"),
            ("LEFTPADDING", (0, 0), (0, -1), 2), ("RIGHTPADDING", (0, 0), (0, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
    for i in knapp_zeilen:
        stil.append(("BACKGROUND", (2, i), (3, i), colors.HexColor("#ffebee")))
    t.setStyle(TableStyle(stil))
    return [KeepTogether([
        Paragraph("Vorrat und Nachbestellung", H2), t, Spacer(1, 2 * mm),
        Paragraph(f"Stand {jetzt.strftime('%d.%m.%Y %H:%M')}. Reichweite nach dem Plan berechnet"
                  + (f"; rot = reicht höchstens {grenze} Tage" if grenze else "")
                  + ". Den Strichcode kann die Apotheke direkt scannen.", KLEIN)])]


def erstellen(db, pers, name="", jetzt=None, extra=None):
    """Erzeugt den Medikationsplan einer Person und gibt die PDF-Bytes zurück.

    extra (optional): vorrat {id: {reichweite, leer_am}}, pzn {id: [{pzn, packung}]},
    warnung_tage, app_url, vorname, nachname, geburtsdatum (für den BMP-Code).
    """
    extra = extra or {}
    jetzt = jetzt or datetime.now()
    puffer = io.BytesIO()
    seite = landscape(A4)
    doc = SimpleDocTemplate(puffer, pagesize=seite, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=6 * mm, bottomMargin=9 * mm,
                            title=f"Medikationsplan {name}".strip(),
                            author=name or "Home Assistant")
    breite = seite[0] - 28 * mm
    zeilen, zeiten = zeilen_und_zeiten(db, pers)
    geplant = {z["medikament_id"] for z in zeilen}
    bedarf = [m for m in db.medikamente(pers, nur_aktive=True) if m["id"] not in geplant]
    extra = {**extra, "bmp_xml": _bmp_xml(zeilen, bedarf, extra, jetzt)}
    teile = _kopf(name, jetzt, extra) + [Spacer(1, 3 * mm)]
    nummern = {}

    if zeilen:
        # Bei sehr vielen Einnahmezeiten werden die Spalten schmaler. Mit der Vorratsspalte
        # rücken Name, Stärke und Uhrzeiten etwas zusammen, damit die Hinweise nicht
        # umbrechen und die Tabelle auf der ersten Seite bleibt.
        vorrat = extra.get("vorrat") or {}
        mit_vorrat = bool(vorrat)
        summe_breite = 15 * mm if not mit_vorrat else 14 * mm
        vorrat_breite = 27 * mm if mit_vorrat else 0
        name_breite, staerke_breite = (50 * mm, 25 * mm) if mit_vorrat else (58 * mm, 28 * mm)
        zeit_breite = max(12 * mm if mit_vorrat else 15 * mm,
                          min(24 * mm, (breite - 150 * mm - summe_breite - vorrat_breite) / max(len(zeiten), 1)))
        hinweis_breite = (breite - 9 * mm - name_breite - staerke_breite - zeit_breite * len(zeiten)
                          - summe_breite - vorrat_breite)
        kopf = ["", "Medikament", "Stärke"] + list(zeiten) + ["Summe"] + (["Vorrat"] if mit_vorrat else []) + ["Hinweise"]
        grenze = extra.get("warnung_tage") or 0
        knapp_zeilen, vorrat_gezeigt = [], set()
        spalten_summe = {zeit: 0.0 for zeit in zeiten}
        daten = [kopf]
        for nr, z in enumerate(zeilen, start=1):
            nummern[(z["medikament_id"], z["tage"])] = nr
            m = z["medikament"]
            hinweise = []
            tage = _tage_text(z["tage"])
            if tage:
                hinweise.append(f"<b>{tage}</b>")
            mahlzeit = mahlzeit_text(m["essen_vorher_min"], m["essen_nachher_min"])
            if mahlzeit:
                hinweise.append(mahlzeit)
            if m["hinweis"]:
                hinweise.append(m["hinweis"])
            zellen = []
            for zeit in zeiten:
                menge = z["mengen"].get(zeit)
                if menge:
                    spalten_summe[zeit] += menge
                zellen.append(Paragraph(zahl(menge), MENGE) if menge else
                              Paragraph('<font color="#bbbbbb">–</font>', MENGE))
            zeilen_summe = sum(z["mengen"].values())
            vorrat_zelle = []
            if mit_vorrat:
                # Restbestand und Reichweite – bei Mehrfachzeilen nur einmal je Medikament
                v = vorrat.get(m["id"], {})
                if m["id"] in vorrat_gezeigt:
                    text = '<font color="#888888">s. o.</font>'
                elif m["vorrat"] is None:
                    text = '<font color="#888888">–</font>'
                else:
                    text = f"<b>{zahl(m['vorrat'])}</b> {EINHEIT_KURZ.get(m['einheit'], 'St.')}"
                    if v.get("reichweite") is not None and v.get("leer_am"):
                        tage = int(v["reichweite"])
                        bis = datetime.strptime(v["leer_am"], "%Y-%m-%d").strftime("%d.%m.")
                        text += f" · {tage} {'Tag' if tage == 1 else 'Tage'}<br/>bis {bis}"
                        if grenze and v["reichweite"] <= grenze:
                            knapp_zeilen.append(len(daten))
                vorrat_gezeigt.add(m["id"])
                vorrat_zelle = [Paragraph(text, VORRAT)]
            daten.append([Nummer(nr), _name_zelle(db, m),
                          Paragraph(m["staerke"] or "", RECHTS)] + zellen +
                         [Paragraph(f"<b>{zahl(zeilen_summe)}</b>", MENGE)] + vorrat_zelle +
                         [Paragraph("<br/>".join(hinweise), HINWEIS)])
        gesamt = sum(spalten_summe.values())
        summen_zeile = len(daten)
        daten.append(["", Paragraph("<b>Summe je Uhrzeit</b>", ZELLE), ""] +
                     [Paragraph(f"<b>{zahl(spalten_summe[zeit])}</b>" if spalten_summe[zeit] else
                                '<font color="#bbbbbb">–</font>', MENGE) for zeit in zeiten] +
                     [Paragraph(f'<font size=15><b>{zahl(gesamt)}</b></font>', MENGE)] +
                     ([""] if mit_vorrat else []) +
                     [Paragraph("Stück am Tag insgesamt", ZELLE)])
        t = Table(daten, colWidths=[9 * mm, name_breite, staerke_breite] + [zeit_breite] * len(zeiten) +
                  [summe_breite] + ([vorrat_breite] if mit_vorrat else []) +
                  [max(hinweis_breite, 38 * mm)], repeatRows=1)
        stil = [
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 10),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e3f2fd")),
            ("ALIGN", (2, 0), (2, 0), "RIGHT"),                 # „Stärke“
            ("ALIGN", (3, 0), (3 + len(zeiten), 0), "CENTER"),  # Uhrzeiten und Summe
            ("ALIGN", (0, 1), (0, -1), "CENTER"),               # Nummern
            ("LEFTPADDING", (0, 0), (0, -1), 2),
            ("RIGHTPADDING", (0, 0), (0, -1), 2),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#b0bec5")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        for i in range(1, len(daten)):
            if i % 2 == 0:
                stil.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fafafa")))
        summe_spalte = 3 + len(zeiten)
        stil += [("BACKGROUND", (summe_spalte, 0), (summe_spalte, -1), colors.HexColor("#eef4f8")),
                 ("BACKGROUND", (0, summen_zeile), (-1, summen_zeile), colors.HexColor("#eef4f8")),
                 ("BACKGROUND", (summe_spalte, summen_zeile), (summe_spalte, summen_zeile),
                  colors.HexColor("#d6e6f2")),
                 ("SPAN", (1, summen_zeile), (2, summen_zeile)),
                 ("LINEABOVE", (0, summen_zeile), (-1, summen_zeile), 1.2, colors.HexColor("#607d8b")),
                 ("LINEBEFORE", (summe_spalte, 0), (summe_spalte, -1), 1.2, colors.HexColor("#607d8b"))]
        if mit_vorrat:
            vs = summe_spalte + 1
            stil += [("LEFTPADDING", (3, 0), (2 + len(zeiten), -1), 1),
                     ("RIGHTPADDING", (3, 0), (2 + len(zeiten), -1), 1),
                     ("FONTSIZE", (3, 0), (2 + len(zeiten), 0), 9.5),
                     ("LINEBEFORE", (vs, 0), (vs, -1), 1.2, colors.HexColor("#607d8b")),
                     ("ALIGN", (vs, 0), (vs, 0), "CENTER"),
                     ("LEFTPADDING", (vs, 0), (vs, -1), 2), ("RIGHTPADDING", (vs, 0), (vs, -1), 2)]
            stil += [("BACKGROUND", (vs, i), (vs, i), colors.HexColor("#ffebee")) for i in knapp_zeilen]
        t.setStyle(TableStyle(stil))
        teile.append(t)
        teile.append(Spacer(1, 2 * mm))
        teile.append(Paragraph("Zahlen = Stück je Einnahme (½ = halbe Tablette) · Summe = Stück am Tag je "
                               "Medikament bzw. je Uhrzeit, unten rechts alle zusammen"
                               + (" · Vorrat = Restbestand, reicht noch so viele Tage, bis zum Datum"
                                  + (f" (rot: höchstens {grenze} Tage)" if grenze else "") if mit_vorrat else "")
                               + (" · <b>aut idem</b> = nicht gegen ein anderes Präparat austauschen"
                                  if any(z["medikament"].get("aut_idem") for z in zeilen) else ""), KLEIN))
        if extra.get("ausschlafen"):
            farbe = ' color="#c62828"' if extra.get("variante") else ""
            teile.append(Paragraph(f"<font{farbe}><b>{extra['ausschlafen']}.</b></font>", KLEIN))
        teile.extend(zeitachse(db, pers, breite, nummern))
    else:
        teile.append(Paragraph("Es sind keine Einnahmezeiten hinterlegt.", TEXT))

    # Aktive Medikamente ohne feste Zeit
    if bedarf:
        teile.append(Paragraph("Bei Bedarf / ohne feste Zeit", H2))
        daten = [["Medikament", "Stärke", "Hinweise"]]
        for m in bedarf:
            hinweise = [h for h in (
                mahlzeit_text(m["essen_vorher_min"], m["essen_nachher_min"]),
                m["hinweis"], "<b>aut idem</b> – nicht austauschen" if m.get("aut_idem") else "") if h]
            daten.append([Paragraph(f"<b>{m['name']}</b> ({einheit_plural(m['einheit'], 2)})", ZELLE),
                          Paragraph(m["staerke"] or "", ZELLE),
                          Paragraph("<br/>".join(hinweise), ZELLE)])
        t = Table(daten, colWidths=[90 * mm, 30 * mm, breite - 120 * mm])
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cfd8dc")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        teile.append(t)

    codes = _codes(extra)
    if codes:
        teile.append(KeepTogether(codes))
    teile.extend(_vorrat_abschnitt(zeilen, bedarf, nummern, extra, jetzt))

    def fusszeile(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(14 * mm, 4.5 * mm, "Selbst geführter Plan (Home Assistant · Add-on "
                                           "Medikamente) – ersetzt nicht den ärztlichen Medikationsplan")
        canvas.drawRightString(seite[0] - 14 * mm, 4.5 * mm, f"Seite {doc_.page}")
        canvas.restoreState()

    doc.build(teile, onFirstPage=fusszeile, onLaterPages=fusszeile)
    return puffer.getvalue()


def dateiname(name, jetzt, zusatz=""):
    from dienst import slug
    return f"medikationsplan_{slug(name or 'plan')}{'_' + zusatz if zusatz else ''}_{jetzt.strftime('%Y-%m-%d')}.pdf"
