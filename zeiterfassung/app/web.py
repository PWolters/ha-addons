"""
Weboberfläche: ein Server für Ingress (Home-Assistant-Benutzer) und ein
getrenntes Portal auf Port 8098 für Handys und Terminals.

Leitungsrechte gibt es ausschließlich über Ingress. Das Portal kennt nur
persönliche Links (eigene Daten) und gekoppelte Terminals (Stempeln mit PIN).
"""

import asyncio
import ipaddress
import json
import logging
import os
import re
import secrets
import time
from urllib.parse import quote

import segno
from aiohttp import web

import bericht
from kern import ABWESEND, ARTEN, hash_pin, hash_token, karten_nr, monat_grenzen, pin_passt, tag

_LOGGER = logging.getLogger("zeiterfassung.web")
STATIC = os.path.join(os.path.dirname(__file__), "static")
ERLAUBT = [ipaddress.ip_network(n) for n in
           os.environ.get("ERLAUBTE_NETZE", "172.30.32.2/32,127.0.0.1/32").split(",")]
PORTAL_PORT = int(os.environ.get("PORTAL_PORT", "8098"))
SITZUNG = 90            # Sekunden am Terminal nach der PIN
VERSUCHE, SPERRE = 5, 300


class Dienst:
    """Gemeinsamer Zustand beider Server."""

    def __init__(self, kern, ha, optionen):
        self.kern, self.db, self.ha, self.o = kern, kern.db, ha, optionen
        self.sitzungen = {}     # Schlüssel → (Person, Terminalname, gültig bis)
        self.fehler = {}        # Person → [Anzahl, gesperrt bis]

    @property
    def organisation(self):
        return (self.o.get("organisation") or "").strip() or "Zeiterfassung"

    async def portal(self):
        url = (self.o.get("portal_url") or "").strip().rstrip("/")
        if url:
            return url
        ip, port = await self.ha.empfangsadresse(PORTAL_PORT)
        return f"http://{ip or 'homeassistant.local'}:{port or PORTAL_PORT}"

    async def anwesend_melden(self):
        """Nur die Anzahl geht an Home Assistant – keine Namen."""
        n = sum(1 for p in self.db.alle("SELECT id FROM person WHERE aktiv=1") if self.kern.laufend(p["id"]))
        await self.ha.zustand_setzen("sensor.zeiterfassung_anwesend", n, {
            "friendly_name": "Zeiterfassung Anwesend", "icon": "mdi:account-clock",
            "unit_of_measurement": "Personen", "state_class": "measurement"})


def jantwort(daten, status=200):
    return web.json_response(daten, status=status, dumps=lambda x: json.dumps(x, ensure_ascii=False),
                             headers={"Cache-Control": "no-store"})


@web.middleware
async def fehler_als_json(request, handler):
    try:
        antwort = await handler(request)
    except web.HTTPException:
        raise
    except PermissionError as e:
        return jantwort({"meldung": str(e)}, 403)
    except (ValueError, KeyError, TypeError) as e:
        _LOGGER.debug("Abgelehnt %s: %r", request.path, e)
        return jantwort({"meldung": str(e) if type(e) is ValueError else "Ungültige Eingabe"}, 400)
    except Exception:
        _LOGGER.exception("Fehler bei %s", request.path)
        return jantwort({"meldung": "Interner Fehler – siehe Protokoll der App"}, 500)
    antwort.headers.setdefault("X-Content-Type-Options", "nosniff")
    antwort.headers.setdefault("Referrer-Policy", "no-referrer")
    return antwort


# --- Wer fragt? -------------------------------------------------------------

def ingress_anmeldung(d):
    @web.middleware
    async def pruefen(request, handler):
        ip = ipaddress.ip_address(request.remote or "0.0.0.0")
        if not any(ip in n for n in ERLAUBT):
            raise web.HTTPForbidden()
        uid = (request.headers.get("X-Remote-User-Id") or "").strip()
        name = (request.headers.get("X-Remote-User-Display-Name") or request.headers.get("X-Remote-User-Name")
                or "").strip()
        p = d.db.eine("SELECT * FROM person WHERE ha_user=? AND aktiv=1", uid) if uid else None
        fest = [x.strip().lower() for x in d.o.get("leitung_benutzer") or []]
        leitung = bool(uid) and (bool(d.db.eine("SELECT ha_user FROM leitung WHERE ha_user=?", uid))
                                 or name.lower() in fest)
        request["wer"] = {"uid": uid, "name": name or (p["name"] if p else "?"), "person": p, "leitung": leitung,
                          "quelle": "Home Assistant"}
        return await handler(request)
    return pruefen


