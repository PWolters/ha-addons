"""
PDF-Bericht über die Belegung der Recorder-Datenbank.
"""

from datetime import datetime

from reportlab.graphics.shapes import Drawing, Line, PolyLine, Circle, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Flowable, KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

import schriften  # noqa: F401  (bettet Liberation Sans als Helvetica ein)

# Farben: eine Akzentfarbe für Mengen, Text immer in Textfarben
AKZENT = colors.HexColor("#257de0")
TEXT = colors.HexColor("#1f1f1f")
TEXT_LEISE = colors.HexColor("#6b6b6b")
LINIE = colors.HexColor("#e7e7e7")
FLAECHE = colors.HexColor("#f5f7fa")
KRITISCH = colors.HexColor("#c62828")
KRITISCH_FLAECHE = colors.HexColor("#fdecea")
GUT = colors.HexColor("#2e7d32")

BREITE, HOEHE = A4
RAND = 16 * mm
NUTZBREITE = BREITE - 2 * RAND

S_TITEL = ParagraphStyle("titel", fontName="Helvetica-Bold", fontSize=18, leading=22,
                         textColor=TEXT)
S_UNTER = ParagraphStyle("unter", fontName="Helvetica", fontSize=9, leading=12,
                         textColor=TEXT_LEISE)
S_H2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=15,
                      textColor=TEXT, spaceBefore=10, spaceAfter=4)
S_TEXT = ParagraphStyle("text", fontName="Helvetica", fontSize=8.5, leading=11,
                        textColor=TEXT)
S_KLEIN = ParagraphStyle("klein", fontName="Helvetica", fontSize=7, leading=9,
                         textColor=TEXT_LEISE)
S_ZELLE = ParagraphStyle("zelle", fontName="Helvetica", fontSize=8, leading=9.5,
                         textColor=TEXT)
S_ZAHL = ParagraphStyle("zahl", parent=S_ZELLE, alignment=TA_RIGHT)
S_ALARM_T = ParagraphStyle("alarmt", fontName="Helvetica-Bold", fontSize=10.5, leading=13,
                           textColor=KRITISCH)
S_MONO = ParagraphStyle("mono", fontName="Courier", fontSize=7, leading=8.5, textColor=TEXT)
S_KPI_W = ParagraphStyle("kpiw", fontName="Helvetica-Bold", fontSize=15, leading=18,
                         textColor=TEXT)
S_KPI_L = ParagraphStyle("kpil", fontName="Helvetica", fontSize=7.5, leading=9,
                         textColor=TEXT_LEISE)


# --------------------------------------------------------------------------
# Formatierung
# --------------------------------------------------------------------------

def groesse(b):
    if b is None:
        return "–"
    b = float(b)
    for einheit in ("B", "KB", "MB", "GB", "TB"):
        if abs(b) < 1024 or einheit == "TB":
            if einheit == "B":
                return f"{int(b)} B"
            return f"{b:,.1f} {einheit}".replace(",", "X").replace(".", ",").replace("X", ".")
        b /= 1024


def zahl(n):
    if n is None:
        return "–"
    return f"{int(n):,}".replace(",", ".")


def komma(x, stellen=1):
    return f"{x:.{stellen}f}".replace(".", ",")


def delta_groesse(b):
    if b is None:
        return ""
    vorzeichen = "+" if b >= 0 else "−"
    return f"{vorzeichen}{groesse(abs(b))}"


def _esc(text):
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# --------------------------------------------------------------------------
# Bausteine
# --------------------------------------------------------------------------

class Balken(Flowable):
    """Horizontaler Anteilsbalken (0..1) mit abgerundetem Ende."""

    def __init__(self, anteil, breite=28 * mm, hoehe=6):
        super().__init__()
        self.anteil = max(0.0, min(1.0, anteil or 0.0))
        self.width = breite
        self.height = hoehe

    def draw(self):
        c = self.canv
        c.setFillColor(LINIE)
        c.roundRect(0, 0, self.width, self.height, 2, stroke=0, fill=1)
        if self.anteil > 0:
            b = max(self.width * self.anteil, 3)
            c.setFillColor(AKZENT)
            c.roundRect(0, 0, b, self.height, 2, stroke=0, fill=1)


