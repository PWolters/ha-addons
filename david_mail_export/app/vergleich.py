"""Vergleicht eine Mail mit ihrer Kopie im Zielordner.

Text und Inhalt der Anhänge müssen übereinstimmen, sonst bleibt das Original liegen.
Im Mailkopf und bei Dateinamen zählt nur der Sinn, nicht die Schreibweise: David speichert
Zeichen wie ® oder Umlaute dort zum Teil anders ab.
"""
import re
from collections import Counter
from email.utils import getaddresses, parsedate_to_datetime

from nachricht import Nachricht

NAMEN = {"Subject": "Betreff", "From": "Absender", "To": "Empfänger", "Date": "Datum",
         "Message-ID": "Message-ID"}


def _kurz(text: str, ab: int = 0) -> str:
    text = re.sub(r"\s+", " ", text[max(0, ab - 10):ab + 80]).strip()
    return f"„{text}“" if text else "nichts"


def _kern(text: str) -> str:
    """Nur ASCII-Buchstaben und Ziffern – falsch umgewandelte Sonderzeichen fallen heraus."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _adressen(text: str) -> set:
    return {a.lower() for _, a in getaddresses([text]) if "@" in a}


def _zeit(text: str):
    try:
        return parsedate_to_datetime(text).timestamp()
    except Exception:
        return None


def _gleicher_sinn(feld: str, a: str, b: str) -> bool:
    if feld == "Message-ID":       # technische Nummer, für den Inhalt ohne Bedeutung
        return True
    if feld == "Date":
        return _zeit(a) is not None and _zeit(a) == _zeit(b)
    if feld in ("From", "To"):
        x, y = _adressen(a), _adressen(b)
        if x or y:
            return x == y
    return _kern(a) == _kern(b)


def _zeilen(texte: list[str]) -> str:
    return "\n".join(texte).replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def vergleichen(original: Nachricht, kopie: Nachricht) -> tuple[list[str], list[str]]:
    """Liefert (echte Abweichungen, bloße Unterschiede in der Schreibweise)."""
    echt, schreibweise = [], []
    for feld, name in NAMEN.items():
        a, b = original.koepfe.get(feld, ""), kopie.koepfe.get(feld, "")
        if a != b:
            ziel = schreibweise if _gleicher_sinn(feld, a, b) else echt
            ziel.append(f"{name}: {_kurz(a)} statt {_kurz(b)} in der Kopie"
                        if ziel is echt else f"{name}: {_kurz(a)} / {_kurz(b)}")

    a, b = _zeilen(original.texte), _zeilen(kopie.texte)
    if a != b:
        stelle = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        echt.append(f"Text ab Zeichen {stelle + 1}: {_kurz(a, stelle)}, "
                    f"in der Kopie {_kurz(b, stelle)}")

    da = Counter(s for s, _ in original.dateien)
    dort = Counter(s for s, _ in kopie.dateien)
    fehlt, neu = da - dort, dort - da
    for liste, zuviel, text in ((original.dateien, fehlt, "fehlt in der Kopie oder ist dort verändert"),
                                (kopie.dateien, neu, "steht so nur in der Kopie")):
        for s, name in liste:
            if zuviel[s]:
                zuviel[s] -= 1
                echt.append(f"Anhang {_kurz(name)} {text}")
    if not (da - dort) and not (dort - da):
        a, b = sorted(original.dateien), sorted(kopie.dateien)
        for (_, x), (_, y) in zip(a, b):
            if x != y:
                schreibweise.append(f"Anhangsname: {_kurz(x)} / {_kurz(y)}")
    return echt, schreibweise
