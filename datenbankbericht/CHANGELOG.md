# Changelog

## 1.3.0
- Neu: Abschnitt „Verwaiste Entitäten“ – Verlauf von Entitäten, die es in HA nicht mehr gibt (gelöscht oder umbenannt), mit Zeilen und geschätzter Größe
- Neu: Die Oberfläche zeigt dafür die fertige Aktion `recorder.purge_entities` zum Kopieren (das Add-on löscht selbst nichts)
- Behoben: Diagramm und „seit … h“ mischten nach einem Datenbankwechsel (z. B. alte SQLite-Datei → MariaDB) beide Datenbanken; der Verlauf gilt jetzt je Datenbank, Läufe gegen eine beschädigte Datenbank zählen nicht mit

## 1.2.0
- Datenbank-Erkennung deutlich gründlicher: `db_url` wird jetzt auch gefunden bei `recorder: !include …`, in beliebigen YAML-Dateien des Konfigurationsordners und als Datenbank-URL in der `secrets.yaml`
- Hinweis im Bericht, wenn die SQLite-Datei seit über einem Tag nicht mehr beschrieben wird (typisch nach dem Umstieg auf MariaDB: die alte `home-assistant_v2.db` bleibt liegen)
- MariaDB-Auswertung gegen einen echten MariaDB-Server getestet

## 1.1.2
- Neu: Oberfläche listet alle Datenbankdateien im Konfigurationsordner (`*.db*`, `*corrupt*`) mit Größe, Änderungszeit und Dateikopf sowie die SQLite-Version – hilft, alte oder von HA umbenannte Dateien zu erkennen

## 1.1.1
- Datenbank-Erkennung findet `recorder: db_url` jetzt auch in Packages (`packages/**/*.yaml`), nicht nur in der `configuration.yaml`
- Oberfläche zeigt an, welche Datenbank ausgewertet wird und woher die Angabe stammt

## 1.1.0
- Neu: Integritätsprüfung (PRAGMA quick_check) bei SQLite – eine beschädigte Datenbank wird oben im PDF rot gemeldet, im Betreff der Mail markiert und in der Oberfläche angezeigt; Event `datenbankbericht_erstellt` enthält `intakt` und `zustand`
- Der Bericht entsteht jetzt auch bei beschädigter Datenbank: Jede Auswertung läuft für sich, fehlgeschlagene Teile werden im Bericht aufgeführt (vorher brach alles mit „database disk image is malformed“ ab)
- Neue Option `integritaetspruefung` (Standard: an)
- Oberfläche: Hinweis, wenn Mail aktiv, aber kein Empfänger eingetragen ist; „Noch keine Berichte“ wird links ausgerichtet

## 1.0.0
- Erste Version: tägliche Analyse der Recorder-Datenbank (SQLite oder MariaDB/MySQL) als PDF per E-Mail
- Gesamtgröße mit Veränderung zum letzten Bericht und Verlaufsdiagramm
- Tabellen mit Zeilen, Größe und Anteil; Top-Entitäten, Statistiken und Ereignistypen mit geschätzter Größe
- „Vielschreiber“: Entitäten mit mehr als einer Änderung pro Minute
- Weboberfläche zum sofortigen Erstellen, Herunterladen und erneuten Mailen
- Steuerung per `hassio.addon_stdin`, Event `datenbankbericht_erstellt`
