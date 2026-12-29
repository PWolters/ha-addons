# Medikamente – Einrichtung & Technik

Medikamentenpläne für eine oder mehrere Personen im Haushalt – mit
Erinnerungen, die sich steigern, bis jemand reagiert, Vorrat mit
Packungs-Scan, automatischer Rezeptanforderung, On/Off-Tagebuch,
Medikationsplan und Arztbericht als PDF.

**Bedienung:** [Kurzanleitung](https://github.com/PWolters/ha-addons/blob/main/medikamente/docs/kurzanleitung.md) ·
[Handbuch mit Bildern](https://github.com/PWolters/ha-addons/blob/main/medikamente/docs/handbuch.md) ·
[Änderungen](https://github.com/PWolters/ha-addons/blob/main/medikamente/CHANGELOG.md)

Diese Seite beschreibt Installation, Konfiguration und die Anbindung an
Home Assistant.

> **Wichtig:** Das Add-on ist eine Erinnerungshilfe, **kein Medizinprodukt**.
> Es läuft nur, solange Home Assistant läuft. Fällt der Server, das Netz oder
> das Handy aus, kommen keine Erinnerungen. Als Rückfallebene empfiehlt sich
> zusätzlich ein unabhängiger Wecker, z. B. die Medikamente-Funktion in Apple
> Health. Dosis, Zeiten und Abstände zum Essen bestimmt der ärztliche Plan.
> Die Software wird ohne Gewähr bereitgestellt (MIT-Lizenz).

## Inhalt

- [Installation](#installation)
- [Erste Einrichtung](#erste-einrichtung)
- [iPhone und Apple Watch](#iphone-und-apple-watch)
- [Konfiguration des Add-ons](#konfiguration-des-add-ons)
- [E-Mail (SMTP)](#e-mail-smtp)
- [Drucken](#drucken)
- [Durchsage](#durchsage)
- [Anruf über ha-sip](#anruf-über-ha-sip)
- [WhatsApp](#whatsapp)
- [Mehrere Personen und Master](#mehrere-personen-und-master)
- [Sensoren](#sensoren)
- [Ereignisse](#ereignisse)
- [Befehle per hassio.addon_stdin](#befehle-per-hassioaddon_stdin)
- [Beispiel: Kachel „Essen“ im Dashboard](#beispiel-kachel-essen-im-dashboard)
- [Datenschutz](#datenschutz)
- [Daten und Sicherung](#daten-und-sicherung)
- [Fehlersuche](#fehlersuche)
- [Lizenz](#lizenz)

## Installation

1. Repository hinzufügen – per Klick:
   [![Repository zu Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPWolters%2Fha-addons)
   oder von Hand unter **Einstellungen → Apps → App-Store → ⋮ → Repositories**
   `https://github.com/PWolters/ha-addons` eintragen.
2. **Medikamente** installieren und starten. Das fertige Paket wird
   heruntergeladen (für 64-Bit-ARM wie Raspberry Pi 4/5 und Home Assistant
   Green sowie für x86-64).
3. **In der Seitenleiste anzeigen** einschalten. Die App erscheint als
   **Medikamente** – auch in der Companion-App.

## Erste Einrichtung

1. App öffnen → Namen eingeben → Profil wird angelegt.
2. **Einstellen → Mitteilungen:** eigenes Handy (`notify.mobile_app_…`) und
   eigene `person`-Entität wählen.
3. **Einstellen → Allgemein → Profil:** Nachname, Geburtsdatum, eigene E-Mail.
4. Medikamente anlegen (am einfachsten per Packungs-Scan unter **Vorrat**,
   sonst **Einstellen → Medikamente**), Ärzte unter **Einstellen → Ärzte**,
   und Einnahmezeiten eintragen (**Plan**).
5. **Arzt → Erinnerungen testen:** jede Stufe einmal ausprobieren.

Alles Weitere zur Bedienung steht im
[Handbuch](https://github.com/PWolters/ha-addons/blob/main/medikamente/docs/handbuch.md).

## iPhone und Apple Watch

| Was | Wo |
|---|---|
| Mitteilungen mit Ton | iPhone-Einstellungen → Mitteilungen → Home Assistant → **Töne** an |
| Kritischer Alarm (Stufe 2) auch im Stumm-/Fokus-Modus | dort **Kritische Hinweise** an |
| Erste Erinnerung trotz Fokus | dort **Zeitkritische Mitteilungen** an |
| Apple Watch | Watch-App → Mitteilungen → Home Assistant → **iPhone spiegeln**; die Watch bekommt Mitteilungen, wenn das iPhone gesperrt ist |
| Eigene Töne | Companion-App → Einstellungen → Mitteilungen → Töne: **Systemtöne importieren** (danach iPhone neu starten) oder eigene WAV-Dateien (32 Bit Float, 48 kHz) importieren |

Die Töne trägt jede Person unter **Einstellen → Eskalation** als Dateinamen
ein (`default` = Dreiklang): „Ton der ersten Erinnerung“ sowie „Ton beim
kritischen Push“ mit Lautstärke. **▶ Ausprobieren** sendet sofort einen Test.

Unter Android läuft der kritische Alarm über den Kanal `alarm_stream`.

## Konfiguration des Add-ons

Fast alles stellt jede Person selbst im Reiter **Einstellen** ein (gilt sofort,
ohne Neustart). In der Konfiguration des Add-ons stehen nur Werte für alle:

| Option | Bedeutung |
|---|---|
| `ha_sip_addon` | Slug des ha-sip-Add-ons, meist `c7744bff_ha-sip` |
| `tts_sprache` | Sprache der Ansagen und Anrufe, z. B. `de-DE` |
| `puenktlich_minuten` | Toleranz für „pünktlich“ im Bericht (Standard 5 Minuten vor oder nach der geplanten Zeit) |
| `druckmodus` | `aus`, `ipp` (direkt an den Drucker) oder `cups` |
| `drucker_uri` | bei `ipp`, z. B. `ipp://192.168.1.50/ipp/print` |
| `cups_server`, `cups_drucker` | bei `cups`: Host:Port und Name der Warteschlange |
| `smtp_server`, `smtp_port`, `smtp_verschluesselung` | Mailserver (leer = kein Mailversand); Verschlüsselung `starttls`, `ssl` oder `keine` |
| `smtp_benutzer`, `smtp_passwort` | Anmeldung am Mailserver |
| `absender` | Absenderadresse; leer = SMTP-Benutzer, falls das eine Adresse ist |
| `log_level` | `debug`, `info`, `warning`, `error` |

Nach Änderungen das Add-on neu starten.

## E-Mail (SMTP)

Gebraucht für: Medikationsplan und Bericht mailen, **Rezeptanforderungen**
beim Arzt, Test-Mails. Typische Werte:

| Anbieter | Server | Port | Verschlüsselung | Hinweis |
|---|---|---|---|---|
| GMX | `mail.gmx.net` | 587 | starttls | |
| Web.de | `smtp.web.de` | 587 | starttls | im Postfach „POP3/IMAP-Zugriff“ erlauben |
| Gmail | `smtp.gmail.com` | 587 | starttls | App-Passwort (Zwei-Faktor-Anmeldung nötig) |
| iCloud | `smtp.mail.me.com` | 587 | starttls | app-spezifisches Passwort |
| T-Online | `securesmtp.t-online.de` | 465 | ssl | E-Mail-Passwort, nicht das Login-Passwort |

Prüfen: **Einstellen → E-Mail-Versand → ✉️ Testen**. Schlägt es fehl, erklärt
die App den Grund (Anmeldung, Port/Verschlüsselung, Servername).
**🧪 Rezeptanforderungen als Test an mich** schickt je Arzt die Mail an die
eigene Adresse, genau so, wie sie beim Arzt ankäme.

Rezeptanforderungen gehen an die beim Arzt eingetragene Adresse, als Bcc an
die eigene E-Mail (Profil); Antworten der Praxis gehen ebenfalls dorthin.

## Drucken

- **`ipp`** – direkt an einen Netzwerkdrucker, der IPP kann (die meisten
  aktuellen Drucker): `drucker_uri` z. B. `ipp://192.168.1.50/ipp/print`.
- **`cups`** – über einen CUPS-Server: `cups_server` (z. B.
  `192.168.1.10:631`) und `cups_drucker` (Name der Warteschlange).

Ohne Drucker lassen sich PDFs über **Teilen** (AirPrint) drucken.

## Durchsage

Stufe 3 spricht die Erinnerung über `media_player`-Entitäten
(`media_player.play_media` mit `announce: true`, Text über die gewählte
TTS-Entität). Sonos-Lautsprecher erkennt die App an der Sonos-Integration
oder am Label `SONOS` und listet sie oben. „Nur, wenn ich zu Hause bin“
nutzt die `person`-Entität aus **Mitteilungen**.

## Anruf über ha-sip

Stufe 4 ruft über das Add-on [ha-sip](https://github.com/arnonym/ha-plugins)
an und spielt die Erinnerung per TTS ab. Taste **1** = genommen, **2** =
später.

1. ha-sip installieren und mit der Telefonanlage bzw. dem SIP-Konto verbinden.
2. In der Konfiguration von Medikamente `ha_sip_addon` auf den Slug von
   ha-sip setzen (steht auf dessen Info-Seite, meist `c7744bff_ha-sip`).
3. **Einstellen → Anruf:** „ha-sip (direkt)“, Nummer im ha-sip-Format, z. B.
   `sip:+49171…@anbieter`, und nach wie vielen Minuten.

Alternativ **Skript**: ein eigenes HA-Skript, das die Variablen `nachricht`,
`prioritaet`, `person`, `geplant` und `medikamente` erhält.

## WhatsApp

Mit der Integration [ha-whatsapp](https://github.com/FaserF/ha-whatsapp)
(`whatsapp.send_message`) erinnert die App zusätzlich per WhatsApp.
**Einstellen → WhatsApp:**

- **Meine Nummer** und **WhatsApp an mich** – mit der ersten oder ab der
  kritischen Erinnerung.
- **Kontakte per WhatsApp** – bekommen bei Stufe 5 eine Nachricht und später
  Bescheid, ob bestätigt oder verpasst.
- Nummern international, z. B. `+49171…`. Bei mehreren WhatsApp-Konten wird
  das Konto gewählt.

Bestätigt wird mit der Antwort **genommen** (auch „erledigt“), verschoben mit
**später**. Ausgewertet werden nur kurze Antworten (bis drei Wörter) von
Nummern, die in den letzten 4 Stunden zu dieser Einnahme erinnert wurden.
Knöpfe statt Antwort-Text sind möglich, zeigt aber nicht jede WhatsApp-Version.

Ist die Integration mit dem eigenen WhatsApp-Konto verknüpft, sind
Nachrichten „an dich selbst“ stumm – dann WhatsApp nur für Kontakte nutzen
oder der Integration eine eigene Nummer geben.

## Arztbesuch per Standort

Hat ein Arzt eine **Zone der Praxis**, prüft das Add-on jede Minute den Zustand
der `person`-Entität des Profils. Steht er mindestens 2 Minuten auf dem Namen
dieser Zone, gilt die Versichertenkarte für das laufende Quartal als
eingelesen. Teilen sich mehrere Ärzte eine Zone (Ärztehaus), fragt eine
Mitteilung, bei wem man war. Dafür braucht es eine Zone (Einstellungen → Bereiche, Labels &
Zonen → Zonen; kleiner Radius, z. B. 50 m), die eigene Person unter
**Einstellen → Mitteilungen** und genaue Standortdaten der Companion-App
(Standortfreigabe „Immer“, „Genauer Standort“ an).

## Mehrere Personen und Master

- Jedes **Profil** gehört zu genau einem Home-Assistant-Benutzer (erkannt am
  angemeldeten Benutzer, der über Ingress mitgeliefert wird). Wer die App
  öffnet, sieht nur sein eigenes Profil. Jede Person braucht dafür einen
  eigenen HA-Benutzer (Einstellungen → Personen).
- **Master** ist der **Eigentümer** der HA-Installation. Er sieht oben
  „👑 Ansicht von“ und kann jedes Profil öffnen und ändern. Lässt sich der
  Eigentümer nicht ermitteln, ist das zuerst angelegte Profil Master.
- **Freigaben:** Jede Person kann ihre Medikation anderen Profilen freigeben
  (nur ansehen / Einnahmen bestätigen / bearbeiten). Der Server prüft das bei
  jeder Anfrage; Einstellungen und Freigaben ändert nur der Besitzer (oder der
  Master).

## Sensoren

Je Person (`<person>` = Profilname in Kleinbuchstaben, z. B. `erika`):

| Entität | Inhalt |
|---|---|
| `sensor.medikamente_<person>_naechste_einnahme` | Zeitpunkt der nächsten Einnahme, Attribut `medikamente` |
| `sensor.medikamente_<person>_gehtempo` | Gehgeschwindigkeit heute (Median, Apple Health), Attribute `schritte_heute`, `schrittlaenge_cm`, `doppelstandphase_prozent` |
| `sensor.medikamente_<person>_naechster_arzttermin` | Zeitpunkt des nächsten Arzttermins, Attribute `arzt`, `titel`, `ort`, `anzeige` |
| `sensor.medikamente_<person>_offen` | Anzahl fälliger, unbestätigter Einnahmen, Attribute `seit`, `stufe` |
| `sensor.medikamente_<person>_essen` | `möglich` / `nicht essen`, Attribute `bis`, `voraussichtlich`, `sperrzeiten`, `essfenster` (z. B. `16:30–19:00`), `sperrzeiten_liste` / `essfenster_liste` (je `von`/`bis` als Zeitstempel), `naechstes_essfenster` – nach tatsächlichen Einnahmezeiten und Mahlzeiten |
| `sensor.medikamente_<person>_heute` | heute genommen, Attribute `geplant`, `ausgelassen`, `verpasst` |
| `sensor.medikament_<person>_<medikament>_vorrat` | Vorrat je Medikament, Attribute `reichweite_tage`, `leer_am` |
| `sensor.medikamente_<person>_beweglichkeit` | letzter Tagebuch-Zustand (`on`, `off`, `dyskinesie`, `schlaf`) |
| `sensor.medikamente_<person>_stuerze` | Stürze der letzten 30 Tage, Attribute `letzter`, `letzter_umstand`, `letzte_verletzung` |

Die Sensoren werden vom Add-on gesetzt und nach einem Neustart von Home
Assistant nach spätestens 5 Minuten wiederhergestellt.

## Ereignisse

`medikamente_erinnerung` (mit `stufe`), `medikamente_genommen`,
`medikamente_ausgelassen`, `medikamente_verpasst`,
`medikamente_vorrat_niedrig`, `medikamente_tagebuch` (bei Stürzen mit `zustand: sturz`,
`umstand`, `verletzung`, `verletzung_kurz`), `medikamente_schlaf`,
`medikamente_gegessen` (mit `zeit` und `verschoben`), `medikamente_zeit_korrigiert`,
`medikamente_arzttermin` (mit `art` vorabend/vorher, `beginn`, `arzt`, `ort`) –
jeweils mit `person`. Beispiel: bei Stufe 3 zusätzlich das Licht blinken
lassen.

```yaml
triggers:
  - trigger: event
    event_type: medikamente_erinnerung
    event_data:
      stufe: 3
actions:
  - action: light.turn_on
    target:
      entity_id: light.wohnzimmer
    data:
      flash: long
```

## Befehle per `hassio.addon_stdin`

Damit lässt sich die Einnahme per Taster, NFC-Tag oder Sprachbefehl bestätigen:

```yaml
action: hassio.addon_stdin
data:
  addon: <slug>_medikamente    # steht auf der Info-Seite des Add-ons
  input:
    aktion: genommen           # alles Fällige (und die nächsten 30 Min.)
    person: Erika              # Profilname; bei nur einem Profil entbehrlich
```

Weitere Befehle:

```yaml
input: {aktion: spaeter, person: Erika}
input: {aktion: ausgelassen, person: Erika, geplant: "2026-11-28T08:00"}
input: {aktion: gegessen, person: Erika}       # außer der Reihe gegessen; optional zeit: "2026-12-03T19:25"
input: {aktion: tagebuch, person: Erika, zustand: off, notiz: "Treppe schwer"}
# zustand: on | off | dyskinesie | eingeschlafen | aufgewacht
```

## Beispiel: Kachel „Essen“ im Dashboard

Eine Kachel, die grün ist, solange gegessen werden darf, und rot, wenn nicht:

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: sensor.medikamente_erika_essen
    name: Essen möglich
    color: green
    visibility:
      - condition: state
        entity: sensor.medikamente_erika_essen
        state: möglich
  - type: tile
    entity: sensor.medikamente_erika_essen
    name: Jetzt nichts essen
    color: red
    visibility:
      - condition: state
        entity: sensor.medikamente_erika_essen
        state: nicht essen
```

## Datenschutz

Alle Daten liegen **lokal** in Home Assistant. Nach außen geht nur, was du
einrichtest:

| Was | Wohin |
|---|---|
| Mitteilungen | über die Companion-App und deren Push-Dienst (Apple/Google) an dein Handy |
| E-Mails (Plan, Bericht, Rezeptanforderungen) | über deinen Mailserver an die eingetragenen Empfänger |
| WhatsApp | über die Integration ha-whatsapp |
| Durchsage, Anruf | Text an den gewählten TTS-Dienst, Anruf über deine Telefonanlage |
| „Beipackzettel suchen“ | öffnet die Website der Apotheken Umschau im Browser |

**Bleibt lokal:** Kamerabild und Fotos beim Scannen (der Code wird im Browser
gelesen, die Texterkennung läuft im Add-on), Fotos der Tabletten, Tagebuch,
alle Auswertungen. Es gibt keine Statistik, kein Tracking und keine
Verbindung zum Entwickler.

## Daten und Sicherung

- Datenbank: `/data/medikamente.db` (SQLite), Fotos: `/data/fotos/`.
- Beides ist in den **Sicherungen** von Home Assistant enthalten (Sicherung
  mit dem Add-on „Medikamente“).
- **Einstellen → Daten zurücksetzen** löscht den Verlauf oder alles des
  eigenen Profils (Bestätigung mit „LÖSCHEN“).

## Fehlersuche

| Problem | Prüfen |
|---|---|
| Keine Erinnerung | **Einstellen → Mitteilungen**: Handy gewählt? **Bericht → Erinnerungen testen → Push**. Protokoll des Add-ons (Reiter „Protokoll“) |
| Erinnerung ohne Ton | Ton der ersten Erinnerung, iPhone-Einstellung „Töne“ für Home Assistant |
| Watch bleibt stumm | iPhone gesperrt? „iPhone spiegeln“ in der Watch-App |
| Kein kritischer Alarm | „Kritische Hinweise“ für Home Assistant |
| Tippen auf die Mitteilung öffnet nicht die App | Add-on in der Seitenleiste anzeigen |
| Keine Durchsage | TTS-Entität und Lautsprecher gewählt? „Nur zu Hause“ und `person`-Entität |
| Kein Anruf | `ha_sip_addon` korrekt? ha-sip läuft? Nummer im Format `sip:…` |
| Mail schlägt fehl | **Einstellen → E-Mail-Versand → Testen** zeigt den Grund |
| Kamera öffnet nicht | Kamera-Erlaubnis für die Companion-App bzw. den Browser; sonst „Foto“ oder PZN eintippen |
| Code auf dem Plan fehlt | Nachname und Geburtsdatum im Profil |
| QR-Code auf dem Plan fehlt | externe oder interne URL in den HA-Netzwerkeinstellungen |

Mehr Details im Protokoll mit `log_level: debug`.

## Lizenz

[MIT-Lizenz](https://github.com/PWolters/ha-addons/blob/main/LICENSE) ·
© 2026 Peter Wolters. Verwendete Fremdsoftware und deren Lizenzen:
[THIRD_PARTY.md](https://github.com/PWolters/ha-addons/blob/main/medikamente/THIRD_PARTY.md).

---

Gefällt dir das Add-on? Über ein Bier freue ich mich: [![Buy me a beer](https://img.buymeacoffee.com/button-api/?text=Buy%20me%20a%20beer&emoji=%F0%9F%8D%BA&slug=don_pedrito&button_colour=FFDD00&font_colour=000000&font_family=Cookie&outline_colour=000000&coffee_colour=ffffff)](https://www.buymeacoffee.com/don_pedrito)


## Empfang für Apple Health (Port 8098)

Das Add-on öffnet Port **8098** nur für Health Auto Export: `POST /api/health`
mit `Authorization: Bearer <Schlüssel>`. Jede Person hat einen eigenen
Schlüssel (Tagebuch → Bewegung & Medikation); ohne gültigen Schlüssel gibt es
nichts – keine Weboberfläche, keine anderen Daten. Wer den Port nicht braucht,
schaltet ihn in der Add-on-Konfiguration unter **Netzwerk** ab. Von unterwegs
geht es nur über VPN oder einen eigenen Reverse-Proxy mit HTTPS – den Port
bitte nicht ungeschützt ins Internet stellen.
