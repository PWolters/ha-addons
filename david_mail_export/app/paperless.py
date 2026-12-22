"""Ablage in Paperless-ngx und Rückfrage, ob das Dokument angekommen ist."""
import json
import re

import requests


class PaperlessWeg(Exception):
    """Nicht erreichbar oder Token falsch – betrifft alle Mails, später erneut versuchen."""


class Paperless:
    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.s = requests.Session()
        self.s.headers["Authorization"] = f"Token {token}"
        self._ids: dict = {}

    def _anfrage(self, methode: str, pfad: str, **kw):
        kw.setdefault("timeout", 120)
        try:
            r = self.s.request(methode, self.url + pfad, allow_redirects=False, **kw)
        except requests.RequestException as e:
            if "resolve" in str(e):
                raise PaperlessWeg(f"Der Name in {self.url} ist nicht bekannt. Läuft die "
                                   "Paperless-App, und stimmt die Adresse?") from e
            raise PaperlessWeg(f"Paperless unter {self.url} nicht erreichbar: {e}") from e
        if r.status_code in (401, 403):
            raise PaperlessWeg(f"Paperless lehnt den Token ab ({r.status_code}): {r.text[:200]}")
        if 300 <= r.status_code < 400:
            raise PaperlessWeg(f"Paperless leitet um nach {r.headers.get('Location')} – "
                               "bitte diese Adresse als paperless_url eintragen")
        if r.status_code in (404, 429, 502, 503, 504):
            raise PaperlessWeg(f"Paperless antwortet auf {pfad} mit {r.status_code}")
        if r.status_code >= 400:
            raise RuntimeError(f"Paperless: {r.status_code} {r.text[:300]}")
        try:
            return r.json()
        except ValueError:
            raise PaperlessWeg(f"{self.url} antwortet nicht wie Paperless") from None

    def pruefen(self):
        self._anfrage("GET", "/api/tags/?page_size=1")

    def id_zu(self, art: str, name: str) -> int:
        """Nummer zu einem Namen (tags, document_types, correspondents), legt ihn bei Bedarf an."""
        name = name.strip()
        schluessel = (art, name.lower())
        if schluessel not in self._ids:
            treffer = self._anfrage("GET", f"/api/{art}/", params={"name__iexact": name})
            liste = treffer.get("results", [])
            self._ids[schluessel] = liste[0]["id"] if liste else \
                self._anfrage("POST", f"/api/{art}/", json={"name": name})["id"]
        return self._ids[schluessel]

    def hochladen(self, pdf: bytes, datei: str, titel: str, datum, ordner: dict) -> str:
        felder = [("title", titel[:127])]
        if datum:
            felder.append(("created", datum.isoformat()))
        for tag in (ordner.get("tags") or "").split(","):
            if tag.strip():
                felder.append(("tags", str(self.id_zu("tags", tag))))
        if ordner.get("dokumenttyp"):
            felder.append(("document_type",
                           str(self.id_zu("document_types", ordner["dokumenttyp"]))))
        if ordner.get("korrespondent"):
            felder.append(("correspondent",
                           str(self.id_zu("correspondents", ordner["korrespondent"]))))
        try:
            antwort = self._anfrage("POST", "/api/documents/post_document/", data=felder,
                                    files={"document": (datei, pdf, "application/pdf")})
        except RuntimeError:
            self._ids.clear()      # evtl. wurde ein Tag inzwischen gelöscht
            raise
        return str(antwort)

    def ergebnis(self, task_id: str) -> tuple[str, int | None, str]:
        """(laeuft|fertig|dublette|fehler|unbekannt, Dokumentnummer, Meldung)"""
        daten = self._anfrage("GET", "/api/tasks/", params={"task_id": task_id})
        # bis API-Version 9 eine Liste, ab 10 seitenweise mit anderen Feldnamen
        liste = daten.get("results", []) if isinstance(daten, dict) else daten
        t = next((x for x in liste if x.get("task_id") == task_id), None)
        if t is None:
            return "unbekannt", None, ""
        status = str(t.get("status", "")).upper()
        roh = t.get("result_data") if t.get("result_data") is not None else t.get("result")
        meldung = roh if isinstance(roh, str) else json.dumps(roh or {}, ensure_ascii=False)
        doc = t.get("related_document") or next(iter(t.get("related_document_ids") or []), None)
        doc = int(doc) if doc else None
        if status == "SUCCESS":
            return "fertig", doc, meldung
        if status in ("FAILURE", "REVOKED"):
            if re.search(r"duplicate", meldung, re.I):
                return "dublette", doc, meldung
            return "fehler", None, meldung
        return "laeuft", None, ""
