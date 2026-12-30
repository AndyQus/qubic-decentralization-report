# Qubic Report — Benutzerhandbuch

Dieses Handbuch erklärt die Seiten von **Qubic Report** (https://report.qubic.tools) für alle, die sie
benutzen, ohne sich mit dem Code zu beschäftigen. Wer den Dienst selbst betreiben oder weiterentwickeln
will, findet alles Technische in der [README](../README.md).

> Qubic Report ist ein Analyse- und Forschungsprojekt. Wir übernehmen keine Gewähr für Vollständigkeit,
> Richtigkeit oder Verfügbarkeit der Daten. Nichts davon ist eine Anlageberatung.

## Inhalt

1. [Was die Seite tut](#1-was-die-seite-tut)
2. [Bedienung](#2-bedienung)
3. [Die Seiten im Einzelnen](#3-die-seiten-im-einzelnen)
4. [Die BTC-Seite ausführlich](#4-die-btc-seite-ausführlich)
5. [Häufige Fragen](#5-häufige-fragen)
6. [Wenn etwas nicht stimmt](#6-wenn-etwas-nicht-stimmt)
7. [Begriffe](#7-begriffe)

## 1. Was die Seite tut

Qubic läuft auf 676 Computor-Plätzen (Slots). Auf dem Papier sieht das aus wie 676 unabhängige Betreiber.
Ein einzelner Betreiber kann aber viele Slots gleichzeitig halten, und das Ledger sagt nicht, wer welche
hält. Der **Report** misst deshalb, wie Umsatz und Kontrolle über die Slots verteilt sind, Epoche für
Epoche.

Dazu sind weitere Messungen gekommen, jede mit eigener Seite: die verbrannte Supply (Burn), der Kurs rund
um die Computor-Auszahlungen (Kurs), das Mining live (Mining), das Netzwerk Tick für Tick (Ticks) und die
Bitcoin-Vorhersage der Ameisenkolonie (BTC).

Alle Zahlen kommen aus öffentlichen Quellen von Qubic (RPC, Nodes, Bob-Nodes). Nichts wird geschätzt oder
nachträglich aufgefüllt: **Was nicht gemessen wurde, fehlt — und wird als Lücke gezeigt.** Ein Tag ohne
Messung ist kein ruhiger Tag.

## 2. Bedienung

- **Navigation:** Oben auf jeder Seite stehen die Seiten Report, Burn, Kurs, Mining, Ticks und BTC.
- **Sprache:** Mit **EN / DE** oben rechts wechselst du zwischen Englisch und Deutsch. Die Wahl wird im
  Browser gespeichert.
- **Hell / Dunkel:** Der Knopf mit Mond bzw. Sonne schaltet das Farbschema um.
- **Erklärungen:** Ein **ⓘ** oder ein gepunktet unterstrichener Wert hat einen Tooltip: Maus darüber
  halten (am Handy antippen).
- **Zeiten** stehen in deiner Ortszeit, wenn nicht ausdrücklich „UTC“ dabeisteht.
- **Aktualisierung:** Die Live-Seiten (etwa BTC, Mining, Ticks, Status & Log) laden ihre Daten selbst nach.
- **Wie es funktioniert:** Unten auf der Seite führt ein Link zur Erklärseite, die aus dem Konzept
  erzeugt wird und ihm deshalb nicht widersprechen kann.

## 3. Die Seiten im Einzelnen

### Report (Startseite)

Die Frage: **Wie konzentriert ist das Netzwerk, je Epoche und über die Zeit?**

- **Nakamoto-Koeffizient:** wie viele Computor-Slots zusammenwirken müssen, um ein Drittel des Umsatzes
  zu kontrollieren. Niedriger heißt konzentrierter.
- **Gini:** wie ungleich der Umsatz über die Slots verteilt ist (0 = alle gleich, 1 = ein Slot bekommt
  alles).
- **Betreiber-Karte:** Jede Kachel ist ein Betreiber, die Fläche ist sein Anteil an der Epoche.
  Deklarierte Betreiber haben sich selbst eingetragen; „unattributed“ sind Slots ohne nachgewiesenen
  Eigentümer. Betreiber können ihren Eintrag per Pull Request auf GitHub korrigieren oder ergänzen.
- **Tabelle und Verteilung:** nach Umsatzanteil bzw. Umsatz der Epoche sortiert.
- Eine **laufende Epoche** ist noch nicht abgeschlossen: Ihre Auszahlungen stehen erst beim Abschluss
  fest.

### Burn

Die Frage: **Wie viel QU wird pro Tag verbrannt, und von welchem Contract?**

- Gezählt aus den einzelnen Burn-Ereignissen, nicht aus der Summe der RPC (die sich nur an
  Epochengrenzen bewegt). Jeder Balken ist eine Periode, die Linie die laufende Summe.
- **Burns mit Contract-Zuordnung** stehen bewusst in einem eigenen Panel. Sie sind eine andere Art von
  Burn und werden nie mit den Transfers oben addiert.
- **Epoche** und **Jahr** sind gesperrt, bis ein ganzer Tag gemessen ist, weil ein Teiltag sonst wie
  eine vollständige Periode aussähe.

### Kurs

Die Frage: **Was macht der Kurs rund um die Computor-Auszahlungen?**

- Einmal pro Woche, beim Epochenwechsel (mittwochs 12:00 UTC), zahlt das Protokoll alle 676 Computors auf
  einmal aus. Diese Auszahlungen sind Emission, keine Überweisungen; die öffentliche RPC führt sie nicht.
  Deshalb gibt es diesen Vergleich sonst nirgends.
- Der Kurs kommt aus Qubics eigener RPC, nicht direkt von einer Börse.
- **Kalender:** ein Feld je Tag, eingefärbt nach der Bewegung gegen den Vortag. Nicht gemessene Tage sind
  schraffiert.
- **Trendlinien:** Eine Linie endet nur, wenn sie gebrochen oder durch eine bessere ersetzt wird; ihre
  Anker verschieben sich nie. Das Archiv zeigt alle Linien eines Zeitraums.

### Mining

Die Frage: **Wie sieht die Ameisenkolonie (das Mining) gerade aus?**

- Alles kommt live von einem Qubic-Node: Aktivität des Schwarms, Zustand des Nodes, Task-Profil,
  Revenue-Verteilung.
- Ein Node antwortet nur für **jetzt**. Was nicht gemessen wurde, lässt sich nicht nachträglich
  rekonstruieren. Jeder Punkt im Verlauf ist eine echte Messung.
- Die **Revenue-Verteilung** während einer Epoche ist laut Core-Dokumentation näherungsweise; genau ist
  sie erst am Epochenende.

### Ticks

Die Frage: **Was macht das Netzwerk in dieser Sekunde?**

Jeder Tick fliegt als Würfel herein: Nummer, Leader, Transaktionen, Burns, Mining-Lösungen,
Contract-Aufrufe, übertragen von einer Bob-Node. Gespeichert wird nichts; die Seite zeigt das Netzwerk,
wie es gerade passiert. Sie läuft auch auf dem Handy.

### BTC

Die Frage: **In welche Richtung ging Bitcoin in dieser Stunde, und was macht die Ameisenkolonie damit?**
Ausführlich in [Abschnitt 4](#4-die-btc-seite-ausführlich).

### Status & Log

Eine Betriebsseite: vier Prüfungen zeigen, ob der Dienst Daten bekommt, dazu die gespeicherten Epochen
und die letzten Zeilen des Ingest-Logs. Sie aktualisiert sich alle 15 Sekunden selbst. Nützlich, wenn
eine Seite auffällig lange „lädt“.

## 4. Die BTC-Seite ausführlich

### Worum es geht

Seit Epoche 240 wird Qubics Mining an der echten Richtung von Bitcoin gemessen. Jede Stunde speichern die
Nodes den BTC/USDT-Kurs (Quelle Binance) über Qubics Preis-Oracle on-chain. Die Ameisenkolonie sucht
Netze, deren Ausgabe „rauf“ (▲) oder „runter“ (▼) trifft. Die Seite liest die Kurse von einer Qubic-Node,
nie direkt von einer Börse.

### Sprungmarken

Unter dem roten Hinweis „Keine Kaufempfehlung“ steht eine Leiste mit einem kurzen Namen für jeden Bereich
der Seite, zum Beispiel **100 Std.** oder **Warnzeichen**. Ein Klick gleitet dorthin. Die Leiste bleibt
beim Scrollen oben stehen und hebt den Bereich hervor, den man gerade liest. Auf schmalen Bildschirmen
lässt sie sich seitlich schieben.

### Der Tipp dieser Seite

- Die Seite baut die Netze der Kolonie mit dem eigenen Referenzcode von qubic/core nach und prüft jedes
  nachgebaute Netz gegen den Fehlerwert, den die Node protokolliert hat.
- Getippt wird vom Netz mit der **besten Bilanz** auf den letzten 48 Stunden, die es nicht kennen konnte,
  nicht vom Netz mit dem besten Score.
- Jeder Tipp steht fest, **bevor seine Stunde beginnt**, und wird danach an der Richtung gemessen, die das
  Netz selbst gespeichert hat.
- **„?“** ist eine Enthaltung: weder Treffer noch Fehler.
- Der Strich bei **50 %** in den Balken ist ein Münzwurf. „immer ▲“, „immer ▼“ und „wie Vorstunde“ zeigen
  zum Vergleich, was drei einfache Regeln auf denselben Stunden erreicht hätten.

### Vortraining (erste 24 Stunden)

Die Netze beginnen jede Epoche neu (Mittwoch 12:00 UTC). Nach Come-from-Beyond sind ihre Antworten in den
ersten 24 Stunden noch keine Vorhersage. Die Seite markiert diese Stunden („Vortraining bis …“, oranger
Rand im Stundenstreifen), zeigt und zählt sie aber weiterhin.

### Stunden, in denen das Netzwerk stillstand

Steht das Netzwerk still, konnte niemand seine Antworten erneuern. Solche Stunden sind im Stundenstreifen
schraffiert („nicht gezählt“) und zählen in keiner Trefferquote dieser Seite. Nur die eigene Rangliste des
Cores enthält sie, weil der Core sie mitzählt.

### Die offizielle Zählung (Core)

Seit Core v1.314.0 zählt das Netzwerk die Vorhersagen selbst, für jeden Computor und seit Epoche 243 auch
für jeden Kandidaten (Miner ohne Computor-Platz). Die Seite zeigt diese Zählung **neben** ihren eigenen
Tipps, nie vermischt:

- **Offizielle Nr. 1:** die Antwort der Identität, die beim Schließen jeder Stunde die Rangliste des Cores
  anführte. Nach Trefferquote rankt der Core erst ab 50 richtigen Stunden.
- **Abstimmung:** die einfache Mehrheit der Antworten aller qualifizierten Computoren. Der Core selbst
  stimmt nicht ab; das ist eine Zusammenfassung.
- **Konsens (55 %):** wie die Abstimmung, aber nur, wenn mindestens 55 % auf einer Seite liegen. Die Marke
  stammt vom Jetski ANN Explorer bzw. qubic.church, sie ist keine Regel des Cores.
- **24-Stunden-Bester:** die Identität, Computor oder Kandidat, mit den meisten Treffern auf den letzten
  24 gezählten Stunden. Das ist die Lesart dieser Seite, der Core berechnet ihn nicht selbst.
- **Die letzten 100 Stunden:** die zehn besten Identitäten nur über die letzten 100 Stunden, weil die
  Netze während einer Epoche neu trainiert werden. Die Besten von vielen liegen auch durch reines Glück
  weit über 50 %: Mit Münzwurf-Antworten kam der erste Platz in unserem Test auf etwa 67 %.

Eine Antwort des Cores muss seit Epoche 243 **60 Minuten vor Ende** ihrer Stunde feststehen, also bevor
die Bewegung beginnt. Die eigenen Tipps der Seite stehen noch früher fest.

### Warnzeichen

Der Core verhindert Schummeln nicht; laut Come-from-Beyond sollen Explorer Schummler herausfiltern. Das
Panel **Warnzeichen** zeigt, was die öffentlichen Daten dazu hergeben. Es ist kein Urteil: Woher die
Antworten eines Netzes kommen, lässt sich nicht beweisen.

- **Oben (Chips):** wie viele Computors einen Hinweis haben, nach Art aufgeteilt, und wie viele Stunden
  der Epoche gelesen sind.
- **Frisch gegen alt:** wie oft Antworten richtig waren, die erst in der Stunde vor dem Annahmeschluss
  kamen, verglichen mit Antworten, die 1–23 bzw. mindestens 24 Stunden vorher feststanden. Würde jemand
  seine Antwort von außen aussuchen (Chart, Bot, Spitzenreiter), lägen die frischen deutlich höher.
- **Strähnen-Test:** Bleiben die Identitäten, die in den letzten 4, 12, 24, 48 oder 100 Stunden am besten
  waren, in der nächsten Stunde richtig? Werte um 50 % heißen: Die Bilanz sagt nichts über die nächste
  Stunde.
- **Tabelle pro Computor:** Trefferquote über 24, 48 und 100 Stunden (Maus auf die Zahl: richtige von
  gezählten Stunden), die Fehler des Netzes, das gerade antwortet, der beste Fehler jetzt und vor 24
  Stunden, Lösungen und neue Netze der letzten 24 Stunden. Umschalter oben rechts: nur Computors mit
  Hinweis oder alle.
- **Hinweise:** *antwortet mit mehr als 4100 Fehlern* (nur Epoche 245: so ein Netz durfte ein Kandidat nicht nutzen),
  *keine neue Lösung in 24 h*, *altes Netz erneut geschickt* (ein neues Netz, das für alle offenen Stunden
  dieselben Antworten gibt wie das vorige).
- **Verbindungsrichtung (seit Epoche 245):** Jedes Neuron eines Netzes liest 2 andere. Laut Come-from-Beyond
  kann bei einem schummelnden Modell fast jede Verbindung zur kleineren (oder größeren) Nummer gehen. Die
  Seite zählt das bei jedem Netz, das sie ohnehin nachbaut, also bei den besten Computors: wie viele
  Identitäten geprüft sind, welcher Anteil der Verbindungen zu einer kleineren Nummer geht (bei Zufall etwa
  50 %), wie viele höchstens zum direkten Nachbarn k−1 oder k+1 gehen (bei Zufall etwa 2 von 256) und
  welche Netze einen Hinweis haben: *fast alle Verbindungen in eine Richtung* oder *fast alle zum direkten
  Nachbarn* (jeweils ab 90 %). Vor Epoche 245 hatte die Richtung keine Bedeutung und wird nicht gezählt.

Die Zahlen werden nach jeder Stunde aus den Logs neu gerechnet. Nach einem Neustart des Servers liest er
die ganze laufende Epoche nach (etwa 25 Minuten). „Neue Netze“ sieht er erst ab dem Neustart.

### Änderungen

Ganz unten steht die Karte **Änderungen**: was in der Community gewünscht wurde, was die Seite von sich
aus angepasst hat (etwa an eine neue qubic/core-Version) und was daraus wurde, die älteste zuerst. Der
Link darunter führt zu [`CORE_RELEASES.de.md`](CORE_RELEASES.de.md), der Übersicht, was sich mit jeder
qubic/core-Version geändert hat.

## 5. Häufige Fragen

**Ist die BTC-Vorhersage eine Handelsempfehlung?**
Nein. Sie ist ein Forschungsexperiment des Qubic-Netzes. Im Rückblick sehen einzelne Netze oft sehr gut
aus; wer über einige Stunden der Beste war, ist es danach oft nicht mehr. Die Seite zeigt deshalb
Trefferquoten mit ihrer Spanne und den Vergleich mit einfachen Regeln.

**Warum gibt es Stunden ohne Tipp?**
Siehe [Abschnitt 6](#6-wenn-etwas-nicht-stimmt): die Lücke am Epochenende, ein neues Core-Update oder
eine laufende Nachberechnung.

**Warum unterscheiden sich unsere Tipps und die offizielle Zählung?**
Sie beantworten verschiedene Fragen: Unsere Tipps stehen vor der Stunde fest und kommen vom Netz mit der
besten Bilanz. Die offizielle Zählung nimmt die Antwort jeder Identität zur Frist des Cores. Beide werden
auf denselben Stunden verglichen.

**Warum fehlen ältere Daten?**
Die Aufzeichnung beginnt mit der ersten Messung dieses Servers. Was davor lag, wird nicht nachgetragen,
weil eine Node nur für die laufende Epoche antwortet.

**Wann sind die Zahlen einer Epoche endgültig?**
Mit dem Epochenwechsel (mittwochs 12:00 UTC). Bis dahin sind Werte der laufenden Epoche vorläufig.

**Wie korrigiere ich meinen Betreiber-Eintrag?**
Per Pull Request im GitHub-Repository; der Link „GitHub“ steht unten auf der Seite.

## 6. Wenn etwas nicht stimmt

| Was du siehst | Was es bedeutet | Was du tun kannst |
|---|---|---|
| „Bericht wird erstellt“ / „lädt…“ bleibt lange stehen | Der Ingest-Dienst holt die Epoche gerade von der Chain; der Report erscheint, sobald mindestens eine Epoche abgeschlossen ist. | Warten; die Seite **Status & Log** zeigt, woran es liegt. |
| BTC: die letzten Stunden vor dem Epochenwechsel ohne Tipp (Tooltip „168 Stunden“) | Jede Epoche hat Platz für 168 Stunden-Tipps; die Stunden danach bis zum Wechsel bekommen keinen, auch nicht im Netzwerk selbst. | Nichts; mit der neuen Epoche geht es weiter. |
| BTC: nach einem Epochenwechsel länger kein Tipp | Meist hat eine neue qubic/core-Version die Netze geändert, und der Nachbau dieser Seite muss nachziehen. Die Seite zeigt dann absichtlich keinen Tipp statt eines falschen. | Unten in **Änderungen** bzw. in `CORE_RELEASES.de.md` nachsehen. |
| BTC: oranger Rand, „Vortraining“ | Die ersten 24 Stunden der Epoche, siehe oben. | Diese Tipps mit Vorsicht lesen. |
| BTC: schraffierte Stunde, „nicht gezählt“ | Das Netzwerk stand in dieser Stunde still. | Nichts; sie zählt in keiner Trefferquote. |
| Schraffierte oder graue Felder, Lücken in Kurven | Nicht gemessen. | Nichts; eine Lücke ist eine Lücke in der Messung, kein Fehler der Anzeige. |
| Mining: „kein Node antwortet“ | Kein Qubic-Node hat auf die Abfrage geantwortet. | Später erneut ansehen. |
| Werte wirken veraltet | Der Browser zeigt eventuell eine alte Version. | Seite neu laden; hilft das nicht, **Status & Log** prüfen. |

## 7. Begriffe

| Begriff | Bedeutung |
|---|---|
| **Epoche** | Eine Woche im Qubic-Netzwerk, von Mittwoch 12:00 UTC bis Mittwoch 12:00 UTC. |
| **Computor** | Einer der 676 Plätze, die das Netzwerk betreiben und dafür am Epochenende ausgezahlt werden. |
| **Kandidat** | Ein Miner ohne Computor-Platz, der um einen Platz konkurriert. |
| **Betreiber** | Wer einen oder mehrere Computor-Slots hält. |
| **Tick** | Ein Schritt des Netzwerks; jeder Tick hat einen Leader und kann Transaktionen enthalten. |
| **Ameisenkolonie** | Qubics Mining: Miner verbessern Netze, die auf echten Daten bewertet werden (seit Epoche 240: die BTC-Richtung). |
| **Netz / ANN** | Ein kleines künstliches neuronales Netz; jede Mining-Lösung ist ein solches Netz. |
| **Fehler** | Wie viele Stunden ein Netz im Jahresrahmen (8760 Stunden) falsch hat. Weniger ist besser. |
| **Tipp (Call)** | Die Richtung, die ein Netz für eine kommende Stunde ausgibt: ▲ rauf, ▼ runter, ? Enthaltung. |
| **Trefferquote** | Richtige Tipps geteilt durch gewertete Tipps. 50 % entspricht einem Münzwurf. |
| **Offizielle Zählung** | Die eigene Zählung des Qubic-Cores, nach der die Computor-Plätze vergeben werden. |
| **Warnzeichen** | Ein Hinweis aus öffentlichen Daten, dass ein Computor nicht trainiert, sich nicht verbessert oder mit einem schwachen Netz antwortet. Kein Beweis für Schummeln. |
| **Frisch / alt** | Eine Antwort ist frisch, wenn ihre Lösung in der Stunde vor dem Annahmeschluss kam, alt, wenn sie mindestens 24 Stunden vorher feststand. |
| **Vortraining** | Die ersten 24 Stunden einer Epoche, in denen die Netze noch nicht als Vorhersage gemeint sind. |
| **Burn** | QU, die dauerhaft vernichtet werden. |
| **Nakamoto-Koeffizient** | Die kleinste Zahl von Slots, die zusammen ein Drittel des Umsatzes kontrollieren. |
| **Gini** | Maß für Ungleichheit, von 0 (alle gleich) bis 1 (einer bekommt alles). |
| **qubic/core** | Die Software der Qubic-Nodes; jede neue Version kann ändern, was diese Seite tun muss. |
