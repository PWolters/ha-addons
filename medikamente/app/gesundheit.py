"""Bewegungsdaten aus Apple Health (über die App „Health Auto Export“) –
annehmen, vereinheitlichen und mit den Einnahmen und dem Tagebuch verknüpfen.

Health Auto Export schickt per REST-API JSON:
    {"data": {"metrics": [{"name": "walking_speed", "units": "km/hr",
                           "data": [{"date": "2026-12-22 08:41:00 +0100", "qty": 3.9,
                                     "source": "iPhone"}]}, …]}}
Die Uhrzeit trägt ihren Versatz zu UTC; gespeichert wird lokale Zeit.

Die Auswertungen sind Beobachtungen, keine Diagnose: Gangwerte misst das iPhone
nur beim Gehen (in der Hosentasche), Puls die Watch.
"""
import bisect
from datetime import datetime, timedelta
from statistics import mean, median

# Metriken, die die App auswertet: Name → (Anzeige, Einheit, Nachkommastellen, besser = höher?)
METRIKEN = {
    "gehtempo": ("Gehgeschwindigkeit", "km/h", 2, True),
    "schrittlaenge": ("Schrittlänge", "cm", 0, True),
    "doppelschritt": ("Doppelstandphase", "%", 1, False),
    "asymmetrie": ("Gang-Asymmetrie", "%", 1, False),
    "gangsicherheit": ("Gangsicherheit", "%", 0, True),
    "schritte": ("Schritte", "", 0, True),
    "puls": ("Puls", "/min", 0, None),
    "ruhepuls": ("Ruhepuls", "/min", 0, None),
}
# für Wirkkurve und Vergleiche – Gangqualität, unabhängig davon, wie viel man läuft
GANG = ("gehtempo", "schrittlaenge", "doppelschritt", "asymmetrie")


def metrik_name(name):
    """Health-Auto-Export-Name (snake_case, je nach Version leicht anders) → eigener Name."""
    n = (name or "").lower().replace(" ", "_")
    if "steadiness" in n:
        return "gangsicherheit"
    if "walking" in n and "speed" in n:
        return "gehtempo"
    if "step_length" in n or ("walking" in n and "length" in n):
        return "schrittlaenge"
    if "double_support" in n:
        return "doppelschritt"
    if "asymmetry" in n:
        return "asymmetrie"
    if n in ("step_count", "steps"):
        return "schritte"
    if n == "resting_heart_rate":
        return "ruhepuls"
    if n == "heart_rate":
        return "puls"
    return None


def _wert(name, einheit, d):
    """Messwert in der Einheit der App, oder None."""
    if name in ("puls", "ruhepuls"):
        w = d.get("Avg", d.get("qty"))
    else:
        w = d.get("qty")
    try:
        w = float(w)
    except (TypeError, ValueError):
        return None
    e = (einheit or "").lower()
    if name == "gehtempo":
        if "mi" in e:
            w *= 1.609344
        elif "m/s" in e:
            w *= 3.6
    elif name == "schrittlaenge":
        if e in ("in", "inch", "inches"):
            w *= 2.54
        elif e == "m":
            w *= 100
    elif name in ("doppelschritt", "asymmetrie", "gangsicherheit") and w <= 1 and e in ("", "%", "percent"):
        # manche Versionen liefern 0,27 statt 27 %
        w *= 100
    return w


def zeit_lesen(text, tz=None):
    """„2026-12-22 08:41:00 +0100“ (oder ISO) → naive Zeit in der Zeitzone von Home Assistant."""
    text = str(text).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(text, fmt)
            break
        except ValueError:
            continue
    else:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo:
        dt = dt.astimezone(tz).replace(tzinfo=None)
    return dt


def auslesen(payload, tz=None):
    """Payload → Liste (metrik, zeit 'JJJJ-MM-TTTHH:MM:SS', wert, quelle). Unbekanntes wird übersprungen."""
    daten = (payload or {}).get("data", payload or {})
    werte, unbekannt = [], set()
    for m in daten.get("metrics") or []:
        name = metrik_name(m.get("name"))
        if not name:
            unbekannt.add(str(m.get("name")))
            continue
        for d in m.get("data") or []:
            w = _wert(name, m.get("units"), d)
            if w is None or not d.get("date"):
                continue
            try:
                z = zeit_lesen(d["date"], tz)
            except ValueError:
                continue
            werte.append((name, z.strftime("%Y-%m-%dT%H:%M:%S"), round(w, 3), str(d.get("source") or "")[:60]))
    return werte, sorted(unbekannt)


