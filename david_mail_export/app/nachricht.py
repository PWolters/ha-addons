"""Zerlegt eine Mail in Kopf, HTML-Text und Anhänge."""
import base64
import hashlib
import html
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime

import lxml.html

BILDTYPEN = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"}
WEG = ("script", "meta", "base", "link", "iframe", "frame", "frameset", "object", "embed",
       "applet", "title", "audio", "video", "input", "button", "select", "textarea", "template")


class Verschluesselt(Exception):
    pass


@dataclass
class Anhang:
    name: str
    typ: str
    daten: bytes
    cid: str = ""
    inline: bool = False
    im_text: bool = False      # Bild ist im Mailtext sichtbar
    hinweis: str = ""

    @property
    def ist_pdf(self) -> bool:
        return (self.typ == "application/pdf" or self.name.lower().endswith(".pdf")
                or b"%PDF-" in self.daten[:1024])


@dataclass
class Nachricht:
    roh: bytes
    betreff: str = ""
    von: str = ""
    an: str = ""
    cc: str = ""
    datum: datetime | None = None
    html: str = ""
    anhaenge: list[Anhang] = field(default_factory=list)
    kennung: str = ""
    koepfe: dict = field(default_factory=dict)       # für den Vergleich mit einer Kopie
    texte: list[str] = field(default_factory=list)
    dateien: list[tuple[str, str]] = field(default_factory=list)   # (Prüfsumme, Name)


def _kopf(msg, name: str) -> str:
    try:
        wert = msg.get(name)
        text = "" if wert is None else str(wert)
    except Exception:            # kaputte Kopfzeile: ohne Prüfung dekodieren
        roh = next((v for k, v in msg.raw_items() if k.lower() == name.lower()), "")
        try:
            text = str(make_header(decode_header(str(roh))))
        except Exception:
            text = str(roh)
    text = text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return re.sub(r"\s+", " ", text).strip()


def _adressen(text: str) -> str:
    try:
        paare = getaddresses([text])
    except Exception:
        return text
    teile = [f"{n} <{a}>" if n and n != a else (a or n) for n, a in paare if n or a]
    return "; ".join(teile) or text


def _dekodieren(teil) -> str:
    daten = teil.get_payload(decode=True) or b""
    zeichensatz = teil.get_content_charset() or "utf-8"
    for z in (zeichensatz, "utf-8", "windows-1252"):
        try:
            return daten.decode(z)
        except (LookupError, UnicodeDecodeError):
            continue
    return daten.decode("utf-8", "replace")


def _text_zu_html(text: str) -> str:
    return ('<div style="white-space:pre-wrap;overflow-wrap:anywhere;'
            f'font-family:Arial,Helvetica,sans-serif;font-size:10.5pt">{html.escape(text)}</div>')


def _dateiname(teil, nr: int) -> str:
    try:
        name = teil.get_filename()
    except Exception:
        name = None
    if name:
        name = str(name).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        name = re.sub(r"[\x00-\x1f/\\]+", "_", name).strip()
    if not name:
        endung = {"application/pdf": "pdf", "image/jpeg": "jpg"}.get(
            teil.get_content_type(), teil.get_content_subtype())
        name = f"Anhang {nr}.{endung}"
    return name