def portal_anmeldung(d):
    @web.middleware
    async def pruefen(request, handler):
        request["wer"] = {"uid": "", "name": "", "person": None, "leitung": False, "quelle": "Handy"}
        if request.path.startswith("/api/") and not request.path.startswith("/api/terminal"):
            token = request.headers.get("X-Schluessel", "")
            p = d.db.eine("SELECT * FROM person WHERE link=? AND aktiv=1", hash_token(token)) if token else None
            if not p:
                await asyncio.sleep(.5)
                return jantwort({"meldung": "Dieser Link ist nicht (mehr) gültig. Bitte die Leitung um einen neuen."},
                                401)
            request["wer"].update(name=p["name"], person=p)
        return await handler(request)
    return pruefen


def nur_leitung(request):
    if not request["wer"]["leitung"]:
        raise PermissionError("Das darf nur die Leitung")
    return request["wer"]["name"]


def ich(request):
    if not request["wer"]["person"]:
        raise PermissionError("Dein Benutzer ist keiner Person zugeordnet")
    return request["wer"]["person"]["id"]


def person_aus(request, wert):
    """Eigene Person – oder eine andere, wenn die Leitung fragt."""
    if wert and request["wer"]["leitung"]:
        return int(wert)
    return ich(request)


async def koerper(request):
    try:
        k = await request.json()
    except Exception:
        raise ValueError("Ungültige Anfrage")
    if not isinstance(k, dict):
        raise ValueError("Ungültige Anfrage")
    return k


def datei(name):
    async def senden(request):
        return web.FileResponse(os.path.join(STATIC, name), headers={"Cache-Control": "no-cache"})
    return senden


# --- Gemeinsame Handler: eigene Daten ---------------------------------------

