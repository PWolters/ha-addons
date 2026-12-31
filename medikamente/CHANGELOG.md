# Changelog

## 1.41.2

- Tagebuch: Bei mehreren Medikamenten zur selben Zeit ist jede zweite Zeile leicht hinterlegt. So lässt sich jede Zeile bis zur Uhrzeit rechts verfolgen.

## 1.41.1

- Uhrzeit und ✏️ einer genommenen Einnahme stehen jetzt in einer eigenen Spalte rechts, auf „Heute“ direkt vor ↺ und im Tagebuch am rechten Rand, sauber untereinander.

## 1.41.0

- **⚠️ Stürze erfassen:** Auf „Heute“ über **Sturz eintragen**, mit Uhrzeit (zum Nachtragen änderbar), Umstand, Verletzung und Notiz. Im Tagebuch rot dargestellt, mit ✎ änderbar und über „Befinden nachtragen“ auch nachträglich einzutragen.
- **Arztbericht:**
  - Stürze erscheinen als violette Raute in der Tagesübersicht.
  - Eine eigene Tabelle zeigt Umstand und Verletzung, den Zustand davor (letzter ON/OFF-Eintrag), den Abstand zur letzten Einnahme und ob der Sturz aus dem Schlaf heraus passierte.
- **Sensor und Ereignis:**
  - Neuer Sensor `sensor.medikamente_<person>_stuerze` (Anzahl der letzten 30 Tage).
  - Das Ereignis `medikamente_tagebuch` liefert bei Stürzen Umstand und Verletzung mit.
- Stürze zählen nicht in die ON/OFF-Zeiten und ändern den Beweglichkeits-Sensor nicht.

## 1.40.1

- **ON/OFF-Zeiten ändern:** Im Tagebuch lassen sich ON-, OFF- und Überbewegungs-Einträge sowie Notizen mit ✎ korrigieren (Uhrzeit, Befinden, Notiz).
- **➕ Befinden nachtragen** mit früherer Uhrzeit. Ein Nachtrag beendet keinen laufenden Schlaf.
- Bei der Freigabe „nur ansehen“ sind die ✎-Knöpfe im Tagebuch ausgeblendet.

## 1.40.0

- **🧳 Mein Urlaub** (Reiter Vorrat): eigenen Urlaub eintragen (Abreise, Rückkehr, Ziel).
  - Beginnt er innerhalb der Rezept-Vorlauftage, fordert die App alles an, was nicht bis zur Rückkehr plus 2 Tage Reserve reicht. Die Mail nennt den Urlaub als Grund (du/Sie, auch an die Vertretung).
  - Die Vorratsmeldung nennt zusätzlich Medikamente, die nicht bis zum Urlaubsende reichen.
  - Ab 30 Tagen vor der Abreise zeigt die Karte, was fehlt. Zu jedem Urlaub steht, wie viel eingepackt werden muss.

## 1.39.0

- **Arzttermine im Kalender (CalDAV)** – z. B. **Tobit David**, Nextcloud oder iCloud. Unter Einstellen → Allgemein → 📅 Kalender Server, Benutzer und Passwort eintragen, **Kalender suchen**, auswählen, speichern.
  - Neue, geänderte und gelöschte Termine (auch Serien) werden sofort übernommen, zusätzlich alle 15 Minuten abgeglichen.
  - Die App ist führend, Änderungen im Kalender werden nicht zurückgeholt.
  - Anmeldung per Basic oder Digest, Kalender werden über `/.well-known/caldav` und den Benutzer gefunden. Für eigene Zertifikate lässt sich die Prüfung ausschalten.
  - Ausschalten oder Kalenderwechsel räumt die Termine im bisherigen Kalender wieder ab.
  - Das Passwort wird nie an die Oberfläche zurückgegeben.
- Die Kalenderdatei „📅 In Kalender“ bricht lange Zeilen jetzt nach RFC 5545 um.

## 1.38.0