def _sammeln(teil, anhaenge: list) -> list[tuple[str, str]]:
    """Liefert den Mailtext als Liste (art, html); Anhänge landen in `anhaenge`."""
    typ = teil.get_content_type()
    if typ == "message/rfc822":
        innen = teil.get_payload()
        innen = innen[0] if isinstance(innen, list) and innen else None
        name = (_kopf(innen, "Subject") if innen is not None else "") or "Nachricht"
        try:
            daten = innen.as_bytes(policy=policy.compat32) if innen is not None else b""
        except Exception:
            daten = str(innen).encode("utf-8", "replace")
        anhaenge.append(Anhang(re.sub(r"[\x00-\x1f/\\]+", "_", name) + ".eml", typ, daten))
        return []
    if teil.is_multipart():
        kinder = [_sammeln(k, anhaenge) for k in teil.iter_parts()] \
            if hasattr(teil, "iter_parts") else [_sammeln(k, anhaenge) for k in teil.get_payload()]
        if typ == "multipart/alternative":
            for art in ("html", "text"):
                for k in reversed(kinder):
                    if any(a == art and h.strip() for a, h in k):
                        return k
            return []
        return [f for k in kinder for f in k]

    lage = teil.get_content_disposition()
    try:
        hat_namen = bool(teil.get_filename())
    except Exception:
        hat_namen = True
    if typ in ("text/plain", "text/html") and lage != "attachment" and not hat_namen:
        text = _dekodieren(teil)
        if typ == "text/html":
            return [("html", text)]
        return [("text", _text_zu_html(text))] if text.strip() else []

    cid = str(teil.get("Content-ID") or "").strip().strip("<>")
    anhaenge.append(Anhang(_dateiname(teil, len(anhaenge) + 1), typ,
                           teil.get_payload(decode=True) or b"", cid, lage == "inline"))
    return []


def _css_saeubern(css: str) -> str:
    # Outlook legt eigene Seitenformate an – die würden den Kopf auf eine Extraseite schieben
    css = re.sub(r"@page[^{]*\{[^}]*\}", "", css, flags=re.I)
    css = re.sub(r"(?<![\w-])page\s*:[^;}]*;?", "", css, flags=re.I)
    return css.replace("<!--", "").replace("-->", "")


def _data_uri(a: Anhang) -> str:
    return f"data:{a.typ};base64,{base64.b64encode(a.daten).decode()}"


def _html_saeubern(quelle: str, cids: dict, externe_bilder: bool) -> str:
    quelle = re.sub(r"^\s*<\?xml[^>]*\?>", "", quelle.replace("\x00", ""))
    if not quelle.strip():
        return ""
    try:
        baum = lxml.html.document_fromstring(
            quelle, parser=lxml.html.HTMLParser(huge_tree=True, remove_comments=True,
                                                remove_pis=True))
    except Exception:
        return _text_zu_html(re.sub(r"<[^>]+>", " ", quelle))

    def cid_ersetzen(text: str) -> str:
        def e(m):
            a = cids.get(m.group(1).strip("'\"").replace("%40", "@"))
            if a is None:
                return m.group(0)
            a.im_text = True
            return _data_uri(a)
        return re.sub(r"cid:([^\s'\")]+)", e, text, flags=re.I)

    stile = []
    for el in list(baum.iter()):
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.lower()
        if tag == "style":
            stile.append(_css_saeubern(cid_ersetzen(el.text or "")))
            el.drop_tree()
            continue
        if tag in WEG:
            if el.getparent() is not None:
                el.drop_tree()
            continue
        for attr in list(el.attrib):
            wert = el.attrib[attr]
            if attr.lower().startswith("on"):
                del el.attrib[attr]
            elif attr.lower() in ("src", "background", "style"):
                wert = cid_ersetzen(wert)
                el.attrib[attr] = _css_saeubern(wert) if attr.lower() == "style" else wert
            elif attr.lower() in ("href", "action") and re.match(
                    r"\s*(javascript|data|file|vbscript):", wert, re.I):
                del el.attrib[attr]
        if tag == "img":
            el.attrib.pop("srcset", None)
            src = el.get("src", "").strip()
            ok = src.startswith("data:image/") or (
                externe_bilder and re.match(r"https?://", src, re.I))
            if not ok:             # nicht geladenes Bild: nur der Alternativtext bleibt
                alt = el.get("alt", "").strip()
                ersatz = lxml.html.Element("span")
                ersatz.text = f"[{alt}]" if alt else ""
                ersatz.tail = el.tail
                if el.getparent() is not None:
                    el.getparent().replace(el, ersatz)

    koerper = baum.find(".//body")
    if koerper is None:
        koerper = baum
    koerper.tag = "div"
    inhalt = lxml.html.tostring(koerper, encoding="unicode", with_tail=False)
    css = "\n".join(stile).replace("</", "<\\/")
    return (f"<style>{css}</style>" if css.strip() else "") + inhalt


