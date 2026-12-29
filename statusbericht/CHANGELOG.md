# Changelog

## 1.9.0
- Neu: Karte „Unbekannte Orte“ – findet im gewählten Zeitraum alle Orte ohne HA-Zone (mit Dauer, Personen, Kartenlink, Hinweis auf benachbarte Zonen) und legt sie per Knopf als Zonen an
- Neue Zonen heißen „Neu: …“ und haben das Symbol `mdi:map-marker-question`, damit sie sich leicht finden und umbenennen lassen; Radius wählbar (50–250 m); bereits angelegte werden nicht erneut vorgeschlagen
- Zugriff auf die WebSocket-API von Home Assistant (Zonen lassen sich nicht über die REST-API anlegen)

## 1.8.1
- Behoben: Leeres Kästchen „☐“ vor Ortsnamen – Zeichen, die die PDF-Schrift nicht kennt (z. B. 📍 vor Zonennamen), werden jetzt weggelassen; gilt auch für Personennamen
- Behoben: Orte, die keine HA-Zone sind oder deren Zonenname ein Symbol enthält, waren in „Längste Aufenthalte“ nicht verlinkt – sie bekommen jetzt einen Kartenpunkt aus den GPS-Daten des Aufenthalts
- Benannte Orte ohne HA-Zone öffnen den Kartenpunkt statt einer Route; Routen nur noch für „Unterwegs“

## 1.8.0
- Neu: Stationen im PDF als Google-Maps-Links – Zonen öffnen den Kartenpunkt, „Unterwegs“ die gefahrene Route (Aufbruch → GPS-Punkte → Ankunft); anklickbar sind die blauen Ortsnamen im Tagesablauf und bei den längsten Aufenthalten sowie die Balken im Zeitstrahl, im Tages- und im Zeitraum-Bericht
- Option `karten_links` (Standard: an) – ausgeschaltet enthält das PDF keine Koordinaten

## 1.7.0
- Neu: Option `ablage_ordner` – Bericht direkt in einen Ordner unter `/share` dieses Home Assistant kopieren (z. B. `paperless/consume` für den Paperless-Eingang), ohne Umweg über SMB und das Samba-Add-on; die Datei wird erst unter `.part` geschrieben und dann umbenannt, damit Paperless keine halbe Datei liest
- „SMB prüfen“ heißt jetzt „Ablage prüfen“ und prüft je nach Einstellung den lokalen Ordner oder die SMB-Freigabe
- Verständliche Meldung für „SMB socket was closed“ (Server beendet die Verbindung sofort)

## 1.6.2
- Behoben: Das Add-on beendete sich bei „SMB prüfen“ bzw. beim Ablegen ohne Fehlermeldung. SMB läuft jetzt in einem eigenen Prozess – stürzt dort eine Bibliothek ab, bleibt das Add-on am Leben, die Oberfläche zeigt „SMB-Modul abgestürzt“ und das Protokoll den genauen Grund (inkl. C-Stack)
- Zeitlimit von 120 s je SMB-Vorgang
- Absturzdiagnose (faulthandler) auch für das Add-on selbst eingeschaltet

## 1.6.1
- Protokoll: Debug-Meldungen der SMB-Bibliotheken (z. B. „Python gssapi not available“) ausgeblendet – sie sind harmlos, die Anmeldung läuft über NTLM

## 1.6.0
- Neu: Bericht auf einer SMB-Freigabe ablegen (Windows, NAS, Samba; SMB 2/3) – neben Drucken und Mailen, beim Erstellen, in der Automation, automatisch täglich und im Archiv (Knopf „SMB“)
- Zielordner mit Platzhaltern `{jahr}` und `{monat}`; fehlende Ordner werden angelegt
- „SMB prüfen“ testet Anmeldung und Freigabe, verständliche Fehlermeldungen (falsches Passwort, Freigabe nicht gefunden, Server nicht erreichbar …)
- `hassio.addon_stdin`: `smb: true` bei „erstellen“, neue Aktion `ablegen`

## 1.5.0
- Neu: Personen direkt beim Erstellen auswählen („Wer?“) – im Bericht und in der Automation; die bisherige Auswahl heißt jetzt „Standardauswahl“ (gilt für den täglichen Bericht)
- Neu: Abschnitt „Tagesablauf“ mit genauen Uhrzeiten von–bis und Dauer je Station; beim Zeitraum-Bericht je Tag, über „genaue Uhrzeiten“ zuschaltbar
- Automationen und `hassio.addon_stdin` verstehen `personen` und `mit_zeiten`
- Mehrseitige Tagesberichte mit Seitenzahl; Blöcke einer Person bzw. eines Tages werden nicht auf zwei Seiten verteilt

## 1.4.2
- Behoben: Die Vorschau des Berichts war leer (ohne Text), weil im Container keine Schrift vorhanden war. Die Schrift (Liberation Sans) wird jetzt mitinstalliert und ins PDF eingebettet – das PDF zeigt den Text damit auf jedem Gerät und Drucker korrekt an

## 1.4.1
- Behoben: „Ansehen“ führte in der Companion-App bzw. im neuen Fenster zu „Not authorized“. Der Bericht wird jetzt in der Oberfläche angezeigt (Seitenbilder) – mit Teilen, Herunterladen und Schließen

## 1.4.0
- Neu: „Automation erstellen“ in der Weboberfläche – legt eine HA-Automation an (täglich, wöchentlich oder monatlich, Uhrzeit, drucken/mailen)
- Relative Zeiträume für Automationen: gestern, letzte 7 Tage, letzte 30 Tage, Vorwoche, Vormonat (`zeitraum` bei `hassio.addon_stdin`)

## 1.3.0
- Zeiträume auswerten: Von/Bis-Felder mit Schnellauswahl (Gestern, 7 Tage, 30 Tage, Vormonat)
- Neuer Zeitraum-Bericht: je Person eine Zeile pro Tag, längste Aufenthalte mit Gesamtdauer und Ø pro Tag
- Automationen: `von`/`bis` bei `hassio.addon_stdin`, Events enthalten `von`, `bis`, `zeitraum`

## 1.2.0
- Neue Option „Mindestaufenthalt (Minuten)“: kurze Stationen werden ausgeblendet und ihre Zeit dem umschließenden Ort (sonst dem vorherigen) zugeschlagen – im Zeitstrahl und in den Top 3

## 1.1.1
- Behoben: „HTTP 401 Unauthorized“ beim Zugriff auf Home Assistant – das Supervisor-Token wird jetzt auch aus der s6-Containerumgebung gelesen

## 1.1.0
- Bewohner werden jetzt in der Weboberfläche aus den vorhandenen Personen ausgewählt (Option `personen` entfällt)
- Feld „Absender“ akzeptiert leere Eingabe beim Speichern; klare Fehlermeldung, wenn keine gültige Absenderadresse vorhanden ist

## 1.0.0
- Erste Version: Aufenthaltsorte der Bewohner als Zeitstrahl, Top-3-Orte mit Dauer
- Druck direkt per IPP oder über einen CUPS-Server
- Versand per E-Mail (SMTP)
- Weboberfläche mit Archiv, Vorschau, Erstellen/Drucken/Mailen und Druckerprüfung
- Steuerung aus Automationen über `hassio.addon_stdin`