- **Aufgeräumt: Stammdaten und Bewegungsdaten getrennt.** **Einstellen** hat jetzt vier Unterreiter: **⚙️ Allgemein**, **💊 Medikamente**, **🩺 Ärzte** und **🏥 Apotheke**. Medikamente anlegen, bearbeiten und löschen, die Ärzte samt Rezeptanforderung und die Stammapotheke stehen dort.
- Der Reiter **Vorrat** zeigt nur noch Bestand und Reichweite: Packung scannen, **+1 Packung**, **Vorrat zählen**. **💊 Stammdaten** springt direkt zum Medikament unter Einstellen.
- Eine unbekannte Packung, die gescannt wird, öffnet das Formular unter Einstellen → Medikamente.
- Wer eine Freigabe hat, sieht unter Einstellen nur Medikamente, Ärzte und Apotheke. „Allgemein“ bleibt dem Besitzer und dem Master vorbehalten. Bei „nur ansehen“ und „Einnahmen bestätigen“ sind die Knöpfe zum Ändern dort ausgeblendet.
- Die Karte „Vorrat & Tagebuch“ heißt jetzt „Vorrat, Rezepte, Termine & Tagebuch“, weil sie auch diese Erinnerungen einstellt.

## 1.37.3
- Ärzte: neues Feld **Website** („praxis-beispiel.de“ genügt, https:// ergänzt die App). Erscheint als Link beim Arzt und als Knopf „🌐 Website“ am Termin

## 1.37.2
- **Mitteilungen an mehrere Geräte** (z. B. iPhone und iPad): unter Einstellen → Mitteilungen ankreuzen statt auswählen. Jede Erinnerung geht an alle Geräte; nach „Genommen“ verschwindet sie überall. Bisherige Einstellung bleibt erhalten

## 1.37.1
- Medikationsplan auch als Fassung **für Sonn- und Feiertage**: alle Uhrzeiten und die Zeitachse um die Ausschlafzeit später, oben rechts rot gekennzeichnet, Satz „Gilt an …“ darunter, eigener Dateiname. Knopf „😴 Plan für Sonn- und Feiertage“ im Reiter Arzt und im Plan, sobald Ausschlafen eingeschaltet ist

## 1.37.0
- **😴 Ausschlafen:** An Sonn- und Feiertagen (gesetzliche Feiertage je Bundesland, selbst berechnet) und auf Wunsch samstags rücken alle Einnahmen um dieselbe Zeit nach hinten (Standard 60 Min.) – die Abstände bleiben gleich. Erinnerungen, Ankündigung, Essensfenster und Sensoren folgen; Hinweis in „Heute“, Satz im Medikationsplan, Vorschau der nächsten Ausschlaftage
- Einnahmen eines Plan-Eintrags werden pro Tag nur noch einmal angelegt – auch wenn sich die Uhrzeit zwischendurch ändert

## 1.36.3
- Apple Health: Schlüssel kann jetzt **direkt in der URL** stehen (`…/api/health/<Schlüssel>`) – kein Header mehr nötig; die App zeigt diese URL zum Kopieren
- Header-Schlüssel wird in jedem Header gesucht, egal wie er heißt; die Fehlermeldung nennt die tatsächlich empfangenen Header

## 1.36.2
- Apple Health verbinden: Doppelt tippen erzeugt keinen zweiten Schlüssel mehr (der zuerst kopierte galt dann nicht); neuer Schlüssel nur noch über „Neuen Schlüssel erzeugen“
- Karte zeigt den letzten abgelehnten Versuch mit Grund und Anfang/Ende des gültigen Schlüssels zum Vergleichen

## 1.36.1
- Apple-Health-Empfang verzeiht mehr: Schlüssel mit oder ohne „Bearer“, eingefügte Leerzeichen, Anführungszeichen und unsichtbare Zeichen werden entfernt; auch die Header `X-Api-Key`/`Token` gehen
- Bei Ablehnung sagt die Antwort, was fehlt („Kein Schlüssel gesendet“ bzw. „Schlüssel passt nicht“ mit Anfang/Ende und Länge des empfangenen Schlüssels)

## 1.36.0
- **📈 Bewegung & Medikation (Apple Health):** Gangwerte über die App *Health Auto Export* empfangen (eigener Port 8098, Schlüssel je Person, doppelte Werte werden ignoriert) – Gehgeschwindigkeit, Schrittlänge, Doppelstandphase, Asymmetrie, Schritte, Puls
- Auswertung im Tagebuch: **Wirkkurve** nach Minuten seit der Einnahme, **On ↔ Off** laut Tagebuch, **pünktlich ↔ spät** genommen, Schritte im Tagesverlauf; Zeitraum und Bezugsmedikament wählbar
- Arztbericht: neuer Abschnitt „Bewegung (Apple Health)“ mit Wirkkurve und Tabelle
- Sensor `…_gehtempo`; „Alles löschen“ entfernt auch die Messwerte

## 1.35.0
- **🔁 Regelmäßige Termine** (Physio, Ergo …): jede Woche, alle 2/4 Wochen oder monatlich, bei wöchentlich mehrere Wochentage (z. B. Mo + Do), Anzahl laut Verordnung – mit Vorschau aller Daten. Jeder Termin einzeln („Physiotherapie (3/10)“), ändern für einen oder alle folgenden, löschen „Nur diesen“ / „Diesen und alle folgenden“; beim letzten Termin Hinweis auf neue Verordnung

## 1.34.1
- Ärzte: neues Feld **Adresse**. Beim Termin wird sie als Ort übernommen; ein Termin ohne Ort zeigt sie trotzdem an. Hat ein Arzt noch keine Adresse, merkt sich die App den Ort des ersten Termins bei ihm

## 1.34.0
- **🩺 Arzttermine:** eintragen mit Arzt aus dem Stamm (oder frei, z. B. „MRT“), Ort, Notiz, „nüchtern“ und „Medikationsplan mitnehmen“. Erinnerung am Vorabend (19:00) und vorher (90 Min.) – einstellbar – mit allem, was mit muss: Versichertenkarte, wenn im Quartal noch nicht eingelesen, Rezepte, die bei diesem Arzt ohnehin fällig sind, Medikationsplan
- Termine der nächsten 7 Tage in **Heute**; „📅 In Kalender“ (Kalenderdatei), „📞 Anrufen“; Ort-Vorschlag vom letzten Termin beim selben Arzt
- Ärztehaus: Ein Termin am selben Tag entscheidet, bei wem die Karte eingelesen wurde – ohne Rückfrage
- Sensor `…_naechster_arzttermin`, Ereignis `medikamente_arzttermin`
- Reiter „Bericht“ heißt jetzt **🩺 Arzt** (Termine, Dokumente, Medikationsplan, Bericht)
- Gelöschter Arzt: seine Termine bleiben, mit seinem Namen im Titel

## 1.33.0
- **📁 Dokumente** (Reiter Bericht): Arztbriefe, Entlassberichte, Befunde ablegen – als PDF oder Seite für Seite fotografiert (wird ein PDF). Ansehen, teilen, drucken
- **An Ärzte schicken:** mehrere Ärzte aus dem Ärzte-Stamm plus weitere Adresse auf einmal; je Arzt eine eigene Mail mit passender Anrede (du/Sie), PDF im Anhang, Kopie an dich, Test-Mail. Versand wird je Dokument vermerkt
- Anrede und Grußformel für Rezept- und Dokumentmails aus einem Guss
- „Alles löschen“ entfernt auch die Dokumente

## 1.32.4
- Rezeptmail: „reicht voraussichtlich bis 22.12.2026“ statt „reicht bis ca. …“

## 1.32.3
- Rezeptmail per du: unterschrieben nur mit dem Vornamen (Name und Geburtsdatum stehen weiter im Betreff)

## 1.32.2
- Ärzte: neuer Schalter **„Wir duzen uns“** – die Rezeptmail ist dann durchgehend per du („bitte stell mir …“, „Danke dir! Viele Grüße“, bei Praxisurlaub „deine Praxis“). Mails an die Urlaubsvertretung bleiben per Sie
- Anrede: Satzzeichen am Ende setzt jetzt die App – aus „Hallo Johannes!“ wird nicht mehr „Hallo Johannes!,“

## 1.32.1
- Verschreibenden Arzt eines Medikaments gewechselt: Eine offene Rezeptanforderung (📧) wird zurückgesetzt, weil sie an den falschen Arzt ging, und die App bietet gleich an, das Rezept beim neuen Arzt anzufordern (nur dieses Medikament vorausgewählt)

## 1.32.0
- **Tagebuch zeigt die Einnahmen:** je geplanter Zeit alle Medikamente mit tatsächlicher Uhrzeit bzw. „ausgelassen“/„verpasst“ (grün = alles genommen, orange = teilweise, rot = verpasst). Uhrzeit auch an Vortagen per ✏️ korrigierbar
- „Ältere Tage anzeigen“ lädt jeweils eine Woche mehr
- Restliche Systemmeldungen (alert) durch den eigenen Dialog ersetzt

## 1.31.0
- **Uhrzeit nachträglich korrigieren:** In „Heute“ auf die Zeit hinter einer genommenen Einnahme tippen (· 09:40 ✏️) → richtige Uhrzeit eintragen, auf Wunsch für alle Medikamente derselben Einnahmezeit. Essensfenster und Sensoren richten sich danach; Ereignis `medikamente_zeit_korrigiert`
- Alle Sicherheitsabfragen (Löschen, Drucken, wieder offen) nutzen jetzt den eigenen Dialog statt des Systemfensters

## 1.30.3
- Medikationsplan: neue Spalte **Vorrat** in der Tabelle – Restbestand, Reichweite in Tagen und „bis“-Datum (rot hinterlegt, wenn knapp). Name, Stärke und Uhrzeitspalten rücken dafür etwas zusammen, Hinweise in kleinerer Schrift – die Tabelle bleibt auf der ersten Seite (jetzt passen sogar 13 Zeilen)

## 1.30.2
- Ärzte & Rezepte: Rot markierte Medikamente zeigen jetzt den Grund („noch 10 Tage“ bzw. „unter Mindestbestand“), dazu eine Zeile, was Rot bedeutet und ob schon angefordert wird

## 1.30.1
- Sensor `…_essen`: neue Attribute `essfenster` (z. B. „16:30–19:00“), `essfenster_liste` und `sperrzeiten_liste` (von/bis als Zeitstempel für Automationen und Vorlagen) sowie `naechstes_essfenster`

## 1.30.0
- **Freigaben:** Jede Person kann ihre Medikation anderen App-Nutzern freigeben (Einstellen → 👥 Freigaben) – wählbar *nur ansehen*, *ansehen und Einnahmen bestätigen* oder *ansehen und bearbeiten*. Die freigegebene Person bekommt eine Mitteilung und wählt sie oben unter „👥 Ansicht von“; ein Hinweis zeigt, was sie darf. Einstellungen und Freigaben bleiben beim Besitzer. Erhaltene Freigaben lassen sich selbst entfernen
- Bei *nur ansehen* sind die Knöpfe zum Ändern ausgeblendet; der Server prüft die Rechte bei jeder Anfrage

## 1.29.0
- **Ankündigung vor der Einnahme:** standardmäßig 5 Minuten vorher erscheint „⏳ Medikamente 20:00“ lautlos auf Sperrbildschirm und Watch – schon mit „Genommen / Später / Auslassen“. Zur Einnahmezeit ersetzt die richtige Erinnerung (mit Ton) sie. Einstellbar unter Eskalation (0 = aus); berücksichtigt nach einer Mahlzeit verschobene Zeiten

## 1.28.0
- **„🍽️ Ich habe gegessen“** (Karte Essen): Mahlzeit außer der Reihe eintragen, auch nachträglich mit Uhrzeit. Offene Einnahmen, vor denen eine Weile nichts gegessen werden soll, rücken um die nötige Pause nach hinten (z. B. gegessen 19:25 → 20-Uhr-Tablette um 20:25). Erinnerung, Eskalation und „Verpasst“ zählen ab der neuen Zeit; in Heute steht ~~20:00~~ 20:25, die Mitteilung heißt „Medikamente 20:25 (statt 20:00)“
- Mahlzeit als 🍽️ auf der Zeitachse, mit ✕ löschbar (Zeiten werden zurückgerechnet)
- Knopf „🍽️ Habe gerade gegessen“ im Hinweis „Jetzt nichts mehr essen“; Befehl `gegessen` per hassio.addon_stdin; Ereignis `medikamente_gegessen`
- Sensor „nächste Einnahme“ zeigt die verschobene Zeit (Attribut `geplant` = ursprüngliche)

## 1.27.2
- Medikationsplan: schmalerer oberer und unterer Seitenrand – eine Tabellenzeile mehr passt auf die erste Seite

## 1.27.1
- Fertige Images (aarch64, amd64) aus der GitHub Container Registry – Installation und Updates in Sekunden statt Minuten, kein Bauen mehr auf dem eigenen Gerät
- Knopf „Repository zu Home Assistant hinzufügen“ in README und Dokumentation

## 1.27.0
- **Apotheke & Wechselwirkungen** (Vorrat): Stammapotheke mit E-Mail und Telefon; „📧 Plan zur Prüfung senden“ schickt den Medikationsplan (PDF) mit der Bitte um Prüfung auf Wechselwirkungen – mit Vorschau, Kopie an die eigene E-Mail
- Neues Medikament angelegt → Hinweis „Lass es von deiner Apotheke auf Wechselwirkungen prüfen“, mit Knopf zum Senden
- Ab 5 Dauermedikamenten jährliche Erinnerung an die kostenlose **erweiterte Medikationsberatung bei Polymedikation** (Knöpfe „Plan an die Apotheke“ / „Schon gemacht“)
- Die App prüft selbst nicht auf Wechselwirkungen – bewusst: ohne lizenzierte Arzneimitteldatenbank wäre eine Prüfung lückenhaft

## 1.26.0
- **aut idem** je Medikament („nicht austauschen“): steht in der Rezeptanforderung, im Medikationsplan (rot unter dem Namen, erklärt in der Fußnote), im BMP-Code-Hinweis und in der Vorratsliste
- Medikationsplan etwas kompakter – Tabelle und Fußnote bleiben auf Seite 1

## 1.25.3
- Medikationsplan: Tablettenfotos werden **freigestellt** (auf die Tablette zugeschnitten) und nur noch so hoch wie Name und Einheit – die Zeilen werden durch Fotos nicht mehr höher, die Tabelle bleibt auf Seite 1

## 1.25.2
- „💳 Heute eingelesen“: eigene Abfrage mit drei Knöpfen – **Ja, mitgenommen** · **Nein, jetzt per Mail anfordern** · **Abbrechen** (vorher nur OK/Abbrechen); ist nichts fällig, nur „Ja, eingelesen“ / „Abbrechen“

## 1.25.1
- Ärztehaus: Teilen sich mehrere Ärzte eine Zone, wird nicht geraten – eine Mitteilung fragt „Bei welchem Arzt warst du?“ (Knopf je Arzt); nur dort gilt die Karte als eingelesen. Bis zur Antwort gehen an diesem Tag keine Mails an diese Ärzte

## 1.25.0
- Ärzte: **Zone der Praxis** – wer mindestens 2 Minuten in der Zone ist (Standort der `person`-Entität), hat die Versichertenkarte für dieses Quartal eingelesen
- Ist dabei ein Rezept fällig, fragt eine Mitteilung „Rezept mitgenommen“ oder „Per Mail anfordern“; die automatische Mail an diesem Tag entfällt

## 1.24.0
- Ärzte: **Versichertenkarte** – „zuletzt eingelesen“ und „muss im Quartal eingelesen sein“ (Standard an)
- Ist die Karte im laufenden Quartal noch nicht eingelesen, geht keine Rezept-Mail raus, sondern eine Erinnerung, mit der Karte in die Praxis zu gehen – mit den Knöpfen „Eingelesen – per Mail anfordern“ und „Rezept gleich mitgenommen“; in der App „💳 Heute eingelesen“
- Vorschau der Rezeptanforderung warnt, wenn die Karte fehlt

## 1.23.1
- Neue Dokumentation: [Kurzanleitung](docs/kurzanleitung.md), [Handbuch mit Bildern](docs/handbuch.md), Einrichtung & Technik (DOCS.md) neu gegliedert
- MIT-Lizenz und Liste der verwendeten Fremdsoftware (THIRD_PARTY.md)
- Medikationsplan: lange Namen neben dem Tablettenfoto brechen an „/“ bzw. „-“ um statt mitten im Wort
- Karte „Essen“: Beschriftung „jetzt“ überdeckt den Text nicht mehr

## 1.23.0
- Erste Erinnerung (und alle anderen Mitteilungen) jetzt **mit Ton** – vorher kamen sie auf dem iPhone lautlos und tippten die Apple Watch nicht an
- Eigener Ton für die erste Erinnerung (Einstellen → Eskalation), mit „▶ Ausprobieren“

## 1.22.0
- **Test-Rezeptanforderung:** Einstellen → E-Mail-Versand schickt je Arzt die Mail an die eigene Adresse, genau so wie beim Arzt (mit „TEST“ im Betreff und Hinweis, wohin sie ginge); beim manuellen Anfordern zusätzlich „🧪 Test an mich“. Es wird nichts angefordert

## 1.21.0
- Ärzte: **Urlaubszeiten** (mehrere Zeiträume) und **Vertretung** (Name, E-Mail, Telefon)
- Vor dem Urlaub (innerhalb der Vorlauf-Tage) wird schon für die ganze Urlaubszeit angefordert – die Mail nennt den Grund
- Während des Urlaubs geht die Anforderung an die Vertretung; ohne deren E-Mail Push zum Anrufen (Vertretung bzw. Bereitschaftsdienst 116 117)

## 1.20.0
- Einstellen → **E-Mail-Versand:** zeigt die SMTP-Einstellungen (ohne Passwort) und schickt eine Test-Mail; Fehler werden verständlich erklärt (Anmeldung, Port/Verschlüsselung, Servername …)

## 1.19.1
- Medikationsplan: Kopf in einer Zeile – Name mit Geburtsdatum links, Datum rechtsbündig; Plan samt Fußnote passt auf Seite 1

## 1.19.0
- **Ärzte-Stamm** (Vorrat → Ärzte & Rezepte): Name, Praxis, E-Mail, Telefon, Anrede, Zusatztext; Medikamente bekommen „Verschreibt“ und optional einen Mindestbestand
- **Automatische Rezeptanforderung per E-Mail:** Reicht ein Medikament nur noch X Tage (Standard 7) oder liegt unter dem Mindestbestand, geht eine Mail an den verschreibenden Arzt – mit allen seinen Medikamenten, die in Y Tagen (Standard 10) auslaufen. Kopie an die eigene Adresse, Push-Bestätigung; Arzt ohne E-Mail → Push zum Anrufen
- Rezept auch von Hand anfordern, mit Auswahl und Vorschau der Mail; Liste der letzten Anforderungen

## 1.18.0
- **Master:** Der Eigentümer der Home-Assistant-Installation kann oben über „👑 Ansicht von“ jedes Profil öffnen und alles darin ändern; alle anderen sehen weiterhin nur ihr eigenes
- Medikationsplan: Summen je Medikament (Spalte „Summe“), je Uhrzeit (Zeile unten) und Gesamtsumme der Stück am Tag in der Ecke

## 1.17.0
- Medikationsplan: Abschnitt **Vorrat und Nachbestellung** mit Restmenge, voraussichtlicher Reichweite (Tage und Datum, knapp = rot) und PZN-Strichcode je Medikament
- Medikationsplan: Code im Format des **bundeseinheitlichen Medikationsplans** (DataMatrix) zum Einscannen in Praxis/Apotheke – braucht Nachname und Geburtsdatum (Einstellen → Profil)
- Medikationsplan: QR-Code, der die App in Home Assistant öffnet

## 1.16.1
- Fotos (Tablette, Packungsvorderseite, Code) auch aus der Fotomediathek oder aus „Dateien“ wählbar, nicht nur mit der Kamera

## 1.16.0
- Foto der Tablette / Kapsel in den Stammdaten – angezeigt bei „Jetzt einnehmen“, in der Tagesliste, im Vorrat (antippen = groß) und im Medikationsplan-PDF

## 1.15.0
- Heute: Karte **Essen** mit Zeitachse – Essenspausen nach den tatsächlichen Einnahmezeiten (später genommen → Pause verschiebt sich)
- Neuer Sensor `sensor.medikamente_<person>_essen`

## 1.14.0
- Eskalation: eigener Ton und Lautstärke für den kritischen Push, mit „▶ Ausprobieren“ (ohne vorher zu speichern)

## 1.13.0
- Neue PZN: **📷 Vorderseite fotografieren** – Texterkennung (lokal, Tesseract) liest Name, Stärke, Darreichungsform und Stückzahl von der Packung und füllt das Formular vor

## 1.12.0
- Vorrat: PZN lässt sich auch von Hand eintippen – gleiche Auswertung wie beim Scan (Zuordnen, neu anlegen, Packung einbuchen)

## 1.11.1
- Zeitstrahl der Eskalation: jede Wiederholung einzeln als ↻ auf dem Strahl und mit Minute in der Liste

## 1.11.0
- Einstellungen: neuer Zeitstrahl „So läuft eine Erinnerung ab“ – zeigt Push, kritischen Push, WhatsApp, Durchsage, Anruf, Kontakte, Wiederholungen und „verpasst“ mit Minuten; ändert sich direkt mit den Eingaben und nennt Stufen, die mangels Einstellung nicht greifen

## 1.10.0
- **Schlaf als Zeitraum:** Der Knopf heißt je nach Zustand „😴 Eingeschlafen“ oder „☀️ Aufgewacht“ (mit „schläft seit …“). Die Uhrzeit lässt sich beim Eintragen ändern – praktisch, wenn man es erst später einträgt
- Schlafphasen im Tagebuch bearbeiten (Einschlaf- und Aufwachzeit) oder löschen; Überschneidungen werden verhindert
- Ein Eintrag ON/OFF/Überbewegungen während einer offenen Schlafphase beendet sie automatisch
- Bericht: Schlaf wird von „eingeschlafen“ bis „aufgewacht“ dargestellt (auch über Mitternacht) und schneidet Beweglichkeits-Einträge ab; neue Zeile „Schlaf (erfasst)“
- Keine Tagebuch-Abfrage per Push während des Schlafs
- Bisherige „Schlaf“-Einträge werden übernommen: als Schlafphase bis zum nächsten Tagebucheintrag (höchstens 12 Stunden); ohne Folgeeintrag entfallen sie

## 1.9.0
- Medikationsplan: Jedes Medikament bekommt eine Nummer im Kreis; die Zeitachse zeigt über jeder Einnahme die Nummern der Medikamente, die dann dran sind (alle Einnahmen, nicht nur die mit Abstand zum Essen)
- Zeitachse heißt jetzt „Einnahmen und Essenszeiten“

## 1.8.1
- Liste „Heute“: Knöpfe ✅ und „Auslassen“ stehen jetzt bündig untereinander

## 1.8.0
- Medikationsplan: neue Zeitachse „Wann darf gegessen werden?“ – grün = Essen möglich, rot = Abstand zu einer Einnahme, darunter die Essenszeiten als Uhrzeiten; unterschiedliche Wochentage in eigenen Zeilen

## 1.7.0
- Packung scannen mit Live-Kamera: Code in den Rahmen halten, die App erkennt ihn automatisch – kein Auslösen nötig
- Ist die Live-Kamera nicht verfügbar, geht es wie bisher per „Foto aufnehmen“

## 1.6.1
- PZN in die Zwischenablage kopieren – nach dem Scan und bei jedem Medikament
- „Beipackzettel suchen“ öffnet die Beipackzettel-Suche der Apotheken Umschau und legt die PZN vorher in die Zwischenablage (statt der bisherigen Websuche)

## 1.6.0
- Neu: **Packung scannen** im Reiter Vorrat – Strichcode mit „PZN“ oder den quadratischen securPharm-Code fotografieren. Erkannt werden PZN, Verfallsdatum und Charge
- Unbekannte PZN: als neues Medikament anlegen oder einem vorhandenen zuordnen (z. B. anderer Hersteller), Packungsgröße wird gemerkt
- Bekannte PZN: Packung mit einem Tipp zum Vorrat hinzufügen
- Der Code wird direkt im Browser gelesen (zxing-wasm, im Add-on enthalten, kein Internet nötig)

## 1.5.3
- Abstand zur Mahlzeit wie im Beipackzettel: „Einnahme 30 Min. vor oder 1 Std. nach der Mahlzeit“ – in der Eingabe, im Medikationsplan, im Bericht und in den Erinnerungen (mit Uhrzeit der nächsten möglichen Mahlzeit). Gespeicherte Werte bleiben gültig

## 1.5.2
- Medikationsplan: Uhrzeiten im Kopf ohne „Uhr“ und zentriert, Stärke rechtsbündig

## 1.5.1
- „Pünktlich“ im Bericht heißt jetzt standardmäßig höchstens 5 Minuten vor oder nach der geplanten Zeit (vorher 15)

## 1.5.0
- Neu: **Medikationsplan** als PDF (Querformat, eine Spalte je Einnahmezeit, Hinweise, „bei Bedarf“) – unter **Bericht** und im Reiter **Plan** („Drucken / Senden“)
- Bericht und Medikationsplan lassen sich in der App teilen, **drucken** (IPP oder CUPS) und **mailen** (SMTP)
- Neu unter **Einstellen**: gespeicherte E-Mail-Empfänger je Person (z. B. die Praxis)
- Neue Add-on-Optionen für Drucker und Mailserver

## 1.4.0
- **Mehrere Personen:** Jede Person hat ein eigenes Profil mit Medikamenten, Plan, Tagebuch, Bericht und Einstellungen. Ein Profil gehört zu einem Home-Assistant-Benutzer; jeder sieht nur sein eigenes
- Eskalationsstufen, Anruf, Vorratswarnung und Tagebuch-Abfrage werden jetzt je Person unter **Einstellen** gepflegt; in der Add-on-Konfiguration bleiben nur `ha_sip_addon`, `tts_sprache`, `puenktlich_minuten` und `log_level`
- Bestehende Daten werden als Profil übernommen, das der erste Benutzer beim Öffnen übernehmen kann
- Sensoren heißen jetzt `sensor.medikamente_<person>_…`; Ereignisse enthalten `person`; Befehle per `hassio.addon_stdin` brauchen bei mehreren Profilen `person`
- Erinnerungen nennen bei mehreren Profilen den Namen im Titel

## 1.3.0
- Neu unter **Einstellen → Daten zurücksetzen**: „Verlauf löschen“ (Einnahmen, Tagebuch, offene Erinnerungen; Vorrat wird auf Wunsch wieder aufgefüllt) und „Alles löschen“ (zusätzlich Medikamente und Plan). Bestätigung durch Eingabe von LÖSCHEN
- Nach dem Zurücksetzen werden heutige, schon vergangene Zeiten nicht nachträglich erinnert

## 1.2.3
- Behoben: Die Vorschau des Berichts war leer (ohne Text), weil im Container keine Schrift vorhanden war. Die Schrift (Liberation Sans) wird jetzt mitinstalliert und ins PDF eingebettet – das PDF zeigt den Text damit auf jedem Gerät und Drucker korrekt an

## 1.2.2
- Behoben: „PDF anzeigen“ führte zu „Not authorized“ (neues Fenster ohne Ingress-Anmeldung). Der Bericht wird jetzt in der App angezeigt – als Seitenbilder, damit er auch in der Companion-App vollständig lesbar ist – mit Teilen, Herunterladen und Schließen

## 1.2.1
- WhatsApp: Auswahl des Kontos, wenn mehrere WhatsApp-Konten eingerichtet sind (Fehler „Multiple WhatsApp accounts found“)
- Sonos-Erkennung bei großem Entitätsregister (Fehler „MESSAGE_TOO_BIG“) – nutzt jetzt die kompakte Liste
- Behoben: Bereits bestätigte Einnahmen konnten weiter eskalieren, wenn sie in der Liste „Heute“ versehentlich wieder geöffnet wurden. Zurücksetzen jetzt nur noch mit Rückfrage und eigenem Symbol (↺); eine wieder geöffnete Einnahme beginnt bei Stufe 1

## 1.2.0
- WhatsApp (Integration FaserF/ha-whatsapp): Erinnerung an die eigene Nummer (mit der ersten oder ab der kritischen Erinnerung) und an Kontakte bei der Stufe „Kontakte“
- Bestätigen per WhatsApp-Antwort „genommen“ bzw. „später“ oder per Knopf; nur von Nummern, die gerade erinnert wurden
- Kontakte bekommen per WhatsApp Bescheid, wenn bestätigt oder verpasst wurde
- Einstellungen und Test-Knopf „WhatsApp“ in der Weboberfläche

## 1.1.1
- Behoben: Antippen der Mitteilung führte in der Companion-App zu „Verbindung wurde getrennt“ – die Mitteilung öffnet jetzt die Medikamente-Seite über den Seitenleisten-Pfad

## 1.1.0
- Neuer Reiter **Einstellen**: Benachrichtigungsdienst, Person, Sprachausgabe, Lautsprecher und Kontakte aus Listen wählen (Sonos zuerst)
- Diese fünf Felder entfallen in der Add-on-Konfiguration; bereits eingetragene Werte werden übernommen
- Hinweis auf der Startseite, solange kein Benachrichtigungsdienst gewählt ist

## 1.0.0
- Erste Version: Medikamente mit Vorrat, Einnahmeplan mit Wochentagen und Teilmengen
- Erinnerung mit Eskalation: Push → kritischer Push → Durchsage → Anruf (ha-sip oder Skript) → Kontakte
- Bestätigen, später, auslassen per Push-Knopf, Weboberfläche, Anruf (Taste 1/2) oder `hassio.addon_stdin`
- Hinweise zum Abstand zum Essen (vorher / danach)
- Vorratszählung mit Reichweite und täglicher Nachbestell-Erinnerung
- On/Off-Tagebuch mit optionaler regelmäßiger Abfrage
- PDF-Bericht für den Arzt mit Einnahmetreue und Tagesübersicht
- Sensoren und Ereignisse für eigene Automationen