def _tabelle(kopf, zeilen, breiten, rechts_ab=1):
    daten = [[Paragraph(f"<b>{k}</b>", S_ZAHL if i >= rechts_ab else S_ZELLE)
              for i, k in enumerate(kopf)]] + zeilen
    t = Table(daten, colWidths=breiten, repeatRows=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, TEXT_LEISE),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, LINIE),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _kpis(eintraege):
    zellen = [[Paragraph(w, S_KPI_W) for w, _ in eintraege],
              [Paragraph(l, S_KPI_L) for _, l in eintraege]]
    t = Table(zellen, colWidths=[NUTZBREITE / len(eintraege)] * len(eintraege))
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), FLAECHE),
        ("LINEAFTER", (0, 0), (-2, -1), 2, colors.white),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def zustand_text(a):
    """Kurzer Zustand für Mail und Oberfläche."""
    z = a.get("zustand") or {}
    if z.get("intakt") is False:
        return "BESCHÄDIGT"
    if a.get("fehler"):
        return "unvollständig ausgewertet"
    if z.get("intakt"):
        return "intakt"
    return "nicht geprüft"


def _alarm(a):
    """Rote Warnbox bei beschädigter Datenbank oder fehlgeschlagenen Auswertungen."""
    z = a.get("zustand") or {}
    meldungen = list(z.get("meldungen") or [])
    fehler = list(a.get("fehler") or [])
    if z.get("intakt") is not False and not fehler:
        return None
    inhalt = []
    if z.get("intakt") is False:
        inhalt.append(Paragraph("Achtung: Die Datenbank ist beschädigt", S_ALARM_T))
        inhalt.append(Paragraph(
            "Die Integritätsprüfung (PRAGMA quick_check) hat Fehler gefunden. Home Assistant "
            "schreibt eventuell weiter, aber Verlauf und Statistiken können verloren gehen. "
            "Teile dieses Berichts fehlen möglicherweise. Reparatur: siehe Dokumentation des "
            "Add-ons, Abschnitt „Beschädigte Datenbank“.", S_TEXT))
    else:
        inhalt.append(Paragraph("Achtung: Nicht alle Auswertungen waren möglich", S_ALARM_T))
    zeilen = meldungen[:8] + fehler[:8]
    if zeilen:
        inhalt.append(Spacer(1, 1.5 * mm))
        for m in zeilen:
            inhalt.append(Paragraph(_esc(m)[:300], S_MONO))
    t = Table([[inhalt]], colWidths=[NUTZBREITE])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), KRITISCH_FLAECHE),
        ("LINEBEFORE", (0, 0), (0, -1), 3, KRITISCH),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
    ]))
    return t


def _verlaufsdiagramm(verlauf, tz):
    """Liniendiagramm der Gesamtgröße der letzten Tage."""
    punkte = [(p["zeitpunkt"], p["gesamt_bytes"]) for p in verlauf if p.get("gesamt_bytes")]
    if len(punkte) < 2:
        return None
    breite, hoehe = NUTZBREITE, 42 * mm
    links, unten, rechts, oben = 16 * mm, 8 * mm, 4 * mm, 4 * mm
    d = Drawing(breite, hoehe)
    t0, t1 = punkte[0][0], punkte[-1][0]
    werte = [b for _, b in punkte]
    vmin, vmax = min(werte), max(werte)
    spanne = (vmax - vmin) or max(vmax * 0.05, 1)
    vmin, vmax = max(vmin - spanne * 0.15, 0), vmax + spanne * 0.15

    def x(t):
        return links + (t - t0) / ((t1 - t0) or 1) * (breite - links - rechts)

    def y(v):
        return unten + (v - vmin) / ((vmax - vmin) or 1) * (hoehe - unten - oben)

    for i in range(4):
        v = vmin + (vmax - vmin) * i / 3
        d.add(Line(links, y(v), breite - rechts, y(v), strokeColor=LINIE, strokeWidth=0.5))
        d.add(String(links - 2, y(v) - 2.5, groesse(v), fontName="Helvetica", fontSize=6.5,
                     fillColor=TEXT_LEISE, textAnchor="end"))
    for t, beschriftung in ((t0, "start"), (t1, "end")):
        d.add(String(x(t), 1, datetime.fromtimestamp(t, tz).strftime("%d.%m."),
                     fontName="Helvetica", fontSize=6.5, fillColor=TEXT_LEISE,
                     textAnchor=beschriftung))
    d.add(PolyLine([c for t, v in punkte for c in (x(t), y(v))], strokeColor=AKZENT,
                   strokeWidth=1.5, strokeLineJoin=1, strokeLineCap=1))
    t, v = punkte[-1]
    d.add(Circle(x(t), y(v), 2.5, fillColor=AKZENT, strokeColor=colors.white, strokeWidth=1))
    return d


