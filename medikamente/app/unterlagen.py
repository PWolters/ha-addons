"""Dokumente (Arztbriefe, Entlassberichte, Befunde …) ablegen.

Jedes Dokument liegt als PDF in /data/unterlagen/p<person>/<id>/dokument.pdf,
daneben Vorschaubilder seite-<n>.png. Fotos vom Handy werden zu einem PDF
zusammengefügt (gedreht, verkleinert, ohne Standortdaten).
"""
import asyncio
import glob
import io
import logging
import os
import re
import shutil

_LOGGER = logging.getLogger(__name__)

ARTEN = ["Entlassbericht", "Arztbrief", "Befund", "Laborwerte", "Bildgebung", "Rezept",
         "Überweisung", "Sonstiges"]
MAX_SEITEN = 40


def ordner(basis, pers, uid):
    return os.path.join(basis, f"p{int(pers)}", str(int(uid)))


def bilder_zu_pdf(bilder):
    """Liste von Bilddaten → ein PDF (eine Seite je Bild)."""
    from PIL import Image, ImageOps
    seiten = []
    for nr, daten in enumerate(bilder, 1):
        try:
            bild = Image.open(io.BytesIO(daten))
            bild = ImageOps.exif_transpose(bild).convert("RGB")
        except Exception as e:
            raise ValueError(f"Bild {nr} konnte nicht gelesen werden: {e}") from e
        bild.thumbnail((2200, 2200), Image.LANCZOS)
        seiten.append(bild)
    if not seiten:
        raise ValueError("Keine Bilder")
    aus = io.BytesIO()
    seiten[0].save(aus, "PDF", save_all=True, append_images=seiten[1:], resolution=200, quality=80)
    return aus.getvalue()


async def ablegen(ziel, pdf):
    """PDF speichern und Vorschaubilder erzeugen. Gibt die Seitenzahl zurück."""
    os.makedirs(ziel, exist_ok=True)
    pfad = os.path.join(ziel, "dokument.pdf")
    with open(pfad, "wb") as f:
        f.write(pdf)
    proc = await asyncio.create_subprocess_exec(
        "pdftoppm", "-r", "100", "-l", str(MAX_SEITEN), "-png", pfad, os.path.join(ziel, "seite"),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, fehler = await proc.communicate()
    seiten = seiten_liste(ziel)
    if proc.returncode != 0 or not seiten:
        shutil.rmtree(ziel, ignore_errors=True)
        _LOGGER.warning("PDF nicht lesbar: %s", fehler.decode(errors="replace")[:300])
        raise ValueError("Das PDF lässt sich nicht öffnen – ist die Datei vielleicht beschädigt oder "
                         "passwortgeschützt?")
    return len(seiten)


def seiten_liste(ziel):
    return [os.path.basename(s) for s in sorted(
        glob.glob(os.path.join(ziel, "seite-*.png")),
        key=lambda x: int(re.search(r"(\d+)\.png$", x).group(1)))]


def dateiname(u):
    """z. B. „2026-12-12 Entlassbericht Krankenhaus.pdf“"""
    name = f"{u['datum']} {u['titel']}".strip()
    name = re.sub(r"[^\w äöüÄÖÜß.,()+-]", "_", name).strip(" ._") or "Dokument"
    return name[:90] + ".pdf"
