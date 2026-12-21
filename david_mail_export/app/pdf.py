"""Baut aus einer Nachricht eine einzige PDF: Kopf, Text, PDF-Anhänge."""
import html
import io
import logging
import re
from datetime import datetime, timezone

import requests
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from nachricht import Anhang, Nachricht

log = logging.getLogger("pdf")
logging.getLogger("pypdf").setLevel(logging.ERROR)


class GotenbergWeg(Exception):
    """Gotenberg nicht erreichbar – später erneut versuchen."""


def _groesse(n: int) -> str:
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} KB"
    return f"{n / 1024 / 1024:.1f} MB".replace(".", ",")


def _signaturfelder_glaetten(w: PdfWriter) -> bool:
    """Unterschriften gelten nach dem Zusammenfügen nicht mehr. Das sichtbare Bild bleibt,
    das Feld selbst wird entfernt, damit kein Programm eine kaputte Signatur meldet."""
    gefunden = False
    for seite in w.pages:
        for ref in seite.get("/Annots") or []:
            a = ref.get_object()
            eltern = a.get("/Parent")
            ft = a.get("/FT") or (eltern.get_object().get("/FT") if eltern else None)
            if a.get("/Subtype") == "/Widget" and ft == "/Sig":
                gefunden = True
                for k in ("/FT", "/V", "/T", "/Parent", "/Kids", "/Lock", "/SV", "/MK", "/A",
                          "/AA"):
                    a.pop(k, None)
                a[NameObject("/Subtype")] = NameObject("/Stamp")
    form = w._root_object.get("/AcroForm")
    if form is not None:
        form = form.get_object()
        form.pop("/SigFlags", None)
        felder = form.get("/Fields")
        if felder is not None:
            felder = felder.get_object()
            for f in list(felder):
                o = f.get_object()
                if o.get("/FT") == "/Sig" or o.get("/Subtype") == "/Stamp":
                    felder.remove(f)
    return gefunden


def anhang_pruefen(a: Anhang) -> bytes | None:
    """Gibt die PDF bereinigt zurück oder None, wenn sie sich nicht einfügen lässt."""
    try:
        r = PdfReader(io.BytesIO(a.daten), strict=False)
        if r.is_encrypted and not r.decrypt(""):
            a.hinweis = "passwortgeschützt, nicht eingefügt"
            return None
        seiten = len(r.pages)
        if not seiten:
            raise ValueError("keine Seiten")
        w = PdfWriter()
        w.append(r, import_outline=False)
        signiert = _signaturfelder_glaetten(w)
        aus = io.BytesIO()
        w.write(aus)
        a.hinweis = f"{seiten} Seite{'n' if seiten != 1 else ''}, eingefügt"
        if signiert:
            a.hinweis += " (Original war signiert)"
        return aus.getvalue()
    except Exception as e:
        log.warning("PDF-Anhang „%s“ ist nicht lesbar: %s", a.name, e)
        a.hinweis = "beschädigt, nicht eingefügt"
        return None


