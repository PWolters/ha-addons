# Statusbericht

Erstellt jeden Morgen eine Statusseite über den Vortag als PDF, druckt sie aus
und verschickt sie auf Wunsch per E-Mail.

## Inhalt des Berichts

- **Wo waren die Bewohner?** – je Person ein Zeitstrahl von 0 bis 24 Uhr,
  jeder Ort (Zone) in eigener Farbe
- **Längste Aufenthalte** – je Person die drei Orte mit der größten
  Gesamtdauer („Unterwegs“ und „Unbekannt“ zählen nicht als Ort)
- **Tagesablauf** – je Person jede Station mit genauer Uhrzeit von–bis und
  Dauer (z. B. `07:40 – 08:05  Unterwegs  25 Min.`). Beim Tagesbericht
  standardmäßig an, beim Zeitraum-Bericht über „genaue Uhrzeiten“ zuschaltbar
  (dann je Tag ein Block)

Die Namen kommen aus den Anzeigenamen der `person`-Entitäten, die Orte aus
den Namen eurer Zonen.

### Google-Maps-Links

Im PDF sind die Stationen anklickbar und öffnen Google Maps:

- **Zonen** (Zuhause, Büro …) – der Kartenpunkt der Zone
- **Unterwegs** – die Route vom Aufbruchsort über die GPS-Punkte unterwegs
  (höchstens 8 Zwischenpunkte) bis zum Ankunftsort; ohne Bewegung ein Kartenpunkt

Anklickbar sind die blauen Ortsnamen im Tagesablauf und bei den längsten
Aufenthalten sowie die farbigen Balken im Zeitstrahl. Dafür liest das Add-on
zusätzlich die Positionsdaten der Personen aus dem Verlauf. Wer das nicht
möchte – das PDF enthält dann Koordinaten, z. B. beim Mailen –, schaltet
`karten_links` aus.

### Unbekannte Orte als Zonen anlegen

Die Karte **Unbekannte Orte** in der Weboberfläche sucht im Zeitraum von
„Bericht erstellen“ (und für die dort gewählten Personen) alle Orte, die noch
keine Zone in Home Assistant sind – z. B. Adressen, die ein Tracker liefert.
Zu jedem Ort zeigt sie die Aufenthaltsdauer, wer dort war, einen Kartenlink und
einen Hinweis, wenn er direkt neben einer vorhandenen Zone liegt (dann nicht
vorausgewählt).

Mit **Als Zonen anlegen** entstehen echte HA-Zonen mit dem gewählten Radius.
Zur Kennzeichnung heißen sie „Neu: …“ (in der Liste änderbar) und haben das
Symbol `mdi:map-marker-question`. Umbenennen unter Einstellungen → Bereiche,
Labels & Zonen → Zonen. Orte, zu denen es schon eine „Neu: …“-Zone gibt,
werden nicht noch einmal vorgeschlagen.

## Zeiträume

In der Weboberfläche lassen sich mit **Von** und **Bis** auch mehrere Tage
auswerten (Schnellauswahl: Gestern, Letzte 7 Tage, Letzte 30 Tage, Vormonat;
höchstens 366 Tage, spätestens bis gestern). Der Zeitraum-Bericht zeigt je
Person eine Zeile pro Tag (Wochenenden fett) und darunter die längsten
Aufenthalte im ganzen Zeitraum mit Gesamtdauer und Durchschnitt pro Tag.

**Wichtig:** Home Assistant hebt den Verlauf standardmäßig nur 10 Tage auf
(`recorder: purge_keep_days`). Für ältere Tage gibt es keine Daten – sie
erscheinen als „Unbekannt“. Wer längere Zeiträume auswerten möchte, erhöht
den Wert in der `configuration.yaml`, z. B.:

```yaml
recorder:
  purge_keep_days: 90
```

## Konfiguration

| Option | Bedeutung |
|---|---|
| `uhrzeit` | Wann der Bericht für den Vortag erstellt wird, z. B. `05:30` |
| `karten_links` | Orte und Strecken im Bericht als Google-Maps-Links (Standard: an) |
| `mindestdauer_minuten` | Kürzere Stationen ausblenden: Zeit geht an den umschließenden Ort, sonst an den vorherigen. `0` = aus |
| `farben` | Eigene Farben, z. B. `ort: Büro`, `farbe: "#1565c0"` |
| `drucken` | Automatisch drucken |
| `druckmodus` | `ipp` = direkt an den Drucker, `cups` = über CUPS-Server |
| `drucker_uri` | Für `ipp`, z. B. `ipp://192.168.1.50/ipp/print` |
| `cups_server` / `cups_drucker` | Für `cups`, z. B. `192.168.1.10:631` / `LaserJet` |
| `mail` | Automatisch per E-Mail verschicken |
| `mail_empfaenger` | Liste der Empfänger |
| `smtp_*` | Zugangsdaten des Mailservers |
| `absender` | Absenderadresse – Pflicht, wenn der SMTP-Benutzer keine E-Mail-Adresse ist |
| `smb` | Bericht automatisch auf eine SMB-Freigabe kopieren |
| `smb_server` / `smb_freigabe` | z. B. `nas.local` / `daten` |
| `smb_ordner` | Unterordner, optional, mit `{jahr}` und `{monat}`, z. B. `Statusberichte/{jahr}/{monat}` |
| `smb_benutzer` / `smb_passwort` | Zugangsdaten, bei Domänen `DOMÄNE\benutzer` |
| `smb_port` | Standard `445` |
| `aufbewahrung_tage` | Ältere Berichte löschen, `0` = nie |

