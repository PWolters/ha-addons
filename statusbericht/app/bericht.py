"""
Statusbericht – PDF-Erzeugung

Reine Funktionen ohne Home-Assistant-Abhängigkeit:
Zeitabschnitte aus der History berechnen, Top-Orte ermitteln, PDF zeichnen.
"""

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import schriften  # bettet die Schrift ein, vor allen reportlab-Ausgaben
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

UTC = timezone.utc

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag",
              "Freitag", "Samstag", "Sonntag"]

# HA-Zustände der person-Entitäten -> Anzeigename
ZUSTAND_NAMEN = {
    "home": "Zuhause",
    "not_home": "Unterwegs",
    "unknown": "Unbekannt",
    "unavailable": "Unbekannt",
}

# Feste Farben für die Standard-Zustände
STANDARD_FARBEN = {
    "Zuhause": "#2e7d32",
    "Unterwegs": "#9e9e9e",
    "Unbekannt": "#e0e0e0",
}

# Farben für alle weiteren Zonen (werden der Reihe nach vergeben)
PALETTE = ["#1565c0", "#ef6c00", "#6a1b9a", "#00838f", "#c62828",
           "#f9a825", "#4e342e", "#ad1457", "#558b2f", "#283593"]

# Diese Zustände zählen nicht als "Ort" für die Top-3-Liste
NICHT_IN_TOP = {"Unterwegs", "Unbekannt"}

# Farbe für anklickbare Ortsnamen (Google-Maps-Links)
LINKFARBE = "#1565c0"


# --------------------------------------------------------------------------
# Hilfsfunktionen (ohne AppDaemon-Abhängigkeit, dadurch einzeln testbar)
# --------------------------------------------------------------------------

def tagesgrenzen(tag, tz):
    """Beginn und Ende des Tages in UTC (berücksichtigt Sommer-/Winterzeit)."""
    start = datetime(tag.year, tag.month, tag.day, tzinfo=tz).astimezone(UTC)
    folgetag = tag + timedelta(days=1)
    ende = datetime(folgetag.year, folgetag.month, folgetag.day,
                    tzinfo=tz).astimezone(UTC)
    return start, ende