# --------------------------------------------------------------------------
# Bericht
# --------------------------------------------------------------------------

def pdf_erzeugen(pfad, a, tz, namen, verlauf, vorher, top=25):
    """
    a       – Ergebnis von analyse.analysieren()
    namen   – {entity_id: Anzeigename}
    verlauf – frühere Kennzahlen [{zeitpunkt, gesamt_bytes}, …] inkl. aktueller
    vorher  – Kennzahlen des letzten Laufs vor diesem (oder None)
    """
    zeit = datetime.fromtimestamp(a["zeitpunkt"], tz)
    story = []

    # Kopf
    story.append(Paragraph("Datenbankbericht", S_TITEL))
    quelle = a["pfad"] or a["url"]
    typ = "SQLite" if a["typ"] == "sqlite" else "MariaDB/MySQL"
    unter = f"{zeit.strftime('%d.%m.%Y, %H:%M Uhr')} · {typ} · {_esc(quelle)}"
    if a.get("schema"):
        unter += f" · Schema {a['schema']}"
    story.append(Paragraph(unter, S_UNTER))
    story.append(Spacer(1, 6 * mm))

    alarm = _alarm(a)
    if alarm:
        story.append(alarm)
        story.append(Spacer(1, 4 * mm))

    # Kennzahlen
    tab = {t["name"]: t for t in a["tabellen"]}
    zustaende = (tab.get("states") or {}).get("zeilen")
    stat = sum(((tab.get(n) or {}).get("zeilen") or 0)
               for n in ("statistics", "statistics_short_term"))
    ereignisse = (tab.get("events") or {}).get("zeilen")
    neu_24h = sum(e["zeilen_24h"] for e in a["entitaeten"])

    delta = ""
    if vorher and vorher.get("gesamt_bytes"):
        diff = a["gesamt_bytes"] - vorher["gesamt_bytes"]
        stunden = (a["zeitpunkt"] - vorher["zeitpunkt"]) / 3600
        delta = f"<br/>{delta_groesse(diff)} seit {stunden:.0f} h"
    verlauf_tage = "–"
    if a.get("aeltester_ts"):
        verlauf_tage = f"{komma((a['zeitpunkt'] - a['aeltester_ts']) / 86400)} Tage"

    story.append(_kpis([
        (groesse(a["gesamt_bytes"]), "Gesamtgröße" + delta),
        (zahl(zustaende), f"Zustände<br/>+{zahl(neu_24h)} in 24 h"),
        (zahl(stat), "Statistikzeilen<br/>(Stunde + 5 Min.)"),
        (zahl(ereignisse), "Ereignisse"),
        (verlauf_tage, "Verlauf reicht zurück"),
    ]))

    if a["typ"] == "sqlite" and a.get("dateien"):
        teile = " · ".join(f"{_esc(n)} {groesse(b)}" for n, b in a["dateien"].items())
        if (a.get("zustand") or {}).get("intakt"):
            teile += " · Integritätsprüfung: <font color='#2e7d32'>ok</font>"
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph(f"Dateien: {teile}", S_KLEIN))

    # Verlauf
    diagramm = _verlaufsdiagramm(verlauf, tz)
    if diagramm:
        story.append(KeepTogether([Paragraph("Größe der Datenbank", S_H2), diagramm]))

    groesse_bekannt = a.get("groessen_bekannt")
    gesamt_tab = sum(t["bytes"] or 0 for t in a["tabellen"]) or 1

    # Tabellen
    zeilen = []
    for t in a["tabellen"]:
        anteil = (t["bytes"] or 0) / gesamt_tab if groesse_bekannt else 0
        zeilen.append([Paragraph(_esc(t["name"]), S_ZELLE), Paragraph(zahl(t["zeilen"]), S_ZAHL),
                       Paragraph(groesse(t["bytes"]), S_ZAHL),
                       Paragraph(f"{komma(anteil * 100)} %" if groesse_bekannt else "–", S_ZAHL),
                       Balken(anteil)])
    story.append(Paragraph("Tabellen", S_H2))
    story.append(_tabelle(["Tabelle", "Zeilen", "Größe", "Anteil", ""], zeilen,
                          [66 * mm, 30 * mm, 26 * mm, 20 * mm, 36 * mm]))
    if not groesse_bekannt:
        story.append(Paragraph("Tabellengrößen nicht ermittelbar (SQLite ohne dbstat) – "
                               "Reihenfolge nach Zeilenzahl.", S_KLEIN))

    # Entitäten
    ent = a["entitaeten"][:top]
    summe_ent = sum(e["bytes"] or 0 for e in a["entitaeten"]) or 1
    max_ent = max([e["bytes"] or 0 for e in ent] + [1])
    zeilen = []
    for e in ent:
        name = namen.get(e["entity_id"])
        text = f"{_esc(name)}<br/><font size=6.5 color='#6b6b6b'>{_esc(e['entity_id'])}</font>" \
            if name and name != e["entity_id"] else _esc(e["entity_id"])
        zeilen.append([
            Paragraph(text, S_ZELLE), Paragraph(zahl(e["zeilen"]), S_ZAHL),
            Paragraph(zahl(e["zeilen_24h"]), S_ZAHL), Paragraph(groesse(e["bytes"]), S_ZAHL),
            Paragraph(f"{komma((e['bytes'] or 0) / summe_ent * 100)} %", S_ZAHL),
            Balken((e["bytes"] or 0) / max_ent, breite=22 * mm),
        ])
    story.append(Paragraph(f"Entitäten – Top {len(ent)} von {zahl(len(a['entitaeten']))}", S_H2))
    story.append(_tabelle(["Entität", "Zeilen", "neu 24 h", "Größe*", "Anteil", ""], zeilen,
                          [72 * mm, 22 * mm, 20 * mm, 20 * mm, 16 * mm, 28 * mm]))

    # Verwaiste Entitäten
    verwaist = a.get("verwaist") or []
    if verwaist:
        summe_b = sum(e["bytes"] or 0 for e in verwaist)
        summe_z = sum(e["zeilen"] for e in verwaist)
        story.append(Paragraph(f"Verwaiste Entitäten – {zahl(len(verwaist))} in HA nicht mehr "
                               "vorhanden", S_H2))
        story.append(Paragraph(
            f"Zusammen {zahl(summe_z)} Zeilen, geschätzt {groesse(summe_b)}. Der Verlauf "
            "gelöschter oder umbenannter Entitäten bleibt bis zur nächsten Bereinigung "
            "(purge_keep_days) liegen. Die fertige Aktion <font face='Courier'>"
            "recorder.purge_entities</font> zum sofortigen Löschen steht in der Oberfläche "
            "des Add-ons.", S_TEXT))
        story.append(Spacer(1, 2 * mm))
        zeilen = [[Paragraph(_esc(e["entity_id"]), S_ZELLE), Paragraph(zahl(e["zeilen"]), S_ZAHL),
                   Paragraph(groesse(e["bytes"]), S_ZAHL)] for e in verwaist[:15]]
        story.append(_tabelle(["Entität", "Zeilen", "Größe*"], zeilen,
                              [118 * mm, 30 * mm, 30 * mm]))

    # Vielschreiber
    viel = [e for e in sorted(a["entitaeten"], key=lambda e: e["zeilen_24h"], reverse=True)
            if e["zeilen_24h"] > 1440][:15]
    if viel:
        story.append(Paragraph("Vielschreiber – mehr als eine Änderung pro Minute", S_H2))
        story.append(Paragraph(
            "Kandidaten für <font face='Courier'>recorder: exclude</font> oder eine "
            "seltenere Aktualisierung (z. B. Abfrageintervall, Schwellwert in ESPHome/Z2M).",
            S_TEXT))
        story.append(Spacer(1, 2 * mm))
        zeilen = [[Paragraph(_esc(e["entity_id"]), S_ZELLE),
                   Paragraph(zahl(e["zeilen_24h"]), S_ZAHL),
                   Paragraph(komma(e['zeilen_24h'] / 1440), S_ZAHL)] for e in viel]
        story.append(_tabelle(["Entität", "Änderungen 24 h", "pro Minute"], zeilen,
                              [110 * mm, 34 * mm, 24 * mm]))

    # Statistiken
    st = a["statistiken"][:top]
    if st:
        max_st = max([s["bytes"] or 0 for s in st] + [1])
        zeilen = []
        for s in st:
            name = s.get("name") or namen.get(s["statistic_id"])
            text = f"{_esc(name)}<br/><font size=6.5 color='#6b6b6b'>{_esc(s['statistic_id'])}</font>" \
                if name and name != s["statistic_id"] else _esc(s["statistic_id"])
            zeilen.append([Paragraph(text, S_ZELLE),
                           Paragraph(zahl(s["zeilen_stunde"]), S_ZAHL),
                           Paragraph(zahl(s["zeilen_5min"]), S_ZAHL),
                           Paragraph(groesse(s["bytes"]), S_ZAHL),
                           Balken((s["bytes"] or 0) / max_st, breite=24 * mm)])
        story.append(Paragraph(f"Statistiken – Top {len(st)} von {zahl(len(a['statistiken']))}",
                               S_H2))
        story.append(_tabelle(["Statistik", "Stundenwerte", "5-Min.-Werte", "Größe*", ""],
                              zeilen, [80 * mm, 24 * mm, 24 * mm, 20 * mm, 30 * mm]))

    # Ereignisse
    ev = a["ereignisse"][:15]
    if ev:
        max_ev = max([e["zeilen"] for e in ev] + [1])
        zeilen = [[Paragraph(_esc(e["event_type"]), S_ZELLE), Paragraph(zahl(e["zeilen"]), S_ZAHL),
                   Paragraph(zahl(e["zeilen_24h"]), S_ZAHL), Paragraph(groesse(e["bytes"]), S_ZAHL),
                   Balken(e["zeilen"] / max_ev, breite=24 * mm)] for e in ev]
        story.append(Paragraph("Ereignistypen", S_H2))
        story.append(_tabelle(["Ereignistyp", "Zeilen", "neu 24 h", "Größe*", ""], zeilen,
                              [80 * mm, 24 * mm, 24 * mm, 20 * mm, 30 * mm]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(
        "* Größen je Entität, Statistik und Ereignistyp sind Schätzungen: Der Platz einer "
        "Tabelle (inkl. Indizes) wird nach Zeilenzahl bzw. Attributlänge verteilt. "
        f"Analyse-Dauer {komma(a.get('dauer_s') or 0)} s.", S_KLEIN))

    def seite(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(TEXT_LEISE)
        canvas.drawString(RAND, 9 * mm, f"Home Assistant · Datenbankbericht {zeit.strftime('%d.%m.%Y')}")
        canvas.drawRightString(BREITE - RAND, 9 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(pfad, pagesize=A4, leftMargin=RAND, rightMargin=RAND,
                            topMargin=RAND, bottomMargin=16 * mm,
                            title=f"Datenbankbericht {zeit.strftime('%d.%m.%Y')}",
                            author="Home Assistant – Datenbankbericht")
    doc.build(story, onFirstPage=seite, onLaterPages=seite)
    return pfad
