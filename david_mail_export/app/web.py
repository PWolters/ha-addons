"""Kleine Statusseite in der Seitenleiste (nur über Home Assistant erreichbar)."""
import html
import os
import re
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAMEN = {"neu": "wird wiederholt", "hochgeladen": "wartet auf Paperless", "fertig": "in Paperless",
         "dublette": "war schon in Paperless", "fehler": "Fehler",
         "uebersprungen": "übersprungen", "unklar": "unklar"}
FARBE = {"fertig": "ok", "dublette": "ok", "fehler": "schlecht", "unklar": "schlecht"}

SEITE = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>David Mail-Export</title>
<style>
:root{{color-scheme:light dark}} body{{font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:900px;padding:16px}}
h1{{font-size:20px}} .z{{padding:9px 0;border-top:1px solid #8885;overflow-wrap:anywhere}}
.ok{{color:#2e9b57}} .schlecht{{color:#d8433b}} small{{opacity:.75}} form{{display:inline}}
button{{font:inherit;padding:6px 12px;border-radius:8px;border:1px solid #8888;cursor:pointer}}
</style></head><body><h1>David Mail-Export</h1>{inhalt}</body></html>"""


def seite(dienst) -> str:
    e = html.escape
    z = dienst.zustand
    t = [f'<p>Letzte Prüfung: {datetime.fromtimestamp(z["lauf"]).strftime("%d.%m.%Y %H:%M:%S") if z["lauf"] else "läuft gerade an"} '
         '&nbsp;<form method="post" action="pruefen"><button>Jetzt prüfen</button></form></p>']
    if z["paperless"]:
        t.append(f'<div class="z schlecht">Paperless: {e(z["paperless"])}</div>')
    for o in dienst.o["ordner"]:
        f = z["quellen"].get(o["name"])
        text = "noch nicht geprüft" if f is None else (f or "in Ordnung")
        t.append(f'<div class="z">Ordner <b>{e(o["name"])}</b>: '
                 f'<span class="{"" if f is None else "schlecht" if f else "ok"}">{e(text)}</span></div>')
    t.append("<h1>Letzte Mails</h1>")
    mails = dienst.sp.letzte()
    if not mails:
        t.append("<p>Noch keine.</p>")
    for m in mails:
        doc = f' · Dokument {m["dokument"]}' if m["dokument"] else ""
        t.append(f'<div class="z"><b>{e(m["betreff"] or "(kein Betreff)")}</b><br><small>{e(m["absender"] or "")} · '
                 f'{e(m["quelle"])} · {time.strftime("%d.%m. %H:%M", time.localtime(m["geaendert"]))}</small><br>'
                 f'<span class="{FARBE.get(m["status"], "")}">{NAMEN.get(m["status"], m["status"])}</span>{doc}')
        if m["meldung"]:
            t.append(f'<br><small>{e(m["meldung"])}</small>')
        if m["status"] in ("fehler", "unklar", "uebersprungen"):
            t.append(f' <form method="post" action="nochmal/{m["id"]}"><button>Erneut versuchen</button></form>')
        t.append("</div>")
    return SEITE.format(inhalt="".join(t))


def starten(dienst, port=8099):
    erlaubt = {"172.30.32.2", "127.0.0.1"} | set(filter(None, [os.environ.get("ERLAUBT")]))

    class H(BaseHTTPRequestHandler):
        def _pruefen(self):
            if self.client_address[0] in erlaubt:
                return True
            self.send_error(403)
            return False

        def do_GET(self):
            if not self._pruefen():
                return
            daten = seite(dienst).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            self.wfile.write(daten)

        def do_POST(self):
            if not self._pruefen():
                return
            m = re.search(r"nochmal/(\d+)$", self.path)
            if m:
                dienst.sp.nochmal(int(m.group(1)))
            dienst.wecker.set()
            self.send_response(303)
            self.send_header("Location", "../" if m else "./")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