def zeit_lesen(wert):
    """Zeitstempel aus der HA-History (String oder datetime) -> UTC-datetime."""
    if isinstance(wert, datetime):
        dt = wert
    else:
        dt = datetime.fromisoformat(str(wert).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def ortsname(zustand):
    """Anzeigename eines Zustands, ohne Zeichen, die die PDF-Schrift nicht kennt."""
    return schriften.darstellbar(ZUSTAND_NAMEN.get(zustand, zustand))


def segmente_berechnen(zustaende, start, ende):
    """
    Wandelt die History einer person-Entität in Abschnitte um:
    [(von_utc, bis_utc, ortsname), ...] lückenlos von start bis ende.
    """
    punkte = []
    for z in zustaende:
        t = zeit_lesen(z.get("last_changed") or z.get("last_updated"))
        punkte.append((max(t, start), ortsname(z.get("state", "unknown"))))
    punkte = sorted((p for p in punkte if p[0] < ende), key=lambda p: p[0])

    if not punkte or punkte[0][0] > start:
        punkte.insert(0, (start, "Unbekannt"))

    segmente = []
    for i, (von, name) in enumerate(punkte):
        bis = punkte[i + 1][0] if i + 1 < len(punkte) else ende
        if bis <= von:
            continue
        if segmente and segmente[-1][2] == name:
            segmente[-1] = (segmente[-1][0], bis, name)
        else:
            segmente.append((von, bis, name))
    return segmente


def kurze_aufenthalte_glaetten(segmente, mindestdauer_sek):
    """
    Entfernt Aufenthalte, die nicht länger als mindestdauer_sek sind.

    - Liegt davor und danach derselbe Ort, wird die Zeit diesem Ort
      zugeschlagen und die drei Abschnitte werden zu einem verschmolzen
      (z. B. Büro 2 Std. – Bäckerei 4 Min. – Büro 3 Std. → Büro 5 Std. 04 Min.).
    - Sind die Orte davor und danach verschieden, bekommt der vorherige Ort
      die Zeit (am Tagesanfang der folgende).

    Die kürzesten Abschnitte werden zuerst bearbeitet, weil durch das
    Verschmelzen längere Abschnitte entstehen können.
    """
    if mindestdauer_sek <= 0 or len(segmente) < 2:
        return list(segmente)

    seg = [list(s) for s in segmente]          # [von, bis, name]

    def dauer(s):
        return (s[1] - s[0]).total_seconds()

    while len(seg) > 1:
        kurze = [i for i, s in enumerate(seg) if dauer(s) <= mindestdauer_sek]
        if not kurze:
            break
        i = min(kurze, key=lambda k: dauer(seg[k]))
        vorher = seg[i - 1] if i > 0 else None
        nachher = seg[i + 1] if i + 1 < len(seg) else None

        if vorher and nachher and vorher[2] == nachher[2]:
            vorher[1] = nachher[1]               # umschließender Ort übernimmt alles
            del seg[i:i + 2]
        elif vorher:
            vorher[1] = seg[i][1]
            del seg[i]
        else:
            nachher[0] = seg[i][0]
            del seg[i]

    return [tuple(s) for s in seg]


def top_orte(segmente, anzahl=3):
    """Die Orte mit der längsten Gesamtdauer: [(name, sekunden), ...]"""
    summe = defaultdict(float)
    for von, bis, name in segmente:
        if name not in NICHT_IN_TOP:
            summe[name] += (bis - von).total_seconds()
    return sorted(summe.items(), key=lambda x: x[1], reverse=True)[:anzahl]


def dauer_text(sekunden):
    minuten = int(round(sekunden / 60))
    h, m = divmod(minuten, 60)
    if h == 0:
        return f"{m} Min."
    return f"{h} Std. {m:02d} Min."


# --------------------------------------------------------------------------
# Google-Maps-Links
# --------------------------------------------------------------------------

MAPS_SUCHE = "https://www.google.com/maps/search/?api=1&query="
MAPS_ROUTE = "https://www.google.com/maps/dir/?api=1"
MAX_WEGPUNKTE = 8                 # Google Maps erlaubt nur wenige Zwischenziele
MAX_GENAUIGKEIT_M = 500           # ungenauere GPS-Punkte werden ignoriert
ZIEL_SPAETESTENS = timedelta(hours=6)


def punkte_aus_historie(zustaende):
    """GPS-Punkte [(zeit_utc, lat, lon), ...] aus der History einer person-Entität."""
    punkte = []
    for z in zustaende:
        attr = z.get("attributes") or {}
        lat, lon = attr.get("latitude"), attr.get("longitude")
        if lat is None or lon is None:
            continue
        genauigkeit = attr.get("gps_accuracy")
        try:
            if genauigkeit is not None and float(genauigkeit) > MAX_GENAUIGKEIT_M:
                continue
            punkt = (zeit_lesen(z.get("last_updated") or z.get("last_changed")),
                     float(lat), float(lon))
        except (TypeError, ValueError):
            continue
        punkte.append(punkt)
    punkte.sort(key=lambda p: p[0])
    return punkte


def zonen_aus_zustaenden(zustaende):
    """{Ortsname: (lat, lon)} aller HA-Zonen; zone.home heißt „Zuhause“."""
    zonen = {}
    for z in zustaende:
        eid = z.get("entity_id", "")
        if not eid.startswith("zone."):
            continue
        attr = z.get("attributes") or {}
        lat, lon = attr.get("latitude"), attr.get("longitude")
        if lat is None or lon is None:
            continue
        name = "Zuhause" if eid == "zone.home" else ortsname(attr.get("friendly_name") or eid[5:])
        zonen[name] = (float(lat), float(lon))
    return zonen


def _abstand_m(a, b):
    """Ungefährer Abstand zweier (lat, lon) in Metern."""
    dlat = math.radians(b[0] - a[0])
    dlon = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371000 * math.hypot(dlat, dlon)


def _koord(punkt):
    return f"{punkt[0]:.6f},{punkt[1]:.6f}"


def maps_link(von, bis, name, punkte=(), zonen=None):
    """
    Google-Maps-Link für einen Abschnitt:
    - Zone (Zuhause, Büro …): Kartenpunkt der Zone
    - anderer benannter Ort (keine HA-Zone): Kartenpunkt aus den GPS-Daten dort
    - Unterwegs: Route vom letzten Punkt vor dem Aufbruch über die
      GPS-Punkte unterwegs bis zum Ankunftsort; ohne Bewegung ein Kartenpunkt
    - keine Daten: None
    """
    zonen = zonen or {}
    if name in zonen:
        return MAPS_SUCHE + quote(_koord(zonen[name]), safe="")
    if name == "Unbekannt" or not punkte:
        return None

    if name != "Unterwegs":
        # benannter Ort ohne HA-Zone: Kartenpunkt am Ort des Aufenthalts
        dort = [p for p in punkte if von <= p[0] < bis] or [p for p in punkte if p[0] < von][-1:]
        return MAPS_SUCHE + quote(_koord((dort[0][1], dort[0][2])), safe="") if dort else None

    vorher = [p for p in punkte if p[0] < von]          # Aufbruchsort
    unterwegs = [p for p in punkte if von <= p[0] < bis]
    danach = [p for p in punkte if bis <= p[0] <= bis + ZIEL_SPAETESTENS]
    weg = ([vorher[-1]] if vorher else []) + unterwegs + ([danach[0]] if danach else [])
    orte = [(p[1], p[2]) for p in weg]
    if not orte:
        return None

    start, ziel = orte[0], orte[-1]
    if len(orte) == 1 or max(_abstand_m(start, o) for o in orte) < 150:
        return MAPS_SUCHE + quote(_koord(start), safe="")

    url = (f"{MAPS_ROUTE}&origin={quote(_koord(start), safe='')}"
           f"&destination={quote(_koord(ziel), safe='')}")
    mitte = orte[1:-1]
    if mitte:
        if len(mitte) > MAX_WEGPUNKTE:
            schritt = len(mitte) / MAX_WEGPUNKTE
            mitte = [mitte[int(i * schritt + schritt / 2)] for i in range(MAX_WEGPUNKTE)]
        url += "&waypoints=" + quote("|".join(_koord(o) for o in mitte), safe="")
    return url


def unbekannte_orte(segmente, punkte, zonen):
    """
    Orte aus den Abschnitten, die keine HA-Zone sind (ohne Unterwegs/Unbekannt).
    Rückgabe: {name: {"sekunden": Gesamtdauer, "punkte": [(lat, lon), ...]}}
    """
    orte = {}
    for von, bis, name in segmente:
        if name in NICHT_IN_TOP or name == "Zuhause" or name in zonen:
            continue
        eintrag = orte.setdefault(name, {"sekunden": 0.0, "punkte": []})
        eintrag["sekunden"] += (bis - von).total_seconds()
        eintrag["punkte"] += [(p[1], p[2]) for p in punkte if von <= p[0] < bis]
    return orte


def mittelpunkt(orte):
    """Robuster Mittelpunkt (Median) einer Liste von (lat, lon)."""
    if not orte:
        return None
    lats = sorted(o[0] for o in orte)
    lons = sorted(o[1] for o in orte)
    mitte = len(orte) // 2
    return (lats[mitte], lons[mitte])


def naechste_zone(punkt, zonen):
    """(Zonenname, Abstand in m) der nächstgelegenen Zone oder (None, None)."""
    if not zonen or punkt is None:
        return None, None
    name, koord = min(zonen.items(), key=lambda z: _abstand_m(punkt, z[1]))
    return name, _abstand_m(punkt, koord)


def _link(person, von, bis, name):
    """Link für einen Abschnitt einer Person (oder None, wenn ausgeschaltet)."""
    funktion = person.get("link") if isinstance(person, dict) else None
    return funktion(von, bis, name) if funktion else None


def uhrzeit(dt, tz, tagesende=None):
    """Ortszeit als HH:MM; das Ende des Tages wird als 24:00 angezeigt."""
    if tagesende is not None and dt >= tagesende:
        return "24:00"
    return dt.astimezone(tz).strftime("%H:%M")


def ablauf_zeichnen(c, y, segmente, tz, farben, x, tagesende, platz, person=None):
    """
    Zeichnet je Abschnitt eine Zeile „07:40 – 08:05  ■ Büro  25 Min.“.
    platz(y, hoehe) prüft den Platz und beginnt bei Bedarf eine neue Seite;
    es gibt das (ggf. neue) y zurück. Mit Karten-Links der Person ist der
    Ortsname anklickbar und öffnet Google Maps.
    """
    zeile = 4.8 * mm
    for von, bis, name in segmente:
        y = platz(y, zeile)
        c.setFont("Helvetica", 9.5)
        c.setFillColor(colors.black)
        c.drawString(x, y, f"{uhrzeit(von, tz)} – {uhrzeit(bis, tz, tagesende)}")
        c.setFillColor(colors.HexColor(farben.get(name, "#607d8b")))
        c.rect(x + 28 * mm, y - 0.5, 3 * mm, 3 * mm, stroke=0, fill=1)
        text = name[:45]
        url = _link(person, von, bis, name)
        if url:
            c.setFillColor(colors.HexColor(LINKFARBE))
            c.drawString(x + 33 * mm, y, text)
            breite = c.stringWidth(text, "Helvetica", 9.5)
            c.setStrokeColor(colors.HexColor(LINKFARBE))
            c.setLineWidth(0.3)
            c.line(x + 33 * mm, y - 0.8, x + 33 * mm + breite, y - 0.8)
            c.linkURL(url, (x + 33 * mm, y - 1.2, x + 33 * mm + breite, y + 3.4 * mm),
                      relative=0, thickness=0)
        else:
            c.setFillColor(colors.black)
            c.drawString(x + 33 * mm, y, text)
        c.setFillColor(colors.HexColor("#616161"))
        c.drawRightString(x + 125 * mm, y, dauer_text((bis - von).total_seconds()))
        y -= zeile
    return y


def top_zeile_zeichnen(c, x, y, nummer, name, person):
    """„1.  Büro“ – der Ortsname ist anklickbar, wenn es eine Zone mit Koordinaten ist."""
    zonen = person.get("zonen") or {} if isinstance(person, dict) else {}
    prefix = f"{nummer}.  "
    c.setFillColor(colors.black)
    c.drawString(x, y, prefix)
    xn = x + c.stringWidth(prefix, "Helvetica", 10)
    url = None
    if person.get("link"):
        if name in zonen:
            url = MAPS_SUCHE + quote(_koord(zonen[name]), safe="")
        else:
            # keine HA-Zone: Kartenpunkt aus den GPS-Daten des längsten Aufenthalts dort
            abschnitte = [s for s in person.get("segmente", []) if s[2] == name]
            if abschnitte:
                von, bis, _ = max(abschnitte, key=lambda s: s[1] - s[0])
                url = _link(person, von, bis, name)
    if url:
        breite = c.stringWidth(name, "Helvetica", 10)
        c.setFillColor(colors.HexColor(LINKFARBE))
        c.drawString(xn, y, name)
        c.setStrokeColor(colors.HexColor(LINKFARBE))
        c.setLineWidth(0.3)
        c.line(xn, y - 0.8, xn + breite, y - 0.8)
        c.linkURL(url, (xn, y - 1.2, xn + breite, y + 3.6 * mm), relative=0, thickness=0)
    else:
        c.drawString(xn, y, name)


def farben_zuordnen(alle_orte, eigene_farben=None):
    """Jeder Ort bekommt eine feste Farbe (eigene > Standard > Palette)."""
    zuordnung = dict(STANDARD_FARBEN)
    zuordnung.update(eigene_farben or {})
    frei = [f for f in PALETTE if f not in zuordnung.values()]
    for name in sorted(alle_orte):
        if name not in zuordnung:
            zuordnung[name] = frei.pop(0) if frei else "#607d8b"
    return zuordnung


def textfarbe_fuer(hexfarbe):
    """Weiß oder Schwarz, je nach Helligkeit des Hintergrunds."""
    c = colors.HexColor(hexfarbe)
    helligkeit = 0.299 * c.red + 0.587 * c.green + 0.114 * c.blue
    return colors.black if helligkeit > 0.6 else colors.white


def pdf_erzeugen(pfad, tag, tz, personen, farben, erstellt=None, mit_zeiten=True):
    """
    personen:   [{"name": "Peter", "segmente": [...]}, ...]
    farben:     {"Zuhause": "#2e7d32", ...}
    mit_zeiten: Abschnitt „Tagesablauf“ mit genauen Uhrzeiten anhängen
    """
    erstellt = erstellt or datetime.now(tz)
    start, ende = tagesgrenzen(tag, tz)
    tageslaenge = (ende - start).total_seconds()

    breite, hoehe = A4
    rand = 18 * mm
    c = canvas.Canvas(pfad, pagesize=A4)
    c.setTitle(f"Statusbericht {tag.isoformat()}")
    c.setAuthor("Home Assistant")

    # Kopf
    y = hoehe - rand
    c.setFont("Helvetica-Bold", 20)
    c.drawString(rand, y - 6 * mm, "Statusbericht")
    c.setFont("Helvetica", 12)
    c.drawRightString(breite - rand, y - 6 * mm,
                      f"{WOCHENTAGE[tag.weekday()]}, {tag.strftime('%d.%m.%Y')}")
    y -= 10 * mm
    c.setStrokeColor(colors.HexColor("#424242"))
    c.setLineWidth(0.8)
    c.line(rand, y, breite - rand, y)

    # Abschnitt: Aufenthaltsorte
    y -= 10 * mm
    c.setFont("Helvetica-Bold", 13)
    c.setFillColor(colors.black)
    c.drawString(rand, y, "Wo waren die Bewohner?")

    namensbreite = 30 * mm
    x0 = rand + namensbreite
    x1 = breite - rand
    balkenbreite = x1 - x0
    balkenhoehe = 9 * mm
    abstand = 13 * mm

    def x_von(dt):
        return x0 + balkenbreite * (dt - start).total_seconds() / tageslaenge

    # Stundenmarken (Ortszeit, alle 3 Stunden)
    marken = []
    for h in range(0, 24, 3):
        t = datetime(tag.year, tag.month, tag.day, h, tzinfo=tz).astimezone(UTC)
        marken.append((x_von(t), f"{h:02d}"))
    marken.append((x1, "24"))

    y -= 9 * mm
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#616161"))
    for x, txt in marken:
        c.drawCentredString(x, y, txt)
    y -= 3 * mm

    c.setDash(1, 2)
    oberkante = y
    for person in personen:
        y -= balkenhoehe

        # Hilfslinien nur in den Lücken zwischen den Balken
        c.setStrokeColor(colors.HexColor("#bdbdbd"))
        c.setLineWidth(0.3)
        c.setDash(1, 2)
        for x, _ in marken[1:-1]:
            c.line(x, y + balkenhoehe, x, oberkante)
        c.setDash()
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(colors.black)
        c.drawString(rand, y + balkenhoehe / 2 - 3.5, person["name"][:18])

        for von, bis, name in person["segmente"]:
            xa, xb = x_von(von), x_von(bis)
            farbe = farben.get(name, "#607d8b")
            c.setFillColor(colors.HexColor(farbe))
            c.rect(xa, y, xb - xa, balkenhoehe, stroke=0, fill=1)
            url = _link(person, von, bis, name)
            if url and xb - xa > 0.8 * mm:
                c.linkURL(url, (xa, y, xb, y + balkenhoehe), relative=0, thickness=0)
            if xb - xa > 16 * mm:
                c.setFillColor(textfarbe_fuer(farbe))
                c.setFont("Helvetica", 7.5)
                text = name
                while c.stringWidth(text, "Helvetica", 7.5) > (xb - xa - 3 * mm) and len(text) > 3:
                    text = text[:-2] + "…"
                c.drawCentredString((xa + xb) / 2, y + balkenhoehe / 2 - 2.6, text)

        c.setStrokeColor(colors.HexColor("#424242"))
        c.setLineWidth(0.5)
        c.rect(x0, y, balkenbreite, balkenhoehe, stroke=1, fill=0)
        oberkante = y
        y -= abstand - balkenhoehe
    c.setDash()

    # Legende
    benutzt = []
    for person in personen:
        for _, _, name in person["segmente"]:
            if name not in benutzt:
                benutzt.append(name)
    y -= 2 * mm
    lx = x0
    c.setFont("Helvetica", 8.5)
    for name in benutzt:
        w = 4 * mm + c.stringWidth(name, "Helvetica", 8.5) + 6 * mm
        if lx + w > x1:
            lx = x0
            y -= 5 * mm
        c.setFillColor(colors.HexColor(farben.get(name, "#607d8b")))
        c.rect(lx, y - 1, 3 * mm, 3 * mm, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.drawString(lx + 4 * mm, y, name)
        lx += w

    # Abschnitt: Top 3
    y -= 14 * mm
    c.setFont("Helvetica-Bold", 13)
    c.drawString(rand, y, "Längste Aufenthalte")
    y -= 8 * mm

    for person in personen:
        c.setFont("Helvetica-Bold", 10.5)
        c.setFillColor(colors.black)
        c.drawString(rand, y, person["name"])
        y -= 5.5 * mm
        top = top_orte(person["segmente"])
        if not top:
            c.setFont("Helvetica-Oblique", 10)
            c.drawString(rand + 6 * mm, y, "keine Ortsdaten")
            y -= 5.5 * mm
        for i, (name, sek) in enumerate(top, start=1):
            c.setFillColor(colors.HexColor(farben.get(name, "#607d8b")))
            c.rect(rand + 6 * mm, y - 0.5, 3 * mm, 3 * mm, stroke=0, fill=1)
            c.setFont("Helvetica", 10)
            top_zeile_zeichnen(c, rand + 11 * mm, y, i, name, person)
            c.setFillColor(colors.black)
            c.drawRightString(rand + 95 * mm, y, dauer_text(sek))
            y -= 5.5 * mm
        y -= 3 * mm

    seite = [1]
    unten_grenze = rand + 6 * mm

    def fuss():
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#757575"))
        c.drawString(rand, rand - 6 * mm,
                     f"Erstellt am {erstellt.strftime('%d.%m.%Y um %H:%M')} Uhr · Home Assistant")
        c.drawRightString(breite - rand, rand - 6 * mm, f"Seite {seite[0]}")

    def neue_seite():
        fuss()
        c.showPage()
        seite[0] += 1
        y = hoehe - rand
        c.setFont("Helvetica", 9)
        c.setFillColor(colors.HexColor("#616161"))
        c.drawString(rand, y - 3 * mm,
                     f"Statusbericht {WOCHENTAGE[tag.weekday()]}, {tag.strftime('%d.%m.%Y')}")
        return y - 12 * mm

    def platz(y, benoetigt):
        return neue_seite() if y - benoetigt < unten_grenze else y

    # Abschnitt: Tagesablauf mit genauen Uhrzeiten
    if mit_zeiten:
        y = platz(y - 6 * mm, 30 * mm)
        c.setFont("Helvetica-Bold", 13)
        c.setFillColor(colors.black)
        c.drawString(rand, y, "Tagesablauf")
        if any(p.get("link") for p in personen):
            c.setFont("Helvetica", 8)
            c.setFillColor(colors.HexColor("#757575"))
            c.drawRightString(breite - rand, y,
                              "Blaue Orte und die Balken oben öffnen Google Maps")
        y -= 8 * mm
        seitenhoehe = hoehe - rand - 12 * mm - unten_grenze
        for person in personen:
            # Block einer Person möglichst nicht auf zwei Seiten verteilen
            block = 5.5 * mm + len(person["segmente"]) * 4.8 * mm
            y = platz(y, block if block <= seitenhoehe else 16 * mm)
            c.setFont("Helvetica-Bold", 10.5)
            c.setFillColor(colors.black)
            c.drawString(rand, y, person["name"])
            y -= 5.5 * mm
            y = ablauf_zeichnen(c, y, person["segmente"], tz, farben,
                                rand + 6 * mm, ende, platz, person)
            y -= 4 * mm

    fuss()
    c.showPage()
    c.save()


# --------------------------------------------------------------------------
# Zeitraum-Bericht (mehrere Tage)
# --------------------------------------------------------------------------

WOCHENTAGE_KURZ = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def zeitraum_grenzen(von, bis, tz):
    """Beginn von `von` bis Ende von `bis` in UTC."""
    start, _ = tagesgrenzen(von, tz)
    _, ende = tagesgrenzen(bis, tz)
    return start, ende


def segmente_schneiden(segmente, start, ende):
    """Nur den Teil der Abschnitte zwischen start und ende."""
    ergebnis = []
    for von, bis, name in segmente:
        a, b = max(von, start), min(bis, ende)
        if b > a:
            ergebnis.append((a, b, name))
    return ergebnis


def zeitraum_text(von, bis):
    tage = (bis - von).days + 1
    if von.year == bis.year:
        return f"{von.strftime('%d.%m.')} – {bis.strftime('%d.%m.%Y')} ({tage} Tage)"
    return f"{von.strftime('%d.%m.%Y')} – {bis.strftime('%d.%m.%Y')} ({tage} Tage)"


def pdf_zeitraum_erzeugen(pfad, von, bis, tz, personen, farben, erstellt=None, top_anzahl=5,
                          mit_zeiten=False):
    """
    personen: [{"name": "Peter", "segmente": [...]}, ...]  – Abschnitte über den
              ganzen Zeitraum (werden hier je Tag zugeschnitten)
    """
    erstellt = erstellt or datetime.now(tz)
    tage = [von + timedelta(days=i) for i in range((bis - von).days + 1)]

    breite, hoehe = A4
    rand = 18 * mm
    c = canvas.Canvas(pfad, pagesize=A4)
    c.setTitle(f"Statusbericht {von.isoformat()} bis {bis.isoformat()}")
    c.setAuthor("Home Assistant")

    labelbreite = 24 * mm
    x0 = rand + labelbreite
    x1 = breite - rand
    balkenbreite = x1 - x0
    zeilenhoehe = 5 * mm
    zeilenabstand = 6.6 * mm
    unten_grenze = rand + 8 * mm
    seite = [1]

    def fuss():
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#757575"))
        c.drawString(rand, rand - 6 * mm,
                     f"Erstellt am {erstellt.strftime('%d.%m.%Y um %H:%M')} Uhr · Home Assistant")
        c.drawRightString(breite - rand, rand - 6 * mm, f"Seite {seite[0]}")

    def neue_seite():
        fuss()
        c.showPage()
        seite[0] += 1
        return hoehe - rand

    def kopf(y):
        c.setFont("Helvetica-Bold", 20)
        c.setFillColor(colors.black)
        c.drawString(rand, y - 6 * mm, "Statusbericht")
        c.setFont("Helvetica", 12)
        c.drawRightString(breite - rand, y - 6 * mm, zeitraum_text(von, bis))
        y -= 10 * mm
        c.setStrokeColor(colors.HexColor("#424242"))
        c.setLineWidth(0.8)
        c.line(rand, y, breite - rand, y)
        return y

    def stundenskala(y):
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#616161"))
        for h in range(0, 25, 3):
            c.drawCentredString(x0 + balkenbreite * h / 24, y, f"{h:02d}")
        return y - 2.5 * mm

    def legende(y):
        benutzt = []
        for person in personen:
            for _, _, name in person["segmente"]:
                if name not in benutzt:
                    benutzt.append(name)
        lx = rand
        c.setFont("Helvetica", 8.5)
        for name in benutzt:
            w = 4 * mm + c.stringWidth(name, "Helvetica", 8.5) + 6 * mm
            if lx + w > x1:
                lx = rand
                y -= 5 * mm
            c.setFillColor(colors.HexColor(farben.get(name, "#607d8b")))
            c.rect(lx, y - 1, 3 * mm, 3 * mm, stroke=0, fill=1)
            c.setFillColor(colors.black)
            c.drawString(lx + 4 * mm, y, name)
            lx += w
        return y

    def tageszeile(y, tag, segmente, person=None):
        """Zeichnet einen Tagesbalken mit Oberkante y, gibt neue Oberkante zurück."""
        t_start, t_ende = tagesgrenzen(tag, tz)
        laenge = (t_ende - t_start).total_seconds()
        unten = y - zeilenhoehe
        wochenende = tag.weekday() >= 5
        c.setFont("Helvetica-Bold" if wochenende else "Helvetica", 8.5)
        c.setFillColor(colors.black)
        c.drawString(rand, unten + 1.4 * mm,
                     f"{WOCHENTAGE_KURZ[tag.weekday()]} {tag.strftime('%d.%m.')}")
        for a, b, name in segmente_schneiden(segmente, t_start, t_ende):
            xa = x0 + balkenbreite * (a - t_start).total_seconds() / laenge
            xb = x0 + balkenbreite * (b - t_start).total_seconds() / laenge
            c.setFillColor(colors.HexColor(farben.get(name, "#607d8b")))
            c.rect(xa, unten, xb - xa, zeilenhoehe, stroke=0, fill=1)
            url = _link(person, a, b, name)
            if url and xb - xa > 0.8 * mm:
                c.linkURL(url, (xa, unten, xb, unten + zeilenhoehe), relative=0, thickness=0)
        c.setStrokeColor(colors.HexColor("#bdbdbd"))
        c.setLineWidth(0.3)
        for h in range(3, 24, 3):
            x = x0 + balkenbreite * h / 24
            c.line(x, unten - 0.6 * mm, x, unten)
        c.setStrokeColor(colors.HexColor("#424242"))
        c.setLineWidth(0.4)
        c.rect(x0, unten, balkenbreite, zeilenhoehe, stroke=1, fill=0)
        return y - zeilenabstand

    y = kopf(hoehe - rand)
    y -= 8 * mm
    y = legende(y)

    gesamt_start, gesamt_ende = zeitraum_grenzen(von, bis, tz)
    person_auf_seite = [False]       # steht auf der aktuellen Seite schon eine Person?
    for person in personen:
        segmente = segmente_schneiden(person["segmente"], gesamt_start, gesamt_ende)

        # Block möglichst nicht trennen: passt er nicht mehr, aber auf eine
        # leere Seite, beginnt er auf einer neuen Seite. Sonst mindestens
        # Überschrift und ein paar Zeilen zusammenhalten.
        top_zeilen = max(len(top_orte(segmente, anzahl=top_anzahl)), 1)
        block = (12 * mm + 6 * mm + 2.5 * mm + len(tage) * zeilenabstand
                 + 9 * mm + top_zeilen * 5.5 * mm)
        seitenhoehe = hoehe - rand - unten_grenze
        if y - block < unten_grenze and block <= seitenhoehe and person_auf_seite[0]:
            y = neue_seite()
            person_auf_seite[0] = False
        elif y - 12 * mm - 4 * zeilenabstand < unten_grenze:
            y = neue_seite()
            person_auf_seite[0] = False
        y -= 12 * mm
        c.setFont("Helvetica-Bold", 13)
        c.setFillColor(colors.black)
        c.drawString(rand, y, person["name"])
        y -= 6 * mm
        y = stundenskala(y)

        for tag in tage:
            if y - zeilenhoehe < unten_grenze:
                y = neue_seite() - 4 * mm
                c.setFont("Helvetica-Bold", 10)
                c.setFillColor(colors.black)
                c.drawString(rand, y, f"{person['name']} (Fortsetzung)")
                y -= 5 * mm
                y = stundenskala(y)
            y = tageszeile(y, tag, segmente, person)

        # Längste Aufenthalte im Zeitraum
        top = top_orte(segmente, anzahl=top_anzahl)
        benoetigt = 9 * mm + max(len(top), 1) * 5.5 * mm
        titel = "Längste Aufenthalte im Zeitraum"
        if y - benoetigt < unten_grenze:
            y = neue_seite()
            titel = f"{person['name']} – {titel}"
        y -= 4 * mm
        c.setFont("Helvetica-Bold", 10.5)
        c.setFillColor(colors.black)
        c.drawString(rand, y, titel)
        c.setFont("Helvetica", 8.5)
        c.setFillColor(colors.HexColor("#616161"))
        c.drawRightString(rand + 125 * mm, y, "Ø pro Tag")
        y -= 5.5 * mm
        if not top:
            c.setFont("Helvetica-Oblique", 10)
            c.setFillColor(colors.black)
            c.drawString(rand + 6 * mm, y, "keine Ortsdaten")
            y -= 5.5 * mm
        for i, (name, sek) in enumerate(top, start=1):
            c.setFillColor(colors.HexColor(farben.get(name, "#607d8b")))
            c.rect(rand + 6 * mm, y - 0.5, 3 * mm, 3 * mm, stroke=0, fill=1)
            c.setFont("Helvetica", 10)
            top_zeile_zeichnen(c, rand + 11 * mm, y, i, name, person)
            c.setFillColor(colors.black)
            c.drawRightString(rand + 95 * mm, y, dauer_text(sek))
            c.setFillColor(colors.HexColor("#616161"))
            c.drawRightString(rand + 125 * mm, y, dauer_text(sek / len(tage)))
            y -= 5.5 * mm

        # Tagesablauf mit genauen Uhrzeiten, je Tag
        if mit_zeiten:
            def platz(y, benoetigt):
                if y - benoetigt < unten_grenze:
                    y = neue_seite() - 4 * mm
                    c.setFont("Helvetica-Bold", 10)
                    c.setFillColor(colors.black)
                    c.drawString(rand, y, f"{person['name']} – Tagesablauf (Fortsetzung)")
                    y -= 7 * mm
                return y

            y = platz(y - 6 * mm, 25 * mm)
            c.setFont("Helvetica-Bold", 10.5)
            c.setFillColor(colors.black)
            c.drawString(rand, y, f"{person['name']} – Tagesablauf")
            y -= 6.5 * mm
            for tag in tage:
                t_start, t_ende = tagesgrenzen(tag, tz)
                tages_seg = segmente_schneiden(segmente, t_start, t_ende)
                # einen Tag möglichst nicht auf zwei Seiten verteilen
                y = platz(y, min(5 * mm + len(tages_seg) * 4.8 * mm, 120 * mm))
                c.setFont("Helvetica-Bold", 9.5)
                c.setFillColor(colors.HexColor("#424242"))
                c.drawString(rand + 2 * mm, y,
                             f"{WOCHENTAGE[tag.weekday()]}, {tag.strftime('%d.%m.%Y')}")
                y -= 5 * mm
                y = ablauf_zeichnen(c, y, tages_seg, tz, farben, rand + 6 * mm, t_ende, platz,
                                    person)
                y -= 2.5 * mm
        person_auf_seite[0] = True

    fuss()
    c.showPage()
    c.save()
