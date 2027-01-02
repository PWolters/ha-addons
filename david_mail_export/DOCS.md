# David Mail-Export

Überwacht Ordner in **Tobit David** und legt jede E-Mail als **eine PDF** in **Paperless-ngx** ab:
zuerst Kopf (Von, An, Cc, Datum, Betreff, Anhangsliste) und Text, dahinter die PDF-Anhänge.

## Voraussetzungen

- David mit eingeschaltetem **Mail Access Server** (IMAP) und einem Login (Alias) für den Ordner
- **Paperless-ngx** mit API-Token (in Paperless: Benutzermenü → Mein Profil → API-Token)
- **Gotenberg**, zum Beispiel aus der App „Tika-Gotenberg“ von Benoit Anastay

Ein IMAP-Proxy wegen des `CHARSET`-Fehlers in David ist für diese App nicht nötig.

## Einrichten

1. Eine vorhandene Mail-Regel in Paperless für denselben Ordner **abschalten**.
2. Optionen ausfüllen, bei `ordner` zum Beispiel:

   ```yaml
   - name: Rechnungen
     benutzer: paperless
     passwort: "geheim"
     tags: "E-Mail, Rechnung"
   ```

3. App starten und ins Protokoll schauen. Dort steht, welche Ordner David für den Login anbietet.
4. Erst wenn die Ergebnisse passen, `nach_export` auf `loeschen` oder `verschieben` stellen.

Zeigt der Login direkt auf den gewünschten David-Ordner, bleibt `imap_ordner` leer (dann `INBOX`).

## Optionen

| Option | Bedeutung |
|---|---|
| `david_server`, `david_port` | Adresse und IMAP-Port des David-Servers |
| `david_verschluesselung` | `keine`, `starttls` oder `ssl` |
| `zertifikat_pruefen` | ausschalten bei selbst signiertem Zertifikat |
| `ordner` | Liste: `name` (frei wählbar, eindeutig), `benutzer`, `passwort`; optional `imap_ordner`, `tags` (durch Komma getrennt), `dokumenttyp`, `korrespondent`, `ziel_ordner`, `ziel_benutzer`, `ziel_passwort`. Fehlende Tags usw. werden in Paperless angelegt |
| `intervall_sekunden` | Abstand der Prüfungen |
| `nach_export` | `behalten`, `loeschen` oder `verschieben` |
| `nur_ab` | nur Mails ab diesem Tag, `JJJJ-MM-TT`; leer = alle vorhandenen |
| `gotenberg_url`, `paperless_url`, `paperless_token` | Verbindungen |
| `externe_bilder` | Bilder aus dem Internet nachladen. Aus: Zählpixel melden nichts an den Absender |
| `original_einbetten` | vollständige Original-Mail (.eml) als Dateianhang in die PDF legen |

Den Namen eines Ordners später nicht ändern: Daran hängt das Gedächtnis, was schon exportiert ist.

## Verschieben

Gibt David für den Login mehrere Ordner frei (siehe Protokoll beim Start), reicht der Name des Ziels:

```yaml
- name: Paperless
  benutzer: paperless
  passwort: "geheim"
  ziel_ordner: Erledigt
```

Zeigt der Login direkt auf einen einzelnen David-Ordner, braucht der Zielordner einen eigenen Login:

```yaml
- name: Paperless
  benutzer: paperless
  passwort: "geheim"
  ziel_benutzer: paperless-erledigt
  ziel_passwort: "geheim2"
```

Die App kopiert die Mail, prüft die Kopie im Zielordner und entfernt erst dann das Original. Den Zielordner
legt sie nicht selbst an, und er darf nicht selbst überwacht werden.

Beim Prüfen müssen Text und Anhänge übereinstimmen. Im Mailkopf und bei Dateinamen ist eine andere
Schreibweise erlaubt, etwa bei ® oder Umlauten. Weicht die Kopie ab, bleibt das Original liegen und die
Meldung nennt die Stelle. Ein weiterer Versuch findet nicht statt, damit sich keine Kopien ansammeln.

## Gut zu wissen

- **Löschen und Verschieben** geschehen erst, wenn Paperless die Ablage bestätigt. Sie betreffen nur Mails, die exportiert
  wurden, während die Einstellung galt. Früher exportierte bleiben liegen.
- Ohne `original_einbetten` bleiben Mails mit Anhängen, die nicht in die PDF passen (Word, XML,
  passwortgeschützte PDF), in David.
- **E-Rechnungen und signierte PDF:** Beim Zusammenfügen gehen eingebettete Rechnungsdaten (ZUGFeRD) und die
  Gültigkeit von Signaturen verloren. In der eingebetteten Original-Mail bleibt beides erhalten, deshalb
  `original_einbetten` dafür eingeschaltet lassen.
- **Verschlüsselte Mails** (S/MIME, PGP) werden übersprungen und bleiben in David.
- Scheitert eine Mail dreimal, kommt eine Benachrichtigung in Home Assistant. Auf der Statusseite in der
  Seitenleiste lässt sie sich erneut anstoßen.
- Ist `http://55eca821-paperless-ngx` nicht erreichbar, in der Paperless-App unter „Netzwerk“ einen Port freigeben
  und hier `http://<Home-Assistant-IP>:<Port>` eintragen.
