import io
import os
import re
from datetime import datetime

import requests
from flask import Flask, request, render_template, send_file, jsonify
from weasyprint import HTML

from parser import merge_threads

app = Flask(__name__)

# --- Konfiguration: Add-on liest Optionen aus /data/options.json (HA-Standard) ---
import json

OPTIONS_PATH = "/data/options.json"
DEFAULTS = {
    "paperless_url": "",
    "paperless_token": "",
    "paperless_tag": "Mail-Thread",
    "paperless_document_type": "",
}


def get_options():
    opts = dict(DEFAULTS)
    if os.path.exists(OPTIONS_PATH):
        try:
            with open(OPTIONS_PATH, "r", encoding="utf-8") as f:
                opts.update(json.load(f))
        except Exception:
            pass
    return opts


def slugify_filename(subject: str) -> str:
    s = re.sub(r"[^\w\säöüÄÖÜß-]", "", subject).strip()
    s = re.sub(r"\s+", "_", s)
    return s[:80] or "Mail_Konversation"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/process", methods=["POST"])
def process():
    """Nimmt hochgeladene .eml-Dateien entgegen, parst/dedupliziert/sortiert
    sie und rendert eine PDF-Vorschau (als Base64 zurückgegeben)."""
    try:
        files = request.files.getlist("emls")
        if not files:
            return jsonify({"error": "Keine Dateien empfangen."}), 400

        parsed_files = [(f.filename, f.read()) for f in files]
        messages = merge_threads(parsed_files)

        if not messages:
            return jsonify({"error": "Es konnten keine Nachrichten erkannt werden."}), 400

        title = messages[0].subject or "E-Mail-Konversation"
        html = render_template(
            "report.html",
            title=title,
            messages=messages,
            file_count=len(parsed_files),
            generated_at=datetime.now().strftime("%d.%m.%Y %H:%M"),
        )
        pdf_bytes = HTML(string=html).write_pdf()

        import base64

        return jsonify(
            {
                "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
                "filename": slugify_filename(title) + ".pdf",
                "message_count": len(messages),
                "file_count": len(parsed_files),
                "messages_preview": [
                    {"dt": m.dt.strftime("%d.%m.%Y %H:%M") if m.dt else m.dt_raw,
                     "sender": m.sender, "subject": m.subject}
                    for m in messages
                ],
            }
        )
    except Exception as e:
        import traceback
        app.logger.error("Fehler in /api/process: %s\n%s", e, traceback.format_exc())
        return jsonify({"error": f"Unerwarteter Fehler: {e}"}), 500


def paperless_id(base: str, headers: dict, art: str, wert: str) -> str:
    """Paperless erwartet Nummern statt Namen. Unbekannte Namen werden angelegt."""
    wert = wert.strip()
    if wert.isdigit():
        return wert
    url = f"{base}/api/{art}/"
    resp = requests.get(url, headers=headers, params={"name__iexact": wert}, timeout=30)
    resp.raise_for_status()
    treffer = resp.json().get("results", [])
    if not treffer:
        resp = requests.post(url, headers=headers, json={"name": wert}, timeout=30)
        resp.raise_for_status()
        return str(resp.json()["id"])
    return str(treffer[0]["id"])


@app.route("/api/paperless-upload", methods=["POST"])
def paperless_upload():
    """Nimmt eine fertige PDF (Base64) entgegen und lädt sie in Paperless-ngx hoch."""
    data = request.get_json(force=True)
    opts = get_options()

    if not opts.get("paperless_url") or not opts.get("paperless_token"):
        return jsonify({"error": "Paperless-URL/Token nicht konfiguriert (Add-on-Einstellungen)."}), 400

    import base64

    pdf_bytes = base64.b64decode(data["pdf_base64"])
    filename = data.get("filename", "Mail_Konversation.pdf")
    title = data.get("title", filename)

    base = opts["paperless_url"].rstrip("/")
    url = base + "/api/documents/post_document/"
    headers = {"Authorization": f"Token {opts['paperless_token']}"}
    files = {"document": (filename, pdf_bytes, "application/pdf")}
    form = {"title": title}

    try:
        if opts.get("paperless_tag"):
            form["tags"] = paperless_id(base, headers, "tags", opts["paperless_tag"])
        if opts.get("paperless_document_type"):
            form["document_type"] = paperless_id(base, headers, "document_types",
                                                 opts["paperless_document_type"])
        resp = requests.post(url, headers=headers, files=files, data=form, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as e:
        return jsonify({"error": f"Paperless-Upload fehlgeschlagen: {e}"}), 502

    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8099)