# --- Auswertungen -------------------------------------------------------------

def _mittel(werte):
    return round(mean(werte), 3) if werte else None


def wirkkurve(messwerte, einnahmen, schritt=30, bis=360):
    """Gangwerte nach Minuten seit der letzten Einnahme.

    messwerte: {metrik: [(datetime, wert)]}, einnahmen: sortierte datetimes.
    Gibt je Metrik [{von, bis, mittel, n}] zurück.
    """
    ergebnis = {}
    for metrik, liste in messwerte.items():
        faecher = {}
        i = 0
        for zeit, wert in liste:
            while i + 1 < len(einnahmen) and einnahmen[i + 1] <= zeit:
                i += 1
            if not einnahmen or einnahmen[i] > zeit:
                continue
            minuten = (zeit - einnahmen[i]).total_seconds() / 60
            if minuten >= bis:
                continue
            faecher.setdefault(int(minuten // schritt), []).append(wert)
        ergebnis[metrik] = [{"von": k * schritt, "bis": (k + 1) * schritt,
                             "mittel": _mittel(faecher.get(k, [])), "n": len(faecher.get(k, []))}
                            for k in range(bis // schritt)]
    return ergebnis


def tagesprofil(messwerte, summe=("schritte",)):
    """Je Stunde des Tages: Mittelwert (bzw. bei Schritten Summe je Tag gemittelt)."""
    ergebnis = {}
    for metrik, liste in messwerte.items():
        if metrik in summe:
            je_tag_stunde = {}
            for zeit, wert in liste:
                je_tag_stunde[(zeit.date(), zeit.hour)] = je_tag_stunde.get((zeit.date(), zeit.hour), 0) + wert
            tage = {k[0] for k in je_tag_stunde} or {None}
            ergebnis[metrik] = [{"stunde": h, "mittel": round(sum(v for (t, s), v in je_tag_stunde.items() if s == h)
                                                             / len(tage), 1),
                                 "n": len(tage)} for h in range(24)]
        else:
            faecher = {}
            for zeit, wert in liste:
                faecher.setdefault(zeit.hour, []).append(wert)
            ergebnis[metrik] = [{"stunde": h, "mittel": _mittel(faecher.get(h, [])),
                                 "n": len(faecher.get(h, []))} for h in range(24)]
    return ergebnis


def zustand_vergleich(messwerte, tagebuch, fenster=30):
    """Gangwerte ± fenster Minuten um Tagebucheinträge (on / off / dyskinesie)."""
    ergebnis = {}
    for metrik, liste in messwerte.items():
        je_zustand = {}
        zeiten = [z for z, _ in liste]
        for e in tagebuch:
            t = e["zeit"]
            von, bis = t - timedelta(minutes=fenster), t + timedelta(minutes=fenster)
            # Messwerte im Fenster (liste ist zeitlich sortiert)
            a, b = bisect.bisect_left(zeiten, von), bisect.bisect_right(zeiten, bis)
            je_zustand.setdefault(e["zustand"], []).extend(w for _, w in liste[a:b])
        ergebnis[metrik] = {z: {"mittel": _mittel(w), "n": len(w)} for z, w in je_zustand.items()}
    return ergebnis


def verspaetung(messwerte, gruppen, spaet=30, puenktlich=10, vorher=60):
    """Gangwerte in der Stunde vor der Einnahme: pünktlich genommen vs. spät (≥ spaet Min.).

    gruppen: [(geplant, genommen)] als datetimes. Bei später Einnahme wird das Fenster
    vor der tatsächlichen Einnahme betrachtet – also die Zeit, in der die Dosis fehlte.
    """
    ergebnis = {}
    for metrik, liste in messwerte.items():
        zeiten = [z for z, _ in liste]
        p, s = [], []
        for geplant, genommen in gruppen:
            verzug = (genommen - geplant).total_seconds() / 60
            ziel = p if verzug <= puenktlich else s if verzug >= spaet else None
            if ziel is None:
                continue
            a = bisect.bisect_left(zeiten, genommen - timedelta(minutes=vorher))
            b = bisect.bisect_right(zeiten, genommen)
            ziel.extend(w for _, w in liste[a:b])
        ergebnis[metrik] = {"puenktlich": {"mittel": _mittel(p), "n": len(p)},
                            "spaet": {"mittel": _mittel(s), "n": len(s)}}
    return ergebnis


def kennzahlen(messwerte):
    return {m: {"median": round(median([w for _, w in l]), 3) if l else None, "n": len(l)}
            for m, l in messwerte.items()}
