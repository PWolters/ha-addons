"""Gesetzliche Feiertage in Deutschland, je Bundesland (ohne Feiertage, die nur in
einzelnen Gemeinden gelten). Ostern nach der Gaußschen Osterformel (Anonymer
Gregorianischer Algorithmus)."""
from datetime import date, timedelta

BUNDESLAENDER = {
    "BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg", "HB": "Bremen",
    "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern", "NI": "Niedersachsen",
    "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz", "SL": "Saarland", "SN": "Sachsen",
    "ST": "Sachsen-Anhalt", "SH": "Schleswig-Holstein", "TH": "Thüringen",
}


def ostersonntag(jahr):
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat = (h + l - 7 * m + 114) // 31
    tag = (h + l - 7 * m + 114) % 31 + 1
    return date(jahr, monat, tag)


def feiertage(jahr, land="NW"):
    """{datum: name} der gesetzlichen Feiertage des Jahres im Bundesland."""
    o = ostersonntag(jahr)
    tage = {
        date(jahr, 1, 1): "Neujahr",
        o - timedelta(days=2): "Karfreitag",
        o: "Ostersonntag",
        o + timedelta(days=1): "Ostermontag",
        date(jahr, 5, 1): "Tag der Arbeit",
        o + timedelta(days=39): "Christi Himmelfahrt",
        o + timedelta(days=49): "Pfingstsonntag",
        o + timedelta(days=50): "Pfingstmontag",
        date(jahr, 10, 3): "Tag der Deutschen Einheit",
        date(jahr, 12, 25): "1. Weihnachtstag",
        date(jahr, 12, 26): "2. Weihnachtstag",
    }
    if land in ("BW", "BY", "ST"):
        tage[date(jahr, 1, 6)] = "Heilige Drei Könige"
    if land in ("BE",) or (land == "MV" and jahr >= 2023):
        tage[date(jahr, 3, 8)] = "Internationaler Frauentag"
    if land in ("BW", "BY", "HE", "NW", "RP", "SL"):
        tage[o + timedelta(days=60)] = "Fronleichnam"
    if land in ("SL", "BY"):
        tage[date(jahr, 8, 15)] = "Mariä Himmelfahrt"
    if land == "TH" and jahr >= 2019:
        tage[date(jahr, 9, 20)] = "Weltkindertag"
    if land in ("BB", "MV", "SN", "ST", "TH") or (land in ("HB", "HH", "NI", "SH") and jahr >= 2018):
        tage[date(jahr, 10, 31)] = "Reformationstag"
    if land in ("BW", "BY", "NW", "RP", "SL"):
        tage[date(jahr, 11, 1)] = "Allerheiligen"
    if land == "SN":
        # Mittwoch vor dem 23. November
        d = date(jahr, 11, 22)
        tage[d - timedelta(days=(d.weekday() - 2) % 7)] = "Buß- und Bettag"
    return tage


def feiertag(tag, land="NW"):
    """Name des Feiertags an diesem Tag oder None."""
    return feiertage(tag.year, land).get(tag)
