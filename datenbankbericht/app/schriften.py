"""
Schriften in das PDF einbetten.

reportlab nutzt sonst die Standardschrift „Helvetica“, ohne sie einzubetten.
Programme ohne passende Ersatzschrift – z. B. pdftoppm im Add-on-Container –
zeigen dann keinen Text an. Ist Liberation Sans (metrisch gleich Helvetica)
installiert, wird sie unter den Namen Helvetica* registriert und eingebettet.
"""

import glob
import logging

from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

_LOGGER = logging.getLogger(__name__)

_SCHNITTE = {
    "Helvetica": "LiberationSans-Regular.ttf",
    "Helvetica-Bold": "LiberationSans-Bold.ttf",
    "Helvetica-Oblique": "LiberationSans-Italic.ttf",
    "Helvetica-BoldOblique": "LiberationSans-BoldItalic.ttf",
}


def _finden(datei):
    for muster in (f"/usr/share/fonts/**/{datei}", f"/usr/local/share/fonts/**/{datei}"):
        treffer = sorted(glob.glob(muster, recursive=True))
        if treffer:
            return treffer[0]
    return None


def einbetten():
    pfade = {name: _finden(datei) for name, datei in _SCHNITTE.items()}
    if not all(pfade.values()):
        _LOGGER.warning("Liberation Sans nicht gefunden – Text im PDF wird nicht eingebettet")
        return False
    for name, pfad in pfade.items():
        pdfmetrics.registerFont(TTFont(name, pfad))
    addMapping("helvetica", 0, 0, "Helvetica")
    addMapping("helvetica", 1, 0, "Helvetica-Bold")
    addMapping("helvetica", 0, 1, "Helvetica-Oblique")
    addMapping("helvetica", 1, 1, "Helvetica-BoldOblique")
    return True


EINGEBETTET = einbetten()
