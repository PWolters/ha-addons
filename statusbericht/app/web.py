"""
Weboberfläche (über HA-Ingress in der Seitenleiste).
"""

import asyncio
import glob
import ipaddress
import logging
import os
import re
import shutil
import tempfile
import uuid
from datetime import date

from aiohttp import web

import dienst as dienst_modul
import smb as smb_modul

_LOGGER = logging.getLogger("statusbericht.web")

STATIC = os.path.join(os.path.dirname(__file__), "static")

# Ingress-Anfragen kommen ausschließlich vom Supervisor
ERLAUBT = [ipaddress.ip_network(n) for n in
           os.environ.get("ERLAUBTE_NETZE", "172.30.32.2/32,127.0.0.1/32").split(",")]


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


def _tag_aus(wert):
    try:
        return date.fromisoformat(wert)
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Ungültiges Datum")


def app_erstellen(d):
    routes = web.RouteTableDef()

    @routes.get("/")
    async def index(request):
        return web.FileResponse(os.path.join(STATIC, "index.html"))

    @routes.get("/api/status")
    async def status(request):
        o = d.optionen
        return web.json_response({
            "berichte": d.berichte(),
            "letzter_lauf": d.letzter_lauf,
            "gestern": d.gestern().isoformat(),
            "max_tage": dienst_modul.MAX_TAGE,
            "uhrzeit": o.get("uhrzeit"),
            "mindestdauer": o.get("mindestdauer_minuten") or 0,
            "drucken": o.get("drucken"),
            "druckmodus": o.get("druckmodus"),
            "drucker": o.get("cups_drucker") if o.get("druckmodus") == "cups" else o.get("drucker_uri"),
            "mail": o.get("mail"),
            "empfaenger": o.get("mail_empfaenger") or [],
            "smb": o.get("smb"),
            "smb_ziel": smb_modul.ziel_text(o),
        })

    # Seitenvorschau als Bilder: Ein neues Fenster hätte keine Ingress-Anmeldung
    # („Not authorized“), und die Companion-App zeigt eingebettete PDFs oft unvollständig.
    vorschau_ordner = os.path.join(tempfile.gettempdir(), "statusbericht_vorschau")

    @routes.post("/api/vorschau")
    async def vorschau(request):
        datei = _datei_aus(await request.json())
        quelle = os.path.join(dienst_modul.ORDNER, datei)
        if not os.path.exists(quelle):
            raise web.HTTPNotFound()
        shutil.rmtree(vorschau_ordner, ignore_errors=True)
        kennung = uuid.uuid4().hex[:12]
        ordner = os.path.join(vorschau_ordner, kennung)
        os.makedirs(ordner)
        proc = await asyncio.create_subprocess_exec(
            "pdftoppm", "-r", "130", "-png", quelle, os.path.join(ordner, "seite"),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        _, fehler = await proc.communicate()
        if proc.returncode != 0:
            return web.json_response({"ok": False, "meldung": "Vorschau fehlgeschlagen: "
                                      + fehler.decode(errors="replace")[:200]})
        seiten = sorted(glob.glob(os.path.join(ordner, "seite-*.png")))
        return web.json_response({"ok": True, "id": kennung,
                                  "seiten": [os.path.basename(s) for s in seiten]})

    @routes.get("/vorschau/{kennung}/{datei}")
    async def vorschau_bild(request):
        kennung, datei = request.match_info["kennung"], request.match_info["datei"]
        if not re.fullmatch(r"[0-9a-f]{12}", kennung) or not re.fullmatch(r"seite-\d+\.png", datei):
            raise web.HTTPNotFound()
        pfad = os.path.join(vorschau_ordner, kennung, datei)
        if not os.path.exists(pfad):
            raise web.HTTPNotFound()
        return web.FileResponse(pfad)

    @routes.get("/pdf/{datei}")
    async def pdf(request):
        datei = request.match_info["datei"]
        if not dienst_modul.DATEINAME.match(datei):
            raise web.HTTPNotFound()
        pfad = os.path.join(dienst_modul.ORDNER, datei)
        if not os.path.exists(pfad):
            raise web.HTTPNotFound()
        return web.FileResponse(pfad, headers={
            "Content-Type": "application/pdf",
            "Content-Disposition": f'inline; filename="{datei}"',
        })

    @routes.post("/api/erstellen")
    async def erstellen(request):
        daten = await request.json()
        von = _tag_aus(daten.get("von") or daten.get("datum"))
        bis = _tag_aus(daten.get("bis")) if daten.get("bis") else von
        personen = daten.get("personen")
        if personen is not None and not isinstance(personen, list):
            raise web.HTTPBadRequest(text="personen muss eine Liste sein")
        ergebnis = await d.erstellen(von, bis,
                                     drucken_an=bool(daten.get("drucken")),
                                     mailen_an=bool(daten.get("mailen")),
                                     smb_an=bool(daten.get("smb")),
                                     personen=personen or None,
                                     mit_zeiten=daten.get("mit_zeiten"))
        return web.json_response(ergebnis)

    def _datei_aus(daten):
        datei = daten.get("datei")
        if not dienst_modul.DATEINAME.match(datei or ""):
            raise web.HTTPBadRequest(text="Ungültiger Berichtsname")
        return datei

    @routes.post("/api/drucken")
    async def drucken(request):
        datei = _datei_aus(await request.json())
        try:
            job = await d.drucken(datei)
            return web.json_response({"ok": True, "meldung": f"Druckauftrag {job} gesendet"})
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})

    @routes.post("/api/mailen")
    async def mailen(request):
        datei = _datei_aus(await request.json())
        try:
            an = await d.mailen(datei)
            return web.json_response({"ok": True, "meldung": f"Verschickt an {an}"})
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})

    @routes.post("/api/ablegen")
    async def ablegen(request):
        datei = _datei_aus(await request.json())
        try:
            ziel = await d.ablegen(datei)
            return web.json_response({"ok": True, "meldung": f"Abgelegt unter {ziel}"})
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})

    @routes.get("/api/smb")
    async def smb_test(request):
        try:
            info = await d.smb_pruefen()
            return web.json_response({"ok": True, **info})
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})

    @routes.post("/api/unbekannte_orte")
    async def unbekannte_orte(request):
        daten = await request.json()
        von = _tag_aus(daten.get("von"))
        bis = _tag_aus(daten.get("bis")) if daten.get("bis") else von
        try:
            orte = await d.unbekannte_orte(von, bis, daten.get("personen") or None)
            return web.json_response({"ok": True, "orte": orte,
                                      "vorsatz": dienst_modul.ZONEN_VORSATZ})
        except Exception as e:
            _LOGGER.error("Unbekannte Orte: %s", e)
            return web.json_response({"ok": False, "meldung": str(e)})

    @routes.post("/api/zonen_anlegen")
    async def zonen_anlegen(request):
        daten = await request.json()
        orte = daten.get("orte")
        if not isinstance(orte, list) or not orte:
            return web.json_response({"ok": False, "meldung": "Keine Orte ausgewählt"})
        try:
            radius = max(20, min(int(daten.get("radius") or 100), 2000))
            ergebnis = await d.zonen_anlegen(orte, radius)
            return web.json_response({"ok": True, "ergebnis": ergebnis})
        except Exception as e:
            _LOGGER.error("Zonen anlegen: %s", e)
            return web.json_response({"ok": False, "meldung": f"Home Assistant lehnt ab: {e}"})

    @routes.get("/api/personen")
    async def personen(request):
        try:
            return web.json_response({"ok": True, "personen": await d.personen_liste(),
                                      "alle": not d.auswahl})
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})

    @routes.post("/api/personen")
    async def personen_speichern(request):
        daten = await request.json()
        auswahl = daten.get("personen")
        if not isinstance(auswahl, list):
            raise web.HTTPBadRequest(text="personen muss eine Liste sein")
        d.auswahl_speichern(auswahl)
        return web.json_response({"ok": True})

    @routes.get("/api/zeitraeume")
    async def zeitraeume(request):
        return web.json_response({
            k: {"name": n, "von": v.isoformat(), "bis": b.isoformat()}
            for k, n in dienst_modul.RELATIVE_ZEITRAEUME.items()
            for v, b in [d.zeitraum_relativ(k)]
        })

    @routes.post("/api/automation")
    async def automation(request):
        daten = await request.json()
        try:
            automation_id = "statusbericht_" + uuid.uuid4().hex[:12]
            personen = daten.get("personen") or []
            if not isinstance(personen, list):
                raise ValueError("personen muss eine Liste sein")
            namen = {p["entity_id"]: p["name"] for p in await d.personen_liste()}
            konfiguration = dienst_modul.automation_bauen(
                slug=await d.ha.addon_slug(),
                automation_id=automation_id,
                name=str(daten.get("name") or ""),
                zeitraum=daten.get("zeitraum"),
                rhythmus=daten.get("rhythmus"),
                uhrzeit=daten.get("uhrzeit"),
                wochentag=daten.get("wochentag", 0),
                monatstag=daten.get("monatstag", 1),
                drucken_an=bool(daten.get("drucken")),
                mailen_an=bool(daten.get("mailen")),
                personen=personen,
                personen_namen=[namen.get(p, p) for p in personen],
                mit_zeiten=bool(daten.get("mit_zeiten", True)),
                smb_an=bool(daten.get("smb")),
            )
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})
        try:
            await d.ha.automation_speichern(automation_id, konfiguration)
        except Exception as e:
            _LOGGER.error("Automation konnte nicht angelegt werden: %s", e)
            return web.json_response({"ok": False,
                                      "meldung": f"Home Assistant lehnt ab: {e}"})
        return web.json_response({
            "ok": True,
            "id": automation_id,
            "name": konfiguration["alias"],
            "beschreibung": konfiguration["description"],
        })

    @routes.get("/api/drucker")
    async def drucker(request):
        try:
            return web.json_response({"ok": True, **(await d.drucker_pruefen())})
        except Exception as e:
            return web.json_response({"ok": False, "meldung": str(e)})

    app = web.Application(middlewares=[nur_ingress], client_max_size=1024 * 1024)
    app.add_routes(routes)
    return app