### Personen

Unter **Bericht erstellen** und **Automation erstellen** wählst du bei
**Wer?** direkt aus, welche Personen im Bericht erscheinen.

Die **Standardauswahl** gilt für den eingebauten täglichen Bericht und ist
oben vorausgewählt. Sind dort alle angehakt, kommen neu angelegte Personen
automatisch dazu.

### Drucker

Im Modus `ipp` wird das PDF direkt an den Drucker geschickt. Mit
**Drucker prüfen** in der Weboberfläche siehst du, ob der Drucker PDF annimmt.
Falls nicht, einen CUPS-Server verwenden (Modus `cups`).

### Ablage auf diesem Home Assistant

Liegt das Ziel auf demselben Home Assistant – etwa der Eingangsordner von
Paperless-ngx unter `\\<HA>\share\paperless\consume` –, braucht es kein SMB:
`ablage_ordner: paperless/consume` eintragen (Pfad unterhalb von `/share`).
Dann kopiert das Add-on direkt dorthin; die SMB-Angaben werden nicht genutzt.
Eingeschaltet wird die Ablage wie bisher mit `smb: true`.

### SMB-Freigabe

Neben Drucken und Mailen kann der Bericht auf eine Windows-Freigabe, ein NAS
oder einen Samba-Server kopiert werden (SMB 2/3). Fehlende Unterordner legt das
Add-on an; ein Bericht mit gleichem Namen wird überschrieben. Mit
**SMB prüfen** in der Weboberfläche testest du Anmeldung und Freigabe.

In der Weboberfläche gibt es dafür „auf SMB ablegen“ beim Erstellen und in der
Automation sowie den Knopf **SMB** im Archiv.

## Ablage

Die Berichte liegen unter `/share/statusbericht/` (über die Samba-Freigabe
`share` erreichbar) als `statusbericht_JJJJ-MM-TT.pdf` bzw. für Zeiträume als
`statusbericht_JJJJ-MM-TT_bis_JJJJ-MM-TT.pdf`.

## Weboberfläche

In der Seitenleiste unter **Statusbericht**: Bericht für ein beliebiges Datum
erstellen, Archiv ansehen, erneut drucken oder mailen, Drucker prüfen.

## Automation erstellen

In der Weboberfläche unter **Automation erstellen** Zeitraum, Rhythmus
(täglich, wöchentlich an einem Wochentag, monatlich an einem Tag 1–28),
Uhrzeit und drucken/mailen wählen. Das Add-on legt die Automation direkt in
Home Assistant an; danach findest du sie unter Einstellungen → Automationen
und kannst sie dort wie jede andere bearbeiten oder löschen.

Die Zeiträume sind relativ und werden beim Ausführen berechnet:

| Zeitraum | Bedeutung |
|---|---|
| `gestern` | der Vortag |
| `letzte_7_tage` | die 7 Tage bis gestern |
| `letzte_30_tage` | die 30 Tage bis gestern |
| `vorwoche` | Montag bis Sonntag der vergangenen Woche |
| `vormonat` | der ganze vergangene Kalendermonat |

Hinweis: Der eingebaute tägliche Bericht (Option `uhrzeit`) läuft zusätzlich.

## Aus Automationen steuern

Den Add-on-Slug findest du in der Adresszeile der Add-on-Seite
(z. B. `a1b2c3d4_statusbericht` oder `local_statusbericht`).

```yaml
action: hassio.addon_stdin
data:
  addon: local_statusbericht
  input:
    aktion: erstellen        # erstellen | drucken | mailen | ablegen
    datum: "2026-11-26"      # optional, Standard = gestern
    # oder ein relativer Zeitraum (siehe oben):
    # zeitraum: vormonat
    # oder ein fester Zeitraum statt datum:
    # von: "2026-11-01"
    # bis: "2026-11-30"
    drucken: true            # optional, nur bei "erstellen"
    mailen: false            # optional, nur bei "erstellen"
    personen:                # optional, sonst Standardauswahl
      - person.peter
      - person.sohn
    mit_zeiten: true         # optional: Tagesablauf mit genauen Uhrzeiten
    smb: true                # optional, nur bei "erstellen": auf SMB ablegen
```

Mit `aktion: ablegen` wird ein bereits erstellter Bericht auf die
SMB-Freigabe kopiert.

## Events

Nach jedem Lauf löst das Add-on in Home Assistant ein Event aus:

- `statusbericht_fertig` – mit `von`, `bis`, `zeitraum`, `datei`, `gedruckt`, `gemailt`, `abgelegt` (und `smb_ziel`)
- `statusbericht_fehler` – zusätzlich mit `fehler` (Liste)

Beispiel für eine Benachrichtigung bei Fehlern:

```yaml
triggers:
  - trigger: event
    event_type: statusbericht_fehler
actions:
  - action: notify.notify
    data:
      title: Statusbericht fehlgeschlagen
      message: "{{ trigger.event.data.fehler | join(', ') }}"
```

---

Gefällt dir das Add-on? Über ein Bier freue ich mich: [![Buy me a beer](https://img.buymeacoffee.com/button-api/?text=Buy%20me%20a%20beer&emoji=%F0%9F%8D%BA&slug=don_pedrito&button_colour=FFDD00&font_colour=000000&font_family=Cookie&outline_colour=000000&coffee_colour=ffffff)](https://www.buymeacoffee.com/don_pedrito)
