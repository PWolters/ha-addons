"""
Monatsbericht: Stundenzettel je Person als PDF, Gesamtübersicht und Excel-Datei.
"""

import io
from datetime import datetime

import schriften  # noqa: F401  – bettet die Schrift ein, vor allen reportlab-Ausgaben
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, NextPageTemplate, PageBreak, BaseDocTemplate, Frame, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)
from xml.sax.saxutils import escape

from kern import ABWESEND, ARTEN, MONATSNAMEN, euro, hm

WT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
_s = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_s["Heading1"], fontSize=16, leading=20, spaceBefore=0, spaceAfter=2)
TEXT = ParagraphStyle("t", parent=_s["Normal"], fontSize=9, leading=12)
ZELLE = ParagraphStyle("z", parent=TEXT, fontSize=8, leading=9.5)
KLEIN = ParagraphStyle("k", parent=TEXT, fontSize=7.5, leading=10, textColor=colors.HexColor("#555555"))
GRAU = colors.HexColor("#eceff1")
LINIE = colors.HexColor("#b0bec5")


def monat_text(monat):
    return f"{MONATSNAMEN[int(monat[5:])]} {monat[:4]}"


def daten(kern, personen, monat):
    erg = []
    for p in personen:
        m = kern.monat(p["id"], monat)
        if not any(t["vertrag"] for t in m["tage"]) and not m["ist"]:
            continue
        erg.append({"person": p, "m": m, "saldo": kern.saldo(p["id"], monat) if m["hat_soll"] else None,
                    "grenze": kern.grenzwert(p["id"], monat)})
    return erg


def tag_zeilen(t):
    """Zeilen eines Tages: (Kommen, Gehen, Pause, Netto, Tätigkeit, Bemerkung). Pausen stehen bei der
    Buchung davor."""
    zeilen = []
    for z in t["segmente"]:
        if z["art"] == "pause":
            if zeilen:
                zeilen[-1][2] += z["dauer"]
                if z["vergessen"]:
                    zeilen[-1][5].append("Ende der Pause fehlt")
            continue
        b = []
        if z["vergessen"]:
            b.append("Gehen fehlt")
        if z["laeuft"]:
            b.append("läuft noch")
        if z["geaendert"]:
            b.append("nachgetragen" if z["quelle"] == "Nachtrag" else "korrigiert")
        if z["notiz"]:
            b.append(z["notiz"])
        zeilen.append([z["von_text"], z["bis_text"] or "–", z["pause"], z["netto"], z["taetigkeit_name"] or "", b])
    extra = [t["feiertag"]] if t["feiertag"] else []
    if t["abwesend"]:
        extra.append(ABWESEND[t["abwesend"]])
    if t["gut"]:
        extra.append(f"Gutschrift {hm(t['gut'])}")
    if extra:
        if not zeilen:
            zeilen.append(["", "", 0, None, "", []])
        zeilen[0][5] = extra + zeilen[0][5]
    return zeilen


def _fuss(organisation, stand):
    def zeichnen(c, doc):
        c.saveState()
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(15 * mm, 9 * mm, f"{organisation} · Zeiterfassung · erstellt am {stand}")
        c.drawRightString(c._pagesize[0] - 15 * mm, 9 * mm,
                          f"Seite {doc.page}")
        c.restoreState()
    return zeichnen


def _uebersicht(liste, monat, organisation, vorlaeufig):
    teile = [Paragraph(f"Übersicht {monat_text(monat)}", H1), Paragraph(escape(organisation) + vorlaeufig, TEXT),
             Spacer(1, 4 * mm)]
    kopf = ["Name", "Art", "Ist", "Gutschrift", "Soll", "Monat +/−", "Konto", "Urlaub", "Krank", "Vergütung", "Hinweis"]
    zeilen = [kopf]
    for x in liste:
        m, s = x["m"], x["m"]["hat_soll"]
        hinweis = [x["grenze"]["text"]] if x["grenze"]["stufe"] else []
        if m["offen"]:
            hinweis.append(f"{m['offen']} × Gehen fehlt")
        zeilen.append([Paragraph(escape(x["person"]["name"]), ZELLE), Paragraph(ARTEN.get(m["art"], ""), ZELLE),
                       hm(m["ist"]), hm(m["gut"]), hm(m["soll"]) if s else "–", hm(m["diff"], True) if s else "–",
                       hm(x["saldo"], True) if s else "–", f"{m['urlaubstage']:g}".replace(".", ","),
                       str(m["krankheitstage"]), euro(m["verguetung"]), Paragraph(escape(" · ".join(hinweis)), ZELLE)])
    zeilen.append(["Summe", "", hm(sum(x["m"]["ist"] for x in liste)), hm(sum(x["m"]["gut"] for x in liste)),
                   "", "", "", "", "", euro(sum(x["m"]["verguetung"] for x in liste)), ""])
    b = [42, 34, 17, 19, 17, 19, 17, 14, 13, 23, 52]
    teile.append(Table(zeilen, colWidths=[x * mm for x in b], repeatRows=1, style=TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, 0), (-1, 0), GRAU),
        ("ALIGN", (2, 0), (9, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), .4, LINIE)])))
    teile += [Spacer(1, 4 * mm), Paragraph(
        "Vergütung = (Ist + Gutschrift) × Stundensatz, brutto und ohne Abgaben. Gutschrift = Urlaub, Krankheit "
        "und Feiertage nach dem hinterlegten Soll. Bei Grenzwerten sind nur die hier erfassten Beträge "
        "berücksichtigt.", KLEIN)]
    return teile


