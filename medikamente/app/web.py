"""
Weboberfläche (über HA-Ingress in der Seitenleiste und in der Companion-App).

Jede Anfrage gehört zu dem Home-Assistant-Benutzer, den Ingress in den
Kopfzeilen X-Remote-User-* mitschickt. Jeder Benutzer sieht und ändert nur
die Daten seines eigenen Profils.
"""

import asyncio
import glob
import io
import ipaddress
import json
import logging
import mimetypes
import os
import re
import shutil
import tempfile
import uuid
from datetime import date, datetime, timedelta, timezone

from aiohttp import web

import aiohttp

import barcode
import bericht
import drucken
import mail
import medikationsplan
import feiertage
import kalender
import packungstext
import unterlagen
from db import DB_DATEI, EREIGNISSE, STURZ_UMSTAENDE, STURZ_VERLETZUNG, ZUSTAENDE
import dienst
from dienst import PERSON_STANDARD

_LOGGER = logging.getLogger("medikamente.web")

STATIC = os.path.join(os.path.dirname(__file__), "static")

# Freigaben: Rangfolge der Rechte und was eine Anfrage braucht
RECHTE = {"lesen": 1, "bestaetigen": 2, "bearbeiten": 3}
RECHT_TEXT = {"lesen": "nur ansehen", "bestaetigen": "ansehen und Einnahmen bestätigen",
              "bearbeiten": "ansehen und bearbeiten"}
# Einstellungen (Benachrichtigungen, Kontakte, persönliche Daten) und Freigaben
# bleiben beim Besitzer – und beim Master
NUR_BESITZER = re.compile(r"^/api/(einstellungen|zuruecksetzen|freigaben|test|rezept-test|mailtest|gesundheit/zugang|kalender)\b")
HEALTH_PORT = int(os.environ.get("HEALTH_PORT", "8098"))
BESTAETIGEN = re.compile(r"^/api/(genommen|gegessen|mahlzeit|spaeter|auslassen|einnahme|zusaetzlich"
                         r"|tagebuch|schlaf)\b")


def health_app_erstellen(d):
    """Eigener kleiner Server (Port 8098) nur zum Empfang von Health Auto Export –
    ohne Weboberfläche, nur mit dem Schlüssel der Person."""

    def bereinigen(wert):
        # iOS fügt beim Einfügen gern Leerzeichen, Anführungszeichen oder unsichtbare Zeichen ein
        wert = re.sub(r"[\s\u200b-\u200f\u2060\ufeff\"'„“”‚‘’«»]", "", wert or "")
        return re.sub(r"^(bearer|token)[:=]?", "", wert, flags=re.I)

    STANDARD_HEADER = {"host", "content-type", "content-length", "accept", "accept-encoding", "accept-language",
                       "user-agent", "connection", "cookie", "x-forwarded-for", "x-real-ip"}

    async def empfangen(request):
        # Den Schlüssel in jedem Header suchen – Health Auto Export übernimmt den Namen so,
        # wie er getippt wurde (z. B. „Authorization “ mit Leerzeichen oder „authorisation“)
        kandidaten = [v for k, v in request.headers.items() if k.lower() not in STANDARD_HEADER]
        kandidaten += [request.query.get("token", ""), request.match_info.get("token", "")]
        token = next((t for t in map(bereinigen, kandidaten) if d.db.gesundheit_person(t)), None)
        if not token:
            eigene = [k for k in request.headers if k.lower() not in STANDARD_HEADER]
            if not eigene and not request.query.get("token") and not request.match_info.get("token"):
                grund = ("Kein Schlüssel gesendet – in Health Auto Export unter „Headers“ einen Eintrag mit "
                         "Key „Authorization“ und Value „Bearer <Schlüssel>“ anlegen (und speichern)")
            else:
                roh = bereinigen(request.headers.get(eigene[0]) if eigene
                                 else request.query.get("token") or request.match_info.get("token"))
                grund = (f"Schlüssel passt nicht (Header {', '.join(eigene) or 'token'}: {roh[:4]}…{roh[-4:]}, "
                         f"{len(roh)} Zeichen) – in der App unter Tagebuch → Bewegung & Medikation neu kopieren")
            _LOGGER.warning("Health-Empfang von %s abgelehnt: %s (Header: %s)", request.remote, grund,
                            ", ".join(request.headers.keys()))
            d.health_abgelehnt = {"zeit": d.text(d.jetzt()), "grund": grund}
            return web.json_response({"ok": False, "meldung": grund}, status=401,
                                     dumps=lambda x: json.dumps(x, ensure_ascii=False))
        try:
            payload = await request.json(loads=json.loads)
        except Exception:
            return web.json_response({"ok": False, "meldung": "Kein gültiges JSON – bitte Format JSON wählen"},
                                     status=400, dumps=lambda x: json.dumps(x, ensure_ascii=False))
        try:
            _, neu, gesamt = await d.gesundheit_annehmen(token, payload)
        except Exception as e:
            _LOGGER.exception("Health-Empfang fehlgeschlagen")
            return web.json_response({"ok": False, "meldung": str(e)}, status=500)
        return web.json_response({"ok": True, "werte": gesamt, "neu": neu})

    async def start(request):
        return web.Response(text="Medikamente – Empfang für Health Auto Export. POST /api/health\n")

    app = web.Application(client_max_size=60 * 1024 * 1024)
    app.router.add_post("/api/health", empfangen)
    app.router.add_post("/api/health/{token}", empfangen)   # Schlüssel in der URL – ohne Header
    app.router.add_get("/", start)
    return app


def benoetigtes_recht(request):
    pfad = request.path
    if NUR_BESITZER.match(pfad):
        return "besitzer"
    if request.method in ("GET", "HEAD") or (request.method == "POST" and pfad == "/api/dokument"):
        return "lesen"
    if BESTAETIGEN.match(pfad):
        return "bestaetigen"
    return "bearbeiten"

# Für den Barcode-Leser (WebAssembly) – sonst lädt der Browser langsamer
mimetypes.add_type("application/wasm", ".wasm")

# Ingress-Anfragen kommen ausschließlich vom Supervisor
ERLAUBT = [ipaddress.ip_network(n) for n in
           os.environ.get("ERLAUBTE_NETZE", "172.30.32.2/32,127.0.0.1/32").split(",")]

UHRZEIT = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
GEPLANT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")


class KeinProfil(Exception):
    """Der angemeldete HA-Benutzer hat noch kein Profil."""


@web.middleware
async def nur_ingress(request, handler):
    try:
        ip = ipaddress.ip_address(request.remote)
    except ValueError:
        raise web.HTTPForbidden()
    if not any(ip in netz for netz in ERLAUBT):
        _LOGGER.warning("Zugriff von %s abgelehnt", request.remote)
        raise web.HTTPForbidden()
    return await handler(request)


