"""
E-Mail-Versand per SMTP.
"""

import asyncio
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

_LOGGER = logging.getLogger("datenbankbericht.mail")


def _senden(optionen, betreff, text, anhang):
    empfaenger = optionen.get("mail_empfaenger") or []
    if not empfaenger:
        raise RuntimeError("Keine E-Mail-Empfänger konfiguriert")
    if not optionen.get("smtp_server"):
        raise RuntimeError("Kein SMTP-Server konfiguriert")

    absender = (optionen.get("absender") or "").strip()
    if not absender and "@" in (optionen.get("smtp_benutzer") or ""):
        absender = optionen["smtp_benutzer"].strip()
    if "@" not in absender:
        raise RuntimeError("Kein gültiger Absender konfiguriert – bitte im Feld "
                           "„Absender“ eine E-Mail-Adresse eintragen")

    msg = EmailMessage()
    msg["Subject"] = betreff
    msg["From"] = absender
    msg["To"] = ", ".join(empfaenger)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=absender.split("@")[-1])
    msg.set_content(text)
    with open(anhang, "rb") as f:
        msg.add_attachment(f.read(), maintype="application", subtype="pdf",
                           filename=os.path.basename(anhang))

    host = optionen["smtp_server"]
    port = int(optionen.get("smtp_port") or 587)
    modus = optionen.get("smtp_verschluesselung", "starttls")
    kontext = ssl.create_default_context()

    if modus == "ssl":
        server = smtplib.SMTP_SSL(host, port, timeout=30, context=kontext)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
    with server:
        server.ehlo()
        if modus == "starttls":
            server.starttls(context=kontext)
            server.ehlo()
        if optionen.get("smtp_benutzer"):
            server.login(optionen["smtp_benutzer"], optionen.get("smtp_passwort", ""))
        server.send_message(msg)
    _LOGGER.info("Mail an %s verschickt", msg["To"])
    return msg["To"]


async def senden(optionen, betreff, text, anhang):
    return await asyncio.to_thread(_senden, optionen, betreff, text, anhang)