def _zettel(x, monat, organisation, vorlaeufig):
    m, p = x["m"], x["person"]
    teile = [Paragraph(f"Stundenzettel {monat_text(monat)}", H1),
             Paragraph(f"<b>{escape(p['name'])}</b> · {ARTEN.get(m['art'], '')} · {escape(organisation)}{vorlaeufig}",
                       TEXT), Spacer(1, 3 * mm)]
    zeilen = [["Tag", "", "Kommen", "Gehen", "Pause", "Netto", "Tätigkeit", "Bemerkung"]]
    stil = [("FONTSIZE", (0, 0), (-1, -1), 8), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), GRAU), ("ALIGN", (2, 0), (5, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 1.6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6), ("LINEBELOW", (0, 0), (-1, 0), .4, LINIE)]
    for t in m["tage"]:
        for i, (von, bis, pause, netto, taet, bem) in enumerate(tag_zeilen(t) or [["", "", 0, None, "", []]]):
            n = len(zeilen)
            zeilen.append([WT[t["wt"]] if not i else "", f"{t['tag'][8:]}.{t['tag'][5:7]}." if not i else "", von, bis,
                           hm(pause) if pause else "", hm(netto) if netto is not None else "",
                           Paragraph(escape(taet), ZELLE), Paragraph(escape(", ".join(bem)), ZELLE)])
            if t["wt"] >= 5 or t["feiertag"]:
                stil.append(("BACKGROUND", (0, n), (-1, n), colors.HexColor("#f6f7f8")))
        stil.append(("LINEBELOW", (0, len(zeilen) - 1), (-1, len(zeilen) - 1), .25, LINIE))
    teile.append(Table(zeilen, colWidths=[b * mm for b in (9, 14, 17, 17, 15, 16, 40, 52)], repeatRows=1,
                       style=TableStyle(stil)))
    links = [["Gearbeitet", hm(m["ist"])]]
    if m["gut"]:
        links.append(["Gutschrift (Urlaub, Krank, Feiertag)", hm(m["gut"])])
    if m["hat_soll"]:
        links += [["Soll", hm(m["soll"])], ["Monat +/−", hm(m["diff"], True)],
                  ["Überstundenkonto", hm(x["saldo"], True)]]
    if m["verguetung"]:
        links.append([f"Vergütung brutto ({euro(m['satz'])}/Std.)", euro(m["verguetung"])])
    rechts = [[Paragraph(escape(n), ZELLE), hm(v)] for n, v in m["taetigkeiten"]]
    st = TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                     ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                     ("LINEBELOW", (0, 0), (-1, -1), .25, LINIE)])
    block = [Table([[Table(links, colWidths=[62 * mm, 22 * mm], style=st),
                     Table(rechts, colWidths=[56 * mm, 20 * mm], style=st) if rechts else ""]],
                   colWidths=[96 * mm, 84 * mm], style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                                                 ("LEFTPADDING", (0, 0), (-1, -1), 0)]))]
    if x["grenze"]["text"]:
        block += [Spacer(1, 2 * mm), Paragraph(escape(x["grenze"]["text"]) + " (nur hier erfasste Beträge)", KLEIN)]
    block += [Spacer(1, 13 * mm), Table([["Datum, Unterschrift " + p["name"], "", "Datum, Unterschrift Leitung"]],
                                       colWidths=[82 * mm, 16 * mm, 82 * mm], style=TableStyle([
                                           ("LINEABOVE", (0, 0), (0, 0), .5, colors.black),
                                           ("LINEABOVE", (2, 0), (2, 0), .5, colors.black),
                                           ("FONTSIZE", (0, 0), (-1, -1), 7.5)]))]
    return teile + [Spacer(1, 4 * mm), KeepTogether(block)]