@web.middleware
async def fehler_als_json(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except KeinProfil:
        return web.json_response({"ok": False, "kein_profil": True,
                                  "meldung": "Für diesen Benutzer gibt es noch kein Profil"},
                                 status=409)
    except PermissionError as e:
        return web.json_response({"ok": False, "meldung": str(e)}, status=403)
    except ValueError as e:
        return web.json_response({"ok": False, "meldung": str(e)}, status=400)
    except Exception as e:
        _LOGGER.exception("Fehler bei %s", request.path)
        return web.json_response({"ok": False, "meldung": str(e)}, status=500)


def benutzer(request):
    """(ID, Anzeigename) des angemeldeten HA-Benutzers aus den Ingress-Kopfzeilen."""
    uid = (request.headers.get("X-Remote-User-Id") or "").strip()
    name = (request.headers.get("X-Remote-User-Display-Name")
            or request.headers.get("X-Remote-User-Name") or "").strip()
    return uid, name


def _zahl(wert, name, minimum=0, maximum=100000, leer_erlaubt=False):
    if wert in (None, ""):
        if leer_erlaubt:
            return None
        raise ValueError(f"{name} fehlt")
    try:
        z = float(str(wert).replace(",", "."))
    except ValueError:
        raise ValueError(f"{name}: keine Zahl")
    if not minimum <= z <= maximum:
        raise ValueError(f"{name}: zwischen {minimum:g} und {maximum:g}")
    return z


def _geplant(wert, pflicht=False):
    if not wert:
        if pflicht:
            raise ValueError("Zeitpunkt fehlt")
        return None
    if not GEPLANT.match(wert):
        raise ValueError("Ungültiger Zeitpunkt")
    return wert


def _medikament_daten(daten):
    name = str(daten.get("name") or "").strip()
    if not name:
        raise ValueError("Name fehlt")
    return {
        "name": name[:80],
        "staerke": str(daten.get("staerke") or "").strip()[:40],
        "einheit": str(daten.get("einheit") or "Tablette").strip()[:20] or "Tablette",
        "vorrat": _zahl(daten.get("vorrat"), "Vorrat", 0, 100000, leer_erlaubt=True),
        "packung": _zahl(daten.get("packung"), "Packungsgröße", 0, 100000, leer_erlaubt=True),
        "essen_vorher_min": int(_zahl(daten.get("essen_vorher_min") or 0, "Abstand nach der Mahlzeit", 0, 240)),
        "essen_nachher_min": int(_zahl(daten.get("essen_nachher_min") or 0, "Abstand vor der Mahlzeit", 0, 240)),
        "hinweis": str(daten.get("hinweis") or "").strip()[:200],
        "arzt_id": int(daten["arzt_id"]) if str(daten.get("arzt_id") or "").strip() else None,
        "mindestbestand": _zahl(daten.get("mindestbestand"), "Mindestbestand", 0, 100000, leer_erlaubt=True),
        "aut_idem": 1 if daten.get("aut_idem") else 0,
    }


def _website(wert):
    """„praxis-mustermann.de“ → „https://praxis-mustermann.de“; nur http(s)."""
    w = str(wert or "").strip()[:200]
    if not w:
        return ""
    if not re.match(r"^https?://", w, re.I):
        w = "https://" + w.lstrip("/")
    # Rechnername mit Punkt (praxis.de), optional Port und Pfad – sonst keine Website
    if not re.fullmatch(r"https?://[^\s/:@]+\.[^\s/:@.]{2,}(:\d{1,5})?(/\S*)?", w, re.I):
        raise ValueError("Website: bitte eine Adresse wie praxis-beispiel.de")
    return w


def _arzt_daten(daten):
    name = str(daten.get("name") or "").strip()
    if not name:
        raise ValueError("Name des Arztes fehlt")
    email = str(daten.get("email") or "").strip()
    if email and not mail.ADRESSE.match(email):
        raise ValueError(f"Ungültige E-Mail-Adresse: {email}")
    return {"name": name[:80], "praxis": str(daten.get("praxis") or "").strip()[:80], "email": email[:120],
            "telefon": str(daten.get("telefon") or "").strip()[:40],
            "adresse": str(daten.get("adresse") or "").strip()[:150],
            "website": _website(daten.get("website")),
            "anrede": str(daten.get("anrede") or "").strip()[:80],
            "hinweis": str(daten.get("hinweis") or "").strip()[:300],
            "vertretung_name": str(daten.get("vertretung_name") or "").strip()[:80],
            "vertretung_email": _mail_pruefen(daten.get("vertretung_email")),
            "vertretung_telefon": str(daten.get("vertretung_telefon") or "").strip()[:40],
            "karte_noetig": 1 if daten.get("karte_noetig", True) else 0,
            "duzen": 1 if daten.get("duzen") else 0,
            "zone": str(daten.get("zone") or "").strip() if str(daten.get("zone") or "").startswith("zone.") else "",
            "karte_am": _datum_pruefen(daten.get("karte_am"), "Karte eingelesen am")}


def _datum_pruefen(wert, was):
    wert = str(wert or "").strip()
    if not wert:
        return ""
    try:
        return datetime.strptime(wert, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError(f"{was}: ungültiges Datum") from None


def _mail_pruefen(wert):
    wert = str(wert or "").strip()[:120]
    if wert and not mail.ADRESSE.match(wert):
        raise ValueError(f"Ungültige E-Mail-Adresse: {wert}")
    return wert


def _urlaube(daten):
    """[{von, bis}] prüfen; leere Zeilen fallen weg."""
    liste = []
    for u in daten.get("urlaub") or []:
        von, bis = str(u.get("von") or "").strip(), str(u.get("bis") or "").strip()
        if not von and not bis:
            continue
        try:
            dv, db_ = datetime.strptime(von, "%Y-%m-%d"), datetime.strptime(bis or von, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Urlaub: bitte Von- und Bis-Datum wählen") from None
        if db_ < dv:
            raise ValueError("Urlaub: „bis“ liegt vor „von“")
        liste.append({"von": dv.strftime("%Y-%m-%d"), "bis": db_.strftime("%Y-%m-%d")})
    return sorted(liste, key=lambda u: u["von"])


def _plan_daten(d, pers, daten):
    mid = int(daten.get("medikament_id") or 0)
    if not d.db.medikament(mid, pers):
        raise ValueError("Bitte ein Medikament wählen")
    uhrzeit = str(daten.get("uhrzeit") or "")
    if not UHRZEIT.match(uhrzeit):
        raise ValueError("Uhrzeit bitte als HH:MM")
    tage = "".join(sorted(set(str(daten.get("wochentage") or "0123456")) & set("0123456")))
    if not tage:
        raise ValueError("Mindestens einen Wochentag wählen")
    return {"medikament_id": mid, "uhrzeit": uhrzeit,
            "menge": _zahl(daten.get("menge"), "Menge", 0.25, 50), "wochentage": tage}


def _tag(wert, name):
    try:
        return date.fromisoformat(wert)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: ungültiges Datum")


def foto_aufbereiten(daten, kante=900):
    """Handyfoto → richtig gedreht, verkleinert, als JPEG (ohne EXIF/Standortdaten)."""
    from PIL import Image, ImageOps
    try:
        bild = Image.open(io.BytesIO(daten))
        bild = ImageOps.exif_transpose(bild).convert("RGB")
    except Exception as e:
        raise ValueError(f"Foto konnte nicht gelesen werden: {e}") from e
    bild.thumbnail((kante, kante), Image.LANCZOS)
    aus = io.BytesIO()
    bild.save(aus, "JPEG", quality=85, optimize=True)
    return aus.getvalue()


def app_erstellen(d):
    routes = web.RouteTableDef()

    def person(request):
        """Profil, um das es geht: das eigene – oder ein gewähltes (Parameter ?person=<id>
        bzw. Kopfzeile X-Person), wenn man Master ist oder es freigegeben wurde."""
        eigen = eigene_person(request)
        gewuenscht = request.query.get("person") or request.headers.get("X-Person")
        if not gewuenscht:
            return eigen
        try:
            gewuenscht = int(gewuenscht)
        except ValueError:
            raise ValueError("Ungültige Person") from None
        if gewuenscht == eigen:
            return eigen
        uid, _ = benutzer(request)
        if not d.db.person(gewuenscht):
            raise ValueError("Diese Person gibt es nicht")
        if d.ist_master(uid, eigen):
            return gewuenscht
        f = d.db.freigabe(gewuenscht, eigen)
        if not f:
            raise PermissionError("Diese Medikation ist nicht für dich freigegeben")
        noetig = benoetigtes_recht(request)
        if noetig == "besitzer":
            raise PermissionError("Einstellungen und Freigaben kann nur die Person selbst ändern")
        if RECHTE.get(f["recht"], 0) < RECHTE[noetig]:
            raise PermissionError(f"Für dich freigegeben ist nur „{RECHT_TEXT.get(f['recht'], f['recht'])}“")
        return gewuenscht

    def eigene_person(request):
        """ID des Profils, das dem angemeldeten HA-Benutzer gehört."""
        uid, _ = benutzer(request)
        if uid:
            p = d.db.person_fuer_benutzer(uid)
            if not p:
                raise KeinProfil()
            return p["id"]
        # Ohne Benutzerkennung (sehr alte HA-Version): nur eindeutig, wenn es genau ein Profil gibt
        personen = d.db.personen()
        if len(personen) == 1:
            return personen[0]["id"]
        if not personen:
            raise KeinProfil()
        raise PermissionError("Home Assistant meldet keinen Benutzer – bitte HA aktualisieren")

    @routes.get("/")
    async def index(request):
        return web.FileResponse(os.path.join(STATIC, "index.html"),
                                headers={"Cache-Control": "no-cache"})

    # --- Profil -----------------------------------------------------------

    @routes.get("/api/ich")
    async def ich(request):
        uid, name = benutzer(request)
        try:
            pers = eigene_person(request)
            p = d.db.person(pers)
            master = d.ist_master(uid, pers)
            if master:
                personen = [{"id": x["id"], "name": x["name"],
                             "recht": "eigen" if x["id"] == pers else "master"} for x in d.db.personen()]
            else:
                personen = [{"id": p["id"], "name": p["name"], "recht": "eigen"}] + [
                    {"id": f["person_id"], "name": f["name"], "recht": f["recht"]}
                    for f in d.db.freigaben_an(pers)]
            return web.json_response({
                "ok": True, "benutzer": name, "person": {"id": p["id"], "name": p["name"]},
                "master": master, "personen": personen})
        except KeinProfil:
            frei = [{"id": p["id"], "name": p["name"]} for p in d.db.personen()
                    if not p["ha_user_id"]]
            return web.json_response({"ok": True, "benutzer": name, "person": None,
                                      "frei": frei, "kennung": bool(uid)})

    # --- Freigaben ----------------------------------------------------------

    @routes.get("/api/freigaben")
    async def freigaben(request):
        pers = person(request)
        eigen = eigene_person(request)
        vergeben = {f["an_person_id"]: f for f in d.db.freigaben(pers)}
        return web.json_response({
            "ok": True, "rechte": RECHT_TEXT,
            "personen": [{"id": x["id"], "name": x["name"],
                          "recht": vergeben[x["id"]]["recht"] if x["id"] in vergeben else None}
                         for x in d.db.personen() if x["id"] != pers and x["ha_user_id"]],
            "erhalten": [{"id": f["person_id"], "name": f["name"], "recht": f["recht"]}
                         for f in d.db.freigaben_an(eigen)] if pers == eigen else []})

    @routes.put("/api/freigaben/{an}")
    async def freigabe_setzen(request):
        pers = person(request)
        an = int(request.match_info["an"])
        empfaenger = d.db.person(an)
        if an == pers or not empfaenger or not empfaenger["ha_user_id"]:
            raise ValueError("An diese Person kann nicht freigegeben werden")
        recht = (await request.json()).get("recht")
        if not recht:
            d.db.freigabe_loeschen(pers, an)
            return web.json_response({"ok": True})
        if recht not in RECHTE:
            raise ValueError("Unbekanntes Recht")
        neu = not d.db.freigabe(pers, an)
        d.db.freigabe_setzen(pers, an, recht, d.text(d.jetzt()))
        if neu:
            besitzer = d.db.person(pers)
            try:
                await d.push(d.konfig(an)["benachrichtigen"], "👥 Medikation freigegeben",
                             f"{besitzer['name']} hat dir die Medikation freigegeben "
                             f"({RECHT_TEXT[recht]}). In der App oben unter „Ansicht von“.",
                             f"medi_freigabe_{pers}_{an}", zeitkritisch=False)
            except Exception as e:
                _LOGGER.warning("Hinweis zur Freigabe nicht gesendet: %s", e)
        return web.json_response({"ok": True})

    @routes.delete("/api/freigaben/erhalten/{von}")
    async def freigabe_abgeben(request):
        """Eine erhaltene Freigabe selbst wieder entfernen."""
        d.db.freigabe_loeschen(int(request.match_info["von"]), eigene_person(request))
        return web.json_response({"ok": True})

    @routes.post("/api/profil")
    async def profil(request):
        uid, uname = benutzer(request)
        if not uid:
            raise PermissionError("Home Assistant meldet keinen Benutzer")
        if d.db.person_fuer_benutzer(uid):
            raise ValueError("Für diesen Benutzer gibt es bereits ein Profil")
        daten = await request.json()
        if daten.get("uebernehmen"):
            p = d.db.person(int(daten["uebernehmen"]))
            if not p or p["ha_user_id"]:
                raise ValueError("Dieses Profil ist nicht mehr frei")
            d.db.person_benutzer_setzen(p["id"], uid, uname)
            if p["name"] == "Ich" and uname:          # Platzhalter aus der Übernahme alter Daten
                d.db.person_speichern(p["id"], name=uname)
            _LOGGER.info("Profil „%s“ von Benutzer %s übernommen", p["name"], uname)
            return web.json_response({"ok": True, "id": p["id"]})
        name = str(daten.get("name") or uname or "").strip()[:40]
        if not name:
            raise ValueError("Bitte einen Namen eingeben")
        if any(p["name"].lower() == name.lower() for p in d.db.personen()):
            raise ValueError("Diesen Namen gibt es schon – bitte einen anderen wählen")
        pers = d.db.person_anlegen(name, dict(PERSON_STANDARD), uid, uname)
        _LOGGER.info("Neues Profil „%s“ für Benutzer %s", name, uname)
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "id": pers})

    # --- Heute ------------------------------------------------------------

    @routes.get("/api/heute")
    async def heute(request):
        pers = person(request)
        p = d.konfig(pers)
        jetzt = d.jetzt()
        tag = jetzt.date().isoformat()
        geplant, zeilen = d.naechste(pers, jetzt)
        fotos = {m["id"]: m["foto"] for m in d.db.medikamente(pers) if m["foto"]}
        gruppen = d.heute(pers)
        for g in gruppen:
            for e in g["einnahmen"]:
                e["foto"] = fotos.get(e["medikament_id"])
        return web.json_response({
            "jetzt": d.text(jetzt),
            "gruppen": gruppen,
            "essen": d.essen_heute(pers, jetzt),
            "ausschlafen": dict(zip(("minuten", "grund"), d.ausschlaftag(p, jetzt.date())))
            if d.ausschlaftag(p, jetzt.date())[0] else None,
            "naechste": {"geplant": geplant,
                         "soll": max((z.get("soll") or geplant for z in zeilen), default=geplant),
                         "medikamente": d._medikamentliste(zeilen) if zeilen else []},
            "tagebuch": d.db.tagebuch(pers, tag, tag + "T99"),
            "arzttermine": [_termin_daten(p, t) for t in d.db.arzttermine(
                pers, d.text(jetzt)[:16], (jetzt + timedelta(days=7)).strftime("%Y-%m-%d"))][:3],
            "schlaf": d.db.schlaf_offen(pers),
            "zustaende": ZUSTAENDE,
            "medikamente": [{"id": m["id"], "name": m["name"], "staerke": m["staerke"],
                             "einheit": m["einheit"]}
                            for m in d.db.medikamente(pers, nur_aktive=True)],
            "schlummern": p["schlummern_minuten"],
            "name": p["name"],
            "eingerichtet": bool(p["benachrichtigen"]),
        })

    @routes.post("/api/genommen")
    async def genommen(request):
        daten = await request.json()
        n = await d.genommen(person(request), _geplant(daten.get("geplant")), "web")
        return web.json_response({"ok": True, "anzahl": n})

    @routes.post("/api/gegessen")
    async def gegessen(request):
        daten = await request.json()
        return web.json_response({"ok": True, **await d.gegessen(
            person(request), daten.get("zeit") or None, "web")})

    @routes.delete("/api/mahlzeit/{mid}")
    async def mahlzeit_loeschen(request):
        geaendert = await d.mahlzeit_loeschen(person(request), int(request.match_info["mid"]))
        return web.json_response({"ok": True, "verschoben": geaendert})

    @routes.post("/api/spaeter")
    async def spaeter(request):
        daten = await request.json()
        n = await d.spaeter(person(request), _geplant(daten.get("geplant")), "web")
        return web.json_response({"ok": True, "anzahl": n})

    @routes.post("/api/auslassen")
    async def auslassen(request):
        daten = await request.json()
        n = await d.auslassen(person(request), _geplant(daten.get("geplant"), pflicht=True), "web")
        return web.json_response({"ok": True, "anzahl": n})

    @routes.post("/api/einnahme/{eid}")
    async def einnahme(request):
        daten = await request.json()
        status = daten.get("status")
        if status not in ("genommen", "ausgelassen", "offen"):
            raise ValueError("Ungültiger Status")
        await d.einzeln(person(request), int(request.match_info["eid"]), status)
        return web.json_response({"ok": True})

    @routes.post("/api/einnahme/{eid}/zeit")
    async def einnahme_zeit(request):
        daten = await request.json()
        n = await d.zeit_korrigieren(person(request), int(request.match_info["eid"]),
                                     daten.get("zeit"), bool(daten.get("gruppe")))
        return web.json_response({"ok": True, "anzahl": n})

    @routes.post("/api/zusaetzlich")
    async def zusaetzlich(request):
        daten = await request.json()
        await d.zusaetzlich(person(request), int(daten.get("medikament_id") or 0),
                            _zahl(daten.get("menge"), "Menge", 0.25, 50),
                            str(daten.get("notiz") or "").strip()[:200])
        return web.json_response({"ok": True})

    # --- Tagebuch ---------------------------------------------------------

    @routes.post("/api/tagebuch")
    async def tagebuch_eintragen(request):
        daten = await request.json()
        await d.tagebuch(person(request), str(daten.get("zustand") or ""),
                         str(daten.get("notiz") or "").strip()[:500], zeit=daten.get("zeit") or None,
                         umstand=str(daten.get("umstand") or ""), verletzung=str(daten.get("verletzung") or ""))
        return web.json_response({"ok": True})

    @routes.put("/api/tagebuch/{tid}")
    async def tagebuch_aendern(request):
        daten = await request.json()
        await d.tagebuch_aendern(person(request), int(request.match_info["tid"]), daten.get("zeit") or None,
                                 str(daten.get("zustand") or ""), str(daten.get("notiz") or "").strip()[:500],
                                 str(daten.get("umstand") or ""), str(daten.get("verletzung") or ""))
        return web.json_response({"ok": True})

    @routes.get("/api/tagebuch")
    async def tagebuch_liste(request):
        pers = person(request)
        bis = _tag(request.query.get("bis") or d.jetzt().date().isoformat(), "Bis")
        von = _tag(request.query.get("von") or (bis - timedelta(days=6)).isoformat(), "Von")
        von_t, bis_t = von.isoformat(), (bis + timedelta(days=1)).isoformat()
        jetzt_t = d.text(d.jetzt())
        einnahmen = [{k: e[k] for k in ("id", "geplant", "name", "menge", "einheit", "status",
                                        "zeitpunkt", "quelle")}
                     for e in d.db.einnahmen_zeitraum(pers, von_t, bis_t)
                     if e["status"] != "offen" or (e["geplant"] or "") <= jetzt_t]
        return web.json_response({"eintraege": d.db.tagebuch(pers, von_t, bis_t),
                                  "schlaf": d.db.schlafphasen(pers, von_t, bis_t),
                                  "einnahmen": einnahmen, "von": von.isoformat(),
                                  "zustaende": ZUSTAENDE, "ereignisse": EREIGNISSE,
                                  "umstaende": STURZ_UMSTAENDE, "verletzungen": STURZ_VERLETZUNG})

    # --- Schlaf -----------------------------------------------------------

    @routes.post("/api/schlaf")
    async def schlaf(request):
        daten = await request.json()
        await d.schlaf(person(request), str(daten.get("aktion") or ""), daten.get("zeit") or None)
        return web.json_response({"ok": True})

    @routes.put("/api/schlaf/{sid}")
    async def schlaf_aendern(request):
        daten = await request.json()
        await d.schlaf_aendern(person(request), int(request.match_info["sid"]),
                               daten.get("von"), daten.get("bis") or None)
        return web.json_response({"ok": True})

    @routes.delete("/api/schlaf/{sid}")
    async def schlaf_loeschen(request):
        d.db.ausfuehren("DELETE FROM schlaf WHERE id = ? AND person_id = ?",
                        int(request.match_info["sid"]), person(request))
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True})

    @routes.delete("/api/tagebuch/{tid}")
    async def tagebuch_loeschen(request):
        d.db.tagebuch_loeschen(person(request), int(request.match_info["tid"]))
        return web.json_response({"ok": True})

    # --- Medikamente ------------------------------------------------------

    @routes.get("/api/medikamente")
    async def medikamente(request):
        pers = person(request)
        aktive = {v["id"]: v for v in d.vorrat_uebersicht(pers)}
        pzn = d.db.pzn_je_medikament(pers)
        liste = [{**aktive.get(m["id"], {**m, "pro_tag": 0, "reichweite": None, "leer_am": None}),
                  "pzn": pzn.get(m["id"], []), "foto": m["foto"]}
                 for m in d.db.medikamente(pers)]
        return web.json_response({"medikamente": liste,
                                  "warnung_tage": d.konfig(pers)["vorrat_warnung_tage"]})

    @routes.post("/api/medikamente")
    async def medikament_neu(request):
        pers = person(request)
        daten = await request.json()
        felder = _medikament_daten(daten)
        pzn = str(daten.get("pzn") or "").strip()
        if pzn and not barcode.pzn_gueltig(pzn):
            raise ValueError("Ungültige PZN")
        if felder["arzt_id"] and not d.db.arzt(felder["arzt_id"], pers):
            raise ValueError("Arzt nicht gefunden")
        mid = d.db.medikament_speichern(pers, felder)
        if pzn:
            d.db.pzn_zuordnen(pers, pzn, mid, felder["packung"])
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "id": mid})

    @routes.put("/api/medikamente/{mid}")
    async def medikament_aendern(request):
        pers = person(request)
        mid = int(request.match_info["mid"])
        if not d.db.medikament(mid, pers):
            raise web.HTTPNotFound()
        daten = await request.json()
        felder = _medikament_daten(daten)
        if "aktiv" in daten:
            felder["aktiv"] = 1 if daten["aktiv"] else 0
        if felder["arzt_id"] and not d.db.arzt(felder["arzt_id"], pers):
            raise ValueError("Arzt nicht gefunden")
        alt = d.db.medikament(mid, pers)
        neuer_arzt = None
        if "arzt_id" in felder and felder["arzt_id"] != alt["arzt_id"]:
            # Anderer Arzt: eine offene Anforderung ging an den falschen – neu anfordern lassen
            felder["angefordert_am"] = None
            if felder["arzt_id"]:
                a = d.db.arzt(felder["arzt_id"], pers)
                neuer_arzt = {"id": a["id"], "name": a["name"], "war_angefordert": bool(alt["angefordert_am"])}
        d.db.medikament_speichern(pers, felder, mid)
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "neuer_arzt": neuer_arzt})

    @routes.delete("/api/medikamente/{mid}")
    async def medikament_loeschen(request):
        ergebnis = d.db.medikament_loeschen(person(request), int(request.match_info["mid"]))
        return web.json_response({"ok": True, "ergebnis": ergebnis})

    # --- Ärzte und Rezeptanforderungen ----------------------------------

    @routes.get("/api/aerzte")
    async def aerzte_liste(request):
        pers = person(request)
        lage = d.rezept_lage(pers)
        meds = d.db.medikamente(pers, nur_aktive=True)
        heute = d.jetzt().date().isoformat()
        aerzte = []
        for a in d.db.aerzte(pers):
            l = lage.get(a["id"], {"faellig": [], "ausloeser": [], "urlaub": {"modus": None}})
            aerzte.append({**a, "urlaube": d.db.urlaube(a["id"], heute), "urlaub_jetzt": l["urlaub"],
                           "karte": l.get("karte") or d.karte_lage(a, d.jetzt().date()),
                           "medikamente": [{"id": m["id"], "name": m["name"], "staerke": m["staerke"],
                                                 "angefordert_am": m["angefordert_am"]}
                                                for m in meds if m["arzt_id"] == a["id"]],
                           "faellig": [m["id"] for m in l["faellig"]],
                           "knapp": {str(m["id"]): {"reicht": m["reichweite"], "unter": bool(m.get("unter")),
                                                    "mindest": m.get("mindestbestand") is not None
                                                    and m["vorrat"] <= m["mindestbestand"]}
                                     for m in l["faellig"]},
                           "ausloeser": [m["id"] for m in l["ausloeser"]]})
        try:
            zonen = (await d.auswahllisten())["zonen"]
        except Exception:
            zonen = []
        return web.json_response({"ok": True, "aerzte": aerzte, "bestellungen": d.db.bestellungen(pers),
                                  "zonen": zonen, "person_gesetzt": bool(d.konfig(pers).get("person")),
                                  "dauermedikamente": len(d.dauermedikamente(pers)),
                                  "mail": mail.eingerichtet(d.o)})

    @routes.post("/api/aerzte")
    async def arzt_neu(request):
        daten = await request.json()
        felder, urlaub = _arzt_daten(daten), _urlaube(daten)
        aid = d.db.arzt_speichern(person(request), felder)
        d.db.urlaube_setzen(aid, urlaub)
        return web.json_response({"ok": True, "id": aid})

    @routes.put("/api/aerzte/{aid}")
    async def arzt_aendern(request):
        pers = person(request)
        aid = int(request.match_info["aid"])
        if not d.db.arzt(aid, pers):
            raise web.HTTPNotFound()
        daten = await request.json()
        felder, urlaub = _arzt_daten(daten), _urlaube(daten)
        d.db.arzt_speichern(pers, felder, aid)
        d.db.urlaube_setzen(aid, urlaub)
        return web.json_response({"ok": True})

    @routes.delete("/api/aerzte/{aid}")
    async def arzt_entfernen(request):
        d.db.arzt_loeschen(person(request), int(request.match_info["aid"]))
        return web.json_response({"ok": True})

    @routes.post("/api/rezept-test")
    async def rezept_testmail(request):
        try:
            ergebnis = await d.rezept_test(person(request))
        except (ValueError, RuntimeError) as e:
            raise ValueError(str(e)) from e
        except Exception as e:
            raise ValueError(mail.fehler_erklaeren(e)) from e
        return web.json_response({"ok": True, **ergebnis})

    @routes.post("/api/apotheke/pruefen")
    async def apotheke_pruefen(request):
        pers = person(request)
        daten = await request.json()
        neu = [int(x) for x in daten.get("neu") or []]
        try:
            ergebnis = await d.apotheke_pruefen_lassen(pers, neu, nur_vorschau=bool(daten.get("vorschau")))
        except (ValueError, RuntimeError) as e:
            raise ValueError(str(e)) from e
        except Exception as e:
            raise ValueError(mail.fehler_erklaeren(e)) from e
        return web.json_response({"ok": True, **ergebnis})

    @routes.post("/api/apotheke/beratung")
    async def apotheke_beratung(request):
        pers = person(request)
        datum = _datum_pruefen((await request.json()).get("datum"), "Datum") or None
        d.beratung_erledigt(pers, datum)
        return web.json_response({"ok": True, "werte": d.einstellungen(pers)})

    @routes.post("/api/aerzte/{aid}/karte")
    async def karte_eingelesen(request):
        pers = person(request)
        aid = int(request.match_info["aid"])
        if not d.db.arzt(aid, pers):
            raise web.HTTPNotFound()
        daten = await request.json()
        datum = _datum_pruefen(daten.get("datum"), "Datum") or None
        await d.karte_eingelesen(pers, aid, datum, mitgenommen=bool(daten.get("mitgenommen")))
        return web.json_response({"ok": True})

    @routes.post("/api/aerzte/{aid}/anfordern")
    async def rezept_anfordern(request):
        pers = person(request)
        daten = await request.json()
        ergebnis = await d.rezept_anfordern(pers, int(request.match_info["aid"]), daten.get("medikamente"),
                                            "manuell", nur_vorschau=bool(daten.get("vorschau")),
                                            test=bool(daten.get("test")))
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, **ergebnis})

    # --- Foto der Tablette / Kapsel --------------------------------------

    @routes.put("/api/medikamente/{mid}/foto")
    async def foto_hochladen(request):
        pers = person(request)
        mid = int(request.match_info["mid"])
        if not d.db.medikament(mid, pers):
            raise web.HTTPNotFound()
        daten = await request.read()
        if not daten:
            raise ValueError("Kein Foto erhalten")
        jpeg = await asyncio.get_running_loop().run_in_executor(None, foto_aufbereiten, daten)
        version = d.jetzt().strftime("%Y%m%d%H%M%S")
        d.db.foto_speichern(pers, mid, jpeg, version)
        return web.json_response({"ok": True, "foto": version})

    @routes.delete("/api/medikamente/{mid}/foto")
    async def foto_entfernen(request):
        pers = person(request)
        mid = int(request.match_info["mid"])
        if not d.db.medikament(mid, pers):
            raise web.HTTPNotFound()
        d.db.foto_loeschen(mid)
        return web.json_response({"ok": True})

    @routes.get("/foto/{mid}.jpg")
    async def foto_anzeigen(request):
        pers = person(request)
        mid = int(request.match_info["mid"])
        m = d.db.medikament(mid, pers)
        if not m or not m["foto"] or not os.path.exists(d.db.foto_pfad(mid)):
            raise web.HTTPNotFound()
        return web.FileResponse(d.db.foto_pfad(mid), headers={"Cache-Control": "private, max-age=31536000"})

    @routes.post("/api/medikamente/{mid}/vorrat")
    async def vorrat(request):
        pers = person(request)
        mid = int(request.match_info["mid"])
        m = d.db.medikament(mid, pers)
        if not m:
            raise web.HTTPNotFound()
        daten = await request.json()
        if daten.get("plus") not in (None, ""):
            neu = float(m["vorrat"] or 0) + _zahl(daten.get("plus"), "Anzahl", 0, 10000)
        elif daten.get("packung"):
            if not m["packung"]:
                raise ValueError("Keine Packungsgröße hinterlegt")
            neu = float(m["vorrat"] or 0) + float(m["packung"]) * int(daten.get("anzahl") or 1)
        else:
            neu = _zahl(daten.get("vorrat"), "Vorrat", 0, 100000)
        d.db.ausfuehren("UPDATE medikamente SET vorrat = ? WHERE id = ?", neu, mid)
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "vorrat": neu})

    # --- Packung scannen ---------------------------------------------------
    # Der Code wird im Browser gelesen (zxing-wasm); hier wird er ausgewertet.

    @routes.post("/api/scan")
    async def scan(request):
        pers = person(request)
        daten = await request.json()
        ergebnis = barcode.auswerten(daten.get("text"))
        treffer = d.db.pzn_suchen(pers, ergebnis["pzn"])
        if treffer:
            ergebnis["medikament"] = {
                "id": treffer["id"], "name": treffer["name"], "staerke": treffer["staerke"],
                "einheit": treffer["einheit"], "aktiv": treffer["aktiv"],
                "vorrat": treffer["vorrat"],
                "packung": treffer["pzn_packung"] or treffer["packung"]}
        _LOGGER.info("Packung gescannt: PZN %s (%s)", ergebnis["pzn"],
                     treffer["name"] if treffer else "unbekannt")
        return web.json_response({"ok": True, **ergebnis})

    @routes.post("/api/packungstext")
    async def packungstext_lesen(request):
        """Foto der Packungsvorderseite → Vorschlag für Name, Stärke, Einheit, Stückzahl."""
        person(request)
        daten = await request.read()
        if not daten:
            raise ValueError("Kein Foto erhalten")
        vorschlag = await packungstext.erkennen(daten)
        return web.json_response({"ok": True, **vorschlag})

    @routes.post("/api/pzn")
    async def pzn_zuordnen(request):
        """PZN einem vorhandenen Medikament zuordnen, optional eine Packung einbuchen."""
        pers = person(request)
        daten = await request.json()
        pzn = str(daten.get("pzn") or "")
        if not barcode.pzn_gueltig(pzn):
            raise ValueError("Ungültige PZN")
        mid = int(daten.get("medikament_id") or 0)
        m = d.db.medikament(mid, pers)
        if not m:
            raise ValueError("Bitte ein Medikament wählen")
        packung = _zahl(daten.get("packung"), "Packungsgröße", 0, 10000, leer_erlaubt=True)
        d.db.pzn_zuordnen(pers, pzn, mid, packung)
        if not m["packung"] and packung:
            d.db.ausfuehren("UPDATE medikamente SET packung = ? WHERE id = ?", packung, mid)
        if daten.get("einbuchen") and packung:
            d.db.ausfuehren("UPDATE medikamente SET vorrat = COALESCE(vorrat, 0) + ? WHERE id = ?",
                            packung, mid)
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True})

    @routes.delete("/api/pzn/{pzn}")
    async def pzn_loeschen(request):
        d.db.pzn_loeschen(person(request), request.match_info["pzn"])
        return web.json_response({"ok": True})

    # --- Plan -------------------------------------------------------------

    @routes.get("/api/plan")
    async def plan(request):
        pers = person(request)
        p = d.konfig(pers)
        return web.json_response({"plan": d.db.plan(pers),
                                  "ausschlafen": {"tage": d.ausschlaf_tage(p), "minuten": p["ausschlafen_minuten"]}
                                  if p.get("ausschlafen_aktiv") and d.ausschlaf_tage(p) else None})

    @routes.post("/api/plan")
    async def plan_neu(request):
        pers = person(request)
        daten = _plan_daten(d, pers, await request.json())
        async with d.sperre:
            plan_id = d.db.plan_speichern(daten, jetzt=d.text(d.jetzt()))
            d.einnahmen_erzeugen(d.jetzt())
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "id": plan_id})

    @routes.put("/api/plan/{plan_id}")
    async def plan_aendern(request):
        pers = person(request)
        plan_id = int(request.match_info["plan_id"])
        if not d.db.plan_eintrag(plan_id, pers):
            raise web.HTTPNotFound()
        daten = _plan_daten(d, pers, await request.json())
        async with d.sperre:
            d.db.plan_speichern(daten, plan_id, jetzt=d.text(d.jetzt()))
            d.einnahmen_erzeugen(d.jetzt())
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True})

    @routes.delete("/api/plan/{plan_id}")
    async def plan_loeschen(request):
        pers = person(request)
        plan_id = int(request.match_info["plan_id"])
        if not d.db.plan_eintrag(plan_id, pers):
            raise web.HTTPNotFound()
        async with d.sperre:
            d.db.plan_loeschen(plan_id, d.text(d.jetzt()))
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True})

    # --- Einstellungen ----------------------------------------------------

    @routes.get("/api/einstellungen")
    async def einstellungen(request):
        pers = person(request)
        try:
            listen = await d.auswahllisten()
            fehler = None
        except Exception as e:
            _LOGGER.warning("Auswahllisten nicht ladbar: %s", e)
            listen, fehler = {"notify": [], "lautsprecher": [], "personen": [], "tts": [],
                              "skripte": [], "whatsapp": False, "whatsapp_konten": []}, str(e)
        p = d.konfig(pers)
        heute = d.jetzt().date()
        ausschlaftage = []
        for i in range(0, 120):
            tag = heute + timedelta(days=i)
            minuten, grund = d.ausschlaftag({**p, "ausschlafen_aktiv": True}, tag)
            if minuten:
                ausschlaftage.append({"datum": tag.isoformat(), "grund": grund})
            if len(ausschlaftage) >= 6:
                break
        return web.json_response({"ok": True, "werte": d.einstellungen(pers), "listen": listen,
                                  "fehler": fehler, "ausschlaftage": ausschlaftage,
                                  "bundeslaender": feiertage.BUNDESLAENDER})

    @routes.post("/api/einstellungen")
    async def einstellungen_speichern(request):
        werte = d.einstellungen_speichern(person(request), await request.json())
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "werte": werte})

    @routes.post("/api/zuruecksetzen")
    async def zuruecksetzen(request):
        pers = person(request)
        daten = await request.json()
        if daten.get("bestaetigung") != "LÖSCHEN":
            raise ValueError("Bitte zur Bestätigung LÖSCHEN eingeben")
        anzahl = await d.zuruecksetzen(pers, bool(daten.get("alles")),
                                       bool(daten.get("vorrat_zurueck", True)))
        return web.json_response({"ok": True, "anzahl": anzahl})

    # --- Dokumente: Bericht und Medikationsplan ----------------------------
    #
    # Ein Dokument wird einmal erzeugt und je Person in einem eigenen Ordner
    # abgelegt: das PDF plus Seitenbilder für die Vorschau. Anzeigen, Teilen,
    # Drucken und Mailen arbeiten dann mit derselben Datei. Ein eingebettetes
    # PDF zeigt die Companion-App oft unvollständig an, ein neues Fenster
    # hätte keine Ingress-Anmeldung – daher die Bilder.
    dok_basis = os.path.join(tempfile.gettempdir(), "medikamente_dokumente")
    KENNUNG = re.compile(r"[0-9a-f]{12}")

    def dok_ordner(pers, kennung=None):
        if kennung is not None and not KENNUNG.fullmatch(kennung):
            raise web.HTTPNotFound()
        basis = os.path.join(dok_basis, f"p{pers}")
        return os.path.join(basis, kennung) if kennung else basis

    def dok_meta(pers, kennung):
        pfad = os.path.join(dok_ordner(pers, kennung), "meta.json")
        if not os.path.exists(pfad):
            raise ValueError("Dokument nicht mehr vorhanden – bitte neu öffnen")
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)

    @routes.post("/api/dokument")
    async def dokument(request):
        pers = person(request)
        p = d.konfig(pers)
        daten = await request.json()
        jetzt = d.jetzt().replace(tzinfo=None)
        if daten.get("art") == "plan":
            ausnahme = bool(daten.get("ausnahme")) and p.get("ausschlafen_aktiv")
            pdf, dateiname = await d.plan_pdf(pers, jetzt, ausnahme=ausnahme)
            fuer = f" für {d.ausschlaf_tage(p)}" if ausnahme else ""
            meta = {"dateiname": dateiname,
                    "titel": f"Medikationsplan {p['name']}{fuer}",
                    "betreff": f"Medikationsplan {p['name']}{fuer} – Stand {jetzt.strftime('%d.%m.%Y')}",
                    "text": f"Guten Tag,\n\nanbei der aktuelle Medikationsplan{fuer} von {p['name']} "
                            f"(Stand {jetzt.strftime('%d.%m.%Y')}).\n\nMit freundlichen Grüßen\n"
                            f"{p['name']}"}
        else:
            von, bis = _tag(daten.get("von"), "Von"), _tag(daten.get("bis"), "Bis")
            bericht.zeitraum_pruefen(von, bis)
            bewegung = None
            if d.db.gesundheit_zugang(pers):
                ende = d.lokal(datetime.combine(bis + timedelta(days=1), datetime.min.time()).isoformat())
                bewegung = await asyncio.get_running_loop().run_in_executor(
                    None, d.gesundheit_auswertung, pers, (bis - von).days + 1, None, ende)
            pdf = bericht.erstellen(d.db, pers, von, bis, p["name"],
                                    int(d.o.get("puenktlich_minuten") or 5), jetzt, bewegung)
            zeitraum = f"{von.strftime('%d.%m.%Y')} – {bis.strftime('%d.%m.%Y')}"
            meta = {"dateiname": bericht.dateiname(von, bis),
                    "titel": f"Medikamentenbericht {p['name']}",
                    "betreff": f"Medikamenten- und Beweglichkeitsprotokoll {p['name']}, {zeitraum}",
                    "text": f"Guten Tag,\n\nanbei das Medikamenten- und Beweglichkeitsprotokoll "
                            f"von {p['name']} für den Zeitraum {zeitraum}.\n\nMit freundlichen "
                            f"Grüßen\n{p['name']}"}
        shutil.rmtree(dok_ordner(pers), ignore_errors=True)   # nur das letzte Dokument behalten
        kennung = uuid.uuid4().hex[:12]
        ordner = dok_ordner(pers, kennung)
        os.makedirs(ordner)
        with open(os.path.join(ordner, "dokument.pdf"), "wb") as f:
            f.write(pdf)
        with open(os.path.join(ordner, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        proc = await asyncio.create_subprocess_exec(
            "pdftoppm", "-r", "130", "-png", os.path.join(ordner, "dokument.pdf"),
            os.path.join(ordner, "seite"),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        _, fehler = await proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"Vorschau fehlgeschlagen: {fehler.decode(errors='replace')[:200]}")
        seiten = sorted(glob.glob(os.path.join(ordner, "seite-*.png")),
                        key=lambda x: int(re.search(r"(\d+)\.png$", x).group(1)))
        return web.json_response({
            "ok": True, "id": kennung, "seiten": [os.path.basename(s) for s in seiten],
            "dateiname": meta["dateiname"],
            "drucken": (d.o.get("druckmodus") or "aus") != "aus",
            "mailen": mail.eingerichtet(d.o),
            "empfaenger": p["mail_empfaenger"],
        })

    @routes.get("/dokument/{kennung}/{datei}")
    async def dokument_datei(request):
        pers = person(request)
        datei = request.match_info["datei"]
        if not re.fullmatch(r"seite-\d+\.png|dokument\.pdf", datei):
            raise web.HTTPNotFound()
        pfad = os.path.join(dok_ordner(pers, request.match_info["kennung"]), datei)
        if not os.path.exists(pfad):
            raise web.HTTPNotFound()
        return web.FileResponse(pfad)

    # --- Bewegung aus Apple Health ----------------------------------------------

    @routes.get("/api/gesundheit/zugang")
    async def gesundheit_zugang(request):
        pers = person(request)
        z = d.db.gesundheit_zugang(pers)
        ip, port = await d.ha.empfangsadresse(HEALTH_PORT)
        return web.json_response({
            "ok": True, "token": z["token"] if z else None, "zuletzt": z["zuletzt"] if z else None,
            "zuletzt_neu": z["zuletzt_neu"] if z else 0, "unbekannt": z["unbekannt"] if z else "",
            "url": f"http://{ip or 'homeassistant.local'}:{port}/api/health" if port else None,
            "url_mit_schluessel": f"http://{ip or 'homeassistant.local'}:{port}/api/health/{z['token']}"
            if port and z else None,
            "port": port, "bestand": d.db.gesundheit_bestand(pers),
            "abgelehnt": getattr(d, "health_abgelehnt", None)})

    @routes.post("/api/gesundheit/zugang")
    async def gesundheit_zugang_neu(request):
        pers = person(request)
        daten = await request.json() if request.can_read_body else {}
        vorhanden = d.db.gesundheit_zugang(pers)
        if vorhanden and not daten.get("neu"):
            # doppelt getippt: denselben Schlüssel behalten, sonst gilt der eben kopierte nicht mehr
            return web.json_response({"ok": True, "token": vorhanden["token"]})
        token = uuid.uuid4().hex + uuid.uuid4().hex[:8]
        d.db.gesundheit_token_setzen(pers, token, d.text(d.jetzt()))
        await d.sensoren(erzwingen=True)
        return web.json_response({"ok": True, "token": token})

    @routes.get("/api/gesundheit/auswertung")
    async def gesundheit_auswertung(request):
        pers = person(request)
        tage = min(365, max(3, int(request.query.get("tage", "30"))))
        mid = int(request.query["medikament"]) if request.query.get("medikament") else None
        aus = await asyncio.get_running_loop().run_in_executor(None, d.gesundheit_auswertung, pers, tage, mid)
        aus["medikamente"] = [{"id": m["id"], "name": f"{m['name']} {m['staerke'] or ''}".strip()}
                              for m in d.db.medikamente(pers, nur_aktive=True)]
        return web.json_response({"ok": True, **aus})

    # --- Arzttermine -----------------------------------------------------------

    def _termin_daten(p, t):
        return {**t, "wer": d.termin_wer(t), "hinweise": d.termin_hinweise(p, t)}

    def _termin_pruefen(pers, daten):
        beginn = str(daten.get("beginn") or "").strip()[:16]
        try:
            beginn = datetime.strptime(beginn, "%Y-%m-%dT%H:%M").strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            raise ValueError("Bitte Datum und Uhrzeit angeben") from None
        arzt_id = int(daten["arzt_id"]) if daten.get("arzt_id") else None
        if arzt_id and not d.db.arzt(arzt_id, pers):
            raise ValueError("Arzt nicht gefunden")
        titel = str(daten.get("titel") or "").strip()[:80]
        if not arzt_id and not titel:
            raise ValueError("Bitte einen Arzt wählen oder einen Titel eintragen")
        try:
            dauer = min(600, max(5, int(daten.get("dauer") or 30)))
        except (TypeError, ValueError):
            raise ValueError("Dauer: bitte Minuten angeben") from None
        return {"arzt_id": arzt_id, "titel": titel, "beginn": beginn, "dauer": dauer,
                "ort": str(daten.get("ort") or "").strip()[:150],
                "notiz": str(daten.get("notiz") or "").strip()[:500],
                "nuechtern": 1 if daten.get("nuechtern") else 0,
                "plan_mit": 1 if daten.get("plan_mit", True) else 0}

    @routes.get("/api/arzttermine")
    async def arzttermine(request):
        pers = person(request)
        p = d.konfig(pers)
        jetzt = d.jetzt()
        heute = jetzt.strftime("%Y-%m-%d")
        tage = min(3650, max(0, int(request.query.get("vergangene_tage", "90"))))
        kommend = [_termin_daten(p, t) for t in d.db.arzttermine(pers, heute)]
        vorbei = d.db.arzttermine(pers, (jetzt - timedelta(days=tage)).strftime("%Y-%m-%d"), heute)
        # Ort je Arzt: Praxisadresse aus dem Ärzte-Stamm, sonst vom letzten Termin
        orte = {}
        for t in d.db.arzttermine(pers):
            if t["arzt_id"] and t["ort"]:
                orte[t["arzt_id"]] = t["ort"]
        for a in d.db.aerzte(pers):
            if a.get("adresse"):
                orte[a["id"]] = a["adresse"]
        return web.json_response({
            "ok": True, "kommend": kommend, "vorbei": list(reversed(vorbei)), "orte": orte,
            "aerzte": [{"id": a["id"], "name": a["name"], "praxis": a["praxis"]} for a in d.db.aerzte(pers)],
            "erinnerung": {"vorabend": p.get("termin_vorabend") if p.get("termin_vorabend_aktiv", True) else "",
                           "vorher": p.get("termin_vorher_minuten")}})

    def _adresse_merken(pers, daten):
        """Hat der Arzt noch keine Adresse, wird der Ort des Termins seine Praxisadresse."""
        if daten["arzt_id"] and daten["ort"]:
            a = d.db.arzt(daten["arzt_id"], pers)
            if a and not (a.get("adresse") or "").strip():
                d.db.ausfuehren("UPDATE aerzte SET adresse = ? WHERE id = ? AND person_id = ?",
                                daten["ort"], a["id"], pers)

    @routes.post("/api/arzttermine")
    async def arzttermin_neu(request):
        pers = person(request)
        eingabe = await request.json()
        daten = _termin_pruefen(pers, eingabe)
        _adresse_merken(pers, daten)
        w = eingabe.get("wiederholen") or {}
        jetzt_t = d.text(d.jetzt())
        if w.get("art") in ("woche", "monat") and int(w.get("anzahl") or 1) > 1:
            zeiten = d.serie_zeiten(datetime.strptime(daten["beginn"], "%Y-%m-%dT%H:%M"), w["art"],
                                    w.get("intervall") or 1, w.get("tage"), w.get("anzahl"))
            serie = uuid.uuid4().hex[:12]
            ids = [d.db.arzttermin_speichern(pers, {**daten, "beginn": z.strftime("%Y-%m-%dT%H:%M"), "serie": serie,
                                                    "serie_nr": nr, "serie_anzahl": len(zeiten)}, jetzt_t)
                   for nr, z in enumerate(zeiten, 1)]
            await d.sensoren(erzwingen=True)
            d.kalender_anstossen(pers)
            return web.json_response({"ok": True, "id": ids[0], "anzahl": len(ids),
                                      "letzter": zeiten[-1].strftime("%Y-%m-%dT%H:%M")})
        tid = d.db.arzttermin_speichern(pers, daten, jetzt_t)
        await d.sensoren(erzwingen=True)
        d.kalender_anstossen(pers)
        return web.json_response({"ok": True, "id": tid, "anzahl": 1})

    @routes.put("/api/arzttermine/{tid}")
    async def arzttermin_aendern(request):
        pers = person(request)
        tid = int(request.match_info["tid"])
        alt = d.db.arzttermin(pers, tid)
        if not alt:
            raise ValueError("Termin nicht gefunden")
        eingabe = await request.json()
        daten = _termin_pruefen(pers, eingabe)
        _adresse_merken(pers, daten)
        jetzt_t = d.text(d.jetzt())
        anzahl = 1
        if eingabe.get("folgende") and alt["serie"]:
            # Für die folgenden Termine alles übernehmen – nur das Datum bleibt, die Uhrzeit wandert mit
            uhrzeit = daten["beginn"][11:16]
            for t in d.db.serie_folgende(pers, alt["serie"], alt["beginn"]):
                if t["id"] != tid:
                    d.db.arzttermin_speichern(pers, {**daten, "beginn": t["beginn"][:11] + uhrzeit}, jetzt_t, t["id"])
                    anzahl += 1
        d.db.arzttermin_speichern(pers, daten, jetzt_t, tid)
        if alt["serie"]:
            d.db._serie_nummerieren(pers, alt["serie"])
        await d.sensoren(erzwingen=True)
        d.kalender_anstossen(pers)
        return web.json_response({"ok": True, "anzahl": anzahl})

    @routes.delete("/api/arzttermine/{tid}")
    async def arzttermin_loeschen(request):
        pers = person(request)
        n = d.db.arzttermin_loeschen(pers, int(request.match_info["tid"]),
                                     request.query.get("folgende") == "1")
        if not n:
            raise ValueError("Termin nicht gefunden")
        await d.sensoren(erzwingen=True)
        d.kalender_anstossen(pers)
        return web.json_response({"ok": True, "anzahl": n})

    @routes.get("/api/arzttermine/{tid}/kalender.ics")
    async def arzttermin_ics(request):
        """Termin als Kalenderdatei – zum Übernehmen in den Kalender des Handys."""
        pers = person(request)
        t = d.db.arzttermin(pers, int(request.match_info["tid"]))
        if not t:
            raise web.HTTPNotFound()
        p = d.konfig(pers)
        text = kalender.ics(pers, {**t, "beginn_utc": d.lokal(t["beginn"]).astimezone(timezone.utc)},
                            "🩺 " + d.termin_wer(t), [h for h in d.termin_hinweise(p, t) if not h.startswith("📍")],
                            60, d.jetzt())
        return web.Response(body=text.encode(), content_type="text/calendar", charset="utf-8",
                            headers={"Content-Disposition": f'attachment; filename="Arzttermin-{t["beginn"][:10]}.ics"'})

    # --- Eigener Urlaub ----------------------------------------------------------

    def _reise_daten(e):
        try:
            von = date.fromisoformat(str(e.get("von") or ""))
            bis = date.fromisoformat(str(e.get("bis") or ""))
        except ValueError:
            raise ValueError("Bitte Abreise und Rückkehr als Datum angeben")
        if bis < von:
            raise ValueError("Die Rückkehr liegt vor der Abreise")
        if (bis - von).days > 366:
            raise ValueError("Ein Urlaub kann höchstens ein Jahr dauern")
        return {"von": von.isoformat(), "bis": bis.isoformat(), "ziel": str(e.get("ziel") or "").strip()[:60]}

    @routes.get("/api/reisen")
    async def reisen_liste(request):
        pers = person(request)
        return web.json_response({"ok": True, "reisen": d.reisen_check(pers), "reserve": dienst.REISE_RESERVE})

    @routes.post("/api/reisen")
    async def reise_neu(request):
        pers = person(request)
        rid = d.db.reise_speichern(pers, _reise_daten(await request.json()))
        return web.json_response({"ok": True, "id": rid})

    @routes.put("/api/reisen/{rid}")
    async def reise_aendern(request):
        pers = person(request)
        d.db.reise_speichern(pers, _reise_daten(await request.json()), int(request.match_info["rid"]))
        return web.json_response({"ok": True})

    @routes.delete("/api/reisen/{rid}")
    async def reise_loeschen(request):
        pers = person(request)
        if not d.db.ausfuehren("DELETE FROM reisen WHERE id = ? AND person_id = ?", int(request.match_info["rid"]), pers):
            raise ValueError("Urlaub nicht gefunden")
        return web.json_response({"ok": True})

    # --- Kalender (CalDAV) ----------------------------------------------------

    @routes.get("/api/kalender")
    async def kalender_stand(request):
        pers = person(request)
        return web.json_response({"ok": True, "status": d.kalender_status.get(pers)})

    @routes.post("/api/kalender/suchen")
    async def kalender_suchen(request):
        """Mit Adresse, Benutzer und Passwort die Kalender des Benutzers finden.
        Leeres Passwort = das gespeicherte verwenden."""
        pers = person(request)
        e = await request.json()
        p = d.konfig(pers)
        try:
            k = d._kalender_client(p, server=str(e.get("server") or "").strip(),
                                   benutzer=str(e.get("benutzer") or "").strip(),
                                   passwort=str(e.get("passwort") or ""), ssl_pruefen=bool(e.get("ssl", True)))
            liste = await k.kalender_suchen()
        except kalender.KalenderFehler as f:
            raise ValueError(str(f))
        return web.json_response({"ok": True, "kalender": liste})

    @routes.post("/api/kalender/abgleichen")
    async def kalender_jetzt(request):
        pers = person(request)
        if not d.konfig(pers).get("kalender_aktiv"):
            raise ValueError("Der Kalender-Abgleich ist ausgeschaltet")
        return web.json_response({"ok": True, "status": await d.kalender_abgleichen(pers)})

    # --- Dokumente (Arztbriefe, Entlassberichte …) -----------------------------

    unterlagen_basis = os.path.join(os.path.dirname(os.path.abspath(DB_DATEI)), "unterlagen")

    def unterlage_holen(pers, uid):
        u = d.db.unterlage(pers, uid)
        if not u:
            raise web.HTTPNotFound()
        return u, unterlagen.ordner(unterlagen_basis, pers, uid)

    def _unterlage_daten(daten):
        titel = str(daten.get("titel") or "").strip()[:120]
        art = str(daten.get("art") or "Sonstiges").strip()
        if art not in unterlagen.ARTEN:
            art = "Sonstiges"
        return {"titel": titel or art, "art": art,
                "datum": _datum_pruefen(daten.get("datum"), "Datum") or d.jetzt().strftime("%Y-%m-%d"),
                "quelle": str(daten.get("quelle") or "").strip()[:120]}

    @routes.get("/api/unterlagen")
    async def unterlagen_liste(request):
        pers = person(request)
        return web.json_response({
            "ok": True, "arten": unterlagen.ARTEN, "unterlagen": d.db.unterlagen(pers),
            "aerzte": [{"id": a["id"], "name": a["name"], "praxis": a["praxis"], "email": a["email"],
                        "duzen": a.get("duzen")} for a in d.db.aerzte(pers)],
            "mailen": mail.eingerichtet(d.o),
            "drucken": (d.o.get("druckmodus") or "aus") != "aus"})

    @routes.post("/api/unterlagen")
    async def unterlage_hochladen(request):
        """Mehrteiliges Formular: titel, art, datum, quelle und eine PDF-Datei oder
        mehrere Fotos (werden zu einem PDF)."""
        pers = person(request)
        felder, pdfs, bilder = {}, [], []
        async for teil in await request.multipart():
            if teil.filename is None:
                felder[teil.name] = (await teil.text())[:300]
                continue
            daten = await teil.read(decode=False)
            if not daten:
                continue
            if daten[:5] == b"%PDF-" or teil.filename.lower().endswith(".pdf"):
                pdfs.append(daten)
            else:
                bilder.append(daten)
        if pdfs and bilder:
            raise ValueError("Bitte entweder ein PDF oder Fotos hochladen, nicht beides zusammen")
        if len(pdfs) > 1:
            raise ValueError("Bitte nur ein PDF auf einmal")
        if not pdfs and not bilder:
            raise ValueError("Keine Datei ausgewählt")
        if len(bilder) > unterlagen.MAX_SEITEN:
            raise ValueError(f"Höchstens {unterlagen.MAX_SEITEN} Seiten")
        pdf = pdfs[0] if pdfs else await asyncio.get_running_loop().run_in_executor(
            None, unterlagen.bilder_zu_pdf, bilder)
        daten = _unterlage_daten(felder)
        daten["groesse"] = len(pdf)
        uid = d.db.unterlage_anlegen(pers, daten, d.text(d.jetzt()))
        try:
            seiten = await unterlagen.ablegen(unterlagen.ordner(unterlagen_basis, pers, uid), pdf)
        except Exception:
            d.db.unterlage_loeschen(pers, uid)
            raise
        d.db.unterlage_setzen(pers, uid, seiten=seiten)
        _LOGGER.info("Dokument „%s“ abgelegt (%d Seiten, %d kB)", daten["titel"], seiten, len(pdf) // 1024)
        return web.json_response({"ok": True, "id": uid, "seiten": seiten})

    @routes.put("/api/unterlagen/{uid}")
    async def unterlage_aendern(request):
        pers = person(request)
        uid = int(request.match_info["uid"])
        unterlage_holen(pers, uid)
        d.db.unterlage_setzen(pers, uid, **_unterlage_daten(await request.json()))
        return web.json_response({"ok": True})

    @routes.delete("/api/unterlagen/{uid}")
    async def unterlage_loeschen(request):
        pers = person(request)
        uid = int(request.match_info["uid"])
        _, ordner = unterlage_holen(pers, uid)
        d.db.unterlage_loeschen(pers, uid)
        shutil.rmtree(ordner, ignore_errors=True)
        return web.json_response({"ok": True})

    @routes.get("/unterlagen/{uid}/{datei}")
    async def unterlage_datei(request):
        pers = person(request)
        datei = request.match_info["datei"]
        if not re.fullmatch(r"seite-\d+\.png|dokument\.pdf", datei):
            raise web.HTTPNotFound()
        u, ordner = unterlage_holen(pers, int(request.match_info["uid"]))
        pfad = os.path.join(ordner, datei)
        if not os.path.exists(pfad):
            raise web.HTTPNotFound()
        kopf = {"Cache-Control": "private, max-age=3600"}
        if datei.endswith(".pdf"):
            kopf["Content-Disposition"] = f'inline; filename="{unterlagen.dateiname(u)}"'
        return web.FileResponse(pfad, headers=kopf)

    @routes.get("/api/unterlagen/{uid}/ansicht")
    async def unterlage_ansicht(request):
        pers = person(request)
        u, ordner = unterlage_holen(pers, int(request.match_info["uid"]))
        return web.json_response({"ok": True, "id": u["id"], "seiten": unterlagen.seiten_liste(ordner),
                                  "dateiname": unterlagen.dateiname(u)})

    @routes.post("/api/unterlagen/{uid}/senden")
    async def unterlage_senden(request):
        pers = person(request)
        uid = int(request.match_info["uid"])
        u, ordner = unterlage_holen(pers, uid)
        daten = await request.json()
        with open(os.path.join(ordner, "dokument.pdf"), "rb") as f:
            pdf = f.read()
        ergebnis = await d.unterlage_senden(
            pers, uid, pdf, unterlagen.dateiname(u), daten.get("aerzte") or [],
            str(daten.get("weitere") or ""), str(daten.get("nachricht") or "")[:2000],
            bool(daten.get("vorschau")), bool(daten.get("test")))
        return web.json_response({"ok": True, "ergebnis": ergebnis})

    @routes.post("/api/unterlagen/{uid}/drucken")
    async def unterlage_drucken(request):
        pers = person(request)
        u, ordner = unterlage_holen(pers, int(request.match_info["uid"]))
        if (d.o.get("druckmodus") or "aus") == "aus":
            raise ValueError("Drucken ist in der Add-on-Konfiguration ausgeschaltet")
        try:
            job = await drucken.drucken(request.app["session"], d.o, os.path.join(ordner, "dokument.pdf"),
                                        u["titel"])
        except Exception as e:
            raise ValueError(f"Drucken fehlgeschlagen: {e}")
        return web.json_response({"ok": True, "meldung": f"An den Drucker gesendet ({job})"})

    @routes.post("/api/dokument/{kennung}/drucken")
    async def dokument_drucken(request):
        pers = person(request)
        kennung = request.match_info["kennung"]
        meta = dok_meta(pers, kennung)
        if (d.o.get("druckmodus") or "aus") == "aus":
            raise ValueError("Drucken ist in der Add-on-Konfiguration ausgeschaltet")
        try:
            job = await drucken.drucken(request.app["session"], d.o,
                                        os.path.join(dok_ordner(pers, kennung), "dokument.pdf"),
                                        meta["titel"])
        except Exception as e:
            _LOGGER.error("Drucken fehlgeschlagen: %s", e)
            raise ValueError(f"Drucken fehlgeschlagen: {e}")
        return web.json_response({"ok": True, "meldung": f"An den Drucker gesendet ({job})"})

    @routes.post("/api/dokument/{kennung}/mailen")
    async def dokument_mailen(request):
        pers = person(request)
        kennung = request.match_info["kennung"]
        meta = dok_meta(pers, kennung)
        daten = await request.json()
        an = daten.get("an") or []
        if isinstance(an, str):
            an = [an]
        with open(os.path.join(dok_ordner(pers, kennung), "dokument.pdf"), "rb") as f:
            pdf = f.read()
        try:
            an_text = await mail.senden(d.o, [str(x) for x in an], meta["betreff"], meta["text"],
                                        pdf, meta["dateiname"])
        except ValueError:
            raise
        except Exception as e:
            _LOGGER.error("Mailversand fehlgeschlagen: %s", e)
            raise ValueError(f"Mailversand fehlgeschlagen: {e}")
        return web.json_response({"ok": True, "meldung": f"Verschickt an {an_text}"})

    # --- Test der Erinnerungsstufen ---------------------------------------

    @routes.get("/api/mailtest")
    async def mail_stand(request):
        person(request)
        o = d.o
        return web.json_response({"ok": True, "eingerichtet": mail.eingerichtet(o),
                                  "server": o.get("smtp_server") or "", "port": o.get("smtp_port") or "",
                                  "verschluesselung": o.get("smtp_verschluesselung") or "",
                                  "benutzer": o.get("smtp_benutzer") or "",
                                  "passwort": bool(o.get("smtp_passwort")),
                                  "absender": o.get("absender") or ""})

    @routes.post("/api/mailtest")
    async def mail_testen(request):
        pers = person(request)
        an = str((await request.json()).get("an") or "").strip()
        p = d.konfig(pers)
        zeit = d.jetzt().strftime("%d.%m.%Y %H:%M")
        try:
            gesendet = await mail.senden(d.o, [an], "Test-Mail der Medikamenten-App",
                                         f"Hallo {p['name']},\n\ndiese Test-Mail kam am {zeit} vom "
                                         "Home-Assistant-Add-on „Medikamente“. Der E-Mail-Versand "
                                         "funktioniert – Arztberichte, Medikationspläne und "
                                         "Rezeptanforderungen können verschickt werden.\n")
        except (ValueError, RuntimeError) as e:
            raise ValueError(str(e)) from e
        except Exception as e:
            _LOGGER.warning("Test-Mail fehlgeschlagen: %r", e)
            raise ValueError(mail.fehler_erklaeren(e)) from e
        return web.json_response({"ok": True, "an": gesendet})

    @routes.post("/api/test")
    async def test(request):
        p = d.konfig(person(request))
        anfrage = await request.json()
        stufe = anfrage.get("stufe")
        # Ton aus dem Formular ausprobieren, ohne vorher speichern zu müssen
        if anfrage.get("kritisch_ton"):
            if not re.fullmatch(r"[\w .()+-]{1,120}", str(anfrage["kritisch_ton"])):
                raise ValueError("Ton: bitte nur den Dateinamen")
            p["kritisch_ton"] = str(anfrage["kritisch_ton"]).strip()
        if anfrage.get("erinnerung_ton"):
            if not re.fullmatch(r"[\w .()+-]{1,120}", str(anfrage["erinnerung_ton"])):
                raise ValueError("Ton: bitte nur den Dateinamen")
            p["erinnerung_ton"] = str(anfrage["erinnerung_ton"]).strip()
        if anfrage.get("kritisch_lautstaerke"):
            p["kritisch_lautstaerke"] = int(anfrage["kritisch_lautstaerke"])
        if stufe == "whatsapp":
            ziele = ([p["whatsapp_ich"]] if p["whatsapp_ich"] else []) + \
                    [k["nummer"] for k in p["whatsapp_kontakte"]]
            if not ziele:
                raise ValueError("Keine WhatsApp-Nummer eingetragen")
            for z in ziele:
                if not await d.whatsapp(p, z, "🧪 Test vom Add-on Medikamente – WhatsApp kommt an."):
                    raise ValueError(f"Senden an {z} fehlgeschlagen – siehe Protokoll")
            return web.json_response({"ok": True, "meldung": f"Gesendet an {', '.join(ziele)}"})
        nr = int(stufe or 1)
        if nr not in (1, 2, 3, 4, 5):
            raise ValueError("Unbekannte Stufe")
        jetzt = d.jetzt()
        geplant = d.text(jetzt)[:16]
        zeilen = [{"menge": 1, "einheit": "Tablette", "name": "Testmedikament",
                   "medikament_id": 0, "stufe": 0}]
        await d._stufe_ausfuehren(p, nr, geplant, zeilen)
        return web.json_response({"ok": True, "meldung": "Test gesendet – Aktionen in der "
                                  "Mitteilung haben hier keine Wirkung."})

    app = web.Application(middlewares=[nur_ingress, fehler_als_json], client_max_size=25 * 1024 ** 2)
    app.add_routes(routes)

    async def sitzung(app_):
        app_["session"] = aiohttp.ClientSession()
        yield
        await app_["session"].close()

    app.cleanup_ctx.append(sitzung)
    app.router.add_static("/static", STATIC)
    return app