def gemeinsame_routen(app, d):
    k, db = d.kern, d.db

    async def start(request):
        w = request["wer"]
        p = w["person"]
        erg = {"organisation": d.organisation, "leitung": w["leitung"], "name": w["name"],
               "eingerichtet": bool(db.eine("SELECT ha_user FROM leitung LIMIT 1")) or w["leitung"],
               "heute": k.heute().isoformat(), "abwesend": ABWESEND, "arten": ARTEN,
               "taetigkeiten": db.alle("SELECT * FROM taetigkeit ORDER BY name"), "person": None}
        if p:
            erg["person"] = {"id": p["id"], "name": p["name"]}
            erg["status"] = k.status(p["id"])
        return jantwort(erg)

    async def stempeln(request):
        b = await koerper(request)
        w = request["wer"]
        pid = ich(request)
        k.stempeln(pid, b.get("aktion"), b.get("taetigkeit"), w["quelle"], w["name"])
        await d.anwesend_melden()
        return jantwort({"status": k.status(pid)})

    async def monat(request):
        pid = person_aus(request, request.query.get("person"))
        m = k.monat(pid, request.query.get("monat", ""))
        for t in m["tage"]:
            t.pop("vertrag")
        m["saldo"] = k.saldo(pid) if m["hat_soll"] else None
        m["urlaub"] = k.urlaub(pid, int(m["monat"][:4]))
        m["grenze"] = k.grenzwert(pid, m["monat"])
        return jantwort(m)

    async def antraege(request):
        pid = ich(request)
        a = db.alle("SELECT * FROM antrag WHERE person=? ORDER BY id DESC LIMIT 20", pid)
        for x in a:
            x["text"] = k.zeit_text(x)
        return jantwort({"antraege": a, "abwesenheiten": db.alle(
            "SELECT * FROM abwesenheit WHERE person=? ORDER BY von DESC LIMIT 30", pid)})

    async def antrag_neu(request):
        b = await koerper(request)
        pid = ich(request)
        start_, ende, pause = k.ts(b["von"]), k.ts(b["bis"]), int(b.get("pause") or 0)
        grund = str(b.get("grund") or "").strip()
        if not grund:
            raise ValueError("Bitte einen Grund angeben")
        zid = b.get("zeit") or None
        if zid and not db.eine("SELECT id FROM zeit WHERE id=? AND person=? AND geloescht=0", zid, pid):
            raise ValueError("Buchung nicht gefunden")
        k.zeit_pruefen(pid, start_, ende, pause, zid)
        with db:
            db.neu("antrag", person=pid, zeit=zid, start=start_, ende=ende, pause=pause,
                   taetigkeit=k.taetigkeit_pruefen(b.get("taetigkeit")), grund=grund[:300], erstellt=int(time.time()))
            db.protokoll(request["wer"]["name"], pid, "Korrektur beantragt", nachher=k.zeit_text(
                {"start": start_, "ende": ende, "pause": pause, "taetigkeit": b.get("taetigkeit") or None}), grund=grund)
        return jantwort({"ok": True})

    async def abwesenheit_neu(request):
        b = await koerper(request)
        pid = person_aus(request, b.get("person"))
        fuer_andere = request["wer"]["leitung"] and b.get("person")
        k.abwesenheit_neu(pid, b.get("von"), b.get("bis"), b.get("art"), b.get("halb"),
                          str(b.get("notiz") or "")[:300], "genehmigt" if fuer_andere else "offen",
                          request["wer"]["name"])
        return jantwort({"ok": True})

    async def zurueckziehen(request):
        b = await koerper(request)
        pid = ich(request)
        tabelle = {"antrag": "antrag", "abwesenheit": "abwesenheit"}[b.get("was")]
        x = db.eine(f"SELECT * FROM {tabelle} WHERE id=? AND person=? AND status='offen'", b.get("id"), pid)
        if not x:
            raise ValueError("Nur offene Anträge lassen sich zurückziehen")
        with db:
            db.tun(f"DELETE FROM {tabelle} WHERE id=?", x["id"])
            db.protokoll(request["wer"]["name"], pid, "Antrag zurückgezogen", grund=x.get("grund") or "")
        return jantwort({"ok": True})

    async def mein_bericht(request):
        pid = person_aus(request, request.query.get("person"))
        monat_ = request.query.get("monat", "")
        monat_grenzen(monat_)
        p = k.person(pid)
        inhalt = await asyncio.to_thread(
            bericht.pdf, bericht.daten(k, [p], monat_), monat_, d.organisation,
            k.lokal(k.jetzt()).strftime("%d.%m.%Y %H:%M"), False)
        return download(inhalt, f"Stundenzettel {monat_} {p['name']}.pdf", "application/pdf")

    app.router.add_get("/", datei("index.html"))
    app.router.add_get("/api/start", start)
    app.router.add_post("/api/stempeln", stempeln)
    app.router.add_get("/api/monat", monat)
    app.router.add_get("/api/antraege", antraege)
    app.router.add_post("/api/antrag", antrag_neu)
    app.router.add_post("/api/abwesenheit", abwesenheit_neu)
    app.router.add_post("/api/zurueckziehen", zurueckziehen)
    app.router.add_get("/api/zettel", mein_bericht)