def html_seite(n: Nachricht, externe_bilder: bool) -> str:
    e = html.escape
    zeilen = [("Von", e(n.von)), ("An", e(n.an))]
    if n.cc:
        zeilen.append(("Cc", e(n.cc)))
    zeilen.append(("Datum", n.datum.strftime("%d.%m.%Y %H:%M") if n.datum else "unbekannt"))
    sichtbar = [a for a in n.anhaenge if not a.im_text]
    if sichtbar:
        zeilen.append(("Anhänge", "<br>".join(
            f"{e(a.name)} <small>({_groesse(len(a.daten))}, {e(a.hinweis)})</small>"
            for a in sichtbar)))
    tabelle = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in zeilen if v)
    bilder = "data: http: https:" if externe_bilder else "data:"
    # Der Kopf steckt in einem Shadow-DOM: Das CSS der Mail kann ihn nicht verändern
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src {bilder}; font-src data:">
<title>{e(n.betreff or 'E-Mail')}</title>
<style>
img {{ max-width: 100%; }}
table {{ max-width: 100%; }}
pre {{ white-space: pre-wrap; }}
</style></head>
<body style="margin:0!important;padding:0!important;width:auto!important;background:#fff!important">
<div style="all:initial!important;display:block!important"><template shadowrootmode="open">
<style>
.kopf {{ font-family: "Liberation Sans", Arial, Helvetica, sans-serif; color: #111; }}
h1 {{ font-size: 14pt; margin: 0 0 7pt; overflow-wrap: anywhere; }}
table {{ font-size: 9.5pt; border-collapse: collapse; width: 100%; }}
th {{ text-align: left; vertical-align: top; width: 52pt; padding: 1.5pt 8pt 1.5pt 0; color: #555; font-weight: normal; }}
td {{ padding: 1.5pt 0; overflow-wrap: anywhere; }}
small {{ color: #555; }}
hr {{ border: 0; border-top: 1pt solid #999; margin: 8pt 0 12pt; }}
</style>
<div class="kopf"><h1>{e(n.betreff or '(kein Betreff)')}</h1><table>{tabelle}</table><hr></div></template></div>
<div style="font-family:Arial,Helvetica,sans-serif;font-size:10.5pt;color:#000">{n.html}</div>
</body></html>"""


def rendern(seite: str, gotenberg_url: str) -> bytes:
    url = gotenberg_url.rstrip("/") + "/forms/chromium/convert/html"
    try:
        r = requests.post(url, files={"files": ("index.html", seite.encode("utf-8", "replace"),
                                                "text/html")},
                          data={"paperWidth": "8.27", "paperHeight": "11.7",
                                "marginTop": "0.6", "marginBottom": "0.6",
                                "marginLeft": "0.7", "marginRight": "0.6",
                                "printBackground": "true"}, timeout=180)
    except requests.ConnectionError as e:
        raise GotenbergWeg(f"Gotenberg unter {gotenberg_url} nicht erreichbar: {e}") from e
    if r.status_code in (502, 503, 504):
        raise GotenbergWeg(f"Gotenberg antwortet mit {r.status_code}")
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise RuntimeError(f"Gotenberg: {r.status_code} {r.text[:300]}")
    return r.content


def bauen(n: Nachricht, optionen: dict) -> tuple[bytes, bool]:
    """Liefert die PDF und ob der komplette Inhalt der Mail darin steckt."""
    einbetten = optionen["original_einbetten"]
    pdfs, vollstaendig = [], True
    for a in n.anhaenge:
        if a.im_text:
            continue
        daten = anhang_pruefen(a) if a.ist_pdf else None
        if daten is not None:
            pdfs.append((a.name, daten))
            continue
        a.hinweis = a.hinweis or "nicht eingefügt"
        if einbetten:
            a.hinweis += ", in der Original-Mail enthalten"
        else:
            vollstaendig = False
    mail = rendern(html_seite(n, optionen["externe_bilder"]), optionen["gotenberg_url"])

    w = PdfWriter()
    w.append(io.BytesIO(mail), outline_item="E-Mail")
    for name, daten in pdfs:
        w.append(io.BytesIO(daten), outline_item=name)
    if einbetten:
        w.add_attachment("Original-E-Mail.eml", n.roh)
    zeit = (n.datum or datetime(2000, 1, 1, tzinfo=timezone.utc)).astimezone(timezone.utc)
    stempel = zeit.strftime("D:%Y%m%d%H%M%S+00'00'")
    w.metadata = None
    w.add_metadata({"/Title": n.betreff or "E-Mail", "/Author": n.von,
                    "/Creator": "David Mail-Export", "/CreationDate": stempel,
                    "/ModDate": stempel})
    aus = io.BytesIO()
    w.write(aus)
    return aus.getvalue(), vollstaendig


def dateiname(n: Nachricht) -> str:
    betreff = re.sub(r"[^\w\s.,()+-]", "", n.betreff).strip()
    betreff = re.sub(r"\s+", " ", betreff)[:100].strip(" .") or "E-Mail"
    return (n.datum.strftime("%Y-%m-%d ") if n.datum else "") + betreff + ".pdf"