def pdf(liste, monat, organisation, stand, uebersicht=True):
    puffer = io.BytesIO()
    fuss = _fuss(organisation, stand)
    doc = BaseDocTemplate(puffer, pagesize=A4, title=f"Zeiterfassung {monat_text(monat)}", author=organisation)
    q = landscape(A4)
    doc.addPageTemplates([
        PageTemplate("hoch", [Frame(15 * mm, 15 * mm, A4[0] - 30 * mm, A4[1] - 27 * mm, 0, 0, 0, 0)],
                     onPage=fuss, pagesize=A4),
        PageTemplate("quer", [Frame(15 * mm, 15 * mm, q[0] - 30 * mm, q[1] - 27 * mm, 0, 0, 0, 0)],
                     onPage=fuss, pagesize=q)])
    teile = []
    vorl = " · <b>vorläufig</b>" if any(not x["m"]["abgeschlossen"] for x in liste) else ""
    if uebersicht:
        doc.pageTemplates.reverse()
        teile += _uebersicht(liste, monat, organisation, vorl)
    for x in liste:
        if teile:
            teile += [NextPageTemplate("hoch"), PageBreak()]
        teile += _zettel(x, monat, organisation, vorl)
    if not teile:
        teile = [Paragraph("Keine Daten in diesem Monat", TEXT)]
    doc.build(teile)
    return puffer.getvalue()


def excel(liste, monat, organisation):
    wb = Workbook()

    def blatt(name, kopf, zeilen, breiten, formate):
        ws = wb.create_sheet(name)
        ws.append(kopf)
        for z in zeilen:
            # Text, der wie eine Formel beginnt, als Text speichern
            ws.append(z)
            for c in ws[ws.max_row]:
                if isinstance(c.value, str):
                    c.data_type = "s"
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="ECEFF1")
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for i, b in enumerate(breiten, 1):
            ws.column_dimensions[get_column_letter(i)].width = b
        for spalte, f in formate.items():
            for c in ws[spalte][1:]:
                c.number_format = f
        ws.freeze_panes = "A2"
        if ws.max_row > 1:
            ws.auto_filter.ref = ws.dimensions
        return ws

    def std(x):
        return round(x / 60, 4)

    wb.remove(wb.active)
    n = len(liste) + 1
    ws = blatt("Übersicht", ["Name", "Art", "Ist (Std.)", "Gutschrift (Std.)", "Soll (Std.)", "Monat +/− (Std.)",
                             "Konto (Std.)", "Urlaubstage", "Krankheitstage", "Stundensatz (€)", "Vergütung (€)",
                             "Hinweis"],
               [[x["person"]["name"], ARTEN.get(x["m"]["art"], ""), std(x["m"]["ist"]), std(x["m"]["gut"]),
                 std(x["m"]["soll"]) if x["m"]["hat_soll"] else None,
                 std(x["m"]["diff"]) if x["m"]["hat_soll"] else None,
                 std(x["saldo"]) if x["m"]["hat_soll"] else None, x["m"]["urlaubstage"], x["m"]["krankheitstage"],
                 x["m"]["satz"] / 100, x["m"]["verguetung"] / 100, x["grenze"]["text"]] for x in liste],
               [26, 22, 11, 12, 11, 12, 11, 12, 14, 13, 13, 60],
               {**{s: "0.00" for s in "CDEFG"}, "J": "#,##0.00", "K": "#,##0.00"})
    if liste:
        ws.append(["Summe", None, f"=SUM(C2:C{n})", f"=SUM(D2:D{n})", None, None, None, None, None, None,
                   f"=SUM(K2:K{n})"])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
            c.number_format = "#,##0.00"
    buch = []
    for x in liste:
        for t in x["m"]["tage"]:
            for von, bis, pause, netto, taet, bem in tag_zeilen(t):
                buch.append([x["person"]["name"], datetime.fromisoformat(t["tag"]), von, bis, pause or None,
                             std(netto) if netto is not None else None, taet, ", ".join(bem)])
    blatt("Buchungen", ["Name", "Datum", "Kommen", "Gehen", "Pause (min)", "Netto (Std.)", "Tätigkeit", "Bemerkung"],
          buch, [26, 12, 10, 10, 12, 12, 26, 50], {"B": "dd.mm.yyyy", "F": "0.00"})
    blatt("Tätigkeiten", ["Name", "Tätigkeit", "Stunden"],
          [[x["person"]["name"], n, std(v)] for x in liste for n, v in x["m"]["taetigkeiten"]],
          [26, 30, 12], {"C": "0.00"})
    wb.properties.title = f"Zeiterfassung {monat_text(monat)}"
    wb.properties.creator = organisation
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()
