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
4. Erst wenn die Ergebnisse passen, `nach_export` auf `loeschen` stellen.

Zeigt der Login direkt auf den gewünschten David-Ordner, bleibt `imap_ordner` leer (dann `INBOX`).

## Optionen

| Option | Bedeutung |
|---|---|
| `david_server`, `david_port` | Adresse und IMAP-Port des David-Servers |
| `david_verschluesselung` | `keine`, `starttls` oder `ssl` |
| `zertifikat_pruefen` | ausschalten bei selbst signiertem Zertifikat |
| `ordner` | Liste: `name` (frei wählbar, eindeutig), `benutzer`, `passwort`; optional `imap_ordner`, `tags` (durch Komma getrennt), `dokumenttyp`, `korrespondent`. Fehlende Tags usw. werden in Paperless angelegt |
| `intervall_sekunden` | Abstand der Prüfungen |
| `nach_export` | `behalten` oder `loeschen` |
| `nur_ab` | nur Mails ab diesem Tag, `JJJJ-MM-TT`; leer = alle vorhandenen |
| `gotenberg_url`, `paperless_url`, `paperless_token` | Verbindungen |
| `externe_bilder` | Bilder aus dem Internet nachladen. Aus: Zählpixel melden nichts an den Absender |
| `original_einbetten` | vollständige Original-Mail (.eml) als Dateianhang in die PDF legen |

Den Namen eines Ordners später nicht ändern: Daran hängt das Gedächtnis, was schon exportiert ist.

## Gut zu wissen

- **Löschen** geschieht erst, wenn Paperless die Ablage bestätigt. Es betrifft nur Mails, die exportiert
  wurden, während `loeschen` eingestellt war. Früher exportierte bleiben liegen.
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
