# Datenbankbericht

Analysiert jeden Morgen die Recorder-Datenbank von Home Assistant und
verschickt das Ergebnis als PDF per E-Mail: Welche Tabellen, Entitäten,
Statistiken und Ereignistypen belegen den meisten Platz – und wie wächst die
Datenbank?

## Inhalt des Berichts

- **Kennzahlen** – Gesamtgröße mit Veränderung seit dem letzten Bericht,
  Anzahl Zustände (davon neu in 24 h), Statistikzeilen, Ereignisse und wie
  weit der Verlauf zurückreicht
- **Größe der Datenbank** – Verlauf der letzten Tage als Diagramm (ab dem
  zweiten Bericht)
- **Tabellen** – Zeilen, Größe inkl. Indizes und Anteil
- **Entitäten** – die größten mit Zeilen, neuen Zeilen in 24 h, geschätzter
  Größe und Anteil; Anzeigenamen kommen aus Home Assistant
- **Verwaiste Entitäten** – Verlauf von Entitäten, die es in HA nicht mehr
  gibt; die Oberfläche zeigt die fertige Aktion `recorder.purge_entities` zum
  Löschen (ausführen unter Entwicklerwerkzeuge → Aktionen)
- **Vielschreiber** – Entitäten mit mehr als einer Änderung pro Minute:
  Kandidaten für `recorder: exclude` oder ein selteneres Abfrageintervall
- **Statistiken** – Stunden- und 5-Minuten-Werte je Statistik
- **Ereignistypen** – Anzahl gesamt und in 24 h

Die Größen je Entität, Statistik und Ereignistyp sind Schätzungen: Der Platz
einer Tabelle wird nach Zeilenzahl (bei Attributen nach deren Länge) verteilt.
Die Tabellengrößen selbst sind exakt.

## Datenbank

| Fall | Was tun |
|---|---|
| Standard (SQLite) | nichts – `home-assistant_v2.db` im Konfigurationsordner wird automatisch gefunden |
| `recorder: db_url:` in der `configuration.yaml`, einem Package, einer per `!include` eingebundenen Datei oder als URL in der `secrets.yaml` | nichts – die URL wird gefunden, auch mit `!secret` |
| Sonst | `db_url` in den Optionen setzen, z. B. `mysql://benutzer:passwort@core-mariadb/homeassistant` |

Unterstützt werden SQLite und MariaDB/MySQL. Die Datenbank wird nur gelesen
(SQLite schreibgeschützt geöffnet); für MariaDB genügt ein Benutzer mit
SELECT-Rechten. Der Konfigurationsordner wird mit Schreibrecht eingebunden,
weil SQLite im WAL-Modus auch beim reinen Lesen die `-shm`-Datei braucht.

Bei großen Datenbanken (mehrere GB) dauert die Analyse einige Minuten – die
Uhrzeit daher in eine ruhige Zeit legen und nicht auf die nächtliche
Recorder-Bereinigung um 04:12 Uhr.

## Konfiguration

| Option | Bedeutung |
|---|---|
| `uhrzeit` | Wann der Bericht täglich erstellt wird, z. B. `06:00` |
| `db_url` | Leer = automatisch (siehe oben) |
| `integritaetspruefung` | SQLite vor der Auswertung auf Beschädigungen prüfen |
| `top_anzahl` | Wie viele Entitäten und Statistiken aufgelistet werden |
| `verlauf_tage` | Zeitraum des Größen-Diagramms |
| `mail` | Automatisch per E-Mail verschicken |
| `mail_empfaenger` | Liste der Empfänger |
| `smtp_*` | Zugangsdaten des Mailservers |
| `absender` | Absenderadresse – Pflicht, wenn der SMTP-Benutzer keine E-Mail-Adresse ist |
| `aufbewahrung_tage` | Ältere Berichte löschen, `0` = nie |

Die Berichte liegen unter `/share/datenbankbericht/`.

## Alte SQLite-Datei nach Umstieg auf MariaDB

Nach dem Wechsel auf MariaDB bleibt die alte `home-assistant_v2.db` liegen.
Findet das Add-on keine `db_url`, wertet es diese Datei aus und meldet, dass
sie seit Langem nicht mehr beschrieben wird. Dann die URL in der Option
`db_url` eintragen. Die alte Datei (samt `-wal`/`-shm`) kann gelöscht werden,
wenn ihr Verlauf nicht mehr gebraucht wird.

## Beschädigte Datenbank

Meldet der Bericht **„Die Datenbank ist beschädigt“** (bzw. SQLite
„database disk image is malformed“), lässt sich die SQLite-Datei meist mit
`.recover` retten. Im Terminal-Add-on (SSH & Web Terminal, dort ist `sqlite3`
enthalten):

```bash
ha core stop
cd /config
cp home-assistant_v2.db home-assistant_v2.db.defekt          # Sicherung
sqlite3 home-assistant_v2.db ".recover" | sqlite3 home-assistant_v2.repariert.db
sqlite3 home-assistant_v2.repariert.db "PRAGMA integrity_check;"   # muss "ok" ausgeben
mv home-assistant_v2.repariert.db home-assistant_v2.db
rm -f home-assistant_v2.db-wal home-assistant_v2.db-shm
ha core start
```

Vor `.recover` müssen HA gestoppt und `home-assistant_v2.db-wal` verschwunden
sein (HA schreibt sie beim Stoppen zurück). Liefert `integrity_check` danach
nicht `ok` oder startet HA nicht sauber, bleibt als letzter Weg: Datei
umbenennen, HA legt eine neue an – Verlauf und Langzeitstatistiken
(Energie-Dashboard!) gehen dabei verloren. Die Sicherung `.defekt` erst
löschen, wenn alles läuft.

## Weboberfläche

In der Seitenleiste unter **Datenbankbericht**: Bericht sofort erstellen
(optional mailen), frühere Berichte herunterladen oder erneut mailen.

## Automationen

Bericht aus einer Automation heraus erstellen:

```yaml
action: hassio.addon_stdin
data:
  addon: <slug>_datenbankbericht
  input:
    aktion: erstellen
    mailen: true
```

Den Slug zeigt die Adresszeile auf der Add-on-Seite. `aktion: mailen`
verschickt den neuesten Bericht erneut.

Nach jedem Bericht feuert das Event `datenbankbericht_erstellt` mit `datei`,
`gesamt_bytes` und `gemailt` – z. B. für eine Warnung, wenn die Datenbank eine
bestimmte Größe überschreitet.
