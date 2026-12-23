# Peter Wolters – Home Assistant Add-ons

Eigene Apps (Add-ons) für Home Assistant. · *My own add-ons for Home Assistant – English summary below.*

[![Buy me a beer](https://img.buymeacoffee.com/button-api/?text=Buy%20me%20a%20beer&emoji=%F0%9F%8D%BA&slug=don_pedrito&button_colour=FFDD00&font_colour=000000&font_family=Cookie&outline_colour=000000&coffee_colour=ffffff)](https://www.buymeacoffee.com/don_pedrito)

| Add-on | Beschreibung |
|---|---|
| [Medikamente](medikamente/) | Medikamentenpläne für mehrere Personen mit eskalierenden Erinnerungen (Push, kritisch, Durchsage, Anruf, WhatsApp, Kontakte), Vorrat mit Packungs-Scan und Texterkennung, automatische Rezeptanforderung beim Arzt, Essenszeiten, On/Off-Tagebuch, Medikationsplan und Arztbericht – anzeigen, drucken, mailen. **[Kurzanleitung](medikamente/docs/kurzanleitung.md) · [Handbuch](medikamente/docs/handbuch.md)** |
| [Statusbericht](statusbericht/) | Aufenthaltsorte der Bewohner am Vortag als Zeitstrahl, Top-3-Orte mit Dauer – jeden Morgen als PDF gedruckt (IPP/CUPS), per E-Mail und/oder auf einer SMB-Freigabe abgelegt |
| [Datenbankbericht](datenbankbericht/) | Jeden Morgen als PDF per E-Mail: welche Tabellen, Entitäten, Statistiken und Ereignistypen die Recorder-Datenbank füllen, Wachstum seit gestern, „Vielschreiber“ (SQLite und MariaDB) |
| [Zeiterfassung](zeiterfassung/) | Arbeitszeiterfassung für Vereine und kleine Betriebe: Stempeln am Tablet mit PIN, per NFC, Handy oder Browser, Überstunden, Urlaub und Krankheit, Monatsbericht als PDF und Excel (Testbetrieb) |
| [David Mail-Export](david_mail_export/) | Überwacht Tobit-David-Ordner im Hintergrund und legt jede E-Mail samt PDF-Anhängen als eine PDF in Paperless-ngx ab |
| [Mail-Thread-Merger](mail_thread_merger/) | Mehrere .eml-Dateien eines Mailverlaufs per Drag & Drop zu einer chronologischen PDF ohne Dubletten – Download oder Ablage in Paperless-ngx (Tobit David und Outlook DE/EN/NL) |
| [Helper Exporter](helper_exporter_addon/) | Exportiert input_number, input_text, input_boolean, input_datetime aus .storage nach YAML |

## Installation

[![Repository zu Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPWolters%2Fha-addons)

Ein Klick öffnet in deinem Home Assistant den Dialog zum Hinzufügen. Oder von Hand:
Einstellungen → Apps → App-Store → ⋮ → Repositories → hinzufügen:

```
https://github.com/PWolters/ha-addons
```

Details zur Konfiguration in [medikamente/DOCS.md](medikamente/DOCS.md) (Bedienung: [Handbuch](medikamente/docs/handbuch.md)), [statusbericht/DOCS.md](statusbericht/DOCS.md), [datenbankbericht/DOCS.md](datenbankbericht/DOCS.md), [zeiterfassung/DOCS.md](zeiterfassung/DOCS.md), [david_mail_export/DOCS.md](david_mail_export/DOCS.md) und [mail_thread_merger/DOCS.md](mail_thread_merger/DOCS.md).

---

## English

Add-ons for Home Assistant. The user interfaces and documentation are in German; the add-on options are translated.

| Add-on | What it does |
|---|---|
| **Medikamente** (medication) | Medication plans for several people, each tied to their own Home Assistant user. Reminders escalate until someone confirms: push → critical push → speaker announcement → phone call (ha-sip) → contacts, plus WhatsApp. Tracks stock with barcode scanning of German medicine packs (PZN, securPharm DataMatrix) and reads name, strength and pack size from a photo of the box (local OCR), requests prescriptions from the doctor by e-mail when stock runs low, keeps an on/off mobility diary (e.g. for Parkinson's) and creates a medication plan and a report for the doctor as PDF – view, share, print or e-mail. |
| **Statusbericht** (status report) | Every morning a PDF page showing where the household members spent the previous day (colored timeline, top 3 places with duration) – printed via IPP/CUPS, sent by e-mail and/or saved to an SMB share. |
| **Datenbankbericht** (database report) | Every morning a PDF by e-mail showing which tables, entities, statistics and event types fill the recorder database, how it grew since yesterday and which entities write more than once a minute (SQLite and MariaDB). |
| **Zeiterfassung** (time tracking) | Working-time tracking for clubs and small businesses: clock in on a tablet with a PIN, by NFC, phone or browser; overtime, leave and sick days, monthly report as PDF and Excel (experimental). |
| **David Mail-Export** | Watches Tobit David folders in the background and stores each e-mail – header, body and PDF attachments merged into one PDF – in Paperless-ngx. |
| **Mail-Thread-Merger** | Drop several .eml files of one e-mail conversation and get a single chronological PDF: every quoted message is extracted once, duplicates are removed. Download it or store it in Paperless-ngx. Understands Tobit David and Outlook quote headers in German, English and Dutch. |
| **Helper Exporter** | Exports helpers (input_number, input_text, input_boolean, input_datetime) from `.storage` to YAML. |

### Installation

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPWolters%2Fha-addons)

Or manually: Settings → Apps → App store → ⋮ → Repositories → add `https://github.com/PWolters/ha-addons`.

Some features are specific to Germany (PZN, securPharm codes, links to German package-leaflet search).

**Note:** The medication add-on is a reminder aid, not a medical device. Dosage and timing follow your doctor's plan.

## Lizenz · License

[MIT](LICENSE) © 2026 Peter Wolters – ohne Gewähr · provided as is. Fremdsoftware · third-party: [medikamente/THIRD_PARTY.md](medikamente/THIRD_PARTY.md).

---

Gefällt dir ein Add-on? Über ein Bier freue ich mich. · *Like an add-on? A beer is always welcome.*

[![Buy me a beer](https://img.buymeacoffee.com/button-api/?text=Buy%20me%20a%20beer&emoji=%F0%9F%8D%BA&slug=don_pedrito&button_colour=FFDD00&font_colour=000000&font_family=Cookie&outline_colour=000000&coffee_colour=ffffff)](https://www.buymeacoffee.com/don_pedrito)
