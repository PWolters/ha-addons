# Medikamente – Handbuch

Das Home-Assistant-Add-on **Medikamente** erinnert an die Einnahme, bis
jemand reagiert, zählt den Vorrat, fordert Rezepte an, führt ein
Beweglichkeits-Tagebuch und erstellt Medikationsplan und Arztbericht als PDF –
für eine oder mehrere Personen im Haushalt.

- **Kurz und knapp für den Alltag:** [Kurzanleitung](kurzanleitung.md)
- **Installation, Konfiguration, Automationen:** [Einrichtung & Technik](../DOCS.md)

> **Wichtig:** Die App ist eine Erinnerungshilfe, **kein Medizinprodukt**.
> Dosis, Einnahmezeiten und Abstände zum Essen bestimmt der ärztliche Plan.
> Erinnerungen kommen nur, solange Home Assistant, Netz und Handy laufen –
> als Rückfallebene empfiehlt sich ein unabhängiger Wecker, z. B. die
> Medikamente-Funktion in Apple Health.

Alle Bilder zeigen die erfundene Beispielperson **Erika Mustermann** mit
Beispieldaten.

## Inhalt

1. [Überblick](#1-überblick)
2. [Erste Schritte](#2-erste-schritte)
3. [Der Tag – Reiter „Heute“](#3-der-tag--reiter-heute)
4. [Erinnerung und Eskalation](#4-erinnerung-und-eskalation)
5. [Einnahme und Essen](#5-einnahme-und-essen)
6. [Tagebuch: Einnahmen, Beweglichkeit, Schlaf und Bewegungsdaten](#6-tagebuch-einnahmen-beweglichkeit-schlaf-und-bewegungsdaten)
7. [Medikamente und Vorrat](#7-medikamente-und-vorrat)
8. [Ärzte und Rezepte](#8-ärzte-und-rezepte)
9. [Der Einnahmeplan](#9-der-einnahmeplan)
10. [Arzttermine, Dokumente, Medikationsplan und Bericht](#10-arzttermine-dokumente-medikationsplan-und-bericht)
11. [Mehrere Personen und Master](#11-mehrere-personen-und-master)
12. [Alle Einstellungen](#12-alle-einstellungen)
13. [Häufige Fragen](#13-häufige-fragen)

---

## 1. Überblick

Die App öffnet sich in der Seitenleiste von Home Assistant unter
**Medikamente** – im Browser genauso wie in der Companion-App auf iPhone und
Android. Unten gibt es sechs Reiter:

| Reiter | Wofür |
|---|---|
| 💊 **Heute** | Was jetzt fällig ist, Beweglichkeit eintragen, Essenszeiten, Übersicht des Tages, zusätzliche Einnahme |
| 📈 **Tagebuch** | Beweglichkeit und Schlaf der letzten 7 Tage, nachträglich korrigieren |
| 📦 **Vorrat** | Bestand und Reichweite: Packung scannen, Packung zubuchen, Vorrat zählen |
| 🕗 **Plan** | Einnahmezeiten mit Menge und Wochentagen |
| 🩺 **Arzt** | Arzttermine, Dokumente, Medikationsplan und Arztbericht als PDF, Erinnerungen testen |
| ⚙️ **Einstellen** | Stammdaten in vier Unterreitern: **Allgemein** (Profil, Mitteilungen, Eskalation, Kontakte, E-Mail …), **Medikamente**, **Ärzte**, **Apotheke** |

Die Trennung ist bewusst: Unter **Einstellen** steht, was sich selten
ändert (Stammdaten – welche Medikamente, welche Ärzte, welche Apotheke).
**Heute**, **Tagebuch** und **Vorrat** zeigen, was jeden Tag passiert
(Einnahmen, Beweglichkeit, Bestand).

Die Knöpfe sind bewusst groß – die App soll sich auch mit zitternden Händen
bedienen lassen.

---

## 2. Erste Schritte

### 2.1 Profil anlegen

Beim ersten Öffnen fragt die App nach dem Namen. Damit entsteht ein
**Profil**, das fest zum angemeldeten Home-Assistant-Benutzer gehört. Jede
Person im Haushalt braucht dafür einen eigenen HA-Benutzer (siehe
[Kapitel 11](#11-mehrere-personen-und-master)).

<img src="bilder/einst_profil.png" width="320" alt="Profil">

Unter **Einstellen → Profil** gehören außerdem hinein:

- **Nachname** und **Geburtsdatum** – nur für den Code auf dem
  Medikationsplan (das Format verlangt beides) und für den Betreff der
  Rezeptanforderungen.
- **Eigene E-Mail** – bekommt Kopien der Rezeptanforderungen, Antworten der
  Praxis landen dort.

### 2.2 Mitteilungen einrichten

<img src="bilder/einst_mitteilungen.png" width="320" alt="Mitteilungen">

Unter **Einstellen → Mitteilungen**:

- **Erinnerungen an** – ein oder mehrere Geräte ankreuzen (z. B. „Erikas iPhone“
  und „Erikas iPad“). Jede Erinnerung geht an alle; wer auf einem Gerät
  „Genommen“ tippt, räumt sie auf allen weg.
- **Person** – die eigene `person`-Entität; damit weiß die App, ob du zu Hause
  bist (für die Durchsage).

**Auf dem iPhone** einmalig:

1. iPhone-Einstellungen → Mitteilungen → Home Assistant → **Mitteilungen
   erlauben**, **Kritische Hinweise** und **Zeitkritische Mitteilungen** an.
2. Für die **Apple Watch**: Watch-App auf dem iPhone → Mitteilungen →
   Home Assistant → **iPhone spiegeln**. Die Watch bekommt Mitteilungen, wenn
   das iPhone gesperrt ist.
3. Unter **Bericht → Erinnerungen testen** auf **Push** und **Kritischer
   Push** tippen und das iPhone gleich sperren – beides sollte klingeln.

### 2.3 Medikamente anlegen

Am schnellsten mit der Packung in der Hand: **Vorrat → 📷 Packung scannen**
(siehe [7.2](#72-packung-scannen)). Ohne Packung: **Einstellen → 💊 Medikamente →
➕ Neues Medikament** und das Formular ausfüllen (siehe [7.1](#71-medikament-anlegen-und-bearbeiten)).

### 2.4 Einnahmezeiten eintragen

Im Reiter **Plan** für jede Einnahme Uhrzeit, Menge und Medikament wählen
(siehe [Kapitel 9](#9-der-einnahmeplan)). Ab jetzt wird erinnert.

---

## 3. Der Tag – Reiter „Heute“

<img src="bilder/heute_oben.png" width="320" alt="Heute">

### 3.1 Jetzt einnehmen

Ist eine Einnahme fällig, steht oben eine orange umrandete Karte **Jetzt
einnehmen** mit Uhrzeit, Menge, Medikament und – falls hinterlegt – Foto der
Tablette. Darunter der Hinweis zur Mahlzeit, z. B. „Einnahme 30 Min. vor oder
1 Std. nach der Mahlzeit – nächste Mahlzeit ab 11:36 Uhr“.

- **✅ Genommen** bestätigt alles, was gerade fällig ist. Der Vorrat wird
  automatisch abgezogen.
- **⏰ In 10 Min. erinnern** verschiebt die Erinnerung (die Minuten stellst du
  unter „Später“ in der Eskalation ein).

Ist nichts fällig, zeigt die Karte die **nächste Einnahme**.

Bestätigen geht auch ohne die App zu öffnen – aus der Mitteilung, auf der
Apple Watch, per WhatsApp-Antwort, beim Anruf mit Taste 1 oder per Taster
und Automation (siehe [Einrichtung & Technik](../DOCS.md)).

### 3.2 Die Tagesliste

<img src="bilder/heute_liste.png" width="320" alt="Tagesliste">

Unter **Heute** stehen alle Einnahmen des Tages mit Status
(genommen · offen · ausgelassen · verpasst) und der tatsächlichen Uhrzeit.
Einzelne Einnahmen lassen sich mit **✅** abhaken oder **auslassen**.
Versehentlich bestätigt? **↺** öffnet die Einnahme wieder (mit Rückfrage) –
die Erinnerung beginnt dann von vorn.

### 3.3 Zusätzliche Einnahme

<img src="bilder/heute_zusaetzlich.png" width="320" alt="Zusätzliche Einnahme">

Für Bedarfsmedikamente oder eine Extra-Dosis: Medikament, Menge, optional
Notiz → **Einnahme eintragen**. Sie erscheint im Bericht und wird vom Vorrat
abgezogen.

### 3.4 Essen

Die Karte **Essen** zeigt, ob gerade gegessen werden darf – Details in
[Kapitel 5](#5-einnahme-und-essen).

---

## 4. Erinnerung und Eskalation

Jede Einnahme wird erinnert, bis sie **bestätigt**, **verschoben** oder
**ausgelassen** ist. Reagiert niemand, steigert sich die Erinnerung. Die
Minuten zählen ab der geplanten Zeit; jede Person stellt sie unter
**Einstellen → Eskalation** selbst ein.

| Stufe | Standard | Was passiert |
|---|---|---|
| 1 Erinnerung | sofort | Mitteilung mit Ton und den Knöpfen **Genommen**, **In 10 Min.**, **Auslassen** |
| 2 Kritisch | nach 10 Min. | Kritischer Alarm – klingelt auch im Stumm- und Fokus-Modus, auf iPhone und Watch |
| 3 Durchsage | nach 20 Min. | Ansage über die gewählten Lautsprecher (auf Wunsch nur, wenn du zu Hause bist) |
| 4 Anruf | nach 30 Min. | Telefonanruf, Taste **1** = genommen, **2** = später |
| 5 Kontakte | nach 45 Min. | Angehörige bekommen einen kritischen Alarm und können **für dich bestätigen** |
| verpasst | nach 120 Min. | Die Einnahme wird als verpasst eingetragen, die Kontakte erfahren es |

<img src="bilder/einst_eskalation.png" width="320" alt="Eskalation">

- **0 Minuten** schaltet eine Stufe aus.
- **Wiederholen alle** – zwischen den Stufen wird der kritische Alarm
  wiederholt.
- **„Später“ (Min.)** – um so viel verschiebt „In … Min.“ die ganze Kette.
- **Verpasst nach** – danach gilt die Einnahme als verpasst.
- **Vorher melden, ab wann nichts mehr gegessen werden soll** – siehe
  [Kapitel 5](#5-einnahme-und-essen).

### 4.1 Der Zeitstrahl

<img src="bilder/einst_ablauf.png" width="320" alt="So läuft eine Erinnerung ab">

**So läuft eine Erinnerung ab** zeigt sofort, was mit deinen Einstellungen
nach wie vielen Minuten passiert – jede Wiederholung als eigener Punkt.

### 4.2 Töne

- **Ton der ersten Erinnerung** – freundlich, Standard ist der Dreiklang
  (`default`).
- **Ton beim kritischen Push** und **Lautstärke** – für Stufe 2.

Eingetragen wird der **Dateiname** eines Tons der Companion-App. Weitere Töne
bekommst du in der Companion-App unter Einstellungen → Mitteilungen → Töne:
**Systemtöne importieren** (danach das iPhone neu starten) oder eigene
WAV-Dateien importieren. **▶ Ausprobieren** schickt sofort einen Test – auch
ohne vorher zu speichern.

### 4.3 Durchsage

<img src="bilder/einst_durchsage.png" width="320" alt="Durchsage">

Sprachausgabe (TTS) und Lautsprecher wählen; Sonos-Lautsprecher stehen oben.
Mit **Durchsage nur, wenn ich zu Hause bin** schweigt das Haus, wenn du
unterwegs bist.

### 4.4 Anruf

<img src="bilder/einst_anruf.png" width="320" alt="Anruf">

Über das Add-on **ha-sip** ruft Home Assistant an und liest die Medikamente
vor: Taste **1** = genommen, **2** = später. Alternativ ein eigenes Skript.
Einrichtung siehe [Einrichtung & Technik](../DOCS.md#anruf-über-ha-sip).

### 4.5 Kontakte

<img src="bilder/einst_kontakte.png" width="320" alt="Kontakte">

Angehörige mit eigener Companion-App ankreuzen. Sie bekommen bei Stufe 5
einen kritischen Alarm mit dem Knopf **Für Erika bestätigen** – ohne deinen
Plan sehen zu können – und später Bescheid, ob bestätigt oder verpasst wurde.

### 4.6 WhatsApp

<img src="bilder/einst_whatsapp.png" width="320" alt="WhatsApp">

Mit der Integration ha-whatsapp erinnert die App zusätzlich per WhatsApp –
an dich (mit der ersten oder ab der kritischen Erinnerung) und an Kontakte
(bei Stufe 5). Bestätigt wird mit der Antwort **genommen**, verschoben mit
**später**.

---

## 5. Einnahme und Essen

### 5.1 Wie im Beipackzettel

Beim Medikament steht, wann es im Verhältnis zur Mahlzeit genommen wird –
genau wie im Beipackzettel, z. B. **„30 Min. vor oder 1 Std. nach der
Mahlzeit“**: Feld *Min. vor der Mahlzeit* = 30, *Min. nach der Mahlzeit* = 60.

Gelesen wird das von der Mahlzeit aus: Die Tablette kommt 30 Minuten **vor**
dem Essen oder 1 Stunde **nach** dem Essen. Bei einer Tablette um 17:00 heißt
das: nichts essen von **16:00 bis 17:30**.

### 5.2 Die Karte „Essen“

<img src="bilder/heute_essen.png" width="320" alt="Essen">

- Groß oben: **🍽️ Essen möglich – bis …** oder **🚫 Jetzt nichts essen –
  wieder ab …**
- Zeitachse des Tages: grün = essen möglich, rot = nicht essen, Striche =
  Einnahmen, „jetzt“ = aktuelle Uhrzeit.
- **Tatsächliche Zeiten zählen:** Wird die 7-Uhr-Tablette erst um 7:12
  genommen, verschiebt sich die Pause danach – darunter steht
  „verschoben: 07:00 → 07:12“.
- Noch nicht genommene Einnahmen sind schraffiert und zählen nach Plan; ist
  eine überfällig, dauert die Pause, bis sie bestätigt ist.

### Uhrzeit einer Einnahme korrigieren

Bestätigt und doch erst später genommen? In **Heute** auf die Uhrzeit hinter
der Einnahme tippen (z. B. „· 09:40 ✏️“), die richtige Zeit eintragen und
**Speichern**. Bei mehreren Medikamenten zur selben Zeit ändert der Haken
„für alle … Medikamente“ alle auf einmal. Die Essenszeiten rechnen mit der
neuen Uhrzeit.

### 😴 Ausschlafen an Sonn- und Feiertagen

Unter **Einstellen → 😴 Ausschlafen**: An Sonntagen, Feiertagen (des gewählten
Bundeslands, z. B. Nordrhein-Westfalen) und auf Wunsch Samstagen rücken **alle**
Einnahmen um dieselbe Zeit nach hinten (Standard 60 Minuten). Die Abstände
zwischen den Dosen bleiben gleich – wichtig etwa bei Levodopa. Erinnerungen,
Ankündigung, Essensfenster und Sensoren richten sich danach; „Heute“ zeigt
„😴 1. Weihnachtstag – heute alle Einnahmen 60 Min. später“, der
Medikationsplan einen Satz dazu. Die Karte nennt die nächsten Ausschlaftage.
Zusätzlich gibt es den Medikationsplan als eigene Fassung **😴 Plan für Sonn- und
Feiertage** – mit den späteren Uhrzeiten, oben rechts gekennzeichnet (Reiter
🩺 Arzt bzw. Plan).
Bitte vorher mit der Ärztin oder dem Arzt absprechen.

### 5.3 Doch gegessen? „Ich habe gegessen“

Wer in der Pause vor einer Einnahme trotzdem etwas gegessen hat, tippt in der
Karte **Essen** auf **🍽️ Ich habe gegessen** und bestätigt die Uhrzeit (auch
nachträglich änderbar, z. B. „vor zehn Minuten“).

- Jede noch offene Einnahme, vor der eine Weile nichts gegessen werden soll,
  rückt nach hinten: Mahlzeit **19:25** + 1 Stunde Pause → die
  20-Uhr-Tablette ist jetzt um **20:25** dran.
- Erinnerung, Eskalation und „Verpasst“ zählen ab der neuen Zeit. In
  **Heute** steht dann ~~20:00~~ **20:25**, die Mitteilung heißt
  „Medikamente 20:25 (statt 20:00)“.
- Einnahmen, für die die Pause schon reicht, bleiben, wie sie sind.
- Die Mahlzeit erscheint als 🍽️ auf der Zeitachse. Falsch eingetragen? Mit
  **✕** daneben löschen – die Zeiten werden zurückgerechnet.
- Der Hinweis **Jetzt nichts mehr essen** hat dafür einen eigenen Knopf
  **🍽️ Habe gerade gegessen**.

### 5.4 Hinweise

- **⏳ Ankündigung** – ein paar Minuten vor jeder Einnahme (Standard 5, unter
  **Einstellungen → Eskalation**, 0 = aus) steht sie lautlos auf dem
  Sperrbildschirm und der Watch, schon mit **Genommen**. Zur Einnahmezeit
  ersetzt die richtige Erinnerung sie.

- **Jetzt nichts mehr essen** – kommt vor einer Einnahme, wenn „nach der
  Mahlzeit“ eingetragen ist (abschaltbar unter Eskalation). Mit dem Knopf
  **🍽️ Habe gerade gegessen** wird die Einnahme gleich verschoben.
- **Essen wieder möglich** – kommt nach der Einnahme, wenn die Wartezeit um
  ist.

Für eigene Dashboards gibt es den Sensor `sensor.medikamente_<person>_essen`
(`möglich` / `nicht essen`) – z. B. um eine Kachel grün oder rot zu färben.

---

## 6. Tagebuch: Einnahmen, Beweglichkeit, Schlaf und Bewegungsdaten

### 6.1 Eintragen

<img src="bilder/heute_bewegung.png" width="320" alt="Beweglichkeit">

Unter **Heute → Wie bewegst du dich gerade?**:

| Knopf | Bedeutung |
|---|---|
| **ON** | gut beweglich |
| **OFF** | unbeweglich |
| **Überbewegungen** | ON mit Dyskinesien |
| **😴 Eingeschlafen** / **☀️ Aufgewacht** | Beginn und Ende einer Schlafphase |

Beim Schlaf ist die Uhrzeit vorbelegt und änderbar – praktisch, wenn man es
morgens nachträgt. Wer während einer Schlafphase ON/OFF einträgt, ist wach:
Die Phase endet dann von selbst. Ein Zustand gilt bis zum nächsten Eintrag,
höchstens 3 Stunden.

#### ⚠️ Stürze

<img src="bilder/sturz.png" width="300" align="right" alt="Sturz eintragen">

Unter den Knöpfen steht **⚠️ Sturz eintragen**. Uhrzeit (vorbelegt mit
jetzt, änderbar zum Nachtragen), **wie es passiert ist** (beim Gehen, beim
Aufstehen/Hinsetzen, beim Umdrehen, auf der Treppe, gestolpert, Festfrieren,
Schwindel/Kreislauf, nachts, sonstiges), **Verletzung** (keine, leicht,
ärztlich behandelt, Krankenhaus) und eine Notiz.

Ein Sturz ist ein Ereignis, kein Zustand: Er zählt nicht in die ON/OFF-Zeiten
und ändert den Sensor „Beweglichkeit“ nicht. Im Tagebuch steht er rot und
lässt sich mit ✎ ändern; **➕ Befinden nachtragen** kennt „Sturz“ ebenfalls.

Im **Bericht für den Arzt** stehen Stürze als violette Raute in der
Tagesübersicht und in einer eigenen Tabelle – mit dem Zustand davor (letzter
ON/OFF-Eintrag, z. B. „OFF seit 30 min“), dem Abstand zur letzten Einnahme
und ob er aus dem Schlaf heraus passierte. Genau das fragt die Neurologin
meist zuerst.

Für Automationen: Ereignis `medikamente_tagebuch` mit `zustand: sturz`,
`umstand`, `verletzung` und `verletzung_kurz` (z. B. bei `arzt` oder `klinik`
jemanden benachrichtigen), Sensor `sensor.medikamente_<person>_stuerze`
(Anzahl der letzten 30 Tage, Attribute zum letzten Sturz).

<br clear="right">

Optional fragt die App regelmäßig nach (**Einstellen → Vorrat, Rezepte, Termine & Tagebuch →
Tagebuch-Abfrage per Push**, z. B. alle 3 Stunden zwischen 8 und 21 Uhr) –
antworten direkt in der Mitteilung. Während des Schlafs wird nicht gefragt.

### 6.2 Ansehen und korrigieren

<img src="bilder/tagebuch.png" width="320" alt="Tagebuch">

Der Reiter **Tagebuch** zeigt die letzten 7 Tage – **Einnahmen** (💊 mit
geplanter Zeit, darunter jedes Medikament mit der tatsächlichen Uhrzeit bzw.
„ausgelassen“/„verpasst“), Befinden und Schlaf. **Ältere Tage anzeigen**
holt jeweils eine weitere Woche dazu.

- Tippen auf die Uhrzeit einer Einnahme (✏️) korrigiert sie – auch an Vortagen.
- **✎** bei einem ON/OFF-Eintrag oder einer Notiz ändert Uhrzeit, Befinden
  und Notiz – z. B. wenn du „OFF“ erst später eingetippt hast.
- **✎** bei einer Schlafphase ändert Beginn und Ende, **✕** löscht einen Eintrag.
- **➕ Befinden nachtragen** trägt ON, OFF, Überbewegungen oder eine Notiz mit
  einer früheren Uhrzeit ein. Ein Nachtrag beendet keinen gerade laufenden Schlaf.

---

### 6.3 Bewegung & Medikation (Apple Health)

Die Karte **📈 Bewegung & Medikation** im Tagebuch verknüpft die Gangwerte aus
Apple Health mit den Einnahmen und dem Tagebuch. Das iPhone misst beim Gehen
(in der Hosentasche) **Gehgeschwindigkeit, Schrittlänge, Doppelstandphase und
Gang-Asymmetrie**, die Apple Watch Schritte und Puls.

**Einrichten** (einmalig, App *Health Auto Export* mit Premium-Funktion
„REST API“):

1. In der Karte **Apple Health verbinden** – die App zeigt URL und Schlüssel.
2. In Health Auto Export → **Automations** → neue Automation, Typ **REST API**:
   die **URL mit Schlüssel** eintragen (oder URL ohne Schlüssel und unter
   **Headers** `Authorization` = `Bearer <Schlüssel>`), Format **JSON**, Health Metrics *Walking Speed, Walking Step Length, Walking
   Double Support Percentage, Walking Asymmetry Percentage, Step Count, Heart
   Rate*, Zeitraum z. B. die letzten 7 Tage, stündlich. Doppelte Werte werden
   ignoriert.
3. Das iPhone muss Home Assistant erreichen (gleiches WLAN oder VPN).
   Health-Daten gibt iOS nur bei entsperrtem iPhone heraus.

**Auswertung** (Zeitraum 14 Tage bis 3 Monate, Bezug wählbar – vorgegeben ist
das Medikament mit den meisten Einnahmezeiten):

- **Wirkkurve** – der Messwert nach Minuten seit der letzten Einnahme: wann die
  Wirkung einsetzt, wann sie nachlässt.
- **On ↔ Off** – Messwerte ± 30 Minuten um die Tagebucheinträge.
- **Pünktlich ↔ spät** – Messwerte in der Stunde vor der Einnahme, wenn sie
  pünktlich bzw. mindestens 30 Minuten zu spät kam.
- **Schritte im Tagesverlauf**.

Der **Arztbericht** bekommt dazu einen Abschnitt „Bewegung (Apple Health)“ mit
Wirkkurve und Tabelle. Alles sind Beobachtungen im Alltag, keine Diagnose –
gut als Grundlage fürs Gespräch mit der Ärztin oder dem Arzt.

Sensor: `sensor.medikamente_<person>_gehtempo` (Median heute; Attribute
Schritte heute, Schrittlänge, Doppelstandphase, zuletzt empfangen).

## 7. Medikamente und Vorrat

### 7.1 Medikament anlegen und bearbeiten

<img src="bilder/einst_medikamente.png" width="320" align="right" alt="Einstellen → Medikamente">

Die Stammdaten stehen unter **Einstellen → 💊 Medikamente**: **➕ Neues
Medikament** öffnet das Formular, **✏️ Bearbeiten** bzw. **🗑 Löschen** stehen
bei jedem Medikament. Vom Reiter **Vorrat** führt **💊 Stammdaten** direkt
zum jeweiligen Medikament.

<img src="bilder/medikament_formular.png" width="320" alt="Medikament bearbeiten">

| Feld | Bedeutung |
|---|---|
| Name, Stärke, Einheit | z. B. „Levodopa/Benserazid“, „100/25 mg“, Tablette |
| Vorrat (Stück) | was gerade im Schrank ist; leer = wird nicht gezählt |
| Packungsgröße | Stück je Packung, für **+1 Packung** |
| Verschreibt | der Arzt, bei dem das Rezept angefordert wird ([Kapitel 8](#8-ärzte-und-rezepte)) |
| Mindestbestand | optional: darunter wird das Rezept angefordert, auch wenn die Reichweite noch reicht |
| aut idem | nicht gegen ein anderes Präparat austauschen – steht in der Rezeptanforderung („aut idem – bitte nicht austauschen“) und im Medikationsplan, damit die Praxis das Aut-idem-Kreuz setzt |
| Min. vor / nach der Mahlzeit | wie im Beipackzettel ([Kapitel 5](#5-einnahme-und-essen)) |
| Hinweis | erscheint in der Erinnerung und im Plan, z. B. „zum Essen“ |
| Foto der Tablette / Kapsel | aufnehmen oder aus Mediathek/Dateien wählen |

**Foto:** Tablette auf einen einfarbigen, kontrastreichen Untergrund legen
(helle Tablette auf dunklem Blatt und umgekehrt) und von oben fotografieren.
Im Medikationsplan wird das Foto automatisch auf die Tablette zugeschnitten.
Das Foto erscheint bei „Jetzt einnehmen“, in der Tagesliste, im Vorrat und
klein im Medikationsplan. Antippen zeigt es groß.

### 7.2 Packung scannen

<img src="bilder/vorrat_scan.png" width="320" alt="Packung scannen">

**📷 Packung scannen** öffnet die Kamera. Den Strichcode mit „PZN“ oder den
quadratischen Code (securPharm) in den Rahmen halten – sobald er erkannt ist,
schließt sich die Kamera. Aus dem quadratischen Code liest die App zusätzlich
Verfallsdatum und Charge. Klappt das Scannen nicht, die PZN unter **… oder PZN
eintippen** eingeben und **Weiter**.

**Bekannte Packung:**

<img src="bilder/vorrat_scan_bekannt.png" width="320" alt="Bekannte Packung">

Stückzahl prüfen → **Zum Vorrat hinzufügen**.

**Neue PZN:**

<img src="bilder/vorrat_scan_neu.png" width="320" alt="Neue PZN">

- **📷 Vorderseite fotografieren** – die Texterkennung liest Name, Stärke,
  Darreichungsform und Stückzahl und füllt das Formular vor. Bitte mit der
  Packung vergleichen, dann speichern.
- **Ohne Foto anlegen** – Formular selbst ausfüllen.
- **… oder einem vorhandenen zuordnen** – wenn das Medikament schon angelegt
  ist (z. B. „aus dem Kopf“ oder die Apotheke gibt einen anderen Hersteller
  aus). Packungsgröße eintragen → **Zuordnen**.

Ab dann wird diese PZN immer erkannt. **📋 PZN kopieren** und
**📄 Beipackzettel suchen** helfen beim Nachschlagen im Beipackzettel.

> Warum kennt die App die PZN nicht von selbst? Die Arzneimitteldaten zu einer
> PZN sind lizenziert und nicht frei verfügbar. Deshalb kommt der Vorschlag vom
> Foto – die Texterkennung läuft im Add-on, das Foto verlässt Home Assistant
> nicht.

### 7.3 Vorrat

<img src="bilder/vorrat_eintrag.png" width="320" alt="Vorrat">

Jedes Medikament zeigt den Vorrat und wie lange er nach Plan reicht
(„reicht ≈ 6 Tage“, rot wenn knapp), den Mindestbestand und ob ein Rezept
angefordert ist. Arzt, PZN und die übrigen Stammdaten stehen unter
**Einstellen → 💊 Medikamente**.

- **+1 Packung** – nach dem Einkauf (ohne Scannen).
- **Vorrat zählen** – Bestand korrigieren.
- **💊 Stammdaten** – springt zu diesem Medikament unter Einstellen → Medikamente.
- Bei Einnahmen zieht die App den Vorrat selbst ab.

Wird ein Medikament knapp, kommt morgens (Uhrzeit unter **Einstellen →
Vorrat, Rezepte, Termine & Tagebuch**) die Mitteilung **📦 Medikamente nachbestellen**.

### 7.4 Mein Urlaub

<img src="bilder/vorrat_urlaub.png" width="320" align="right" alt="Mein Urlaub">

Damit im Urlaub nichts ausgeht, trägst du ihn unter **Vorrat → 🧳 Mein
Urlaub** ein: **➕ Urlaub eintragen**, Abreise, Rückkehr und – wenn du magst –
das Ziel. Danach:

- **Rezepte:** Beginnt der Urlaub innerhalb der Vorlauf-Tage
  ([8.2](#82-automatisch-anfordern), Standard 10), fordert die App schon jetzt
  alles an, was nicht bis zur Rückkehr plus 2 Tage Reserve reicht. In der
  Mail steht, warum: „da ich vom … bis … im Urlaub bin, bitte ich schon jetzt
  um ein neues Rezept …“ (per du oder Sie, wie beim Arzt eingestellt). Ist
  gleichzeitig die Praxis zu, geht die Anforderung wie gewohnt an die
  Vertretung, mit dem Hinweis auf deinen Urlaub.
- **Vorratsmeldung:** Die morgendliche Meldung **📦 Medikamente
  nachbestellen** nennt auch Medikamente, die zwar noch länger als die
  Warngrenze, aber nicht bis zum Urlaubsende reichen.
- **Prüfung:** Ab 30 Tagen vor der Abreise zeigt die Karte, welches
  Medikament nicht reicht und wie viel fehlt – oder ✅, wenn alles passt.
  Bei Urlauben, die weiter weg sind, steht, ab wann geprüft wird.
- **Einpacken:** Für jeden Urlaub steht, wie viel du mitnehmen musst – der
  Bedarf der Urlaubstage laut Plan plus 2 Tage Reserve, aufgerundet.

Medikamente ohne Arzt im Ärzte-Stamm werden geprüft und gemeldet, aber
natürlich nicht angefordert.

<br clear="right">

---

## 8. Ärzte und Rezepte

Die App fordert Rezepte selbst per E-Mail beim verschreibenden Arzt an.
Voraussetzung: Der Mailversand ist eingerichtet (SMTP, siehe
[Einrichtung & Technik](../DOCS.md#e-mail-smtp)).

### 8.1 Ärzte anlegen

<img src="bilder/arzt_formular.png" width="320" alt="Arzt bearbeiten">

Unter **Einstellen → 🩺 Ärzte**:

- **Name**, **Praxis / Fachrichtung**, **E-Mail** (die Adresse für
  Rezeptanfragen), **Telefon**
- **Anrede in der Mail** – z. B. „Liebes Praxisteam“ (leer = „Guten Tag“); das
  Komma dahinter setzt die App
- **Adresse** und **Website** – die Website steht als Link beim Arzt und am Termin
  (für Online-Terminbuchung, Öffnungszeiten)
- **👋 Wir duzen uns** – die ganze Mail per du („bitte stell mir …“, „Viele Grüße“)
- **Zusatz in der Mail** – z. B. „Bitte als E-Rezept auf die Gesundheitskarte.“
- **💳 Versichertenkarte muss im Quartal eingelesen sein** und **Karte zuletzt
  eingelesen** – siehe [8.4](#84-versichertenkarte)
- **🏖 Urlaub / Praxis geschlossen** – beliebig viele Zeiträume
- **Vertretung** – Name, E-Mail, Telefon

Dann beim Medikament unter **Verschreibt** den Arzt auswählen.

### 8.2 Automatisch anfordern

Reicht ein Medikament nur noch **7 Tage** oder liegt es unter seinem
**Mindestbestand**, geht ab der Hinweis-Uhrzeit (bis 20 Uhr) eine Mail an
den verschreibenden Arzt. Sie enthält **alle** seine Medikamente, die in den
nächsten **10 Tagen** auslaufen – mit Packungsgröße, PZN, Restmenge und
„reicht bis“. Beide Zeiträume stellst du unter **Einstellen → Vorrat, Rezepte, Termine &
Tagebuch** ein; dort lässt sich die Automatik auch abschalten.

- Kopie an deine eigene E-Mail, Antworten der Praxis gehen an dich.
- Eine Mitteilung bestätigt den Versand.
- Ein angefordertes Medikament wird erst wieder angefordert, wenn der Vorrat
  aufgefüllt war.
- Hat der Arzt keine E-Mail-Adresse, kommt eine Mitteilung mit der
  Telefonnummer zum Anrufen.
- Schlägt der Versand fehl, kommt eine Mitteilung; am nächsten Tag versucht
  es die App erneut.

### 8.3 Urlaub und Vertretung

- **Vor dem Urlaub:** Beginnt der Urlaub innerhalb der 10 Vorlauf-Tage, wird
  schon jetzt alles angefordert, was bis Urlaubsende plus 7 Tage knapp würde.
  Die Mail nennt den Grund („da Ihre Praxis vom … bis … geschlossen ist …“).
- **Während des Urlaubs:** Die Anforderung geht an die **Vertretung**. Ohne
  deren E-Mail kommt eine Mitteilung zum Anrufen – mit der Nummer der
  Vertretung oder dem ärztlichen Bereitschaftsdienst **116 117**.

<img src="bilder/aerzte_liste.png" width="320" alt="Ärzteliste">

In der Ärzteliste steht der Urlaub in Orange; Medikamente, die gerade fällig
sind, sind rot, angeforderte haben ein 📧.

### 8.4 Versichertenkarte

Gesetzlich Versicherte müssen ihre Karte in jedem Quartal einmal in der Praxis
einlesen lassen – vorher stellt die Praxis meist kein Rezept aus. Deshalb
merkt sich die App beim Arzt, wann die Karte **zuletzt eingelesen** wurde.

- Ist sie im laufenden Quartal (Januar–März, April–Juni, Juli–September,
  Oktober–Dezember) **noch nicht eingelesen**, geht **keine Rezept-Mail**
  raus. Stattdessen kommt die Mitteilung **💳 Karte bei … einlesen lassen**
  mit der Liste der Medikamente – einmal am Tag, bis es erledigt ist.
- In der Mitteilung:
  - **💳 Eingelesen – per Mail anfordern** – das Datum wird gespeichert, die
    Rezeptanforderung geht sofort raus.
  - **✅ Rezept gleich mitgenommen** – Datum gespeichert, die Medikamente
    gelten als erledigt, es geht keine Mail raus.
- In der App steht beim Arzt „💳 Karte eingelesen am … ✓“ oder rot „im Q1/2027
  **noch nicht**“, dazu der Knopf **💳 Heute eingelesen** (mit derselben
  Frage).
- **Automatisch per Standort:** Beim Arzt unter **📍 Zone der Praxis** eine
  Home-Assistant-Zone wählen. Bist du mindestens **2 Minuten** in dieser Zone,
  gilt die Karte für das Quartal als eingelesen – du bekommst die Mitteilung
  **💳 Karte bei … vermerkt**. Ist gerade ein Rezept fällig, fragt sie
  **✅ Rezept mitgenommen** oder **📧 Per Mail anfordern**; die automatische
  Mail entfällt an diesem Tag, damit nichts doppelt angefordert wird.
  **Ärztehaus:** Haben mehrere Ärzte dieselbe Zone, fragt die Mitteilung
  **Bei welchem Arzt warst du?** mit einem Knopf je Arzt – nur dort gilt die
  Karte als eingelesen. Bis zur Antwort gehen an diesem Tag keine Mails an
  diese Ärzte; alternativ in der App beim richtigen Arzt **💳 Heute
  eingelesen**.
  Voraussetzungen: eine Zone für die Praxis (Home Assistant → Einstellungen →
  Bereiche, Labels & Zonen → Zonen, Praxis auf der Karte markieren, Radius
  z. B. 50 m), unter **Einstellen → Mitteilungen** die eigene Person und in
  der Companion-App die Standortfreigabe „Immer“.
- Privat Versicherte oder Praxen, die das nicht verlangen: beim Arzt das
  Häkchen **Versichertenkarte muss im Quartal eingelesen sein** entfernen.
- Während des Urlaubs geht die Anforderung trotzdem an die Vertretung.

### 8.5 Von Hand anfordern

<img src="bilder/rezept_vorschau.png" width="320" alt="Rezept anfordern">

**📧 Rezept anfordern** beim Arzt: Medikamente ankreuzen (fällige sind
vorausgewählt), die **Vorschau** zeigt die Mail genau so, wie sie verschickt
wird – und warnt, wenn die Versichertenkarte im Quartal noch fehlt.

- **📧 Jetzt senden** – an den Arzt (bzw. die Vertretung).
- **🧪 Test an mich** – dieselbe Mail an deine eigene Adresse, „TEST“ im
  Betreff, es wird nichts angefordert.

Unter **Einstellen → E-Mail-Versand → Rezeptanforderungen als Test an mich**
geht für jeden Arzt eine solche Test-Mail auf einmal raus.

<img src="bilder/rezept_verlauf.png" width="320" alt="Letzte Anforderungen">

**Letzte Anforderungen** listet, was wann an wen ging (✅ gesendet,
❌ Fehler mit Grund).

### 8.6 Apotheke & Wechselwirkungen

Die App prüft **nicht selbst** auf Wechselwirkungen – dafür braucht es die
lizenzierte Arzneimitteldatenbank, mit der Apotheken und Praxen arbeiten; eine
selbst gebaute Prüfung wäre lückenhaft und würde falsche Sicherheit geben.
Stattdessen bringt sie den Plan schnell zur **Apotheke**:

- Unter **Einstellen → 🏥 Apotheke** die **Stammapotheke** mit
  E-Mail und Telefon eintragen.
- **📧 Plan zur Prüfung senden** – zeigt die Mail als Vorschau und schickt den
  Medikationsplan (PDF, mit dem einscannbaren Code) mit der Bitte, alle
  Medikamente auf Wechselwirkungen zu prüfen. Kopie an die eigene E-Mail,
  die Antwort der Apotheke kommt dorthin.
- **Neues Medikament:** Nach dem Anlegen fragt die App, ob der Plan gleich zur
  Prüfung an die Apotheke gehen soll; das neue Medikament steht dann in der
  Mail ganz oben („ich bekomme neu: …“).
- **Medikationsberatung:** Wer mindestens **5 Dauermedikamente** nimmt, hat
  einmal im Jahr Anspruch auf die kostenlose *erweiterte
  Medikationsberatung bei Polymedikation* in der Apotheke. Die App erinnert
  daran, wenn die letzte Prüfung über ein Jahr zurückliegt (abschaltbar) –
  mit den Knöpfen **📧 Plan an die Apotheke** und **✅ Schon gemacht**.
  **✅ Beratung heute gemacht** vermerkt das Datum von Hand.

---

## 9. Der Einnahmeplan

<img src="bilder/plan.png" width="320" alt="Plan">

Der Reiter **Plan** zeigt alle Einnahmezeiten. **Einnahmezeit hinzufügen**:

- **Uhrzeit** und **Menge** – auch ½ oder ¼ (Eingabe 0,5 bzw. 0,25)
- **Medikament**
- **Wochentage** – alle sind angehakt; für „nur Mo–Fr“ Sa und So abwählen

**✎** ändert, **✕** löscht eine Zeile. Medikamente ohne feste Zeit stehen im
Medikationsplan unter „Bei Bedarf“. Über **🖨 Drucken / Senden** entsteht
direkt der Medikationsplan.

---

## 10. Arzttermine, Dokumente, Medikationsplan und Bericht

### 🩺 Arzttermine

Im Reiter **🩺 Arzt** oben: **➕ Termin eintragen** – Arzt aus dem Ärzte-Stamm
(oder ohne, z. B. „MRT“), Was, Wann, Dauer, Wo, Notiz; dazu die Haken
**📄 Medikationsplan mitnehmen** und **🍽️ Nüchtern erscheinen**. Den Ort übernimmt
die App aus der **Adresse** beim Arzt (Ärzte & Rezepte); fehlt sie, merkt sie
sich den Ort des ersten Termins als Praxisadresse.

Die Erinnerung kommt **am Vorabend** (Standard 19:00) und **kurz vorher**
(Standard 90 Minuten) – einstellbar unter **Einstellen → Vorrat, Rezepte, Termine & Tagebuch**.
Sie nennt alles, was man mitnehmen sollte:

- 💳 **Versichertenkarte**, wenn sie bei diesem Arzt im Quartal noch nicht eingelesen ist
- 💊 **Rezepte**, die bei diesem Arzt ohnehin bald fällig sind – gleich mitnehmen
- 📄 Medikationsplan, 🍽️ nüchtern, Ort und Notiz

**🔁 Regelmäßige Termine** (Physiotherapie, Ergotherapie …): beim Eintragen
„Wiederholen“ wählen – jede Woche, alle 2 oder 4 Wochen oder jeden Monat –,
bei wöchentlich die Wochentage ankreuzen (z. B. Mo und Do) und die **Anzahl**
laut Verordnung eintragen. Die App zeigt vorab alle Daten und legt jeden Termin
einzeln an („Physiotherapie (3/10)“). Ändern geht für einen Termin oder – mit
Haken – für alle folgenden (Uhrzeit, Ort, Notiz); beim Löschen fragt sie
„Nur diesen“ oder „Diesen und alle folgenden“. Beim letzten Termin der Serie
erinnert sie an eine neue Verordnung.

Termine der nächsten 7 Tage stehen auch in **Heute**. **📅 In Kalender**
übernimmt einen Termin in den Kalender des Handys, **📞 Anrufen** wählt die
Praxis. Im **Ärztehaus** (mehrere Ärzte in einer Zone) entscheidet ein Termin
am selben Tag, bei wem die Karte eingelesen wurde – ohne Rückfrage.

#### 📅 Kalender (CalDAV) – z. B. Tobit David

<img src="bilder/einst_kalender.png" width="300" align="right" alt="Kalender (CalDAV)">

Statt jeden Termin einzeln mit „📅 In Kalender“ zu übernehmen, trägt die App
alle Arzttermine selbst in einen CalDAV-Kalender ein – **Tobit David**,
Nextcloud, iCloud, mailbox.org und andere. Einrichtung unter
**Einstellen → Allgemein → 📅 Kalender (CalDAV)**:

1. **Server-Adresse** eintragen, bei David die Adresse des Servers mit dem
   Port des Fernzugriffs (WebBox), z. B. `https://192.168.93.1:8443/`. Die
   App sucht den Kalender selbst (über `/.well-known/caldav` und den
   Benutzer). Klappt das nicht, die vollständige CalDAV-Adresse des Kalenders
   angeben, wie sie auch das iPhone oder Thunderbird verwendet.
2. **Benutzer** und **Passwort**: bei David die Zugangsdaten des
   Fernzugriffs. CalDAV muss in David für den Fernzugriff freigeschaltet sein.
3. Bei einem eigenen (selbst signierten) Zertifikat **Zertifikat prüfen**
   ausschalten.
4. **🔎 Kalender suchen**, den Kalender auswählen, **Arzttermine in den
   Kalender eintragen** anhaken und **Speichern**.

Danach gilt:

- Neue, geänderte und gelöschte Termine (auch Serien) landen sofort im
  Kalender, zusätzlich gleicht die App alle 15 Minuten ab. Eingetragen werden
  Termine ab 30 Tagen vor heute.
- Im Termin stehen Arzt, Ort, Dauer und die Hinweise (nüchtern,
  Versichertenkarte, Rezepte, Medikationsplan, Notiz).
- Die App ist führend: Was du im Kalender selbst änderst, wird beim nächsten
  Abgleich wieder überschrieben. Termine also in der App ändern.
- **Erinnerung im Kalender**: standardmäßig keine, weil die App am Vorabend
  und vorher selbst erinnert. Wer zusätzlich eine Kalender-Erinnerung möchte,
  trägt die Minuten ein.
- Wird der Abgleich ausgeschaltet oder ein anderer Kalender gewählt, löscht
  die App ihre Termine im bisherigen Kalender wieder.
- Das Passwort wird nur in der App gespeichert und nie wieder angezeigt.
  Zum Ändern einfach neu eintippen, leer lassen behält das alte.
- Unter der Karte steht, wann zuletzt abgeglichen wurde und wie viele
  Termine im Kalender stehen, oder was schiefging.

<br clear="right">

Sensor: `sensor.medikamente_<person>_naechster_arzttermin` (Zeitpunkt; Attribute
`arzt`, `titel`, `ort`, `anzeige`), Ereignis `medikamente_arzttermin` bei jeder
Erinnerung.

<img src="bilder/bericht_tab.png" width="320" alt="Bericht">

Beide PDFs entstehen im Reiter **🩺 Arzt** und erscheinen in der App. Von dort:

- **Teilen** – iPhone-Teilen-Menü (Mail, Dateien, AirPrint …)
- **Drucken** – direkt auf dem eingerichteten Drucker
- **Mailen** – an die gespeicherten Empfänger (z. B. die Praxis) oder eine
  weitere Adresse

<img src="bilder/dokument_ansicht.png" width="320" alt="Dokument in der App">

### 10.1 Medikationsplan

<img src="bilder/pdf_plan-1.png" width="700" alt="Medikationsplan Seite 1">

**Seite 1:** Name, Geburtsdatum und Datum in der Kopfzeile; eine Zeile je
Medikament mit Nummer im Kreis, Foto, Stärke, Menge je Uhrzeit und Hinweisen.

- **Summe** (Spalte) – Stück am Tag je Medikament
- **Summe je Uhrzeit** (Zeile) – Stück zu jeder Uhrzeit
- In der Ecke – alle Stück am Tag zusammen

<img src="bilder/pdf_plan-2.png" width="700" alt="Medikationsplan Seite 2">

**Weiter hinten:**

- **Einnahmen und Essenszeiten** – Zeitachse: über jeder Einnahme die
  Nummern der Medikamente, grün = essen möglich, rot = nicht essen, darunter
  die freien Zeiten als Uhrzeiten.
- **Bei Bedarf** – Medikamente ohne feste Zeit.
- **Für Praxis und Apotheke** – ein quadratischer Code im Format des
  bundeseinheitlichen Medikationsplans. Praxis- oder Apothekensoftware mit
  Medikationsplan-Modul kann den Plan damit einlesen. Nur mit Nachname und
  Geburtsdatum im Profil. Es ist ein selbst geführter Plan, kein ärztlich
  erstellter.
- **In Home Assistant öffnen** – QR-Code, der die App auf dem Handy öffnet.
- **Vorrat und Nachbestellung** – Restmenge, Reichweite (Tage und Datum,
  knapp = rot) und der PZN-Strichcode, den die Apotheke direkt scannen kann.

### 10.2 Arztbericht

<img src="bilder/pdf_bericht-1.png" width="500" alt="Arztbericht">

Für einen Zeitraum (Von/Bis oder 7 Tage, 14 Tage, 30 Tage, 3 Monate):

- der aktuelle Plan
- **Einnahmetreue** – pünktlich (± 5 Min.), verspätet mit Ø Verspätung,
  ausgelassen, verpasst, zusätzlich
- Anteile **ON / OFF / Überbewegungen** und erfasster Schlaf
- **Tagesübersicht** – Beweglichkeit als farbiger Balken, Einnahmen als
  Marken, Schlaf
- alle Einnahmen einzeln und die Notizen

---

### 📁 Dokumente

Im Reiter **🩺 Arzt**: Arztbriefe, Entlassberichte, Befunde ablegen,
ansehen und an Ärzte schicken.

1. **➕ Dokument hinzufügen** – Art (Entlassbericht, Arztbrief, Befund …),
   Datum, Titel und „Von“ (z. B. *Krankenhaus Krefeld, Neurologie*).
2. Papier mit **📷 Seite fotografieren** Seite für Seite aufnehmen – die Fotos
   werden zu einem PDF zusammengefügt (gerade gedreht, ohne Standortdaten).
   Oder mit **📄 PDF / Bilder wählen** ein PDF aus Dateien bzw. Fotos aus der
   Mediathek nehmen.
3. **📧 Senden** – einen oder mehrere Ärzte aus dem Ärzte-Stamm ankreuzen (und
   bei Bedarf eine weitere Adresse), optional ein paar persönliche Zeilen.
   Jeder Arzt bekommt eine eigene Mail mit passender Anrede – per du, wenn beim
   Arzt „Wir duzen uns“ gesetzt ist – und das PDF im Anhang; eine Kopie geht
   an die eigene Adresse. **🧪 Test an mich** zeigt vorher, wie sie ankommt.

Unter jedem Dokument steht, wann es an wen ging (⚠️ rot, wenn es nicht
geklappt hat). **👁 Ansehen** zeigt die Seiten, von dort lässt es sich teilen
oder drucken. Die Dokumente liegen in Home Assistant unter
`/data/unterlagen` und sind damit Teil der normalen Datensicherung.

## 11. Mehrere Personen und Master

Jede Person hat ihr eigenes **Profil** mit eigenen Medikamenten, Plan, Vorrat,
Ärzten, Tagebuch und Einstellungen. Ein Profil gehört zu genau einem
Home-Assistant-Benutzer. Wer die App öffnet, sieht **nur sein eigenes
Profil**.

Damit Angehörige füreinander bestätigen können, trägt man sich gegenseitig als
**Kontakt** ein ([4.5](#45-kontakte)) – den Plan des anderen sieht man dadurch
nicht. Dafür gibt es **Freigaben**.

### Freigaben

Unter **Einstellen → 👥 Freigaben** stehen alle anderen, die die App mit ihrem
Home-Assistant-Benutzer nutzen. Für jeden wählt man:

| Recht | Darf |
|---|---|
| **nur ansehen** | Heute, Tagebuch, Vorrat, Plan, Bericht und Medikationsplan ansehen |
| **ansehen und Einnahmen bestätigen** | dazu: Genommen / Später / Auslassen, Gegessen, Tagebuch und Schlaf eintragen |
| **ansehen und bearbeiten** | dazu: Medikamente, Plan, Vorrat, Ärzte und Rezepte ändern |

Wer eine Freigabe bekommt, erhält eine Mitteilung und findet die Person oben
unter **👥 Ansicht von**. Ein oranger Hinweis zeigt, wessen Medikation offen
ist und was man darf. **Einstellungen** (Benachrichtigungen, Kontakte,
persönliche Daten) und die Freigaben selbst bleiben immer beim Besitzer.
Freigaben lassen sich jederzeit ändern oder auf „nicht freigegeben“ zurücksetzen;
wer eine Freigabe nicht mehr möchte, entfernt sie in derselben Karte unter
„Für dich freigegeben“.

### Master

<img src="bilder/master.png" width="320" alt="Master-Ansicht">

Der **Eigentümer** der Home-Assistant-Installation (wer HA eingerichtet hat)
ist **Master**. Er sieht oben **👑 Ansicht von** und kann damit jedes Profil
öffnen und alles darin ändern – zum Beispiel für einen Angehörigen, der mit
dem Handy nicht zurechtkommt. Ein oranger Hinweis zeigt, wessen Daten gerade
offen sind.

---

## 12. Alle Einstellungen

Alles unter **Einstellen** gilt nur für das eigene Profil und sofort, ohne
Neustart. Oben wählst du den Unterreiter: **⚙️ Allgemein** (die Karten
unten), **💊 Medikamente** ([Kapitel 7](#7-medikamente-und-vorrat)),
**🩺 Ärzte** ([Kapitel 8](#8-ärzte-und-rezepte)) und **🏥 Apotheke**
([8.6](#86-apotheke--wechselwirkungen)). Wer eine Freigabe hat, sieht dort
nur Medikamente, Ärzte und Apotheke – „Allgemein“ bleibt dem Besitzer und
dem Master vorbehalten.

| Karte | Inhalt |
|---|---|
| **Profil** | Name, Nachname, Geburtsdatum, eigene E-Mail |
| **Mitteilungen** | Handy für die Erinnerungen, `person`-Entität |
| **Durchsage** | Sprachausgabe, Lautsprecher |
| **Kontakte** | Angehörige, die bei Stufe 5 benachrichtigt werden |
| **WhatsApp** | eigene Nummer, ab welcher Stufe, Kontakte, Konto, Knöpfe |
| **E-Mail-Empfänger** | gespeicherte Adressen für Plan und Bericht, z. B. die Praxis |
| **Eskalation** | Minuten der Stufen, Wiederholung, Töne, „Später“, „Verpasst nach“, Hinweis vor dem Essen |
| **Anruf** | ha-sip oder Skript, Nummer, ab wann |
| **So läuft eine Erinnerung ab** | Zeitstrahl der eingestellten Stufen |
| **E-Mail-Versand** | zeigt die SMTP-Einstellungen, Test-Mail, Test der Rezeptanforderungen |
| **Vorrat, Rezepte, Termine & Tagebuch** | Warnung ab Tagen und Uhrzeit, Rezepte automatisch anfordern (ab Tagen, Vorlauf), Erinnerung an Arzttermine, Tagebuch-Abfrage |
| **📅 Kalender (CalDAV)** | Arzttermine in einen Kalender eintragen (z. B. Tobit David): Server, Benutzer, Passwort, Kalender, Erinnerung |
| **Daten zurücksetzen** | Verlauf oder alles des eigenen Profils löschen |

<img src="bilder/einst_mail.png" width="320" alt="E-Mail-Versand">
<img src="bilder/einst_vorrat.png" width="320" alt="Vorrat und Tagebuch">

### Daten zurücksetzen

<img src="bilder/einst_reset.png" width="320" alt="Daten zurücksetzen">

- **Verlauf löschen** – Einnahmen, Tagebuch, Schlaf, Rezeptanforderungen und
  offene Erinnerungen (z. B. nach dem Ausprobieren). Medikamente, Plan, Ärzte
  und Einstellungen bleiben; auf Wunsch wird der Vorrat um die gelöschten
  Einnahmen wieder aufgefüllt.
- **Alles löschen** – zusätzlich Medikamente, Plan, Ärzte und PZN-Zuordnungen.

Zur Sicherheit muss **LÖSCHEN** eingetippt werden.

---

## 13. Häufige Fragen

**Die erste Erinnerung kommt lautlos.**
Unter **Einstellen → Eskalation** den „Ton der ersten Erinnerung“ prüfen
(`default` = Dreiklang) und **▶ Ausprobieren**. In den iPhone-Einstellungen
müssen Töne für Home Assistant erlaubt sein.

**Auf der Apple Watch kommt nichts.**
Die Watch bekommt Mitteilungen nur, wenn das iPhone gesperrt ist. In der
Watch-App → Mitteilungen → Home Assistant **iPhone spiegeln** einschalten.

**Der kritische Alarm klingelt im Stumm-Modus nicht.**
iPhone-Einstellungen → Mitteilungen → Home Assistant → **Kritische Hinweise**.

**Ich habe versehentlich „Genommen“ getippt.**
In **Heute** bei der Einnahme **↺** – sie ist wieder offen und wird neu
erinnert.

**Ich nehme eine Tablette später als geplant – stimmen die Essenszeiten?**
Ja. Die Karte **Essen** rechnet mit der tatsächlichen Einnahmezeit.

**Ich habe in der Pause vor einer Einnahme gegessen.**
In der Karte **Essen** auf **🍽️ Ich habe gegessen** – die betroffenen
Einnahmen rücken um die nötige Pause nach hinten (siehe 5.3).

**Die Packung wird nicht erkannt.**
Näher heran, ohne Spiegelung – oder die PZN eintippen. Kennt die App die PZN
nicht, einmal zuordnen oder anlegen.

**Die Texterkennung liest etwas Falsches.**
Die Werte sind nur ein Vorschlag – vor dem Speichern mit der Packung
vergleichen und korrigieren.

**Die Rezept-Mail kommt nicht an.**
**Einstellen → E-Mail-Versand → Testen** zeigt, was nicht stimmt (Anmeldung,
Port, Verschlüsselung). Mit **Rezeptanforderungen als Test an mich** siehst
du die Mail so, wie sie beim Arzt ankäme.

**Die Praxis kann den Code auf dem Medikationsplan nicht einlesen.**
Der Code folgt dem Format des bundeseinheitlichen Medikationsplans (Schema
2.5). Ob eine Praxis- oder Apothekensoftware ihn übernimmt, hängt von ihr ab;
der Plan ist auch ohne Code vollständig lesbar.

**Wo liegen meine Daten?**
Lokal in Home Assistant und in dessen Sicherungen. Was nach außen geht und
wann, steht in [Einrichtung & Technik](../DOCS.md#datenschutz).
