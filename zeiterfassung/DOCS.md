# Zeiterfassung

Arbeitszeiterfassung für Vereine und kleine Betriebe: Minijobber, Übungsleiter,
Ehrenamtliche und Angestellte stempeln am Tablet, mit NFC-Chip, am Handy oder im
Browser. Die Leitung sieht alle Zeiten, genehmigt Anträge und erstellt den
Monatsbericht.

> Version 0.1 ist für den Testbetrieb gedacht. Bitte einen Monat parallel zur
> bisherigen Erfassung laufen lassen und die Ergebnisse vergleichen.

## Erste Schritte

1. App installieren, in der Konfiguration **Name** und **Bundesland** eintragen, starten.
2. Als **Administrator** von Home Assistant die Seite „Zeiterfassung“ öffnen und
   „Leitung übernehmen“ wählen.
3. Unter **Personen** jemanden anlegen. Danach fragt die App nach der Regelung:
   Art, Stundensatz, Soll-Stunden und Urlaubstage.
4. Bei der Person den **Zugang** einrichten: PIN, Handy-Link oder NFC-Chip.
5. Unter **Verwaltung → Terminals** das Tablet koppeln.

## Stempeln

| Weg | Einrichtung |
|---|---|
| Tablet mit PIN | Terminal koppeln und den Link auf dem Tablet öffnen |
| NFC am Tablet | USB-Leser, der sich wie eine Tastatur verhält, oder das eingebaute NFC eines Android-Tablets (Chrome, nur über `https`) |
| NFC-Leser an Home Assistant | z. B. ein ESPHome-Leser, der `tag_scanned` auslöst. Einmal vorhalten stempelt Kommen, Gehen oder das Ende der Pause |
| Handy | Persönlichen Link als QR-Code scannen und zum Home-Bildschirm hinzufügen |
| Browser | Seite „Zeiterfassung“ in Home Assistant; dazu bei der Person den HA-Benutzer auswählen |

**Chip anlernen:** bei der Person „Anlernen“ drücken und den Chip innerhalb von
90 Sekunden vorhalten. Gelesen wird die Seriennummer. Sie lässt sich mit
Aufwand kopieren, der Chip ist also kein sicherer Ausweis.

## Handy und Tablet erreichbar machen

Das Portal läuft auf Port **8098** und ist von der Leitungsansicht getrennt:
Dort gibt es nur die eigenen Daten und das Terminal, nie die Verwaltung.

- **Nur im WLAN:** nichts weiter nötig. Links zeigen auf die IP von Home Assistant.
  Die Verbindung ist dann unverschlüsselt.
- **Unterwegs oder mit `https`:** einen Reverse Proxy davorsetzen und dessen
  Adresse als **Adresse des Portals** eintragen. Beispiel für nginx:

```nginx
server {
    listen 443 ssl;
    server_name zeit.example.de;
    ssl_certificate     /etc/letsencrypt/live/zeit.example.de/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/zeit.example.de/privkey.pem;

    location / {
        proxy_pass http://IP-VON-HOME-ASSISTANT:8098;
        proxy_set_header Host $host;
    }
}
```

Links erst **nach** dem Eintragen der Adresse erstellen. Ein persönlicher Link
gilt wie ein Schlüssel. Geht ein Handy verloren, bei der Person „Sperren“ drücken.

## So wird gerechnet

- **Regelungen** gelten ab einem Datum. Bei neuem Stundensatz oder Soll eine neue
  Regelung anlegen und nicht die alte ändern.
- **Soll je Wochentag:** jeder Tag zählt mit seinen Stunden. **Soll im Monat:** der
  Monat zählt am Ende als Ganzes, bei Ein- oder Austritt anteilig nach Kalendertagen.
- **Gutschrift** für Urlaub, Krankheit und Feiertage gibt es in Höhe der Stunden, die
  für den Wochentag hinterlegt sind, höchstens bis zum Soll des Tages. Ohne Soll gibt
  es keine Gutschrift.
- **Überstundenkonto:** Der laufende Monat zählt bis gestern. Startguthaben, Auszahlungen
  und Resturlaub aus dem Vorjahr werden als Kontobuchung eingetragen.
- **Freizeitausgleich** bringt keine Gutschrift und baut damit das Konto ab.
  **Unbezahlt frei** senkt das Soll.
- **Schichten über Mitternacht** zählen vollständig zum Starttag.
- **Gehen vergessen:** Eine offene Buchung zählt nach der eingestellten längsten Schicht
  nicht mehr, bis jemand das Ende nachträgt. Die App erfindet keine Zeiten.
- **Pausen** werden nicht automatisch abgezogen. Bei Minijobbern und Angestellten weist die
  App auf fehlende Pausen (30 min ab mehr als 6 Std., 45 min ab mehr als 9 Std.) und auf
  Tage über 10 Stunden hin.
- **Vergütung** = (gearbeitete Zeit + Gutschrift) × Stundensatz, brutto. Zuschläge, Abgaben und
  die Sechs-Wochen-Grenze bei Krankheit berücksichtigt die App nicht.

## Grenzwerte

Hinterlegt sind Minijob-Grenze, Mindestlohn, Übungsleiter- und Ehrenamtsfreibetrag für 2026 und
2027. Sie stehen unter **Verwaltung → Grenzwerte** und sollten jedes Jahr geprüft werden. Die App
kennt nur die hier erfassten Beträge, keine anderen Beschäftigungen. Je Zeitraum hat eine Person
eine Art; eine Mischung aus Minijob und Übungsleiterfreibetrag rechnet sie nicht aus.

## Korrekturen und Abschluss

Mitarbeiter ändern nichts direkt, sondern stellen einen Antrag mit Grund. Jede Änderung steht mit
altem und neuem Wert im Änderungsprotokoll. Es lässt sich in der App nicht ändern oder löschen. Wer
vollen Zugriff auf den Server hat, kann die Datenbank trotzdem verändern.

Nach **Monat abschließen** sind Zeiten, Abwesenheiten und Regelungen dieses Monats gesperrt. Das
Öffnen braucht einen Grund und steht im Protokoll.

## Datenschutz

- Die Daten liegen in der Datenbank der App (`/data/zeiterfassung.db`) und in jedem Backup von
  Home Assistant. Backups an externen Orten sollten verschlüsselt sein.
- An Home Assistant geht nur `sensor.zeiterfassung_anwesend` mit der Anzahl, ohne Namen.
- Es gibt keine Standorterfassung.
- Eine automatische Löschung nach Ablauf der Aufbewahrungsfrist gibt es noch nicht.
- Vor dem Echtbetrieb sollten die Beteiligten informiert, die Verarbeitung dokumentiert und die
  Aufbewahrungsfristen mit dem Steuerbüro geklärt werden.

Die App ist keine Rechts- oder Lohnberatung und ersetzt keine Lohnabrechnung.
