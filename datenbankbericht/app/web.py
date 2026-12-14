"""
Weboberfläche (über HA-Ingress in der Seitenleiste).
"""

import ipaddress
import logging
import os
import re
from datetime import datetime

from aiohttp import web

import analyse
import bericht
import dienst as dienst_modul

_LOGGER = logging.getLogger("datenbankbericht.web")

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


def _datei(name):
    if not re.fullmatch(r"datenbankbericht_\d{4}-\d{2}-\d{2}\.pdf", name or ""):
        raise web.HTTPBadRequest(text="Ungültiger Dateiname")
    pfad = os.path.join(dienst_modul.ORDNER, name)
    if not os.path.exists(pfad):
        raise web.HTTPNotFound(text="Bericht nicht gefunden")
    return pfad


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
            "laeuft": d._sperre.locked(),
            "datenbank": d.datenbank,
            "uhrzeit": o.get("uhrzeit"),
            "mail": o.get("mail"),
            "empfaenger": o.get("mail_empfaenger") or [],
        })

    @routes.get("/api/diagnose")
    async def diagnose(request):
        dg = analyse.diagnose()
        for e in dg["dateien"]:
            e["groesse"] = bericht.groesse(e["bytes"])
            e["geaendert"] = datetime.fromtimestamp(e["geaendert"], d.tz).strftime("%d.%m.%Y %H:%M:%S")
        dg["datenbank"] = d.datenbank
        return web.json_response(dg)

    @routes.get("/api/verwaist")
    async def verwaist(request):
        return web.json_response({"anzahl": len(d.verwaist), "yaml": d.bereinigungs_yaml()})

    @routes.post("/api/erstellen")
    async def erstellen(request):
        daten = await request.json() if request.can_read_body else {}
        try:
            return web.json_response(await d.erstellen(bool(daten.get("mailen"))))
        except Exception as e:
            _LOGGER.error("Erstellen fehlgeschlagen: %s", e)
            return web.json_response({"fehler": str(e)}, status=500)

    @routes.post("/api/mailen")
    async def mailen(request):
        daten = await request.json()
        _datei(daten.get("datei"))
        try:
            return web.json_response({"an": await d.mailen(daten["datei"])})
        except Exception as e:
            return web.json_response({"fehler": str(e)}, status=500)

    @routes.get("/api/datei/{name}")
    async def datei(request):
        pfad = _datei(request.match_info["name"])
        return web.FileResponse(pfad, headers={
            "Content-Disposition": f'attachment; filename="{os.path.basename(pfad)}"'})

    app = web.Application(middlewares=[nur_ingress])
    app.add_routes(routes)
    return app