def download(inhalt, name, typ):
    name = re.sub(r'[^\w .()-]', "", name)
    return web.Response(body=inhalt, content_type=typ, headers={
        "Cache-Control": "no-store", "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


# --- Ingress: Leitung -------------------------------------------------------

def leitung_routen(app, d):
    k, db = d.kern, d.db

    async def einrichten(request):
        w = request["wer"]
        if db.eine("SELECT ha_user FROM leitung LIMIT 1"):
            raise PermissionError("Die App ist schon eingerichtet")
        if not w["uid"]:
            raise PermissionError("Home Assistant hat keinen Benutzer übermittelt")
        if not w["leitung"]:
            try:
                nutzer = await d.ha.ws_befehl("config/auth/list")
            except Exception as e:
                _LOGGER.warning("Benutzerliste nicht lesbar: %s", e)
                raise PermissionError("Home Assistant gibt die Benutzerliste nicht heraus. Bitte deinen "
                                      "Anzeigenamen in der App-Konfiguration unter „Leitung“ eintragen.")
            n = next((x for x in nutzer if x["id"] == w["uid"]), None)
            if not n or not (n.get("is_owner") or "system-admin" in (n.get("group_ids") or [])):
                raise PermissionError("Die Ersteinrichtung muss ein Administrator von Home Assistant machen")
        with db:
            db.neu("leitung", ha_user=w["uid"], name=w["name"])
            db.protokoll(w["name"], None, "Ersteinrichtung")
        return jantwort({"ok": True})

    async def ueberblick(request):
        nur_leitung(request)
        monat = k.heute().isoformat()[:7]
        personen = []
        for p in db.alle("SELECT * FROM person WHERE aktiv=1 ORDER BY name"):
            m = k.monat(p["id"], monat)
            hinweise = [f"{t['tag'][8:]}.{t['tag'][5:7]}.: {h}" for t in m["tage"] for h in t["hinweise"]]
            personen.append({"id": p["id"], "name": p["name"], "status": k.status(p["id"]), "ist": m["ist"],
                             "saldo": k.saldo(p["id"]) if m["hat_soll"] else None, "hinweise": hinweise,
                             "abwesend": next((t["abwesend"] for t in m["tage"] if t["tag"] == k.heute().isoformat()),
                                              None), "grenze": k.grenzwert(p["id"], monat)})
        antr = db.alle("SELECT a.*, p.name FROM antrag a JOIN person p ON p.id=a.person WHERE a.status='offen' "
                       "ORDER BY a.id")
        for a in antr:
            a["text"] = k.zeit_text(a)
            alt = db.eine("SELECT * FROM zeit WHERE id=?", a["zeit"]) if a["zeit"] else None
            a["alt"] = k.zeit_text(alt) if alt else None
        return jantwort({"personen": personen, "antraege": antr, "abwesenheiten": db.alle(
            "SELECT a.*, p.name FROM abwesenheit a JOIN person p ON p.id=a.person WHERE a.status='offen' ORDER BY a.von")})

    async def entscheiden(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        ja = bool(b.get("ja"))
        antwort = str(b.get("antwort") or "")[:300]
        status = "genehmigt" if ja else "abgelehnt"
        if b.get("was") == "abwesenheit":
            a = db.eine("SELECT * FROM abwesenheit WHERE id=? AND status='offen'", b.get("id"))
            if not a:
                raise ValueError("Dieser Antrag ist schon entschieden")
            k.zeitraum_offen(a["von"], a["bis"])
            with db:
                db.setzen("abwesenheit", a["id"], status=status)
                db.protokoll(wer, a["person"], f"{ABWESEND[a['art']]} {status}",
                             nachher={"von": a["von"], "bis": a["bis"]}, grund=antwort)
        else:
            a = db.eine("SELECT * FROM antrag WHERE id=? AND status='offen'", b.get("id"))
            if not a:
                raise ValueError("Dieser Antrag ist schon entschieden")
            with db:
                if ja:
                    k.zeit_speichern(a["person"], a["zeit"], a["start"], a["ende"], a["pause"], a["taetigkeit"], "",
                                     "Antrag: " + a["grund"], wer)
                else:
                    db.protokoll(wer, a["person"], "Korrektur abgelehnt", k.zeit_text(a), None, antwort)
                db.setzen("antrag", a["id"], status=status, antwort=antwort)
        await d.anwesend_melden()
        return jantwort({"ok": True})

    async def zeit(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        if b.get("loeschen"):
            k.zeit_loeschen(b["id"], str(b.get("grund") or ""), wer)
        else:
            with db:
                k.zeit_speichern(int(b["person"]), b.get("id") or None, k.ts(b["von"]), k.ts(b["bis"]),
                                 int(b.get("pause") or 0), b.get("taetigkeit"), str(b.get("notiz") or "")[:300],
                                 str(b.get("grund") or ""), wer)
        await d.anwesend_melden()
        return jantwort({"ok": True})

    async def personen(request):
        nur_leitung(request)
        erg = db.alle("SELECT * FROM person ORDER BY aktiv DESC, name")
        for p in erg:
            p["pin"], p["link"] = bool(p["pin"]), bool(p["link"])
            p["karten"] = [{"nr": x["nr"], "text": "…" + x["nr"][-4:]} for x in
                           db.alle("SELECT nr FROM karte WHERE person=?", p["id"])]
            p["vertraege"] = k.vertraege(p["id"])
            p["konto"] = db.alle("SELECT * FROM konto WHERE person=? ORDER BY datum DESC", p["id"])
            p["abwesenheiten"] = db.alle("SELECT * FROM abwesenheit WHERE person=? AND status!='abgelehnt' "
                                         "ORDER BY von DESC LIMIT 30", p["id"])
        try:
            nutzer = [{"id": n["id"], "name": n["name"]} for n in await d.ha.ws_befehl("config/auth/list")
                      if n.get("is_active", True) and not n.get("system_generated")]
        except Exception as e:
            _LOGGER.info("Benutzerliste nicht lesbar: %s", e)
            nutzer = []
        return jantwort({"personen": erg, "nutzer": nutzer})

    async def person(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        name = str(b.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("Bitte einen Namen angeben")
        eintritt = tag(b.get("eintritt")).isoformat()
        austritt = tag(b["austritt"]).isoformat() if b.get("austritt") else None
        if austritt and austritt < eintritt:
            raise ValueError("Der Austritt liegt vor dem Eintritt")
        ha_user = b.get("ha_user") or None
        pid = b.get("id")
        if ha_user and db.eine("SELECT id FROM person WHERE ha_user=? AND id!=?", ha_user, pid or 0):
            raise ValueError("Dieser HA-Benutzer ist schon einer anderen Person zugeordnet")
        w = {"name": name, "eintritt": eintritt, "austritt": austritt, "ha_user": ha_user,
             "aktiv": int(bool(b.get("aktiv", True)))}
        alt = {x: k.person(pid)[x] for x in w} if pid else None
        if alt and (alt["eintritt"] != eintritt or alt["austritt"] != austritt):
            k.offen_pruefen(*[x for x in (alt["eintritt"], eintritt, alt["austritt"], austritt) if x])
        with db:
            if pid:
                db.setzen("person", pid, **w)
            else:
                pid = db.neu("person", **w)
            db.protokoll(wer, pid, "Person geändert" if alt else "Person angelegt", alt, w)
        return jantwort({"id": pid})

    async def vertrag(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        p = k.person(b.get("person"))
        if b.get("loeschen"):
            v = db.eine("SELECT * FROM vertrag WHERE id=? AND person=?", b["loeschen"], p["id"])
            if not v:
                raise ValueError("Eintrag nicht gefunden")
            k.zeitraum_offen(v["ab"], "9999-12")
            with db:
                db.tun("DELETE FROM vertrag WHERE id=?", v["id"])
                db.protokoll(wer, p["id"], "Regelung gelöscht", v)
            return jantwort({"ok": True})
        ab = tag(b.get("ab")).isoformat()
        k.zeitraum_offen(ab, "9999-12")
        if b.get("art") not in ARTEN or b.get("soll_art") not in ("keine", "woche", "monat"):
            raise ValueError("Bitte Art und Soll auswählen")
        tage = [int(x) for x in b.get("tage") or [0] * 7]
        w = {"art": b["art"], "soll_art": b["soll_art"], "monat_min": int(b.get("monat_min") or 0),
             "satz": int(b.get("satz") or 0), "urlaub": float(b.get("urlaub") or 0)}
        if len(tage) != 7 or not all(0 <= x <= 1440 for x in tage) or not 0 <= w["monat_min"] <= 44640 \
                or not 0 <= w["satz"] <= 100000 or not 0 <= w["urlaub"] <= 366:
            raise ValueError("Ein Wert ist außerhalb des erlaubten Bereichs")
        if b["soll_art"] == "woche" and not any(tage):
            raise ValueError("Bitte Stunden für mindestens einen Wochentag angeben")
        with db:
            alt = db.eine("SELECT * FROM vertrag WHERE person=? AND ab=?", p["id"], ab)
            if alt:
                db.setzen("vertrag", alt["id"], tage=json.dumps(tage), **w)
            else:
                db.neu("vertrag", person=p["id"], ab=ab, tage=json.dumps(tage), **w)
            db.protokoll(wer, p["id"], "Regelung gespeichert", alt, {"ab": ab, "tage": tage, **w})
        return jantwort({"ok": True})

    async def zugang(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        p = k.person(b.get("person"))
        was = b.get("was")
        erg = {"ok": True}
        if was == "pin":
            pin = str(b.get("pin") or "")
            if not re.fullmatch(r"\d{4,8}", pin):
                raise ValueError("Die PIN muss 4 bis 8 Ziffern haben")
            if len(set(pin)) == 1 or pin in "0123456789876543210":
                raise ValueError("Diese PIN ist zu leicht zu erraten")
            db.setzen("person", p["id"], pin=hash_pin(pin))
            d.fehler.pop(p["id"], None)
            aktion = "PIN gesetzt"
        elif was == "link":
            token = secrets.token_urlsafe(24)
            db.setzen("person", p["id"], link=hash_token(token))
            erg["url"] = f"{await d.portal()}/#{token}"
            erg["qr"] = segno.make(erg["url"], error="m").svg_inline(scale=5, border=3, dark="#000", light="#fff")
            aktion = "Handy-Link erstellt"
        elif was == "link_aus":
            db.setzen("person", p["id"], link=None)
            aktion = "Handy-Link gesperrt"
        elif was == "karte":
            k.anlernen = (p["id"], time.time() + 90)
            return jantwort(erg)
        elif was == "karte_aus":
            db.tun("DELETE FROM karte WHERE nr=? AND person=?", str(b.get("nr")), p["id"])
            aktion = "NFC-Chip entfernt"
        else:
            raise ValueError("Unbekannte Aktion")
        db.protokoll(wer, p["id"], aktion)
        return jantwort(erg)

    async def konto(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        p = k.person(b.get("person"))
        if b.get("loeschen"):
            x = db.eine("SELECT * FROM konto WHERE id=? AND person=?", b["loeschen"], p["id"])
            if not x:
                raise ValueError("Eintrag nicht gefunden")
            k.offen_pruefen(x["datum"])
            with db:
                db.tun("DELETE FROM konto WHERE id=?", x["id"])
                db.protokoll(wer, p["id"], "Kontobuchung gelöscht", x)
            return jantwort({"ok": True})
        datum = tag(b.get("datum")).isoformat()
        k.offen_pruefen(datum)
        grund = str(b.get("grund") or "").strip()[:300]
        wert = float(b.get("wert") or 0)
        if b.get("art") not in ("stunden", "urlaub") or not grund or not wert or abs(wert) > 600000:
            raise ValueError("Bitte Wert und Grund angeben")
        w = {"datum": datum, "art": b["art"], "wert": wert, "grund": grund}
        with db:
            db.neu("konto", person=p["id"], **w)
            db.protokoll(wer, p["id"], "Kontobuchung", nachher=w, grund=grund)
        return jantwort({"ok": True})

    async def abwesenheit_loeschen(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        a = db.eine("SELECT * FROM abwesenheit WHERE id=?", b.get("id"))
        if not a:
            raise ValueError("Eintrag nicht gefunden")
        k.zeitraum_offen(a["von"], a["bis"])
        with db:
            db.tun("DELETE FROM abwesenheit WHERE id=?", a["id"])
            db.protokoll(wer, a["person"], "Abwesenheit gelöscht", a)
        return jantwort({"ok": True})

    async def einstellungen(request):
        nur_leitung(request)
        prot = db.alle("SELECT l.*, p.name FROM protokoll l LEFT JOIN person p ON p.id=l.person "
                       "ORDER BY l.id DESC LIMIT 200")
        for x in prot:
            x["zeit"] = k.lokal(x["zeit"]).strftime("%d.%m.%Y %H:%M")
        return jantwort({"terminals": db.alle("SELECT id, name FROM terminal ORDER BY name"),
                         "leitung": db.alle("SELECT * FROM leitung ORDER BY name"),
                         "grenzen": db.alle("SELECT * FROM grenze ORDER BY jahr DESC"),
                         "abschluss": db.alle("SELECT * FROM abschluss ORDER BY monat DESC"), "protokoll": prot})

    async def einstellung(request):
        wer = nur_leitung(request)
        b = await koerper(request)
        was = b.get("was")
        erg = {"ok": True}
        name = str(b.get("name") or "").strip()[:80]
        if was in ("taetigkeit", "terminal", "leitung") and not b.get("loeschen") and not name:
            raise ValueError("Bitte einen Namen angeben")
        if was == "taetigkeit":
            if db.eine("SELECT id FROM taetigkeit WHERE name=? AND id!=?", name, b.get("id") or 0):
                raise ValueError("Diese Tätigkeit gibt es schon")
            if b.get("id"):
                db.setzen("taetigkeit", b["id"], name=name, aktiv=int(bool(b.get("aktiv", True))))
            else:
                db.neu("taetigkeit", name=name)
        elif was == "terminal":
            if b.get("loeschen"):
                db.tun("DELETE FROM terminal WHERE id=?", b["loeschen"])
            else:
                token = secrets.token_urlsafe(24)
                db.neu("terminal", name=name, schluessel=hash_token(token))
                erg["url"] = f"{await d.portal()}/terminal#{token}"
                erg["qr"] = segno.make(erg["url"], error="m").svg_inline(scale=5, border=3, dark="#000", light="#fff")
        elif was == "leitung":
            if b.get("loeschen"):
                if b["loeschen"] == request["wer"]["uid"]:
                    raise ValueError("Du kannst dir die Leitungsrechte nicht selbst entziehen")
                db.tun("DELETE FROM leitung WHERE ha_user=?", b["loeschen"])
            else:
                if not b.get("ha_user"):
                    raise ValueError("Bitte einen Benutzer auswählen")
                db.tun("INSERT OR REPLACE INTO leitung VALUES (?,?)", b["ha_user"], name)
        elif was == "grenze":
            werte = [int(b[x]) for x in ("jahr", "minijob", "mindestlohn", "uebungsleiter", "ehrenamt")]
            if not 2020 <= werte[0] <= 2100 or min(werte) < 0:
                raise ValueError("Ungültige Werte")
            db.tun("INSERT OR REPLACE INTO grenze VALUES (?,?,?,?,?)", *werte)
        elif was == "abschluss":
            monat = b.get("monat")
            _, bis = monat_grenzen(monat)
            if b.get("oeffnen"):
                if not str(b.get("grund") or "").strip():
                    raise ValueError("Bitte einen Grund angeben")
                db.tun("DELETE FROM abschluss WHERE monat=?", monat)
            else:
                if bis >= k.heute():
                    raise ValueError("Der Monat ist noch nicht vorbei")
                offen = [p["name"] for p in db.alle("SELECT * FROM person") if k.monat(p["id"], monat)["offen"]]
                if offen:
                    raise ValueError("Es fehlt noch ein „Gehen“ bei: " + ", ".join(offen))
                if db.eine("SELECT id FROM abwesenheit WHERE status='offen' AND von<=? AND bis>=?",
                           bis.isoformat(), monat + "-01"):
                    raise ValueError("Es gibt noch offene Abwesenheitsanträge in diesem Monat")
                if any(k.lokal(a["start"]).strftime("%Y-%m") == monat for a in
                       db.alle("SELECT start FROM antrag WHERE status='offen'")):
                    raise ValueError("Es gibt noch offene Korrekturanträge in diesem Monat")
                db.tun("INSERT OR IGNORE INTO abschluss VALUES (?,?,?)", monat, wer, int(time.time()))
        else:
            raise ValueError("Unbekannte Einstellung")
        db.protokoll(wer, None, "Einstellung: " + was,
                     nachher={x: y for x, y in b.items() if x not in ("was", "grund")}, grund=str(b.get("grund") or ""))
        return jantwort(erg)

    async def berichte(request):
        nur_leitung(request)
        monat_ = request.query.get("monat", "")
        monat_grenzen(monat_)
        liste = bericht.daten(k, db.alle("SELECT * FROM person ORDER BY name"), monat_)
        if request.query.get("format") == "xlsx":
            inhalt = await asyncio.to_thread(bericht.excel, liste, monat_, d.organisation)
            return download(inhalt, f"Zeiterfassung {monat_}.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        inhalt = await asyncio.to_thread(bericht.pdf, liste, monat_, d.organisation,
                                         k.lokal(k.jetzt()).strftime("%d.%m.%Y %H:%M"))
        return download(inhalt, f"Zeiterfassung {monat_}.pdf", "application/pdf")

    r = app.router
    r.add_post("/api/einrichten", einrichten)
    r.add_get("/api/leitung/ueberblick", ueberblick)
    r.add_post("/api/leitung/entscheiden", entscheiden)
    r.add_post("/api/leitung/zeit", zeit)
    r.add_get("/api/leitung/personen", personen)
    r.add_post("/api/leitung/person", person)
    r.add_post("/api/leitung/vertrag", vertrag)
    r.add_post("/api/leitung/zugang", zugang)
    r.add_post("/api/leitung/konto", konto)
    r.add_post("/api/leitung/abwesenheit-loeschen", abwesenheit_loeschen)
    r.add_get("/api/leitung/einstellungen", einstellungen)
    r.add_post("/api/leitung/einstellung", einstellung)
    r.add_get("/api/leitung/bericht", berichte)


# --- Portal: Terminal -------------------------------------------------------

def terminal_routen(app, d):
    k, db = d.kern, d.db

    async def terminal(request):
        token = request.headers.get("X-Schluessel", "")
        t = db.eine("SELECT * FROM terminal WHERE schluessel=?", hash_token(token)) if token else None
        if not t:
            await asyncio.sleep(.5)
            raise PermissionError("Dieses Terminal ist nicht (mehr) gekoppelt")
        return t

    def sitzung_neu(pid, t):
        jetzt = time.time()
        for s in [s for s, x in d.sitzungen.items() if x[2] < jetzt]:
            del d.sitzungen[s]
        s = secrets.token_urlsafe(18)
        d.sitzungen[s] = (pid, t["name"], jetzt + SITZUNG)
        return {"sitzung": s, "name": k.person(pid)["name"], "status": k.status(pid)}

    async def start(request):
        await terminal(request)
        heute = k.heute().isoformat()
        return jantwort({"organisation": d.organisation,
                         "personen": db.alle("SELECT id, name FROM person WHERE aktiv=1 AND pin IS NOT NULL "
                                             "AND eintritt<=? AND (austritt IS NULL OR austritt>=?) ORDER BY name",
                                             heute, heute),
                         "taetigkeiten": db.alle("SELECT id, name FROM taetigkeit WHERE aktiv=1 ORDER BY name")})

    async def anmelden(request):
        t = await terminal(request)
        b = await koerper(request)
        if b.get("karte"):
            pid, neu = k.karte(b["karte"], t["name"])
            if not pid:
                raise ValueError("Dieser Chip ist nicht zugeordnet" if karten_nr(b["karte"]) else "Chip nicht lesbar")
            if neu:
                return jantwort({"angelernt": k.person(pid)["name"]})
            return jantwort(sitzung_neu(pid, t))
        p = db.eine("SELECT * FROM person WHERE id=? AND aktiv=1", b.get("person"))
        f = d.fehler.setdefault(p["id"] if p else 0, [0, 0])
        if f[1] > time.time():
            raise PermissionError("Zu viele falsche PINs – bitte in ein paar Minuten noch einmal versuchen")
        # Vor der (langsamen) Prüfung zählen, damit parallele Versuche nicht durchrutschen
        f[0] += 1
        if not p or not await asyncio.to_thread(pin_passt, b.get("pin"), p["pin"]):
            if f[0] >= VERSUCHE:
                f[0], f[1] = 0, time.time() + SPERRE
                _LOGGER.warning("Terminal %s: zu viele falsche PINs (Person %s)", t["name"], b.get("person"))
            raise PermissionError("Die PIN stimmt nicht")
        d.fehler.pop(p["id"], None)
        return jantwort(sitzung_neu(p["id"], t))

    async def stempeln(request):
        await terminal(request)
        b = await koerper(request)
        s = d.sitzungen.get(str(b.get("sitzung")))
        if not s or s[2] < time.time():
            raise PermissionError("Bitte noch einmal anmelden")
        k.stempeln(s[0], b.get("aktion"), b.get("taetigkeit"), "Terminal " + s[1])
        d.sitzungen.pop(str(b.get("sitzung")), None)
        await d.anwesend_melden()
        return jantwort({"status": k.status(s[0]), "name": k.person(s[0])["name"]})

    app.router.add_get("/terminal", datei("terminal.html"))
    app.router.add_get("/api/terminal/start", start)
    app.router.add_post("/api/terminal/anmelden", anmelden)
    app.router.add_post("/api/terminal/stempeln", stempeln)


def ingress_app(d):
    app = web.Application(middlewares=[fehler_als_json, ingress_anmeldung(d)], client_max_size=256 * 1024)
    gemeinsame_routen(app, d)
    leitung_routen(app, d)
    return app


def portal_app(d):
    app = web.Application(middlewares=[fehler_als_json, portal_anmeldung(d)], client_max_size=64 * 1024)
    gemeinsame_routen(app, d)
    terminal_routen(app, d)
    return app
