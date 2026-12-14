# Changelog

## 1.0.0
- Erste Version: tägliche Analyse der Recorder-Datenbank (SQLite oder MariaDB/MySQL) als PDF per E-Mail
- Gesamtgröße mit Veränderung zum letzten Bericht und Verlaufsdiagramm
- Tabellen mit Zeilen, Größe und Anteil; Top-Entitäten, Statistiken und Ereignistypen mit geschätzter Größe
- „Vielschreiber“: Entitäten mit mehr als einer Änderung pro Minute
- Weboberfläche zum sofortigen Erstellen, Herunterladen und erneuten Mailen
- Steuerung per `hassio.addon_stdin`, Event `datenbankbericht_erstellt`
