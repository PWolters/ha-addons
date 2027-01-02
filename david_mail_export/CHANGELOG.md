# Changelog

## 0.2.1
- Verschieben: Speichert David Betreff, Namen oder Dateinamen in der Kopie nur anders ab (z. B. ® oder Umlaute), gilt sie jetzt als gleich. Text und Anhänge müssen weiterhin übereinstimmen
- Weicht eine Kopie wirklich ab, nennt die Meldung die genaue Stelle

## 0.2.0
- Neu bei `nach_export`: `verschieben` legt exportierte Mails in einen anderen David-Ordner (`ziel_ordner`, auf Wunsch mit eigenem Login `ziel_benutzer`/`ziel_passwort`). Das Original wird erst entfernt, wenn die Kopie dort nachweislich angekommen ist

## 0.1.1
- Statusseite verwechselt Ordner und Paperless nicht mehr, wenn der Ordner „paperless“ heißt
- Verständliche Meldung, wenn der Name des Paperless-Servers nicht gefunden wird

## 0.1.0
- Erste Version: überwacht einen oder mehrere David-Ordner per IMAP und legt jede E-Mail (Kopf, Text, PDF-Anhänge) als eine PDF in Paperless-ngx ab
- Original-Mail wird auf Wunsch in die PDF eingebettet
- Löschen in David erst, wenn Paperless die Ablage bestätigt hat