def _smime(msg, roh: bytes):
    """Signierte Mails auspacken, verschlüsselte ablehnen."""
    typ = msg.get_content_type()
    if typ not in ("application/pkcs7-mime", "application/x-pkcs7-mime"):
        if typ == "multipart/encrypted":
            raise Verschluesselt("PGP-verschlüsselte Mail")
        return msg
    art = str(msg.get_param("smime-type") or "").lower()
    if art not in ("enveloped-data", "authenveloped-data"):
        with tempfile.NamedTemporaryFile(suffix=".p7m") as f:
            f.write(msg.get_payload(decode=True) or b"")
            f.flush()
            p = subprocess.run(["openssl", "cms", "-verify", "-noverify", "-inform", "DER",
                                "-in", f.name], capture_output=True, timeout=60)
        if p.returncode == 0 and p.stdout:
            return message_from_bytes(p.stdout, policy=policy.default)
    raise Verschluesselt("S/MIME-verschlüsselte Mail")


def lesen(roh: bytes, externe_bilder: bool = False) -> Nachricht:
    msg = message_from_bytes(roh, policy=policy.default)
    n = Nachricht(roh=roh)
    n.betreff = _kopf(msg, "Subject")
    n.von = _adressen(_kopf(msg, "From"))
    n.an = _adressen(_kopf(msg, "To"))
    n.cc = _adressen(_kopf(msg, "Cc"))
    try:
        d = parsedate_to_datetime(_kopf(msg, "Date"))
        n.datum = d.astimezone()
    except Exception:
        n.datum = None

    h = hashlib.sha256()
    for k in ("Message-ID", "Date", "From", "To", "Subject"):
        n.koepfe[k] = _kopf(msg, k)
        h.update(n.koepfe[k].encode("utf-8", "replace") + b"\0")

    try:
        inhalt = _smime(msg, roh)
    except Verschluesselt:
        summe = hashlib.sha256(msg.get_payload(decode=True) or b"")
        h.update(summe.digest())
        n.dateien.append((summe.hexdigest(), "verschlüsselter Inhalt"))
        n.kennung = h.hexdigest()
        n.html = None
        return n

    teile = _sammeln(inhalt, n.anhaenge)
    # Kennung aus dem Inhalt statt aus dem Rohtext: David darf MIME-Grenzen neu erzeugen
    for _, t in teile:
        n.texte.append(t)
        h.update(t.encode("utf-8", "replace") + b"\0")
    for a in n.anhaenge:
        summe = hashlib.sha256(a.daten)
        n.dateien.append((summe.hexdigest(), a.name))
        h.update(a.name.encode("utf-8", "replace") + summe.digest())
    n.kennung = h.hexdigest()

    cids = {a.cid: a for a in n.anhaenge if a.cid and a.typ in BILDTYPEN}
    n.html = "\n".join(_html_saeubern(t, cids, externe_bilder) if art == "html" else t
                       for art, t in teile)
    for a in n.anhaenge:           # Bilder „im Text“ ohne Verweis, z. B. Apple Mail
        if a.inline and not a.im_text and a.typ in BILDTYPEN and a.daten:
            a.im_text = True
            n.html += f'<p><img src="{_data_uri(a)}" alt=""></p>'
    # Die äußere Signaturdatei ist kein Anhang im eigentlichen Sinn
    n.anhaenge = [a for a in n.anhaenge if a.typ not in
                  ("application/pkcs7-signature", "application/x-pkcs7-signature",
                   "application/pgp-signature")]
    return n
