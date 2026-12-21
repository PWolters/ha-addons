# Changelog

## 0.2.1
- Ablage in Paperless-ngx mit Tag oder Dokumenttyp repariert: Namen werden jetzt in die von Paperless erwarteten Nummern übersetzt, fehlende werden angelegt

## 0.2.0
- Neu im Repository **Peter Wolters** (vorher lokales Add-on)
- Outlook-Zitatköpfe auch auf Englisch und Niederländisch (`From/Sent/To/Subject`, `Van/Verzonden/Aan/Onderwerp`), optionale `Cc`-Zeile
- Datumsangaben auf Deutsch, Englisch und Niederländisch, auch mit AM/PM und als `TT.MM.JJJJ`
- Dubletten werden über Textähnlichkeit und Zeitfenster erkannt statt über den Absender – derselbe Absender steht in Zitaten oft nur mit Namen da
- PDF ohne `<mailto:…>`-Reste, `[cid:…]`-Bildverweise, Outlook-Warnhinweise und Leerzeilen-Wüsten
- Grußformeln in Schweizer Schreibweise, Niederländisch und Englisch
- Basis-Image wie die übrigen Add-ons des Repos (Python 3.13), Optionen in Deutsch und Englisch beschriftet

## 0.1.5
- Weboberfläche zusätzlich direkt über Port 8099 erreichbar

## 0.1.4
- WeasyPrint 69.0 (behebt „'super' object has no attribute 'transform'“)

## 0.1.3
- Fehler kommen als lesbare Meldung statt als HTML-Fehlerseite
- Zeitzonen-Daten im Image

## 0.1.2
- Tobit-David-Zitatblöcke mit Tabulator, `An (2)` und `Cc`

## 0.1.1
- Funktioniert über die Seitenleiste (Ingress)

## 0.1.0
- Erste Version
