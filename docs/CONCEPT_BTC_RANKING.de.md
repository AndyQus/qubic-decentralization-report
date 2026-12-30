# Konzept: Das Netz für den Tipp nach seiner Vorhersage wählen (BTC-Seite)

Stand: 2026-11-24 · umgesetzt in **v0.17.0**, live ab Epoche 241 (Wechsel am 2026-11-25; Epoche 240 war die Testepoche)
Baut auf `docs/CONCEPT_BTC_PREDICTION.de.md` auf (Nachbau der Netze, Stufe 2).

**English version:** [CONCEPT_BTC_RANKING.md](CONCEPT_BTC_RANKING.md). Beide Fassungen sagen
dasselbe; eine Änderung an der einen wird auch in der anderen gemacht.

Dieses Dokument hält fest, **warum** die BTC-Seite ihr Netz so wählt, wie sie es tut. Grundlage
ist der Austausch mit Come-from-Beyond (CFB) vom 2026-11-24. Wer später etwas ändert, findet
hier, was CFB gesagt hat, was wir daraus gemacht haben und welche Werte noch offen sind.

---

## 1. Der Austausch mit CFB (2026-11-24, Discord)

### CFBs Hinweis (19:56)

> "Hi. I heard you use top 1 model for predictions. You should use another rating to get which
> model is top 1. Instead of best score -- use model which predicts the most accurate. Score
> based on historical data is a kludge, we use it only until we see which model predicts the
> best."

**Was er meint:** Der Score ist die Fehlerzahl eines Netzes über den Jahresrahmen (8760 Stunden
plus Shift). Er misst, wie gut ein Netz eine **bekannte** Folge nachbildet. Das ist
Kurvenanpassung. Bei 1024 Neuronen und tausenden Mutationen pro Stunde gewinnt so das am
stärksten angepasste Netz, nicht das, das am besten vorhersagt. Qubic nutzt den Score fürs
Mining nur, bis sichtbar ist, welche Netze wirklich treffen.

**Was wir bis v0.16.14 taten:** `Tracker._step` in `qdr/colony.py` nahm
`best_ant_solutions(epoch, 1)`, also das Netz mit dem geringsten protokollierten Fehler. Es baute
dessen Linie nach, und dieses eine Netz gab den Tipp. Genau dieses „Top 1 nach Score“ meint CFB.

### Unsere Antwort mit dem Vorschlag (20:27)

> Thanks for the hint, that makes sense. Here is how we would do it:
>
> - The networks have no inputs, so each network's output for every hour is fixed the moment it
>   is created (anchor tick).
> - For every network we rebuild, we count hits only on hours the oracle stored after that
>   network's anchor tick. These are genuine forecasts, not curve fitting.
> - We rebuild the lineages of the top trees. Every node along them is a candidate.
> - The network with the best measured hit rate makes the call. It only counts after a minimum
>   number of hours, and we rank by the conservative lower bound of the rate, so a network cannot
>   win by luck. Until enough hours are measured, we fall back to the score and say so on the
>   page.
> - Every call is stored before its hour and never changed. Each call records which rule picked
>   it.
>
> Three questions:
> 1. What window do you mean by "most accurate": all live hours of the epoch, or a rolling
>    window, e.g. the last 24 or 72 hours?
> 2. Should a "?" (trit 2) count as a miss, as the scorer does, or as an abstention?
> 3. Is the core going to rank by prediction accuracy itself, or publish the best networks'
>    outputs? Then we would take the data from there and keep our rebuild only as a cross-check.

### CFBs Antworten (20:30)

> 1. I don't know, we cannot use whole epoch because models are retrained, pick some number from
>    practice
> 2. Abstention
> 3. Core will do that because need it for correct list of future computors

### Was daraus folgt

| Frage | CFBs Antwort | Unsere Entscheidung |
|---|---|---|
| 1. Zeitfenster | Nicht die ganze Epoche, weil die Modelle neu trainiert werden. Die Zahl soll sich aus der Praxis ergeben. | **Gleitendes Fenster von 48 Live-Stunden** als Startwert, einstellbar (`QDR_COLONY_WINDOW_H`). Nach den ersten Epochen anhand der Daten prüfen (Abschnitt 6). |
| 2. „?“ (Trit 2) | Enthaltung | „?“ zählt weder als Treffer noch als Fehler, **beim Ranking und in allen Quoten der Seite**. Bis v0.16.14 zählte es als Fehler. |
| 3. Rangliste im Core | Der Core wird das selbst tun, weil er es für die richtige Liste der künftigen Computoren braucht. | Unser Ranking ist eine Übergangslösung und später eine **Gegenprobe**. Sobald der Core es veröffentlicht (neue Nachrichtentypen ≥ 82, siehe Skill `pruefe-btc-vorhersage`), nehmen wir die Daten von dort. |

Bemerkenswert an Antwort 3: Die Vorhersagegüte soll künftig mitbestimmen, wer Computor wird.
Das Ranking ist also nicht nur eine Frage unserer Seite, sondern des Protokolls.

---

## 2. Die Einsicht, die es machbar macht

Die Netze haben **keine Eingänge**. `calls()` in `tools/replayer/replay_bpp9000.cpp` lässt das
Netz aus seinem Startzustand laufen und liest die Ziele nie. Die Ausgabe eines Netzes für jede
Stunde steht also fest, **sobald das Netz existiert**.

Daraus folgt: Für jedes nachgebaute Netz lässt sich **rückwirkend und trotzdem ehrlich**
ausrechnen, wie es jede Stunde getippt hätte, die es bei seiner Entstehung nicht kannte. Wir
müssen nicht tagelang warten, um eine Bilanz zu haben. Und wer eine Linie nachbaut, hat jeden
Vorfahren gleich mit. Jeder Knoten ist ein eigenes, geprüftes Netz und damit ein Kandidat.

```
 Stunde h:         h1    h2    h3    h4    h5    h6    h7
 gespeichert in:  1000  1010  1020  1030  1040  1050  1060   (Tick)
 Netz geboren in Tick 1015
   zählt Stunde h, wenn h-2 NACH der Geburt gespeichert wurde:
   h-2 = h3 (1020) → h5 zählt;  h4, h6 … zählen auch;  h1-h4 nicht
```

**Die Regel im Detail** (`net_record`): Eine Stunde *h* zählt für ein Netz nur, wenn die Stunde
*h−2* in einem Tick **nach** dem Tick des Netzes gespeichert wurde. Das Oracle speichert eine
Stunde frühestens 300 s nach ihrem Ende. *h−2* wird also ein paar Minuten nach Beginn von *h−1*
gespeichert, und das Netz existierte sicher, bevor *h* begann. Diese Grenze ist strenger als
„nach dem Anker-Tick“ aus der Nachricht an CFB. Sie verhindert auch, dass ein Miner, der den
Binance-Kurs schon kennt, ein Netz kurz vor dem Speichern einer Stunde passend einreicht. Der
Preis dafür ist eine Stunde Bilanz pro Netz.

## 3. Die Regel

1. **Kandidaten:** alle nachgebauten und geprüften Netze der laufenden Epoche, also alle Knoten
   der nachgebauten Linien.
2. **Linien:** die beste Linie nach Score (wie bisher) und die besten Linien der nächsten
   Identitäten, je Identität ihr bester Baum. Zusammen sind es `QDR_COLONY_LINES` = 4.
3. **Bilanz:** Treffer und Fehler auf den Stunden aus Abschnitt 2, nur innerhalb der letzten
   48 Live-Stunden. „?“ oder eine fehlende Ausgabe ist eine Enthaltung.
4. **Rang:** die untere Grenze des 95-%-Wilson-Intervalls der Trefferquote. So schlägt 5 von 5
   (untere Grenze 57 %) nicht automatisch 60 von 100 (50 %), und kleine Stichproben werden
   bestraft. Bei Gleichstand gewinnt das Netz mit mehr Stunden, dann mit höherem Shift, dann mit
   weniger Fehlern, dann das neuere.
5. **Mindeststichprobe:** Ein Netz braucht 12 entschiedene Stunden (Treffer + Fehler), um gewählt
   zu werden (`QDR_COLONY_MIN_DECIDED`).
6. **Rückfall:** Solange kein Netz 12 Stunden hat, also etwa in den ersten 14 Stunden jeder
   Epoche, tippt das Netz mit dem besten Score. Der Tipp wird als `fallback` gespeichert, und die
   Seite sagt das.

### Beide Regeln laufen parallel

Jede Stunde werden **zwei** Tipps gespeichert. Beide werden vor ihrer Stunde festgehalten und nie
geändert.

| Regel | Tabelle | Netz |
|---|---|---|
| `score` | `btc_calls` (unverändert seit v0.16.0) | das vollständig nachgebaute Netz mit dem besten Score |
| `accuracy` | `btc_calls_accuracy` (neu) | das Netz mit der besten Bilanz, sonst das Score-Netz (`fallback` = 1); dazu `net_hits`, `net_decided` und `net_abstained` zum Zeitpunkt der Wahl |

Die Seite zeigt den Tipp der Regel `accuracy`. Für Stunden vor v0.17.0 gibt es nur Tipps nach
Score. Unter der Trefferquote stehen beide Regeln auf **denselben** Stunden nebeneinander.

**Warum parallel:** Läuft bei der neuen Regel etwas schief, läuft die alte unverändert weiter und
die Daten haben keine Lücke. Dazu können wir belegen, ob CFBs Regel wirklich besser trifft. Das
ist auch die Antwort, die wir CFB später geben können.

**Gegen Selbstbetrug:** Wer aus vielen Netzen das mit der besten Bilanz wählt, erwischt oft das
glücklichste (Winner's Curse). Deshalb wird nicht die rückwirkend beste Bilanz bewertet, sondern
die **Auswahlregel**: Jeder Tipp der Regel steht vor seiner Stunde fest.

## 4. Umsetzung (v0.17.0)

| Baustein | Was |
|---|---|
| `qdr/colony.py` | `hour_points`, `net_record`, `wilson_low`, `select_network`. `Tracker._advance` baut eine Linie inkrementell nach und speichert die Ausgaben jedes geprüften Netzes, `_side_lines` die weiteren Linien reihum, `_rank` erstellt die Rangliste, `_call` schreibt beide Tipps. Ein Netz einer Nebenlinie, das seinen Fehler nicht trifft, wird samt Nachfolgern beiseitegelegt. Die Score-Linie bricht dabei nicht ab. |
| `qdr/store.py` | Tabellen `colony_outputs` (168 Trits je Netz) und `btc_calls_accuracy`. Dazu `best_ant_solutions_per_identity`. |
| `judge`/`rate` | „?“ ist eine Enthaltung: `hit` = null, `abstained` = true. `rate.calls` zählt nur entschiedene Tipps. |
| `/v1/btc` | `call.rule`, `call.fallback`, `call.network.record`; `call.rules` (beide Regeln); `call.selection` (Regel, Fenster, Rangliste der besten 10, Linien); `stats.rules` (beide Quoten auf denselben Stunden). |
| `dashboard/btc.html` | Der Satz unter dem Tipp nennt die Bilanz des Netzes oder den Rückfall. Die Rangliste steht unter „Wie die Tipps entstehen“, der Regelvergleich unter der Trefferquote. „?“ ist überall eine Enthaltung. |
| Tests | `tests/test_colony.py`: Grenze „nicht gekannt“, Fenster, Enthaltung, Wilson, Auswahl und Rückfall, zweite Linie, Nebenlinie mit falschem Fehler, API mit beiden Regeln. |

## 5. Rechenbudget

Ein Walk dauert etwa 11 s auf einem Kern. Die Score-Linie bekommt wie bisher bis zu 25 Walks pro
Schritt, die anderen Linien zusammen 10 (`QDR_COLONY_SIDE_WALKS`). Den ersten Platz bekommt
dabei jedes Mal eine andere Linie. Eine neue Linie ist 100 bis 150 Knoten tief, ihr Aufholen
dauert also einige Stunden. In dieser Zeit sind ihre bisherigen Knoten schon Kandidaten. Die
Ausgaben eines Netzes kosten einen einzigen Rollout (Millisekunden). Insgesamt ist das bis zu
etwa eine halbe Stunde Rechenzeit eines Kerns pro Stunde.

## 6. Offen und zu beobachten

- **Fenster (48 h) und Mindeststichprobe (12):** Beide Werte sind Startwerte „aus der Praxis“,
  wie CFB es wollte. Nach ein bis zwei Epochen anhand von `stats.rules` und der Rangliste prüfen:
  Wechselt das gewählte Netz zu oft, ist das Fenster zu kurz. Gewinnen alte Netze, die längst
  überholt sind, ist es zu lang.
- **Anzahl der Linien (4):** Mehr Linien bedeuten mehr Kandidaten, aber auch mehr Rechenzeit.
  Prüfen, ob die Nebenlinien mithalten (`call.selection.lines`, Zustand `waiting`).
- **Core-Ranking:** Sobald der Core die Vorhersagegüte selbst veröffentlicht (CFB, Antwort 3),
  dessen Daten übernehmen und unser Ranking als Gegenprobe zeigen. Das kommt mit v1.314.0, siehe
  Abschnitt 9.
- **Fenster und Ensemble nachgerechnet (2026-12-05):** 24 h schlechter als 48 h, Ensemble ohne
  belastbaren Vorteil; offen ist, ob die offiziellen Antworten Kandidaten werden. Siehe Abschnitt 13.
- **Epoche 243 (v1.316.0):** Frist vor der Stunde, Kandidaten, 24-Stunden-Bester als unsere Umsetzung
  von CFBs Ankündigung; wie Qubic es genau macht, ist offen. Siehe Abschnitt 14.
- **Rückmeldung an CFB:** Nach der ersten vollen Epoche die Zahlen „nach Bilanz gegen nach
  Score“ schicken.

---

## 7. Erste Messung: Live-Test vor dem Deploy (2026-11-24, Epoche 240)

**Aufbau:** Image v0.17.0 lokal gebaut, Tracker im Container mit dem echten Replayer gegen das
Live-Netz. Die Datenbank war eine Wegwerf-Datei, das Skript lag im Scratchpad. Damit der Test
kurz blieb, las der Scan nur die ersten 6.000 Ticks der Epoche, und pro Schritt waren 6 + 6
Walks erlaubt. Die Linien waren deshalb kurz, aber alle Netze echt und geprüft.

**Ergebnis:**

| Schritt | Dauer | Was passierte |
|---|---|---|
| 0 | 278 s | 6 Walks Score-Linie (Tiefe 6 von 145), 6 Walks Nebenlinie 2. Linien 3 und 4 `waiting`. Rangliste erstellt, **Treffer-Tipp nach Bilanz** geschrieben (kein Rückfall). |
| 1 | 272 s | Score-Linie Tiefe 12. Diesmal kam Nebenlinie 3 zuerst an die Reihe, wie vorgesehen. Neues Netz an der Spitze. Der Tipp für dieselbe Stunde wurde **nicht** überschrieben (`new: false`). |
| 2 | 20 s | `no-task`: Ein Node antwortete nicht auf die Task-Abfrage. Das ist das bekannte, vorübergehende Verhalten; der nächste Schritt versucht es erneut. |

- 24 Netze aus 3 Identitäten gespeichert, jedes mit genau 168 Trits.
- Einen Score-Tipp gab es nicht, weil die Score-Linie noch nicht vollständig nachgebaut war.
  Das ist gewollt: Der Score-Tipp kommt nur vom vollständigen Blatt.
- Die Spitze der Rangliste nach Schritt 1:

| Netz (Tick) | Tiefe | Fehler (Score) | Richtig | Quote | Mindestens (Wilson) |
|---|---|---|---|---|---|
| 91.912.523 | 8 | 4146 | 34 / 46 (2 ?) | 73,9 % | 59,7 % |
| 91.912.518 | 7 | 4157 | 33 / 47 (1 ?) | 70,2 % | 56,0 % |
| 91.912.513 | 6 | 4170 | 31 / 47 (1 ?) | 66,0 % | 51,7 % |
| 91.911.185 | 1 | 4265 | 29 / 46 (2 ?) | 63,0 % | 48,6 % |

**Was das zeigt:**

- Frühe Netze mit **schlechtem** Score (über 4100 Fehler; das Blatt der Linie hat 3431) treffen
  auf den Stunden, die sie nicht kannten, deutlich besser als 50 %. Score und Vorhersage sind
  also nicht dasselbe. Das stützt CFBs Hinweis.
- **Vorsicht:** Bei vielen Kandidaten liegt das beste fast immer über 50 %, auch durch Glück
  (Winner's Curse). Ob die Regel wirklich etwas taugt, zeigt erst der Vergleich der vorab
  festgehaltenen Tipps beider Regeln (`stats.rules`), nicht diese Rangliste.
- Ein Schritt mit 12 Walks dauerte etwa 4,5 Minuten, also gut 11 s pro Walk, wie gemessen.

## 8. Betrieb: wie es läuft und woran man es sieht

**Ein Schritt des Trackers** (`scripts/ingest.py`, Thread `colony-tracker`, etwa jede Minute
oder sobald der vorige Schritt fertig ist):

1. Task und Preisreihe vom Node lesen, `dataHash` prüfen.
2. Neue Lösungen aus den Bob-Logs lesen (`scan`).
3. Score-Linie: bis zu 25 Walks. Jedes geprüfte Netz bekommt seine 168 Trits in
   `colony_outputs`.
4. Rangliste aus allen gespeicherten Netzen der Epoche (`_rank`).
5. Für die kommende Stunde beide Tipps schreiben, sofern sie noch nicht begonnen hat und das
   Oracle sie noch nicht kennt.
6. Nebenlinien: zusammen bis zu 10 Walks, jedes Mal eine andere zuerst. Ihre neuen Netze kommen
   im nächsten Schritt in die Rangliste (seit v0.17.2; vorher standen die Nebenlinien vor dem Tipp).

**Beim Deploy (Neustart):** Der Replayer startet neu und lädt pro Linie das zuletzt gespeicherte
Netz (`colony_nets`). Der Score-Tipp läuft deshalb ohne Lücke weiter. Netze aus der Zeit vor
v0.17.0 haben noch keine Trits. Für das geladene Netz werden sie sofort berechnet, für ältere
Vorfahren nicht. Die Nebenlinien werden von vorn nachgebaut, ihre frühen Netze haben aber schon
eine Bilanz.

**Beim Epochenwechsel:** Neuer Spectrum-Digest → neuer Pool (512 MB, als Datei unter
`DATA_DIR/raw`), Replayer-Neustart, alte Netze und Trits werden gelöscht (eine Epoche bleibt).
In den ersten etwa 14 Stunden hat kein Netz 12 gewertete Stunden. Die Treffer-Regel fällt dann
auf den Score zurück (`fallback` = 1), und die Seite sagt das.

**Woran man sieht, ob es läuft** (`GET /v1/btc`):

| Feld | Gesund | Wenn nicht |
|---|---|---|
| `call.tracker` | `tracking` oder `catching-up` | Grund in `call.reason` / `call.detail` |
| `call.rule` | `accuracy` | `score`: Stunde vor v0.17.0 oder kein Tipp der Treffer-Regel |
| `call.fallback` | `false`, sobald ein Netz 12 Stunden hat | `true` am Epochenanfang ist normal |
| `call.selection.chosen` | ein Netz mit `decided` ≥ 12 | `null` = Rückfall auf den Score |
| `call.selection.lines[].state` | `tracking` / `catching-up` | dauerhaft `waiting` = zu wenig Walks; `mismatch` = Linie beiseitegelegt; `lineage-incomplete` = Vorfahren fehlen in den Logs |
| `stats.rules` | beide Quoten auf denselben Stunden | `null` = noch kein Treffer-Tipp |

**Stellschrauben** (Umgebungsvariablen, ändern nur per neuem Image, weil wir keinen Serverzugang
haben): `QDR_COLONY_LINES`, `QDR_COLONY_SIDE_WALKS`, `QDR_COLONY_WINDOW_H`,
`QDR_COLONY_MIN_DECIDED`, siehe README.

**Vorfall beim ersten Deploy (v0.17.0, 2026-11-24):** Der neue Tracker schloss auf
report.qubic.tools über 30 Minuten keinen Schritt ab. Es gab keine Rangliste und keinen Tipp für
die nächste Stunde. Ursache war die Abfrage „bester Tipp je Identität“ (`best_ant_solutions_per_identity`):
Als Fensterfunktion sortierte sie in jedem Schritt alle angenommenen Lösungen der Epoche, und eine
Epoche hat Millionen davon. Gemessen bei 3 Mio. Zeilen: 54 s auf einem Desktop, gegenüber 0,04 s
für die alte Abfrage. Der Live-Test vorher hatte nur die ersten 6.000 Ticks gelesen und konnte das
nicht zeigen. **Behoben in v0.17.2:** Die Abfrage liest den Index (epoch, score) in Score-Reihenfolge
und hört bei der vierten Identität auf (0,055 s, gleiches Ergebnis). Außerdem schreibt der Tracker
die Tipps jetzt **vor** den Nebenlinien, damit diese den Tipp nie aufhalten. Nebenlinien fragen
höchstens 5 Nodes nach Tick-Daten und laden fehlende Vorfahren je Linie nur einmal nach.
**Lehre:** Live-Tests mit der Datenmenge einer vollen Epoche machen, nicht nur mit dem Anfang.

**Vorfall beim Epochenwechsel (240 → 241, 2026-11-25):** Ab etwa 14:30 UTC meldete der Tracker
`mismatch`: Ein nachgebautes Netz traf den protokollierten Fehler nicht mehr. Die Tipps kamen nur
noch vom zuletzt geprüften, schwachen Netz (`fallback`). Ursache: Wir lesen die Preisreihe ab
`base_hour` einschließlich, und `shift_limit_at` zählte jeden Punkt mit Append-Tick vor dem Anker.
In Epoche 240 kam die Basisstunde aus der Bootstrap-Datei (Append-Tick 0, übersprungen). In Epoche
241 wurde sie in Epoche 240 live gespeichert (Tick 92239961) und zählte mit. Jedes Shift-Limit lag
damit um eins zu hoch. Das fiel erst auf, als die ersten Netze am echten Limit hätten weiterrutschen
können. **Behoben in v0.17.4:** `live_append_ticks` zählt nur Stunden nach `base_hour`
(doc §2.3a). Geprüft gegen die Node selbst (Nachricht 80) an 8 Ankern: neu immer gleich, alt
immer +1. **Lehre:** Annahmen über die Preisreihe am Epochenrand gegen die Node prüfen, nicht nur
gegen die erste Epoche.

**Rückweg:** Image v0.16.14 erneut pushen. Die neuen Tabellen stören die alte Version nicht.
Die Tipps beider Regeln bleiben gespeichert.

---

## 9. Offizielle Zählung im Core ab v1.314.0 (Stand 2026-11-25)

**Anlass:** Am 25.11. fragte QubicChurch auf Discord, ob wir das v1.314.0-Update gesehen haben:
Der Core zähle jetzt selbst getroffene und gezählte Stunden je ID und ranke ab 12 Treffern nach
Trefferquote, also gebe es einen offiziellen Weg zu zählen.

**Stand im Code:** Ein Release v1.314.0 gibt es noch nicht, aber `develop` enthält PR #1077
„Bpp9000: live feed with prediction“ (gemergt am 23.11.) und die Parameter für Epoche 241
(Tick 92260000). Regeln laut `doc/ant_colony_mining.md` §2.4a:

- **Qualifikation:** eine Identität mit einer angenommenen Lösung mit Shift ≥ 1 oder mit Shift 0
  und höchstens 3504 Fehlern.
- **Umschalten:** Die Epoche wechselt von Training zu Vorhersage, sobald sich 226 Computoren
  qualifiziert haben, aber nicht mehr, wenn höchstens 24 Stunden übrig sind. Ein Wechsel je Epoche.
- **Antwort:** Je Stunde H die Ausgabe des Netzes an der Position für H (dieselben 168 Stunden
  wie bei uns). Nach dem Umschalten ersetzt jede angenommene Lösung der Identität ihre Antworten
  für die offenen Stunden, auch eine schwächere. Frist: 30 Minuten vor dem **Ende** von H.
- **Zählung:** je Identität, über die ganze Vorhersagephase. Keine Antwort (?) zählt als gezählt,
  aber nicht getroffen. Gerankt nach Quote ab 12 Treffern. Gleichstand: mehr gezählte Stunden,
  dann Shift, Fehler, Tick.
- **Die Sitze werden nach dieser Rangliste vergeben** (451 Computoren bleiben, 225 Plätze für die
  Besten aus restlichen Computoren und Kandidaten). Damit hängt die Wahl der Computoren ab
  v1.314.0 an der Vorhersagegüte; das betrifft das Hauptthema dieses Berichts.
- **Lesbar:** Nachrichten 82/83 (Phase) und 84/85 (Stand einer Identität: `hours`, `correct`),
  Operator-Befehl 21 (ganze Rangliste, nicht öffentlich), Event-Logs `PRED_SWI`, `PRED_ANS`
  (Antwort je Identität und Stunde, mit der antwortenden Lösung), `PRED_RES` (Ergebnis je Stunde).

**Unterschiede zu unserer Regel (v0.17):**

| | Core v1.314.0 | wir v0.17 |
|---|---|---|
| Einheit | Identität, Zähler laufen über Netzwechsel weiter | einzelnes Netz |
| Zeitraum | ganze Vorhersagephase | letzte 48 Stunden |
| Schwelle | 12 Treffer | 12 gewertete Stunden |
| „?“ | zählt als falsch | Enthaltung (so hatte CFB es am 24.11. gesagt) |
| Frist | 30 min vor dem Ende der Stunde, also mitten in der Bewegung | vor dem Beginn der Stunde |
| Wer tippt | jede qualifizierte Identität | ein Netz, nach Bilanz gewählt |

**Offene Frage an die Core-Devs:** Die Frist liegt in der Mitte der Stunde, deren Bewegung
vorhergesagt wird. Weil jede neue angenommene Lösung die offenen Antworten ersetzt, könnte ein
Miner um :29 ein Netz veröffentlichen, dessen Antwort zur ersten halben Stunde passt. Ist das
gewollt? (Im Discord-Antwortvorschlag vom 25.11. gestellt.)

**Wann wir umstellen (Empfehlung):**

1. **Jetzt nichts.** Bis zum Umschalten in Epoche 241 gibt es keine offiziellen Zahlen; unser
   Tracker läuft weiter. Nach dem Epochenwechsel prüfen, ob er mit v1.314.0 sauber anläuft.
2. **Sobald Epoche 241 umgeschaltet hat** (Nachricht 82/83 live auf einem Node prüfen, dann
   gibt es echte Daten zum Testen): die offiziellen Zähler lesen und auf der Seite **neben**
   unserer Rangliste zeigen, als Gegenprobe. Dazu die Sitz-Frage für den Bericht.
   **Vorbereitet in v0.17.3:** `antnode` liest Nachricht 82/83 (Phase) und 84/85 (Stand einer
   Identität), aber erst ab Epoche 241, weil ältere Nodes nicht antworten und jede stumme Node
   den vollen Timeout kosten würde. `/v1/btc` liefert `prediction`, die Seite zeigt unter der
   Statuszeile „Trainingsphase: x von 226 Computoren qualifiziert“ bzw. „Vorhersagephase seit …“
   mit Tooltip (de + en). Vor dem Wechsel (25.11., 09:50 UTC) antwortete noch keine Node (alle
   v1.313); das Wire-Format ist also erst nach 12:00 UTC live geprüft.
3. **Ab Beginn von Epoche 242:** der offizielle Erstplatzierte gibt den Tipp der Seite, unsere
   Regel läuft als Gegenprobe mit. Der Wechsel an einer Epochengrenze hält jede Epoche in sich
   einheitlich. Dabei bleibt unsere Frist: gezählt wird die Antwort, die vor Beginn der Stunde
   feststand, nicht die bis :30 nachgereichte.
4. **„?“ angleichen:** In unserer Quote „?“ wie der Core als falsch zählen oder beide Zahlen
   zeigen. Das widerspricht CFBs Aussage vom 24.11.; sie war vor dem Core-Code. Mit Schritt 3
   entscheiden.

## 10. „Die besten Computoren“ auf der Seite (v0.17.6, 2026-11-27)

**Anlass:** Ein User schrieb, einige Computoren lägen über 70 %, und schlug vor, die besten ins
Dashboard zu holen. Die Zahl stimmte: das beste Netz stand bei 34 von 48 = 70,8 % (Wilson-Untergrenze
56,8 %). Zwei Einschränkungen gehören aber dazu, und die Seite zeigt beide:

- **Rückblick ist keine Vorhersage.** Unsere eigenen Tipps, jeder vom Netz mit der jeweils besten
  Bilanz und vor seiner Stunde festgelegt, trafen über dieselbe Zeit deutlich weniger (Stand
  27.11.: 24 von 48 laut `stats.rules.measured`; die Epochenquote aller Tipps 20 von 46). Wer über
  48 Stunden der Beste war, ist es danach oft nicht mehr: Regression zur Mitte.
- **Wir sehen nicht alle Computoren.** Die alte Rangliste zeigte zehn Netze, alle von derselben
  Identität. Wir bauen gleichzeitig `QDR_COLONY_LINES` = 4 Linien nach und wechseln im Lauf der
  Epoche zwischen den Identitäten; jedes nachgebaute Netz bleibt gespeichert. So kamen am 27.11.
  zehn Computoren zusammen (erster Live-Stand nach dem Deploy: 70,8 % bis 50,0 %), aber nie alle 676.

**Umsetzung:**

- `colony.board()` hält **eine Zeile pro Identität** (ihr bestes Netz nach `rank_key`, also nach
  derselben Regel, nach der gewählt wird), mit `strip` – dem Urteil pro Stunde des Fensters
  (`1` richtig, `0` falsch, `?` Enthaltung, `.` nicht gezählt, aus `net_strip()`, das dieselbe
  Regel wie `net_record()` nutzt) –, `wilson`/`wilson_high` (95-%-Spanne) und der 60-stelligen
  Identität (`antask.identity_from_pubkey`, geprüft an der Null-Adresse `…FXIB`).
- Der Worker legt das in den Status, `/v1/btc` liefert es unter `call.selection.board`, zusammen
  mit den Stunden des Fensters und `always_up` auf genau diesen Stunden.
- Die Seite zeigt den Bereich als eigenes Panel unter dem Kolonie-Puls: oben vier Chips (beste Bilanz ·
  tatsächlich getippt · immer hoch · Münzwurf), dann pro Computor den Stundenstreifen und ein
  Punktdiagramm der Quote mit Spanne, gegen 50 % und „immer hoch“. Die Farben sind die der
  Tipp-Icons. Die alte Netz-Tabelle im Info-Bereich bleibt als Detail.

**Ergänzung v0.17.8 (2026-12-01): die offenen Tipps.** Hinter dem Streifen stehen pro Computor zwei
größere Icons: sein Tipp für die laufende Stunde und für die nächste – dieselben zwei Stunden wie in
der Tipp-Karte oben. So sieht man, wie die besten Computoren die kommenden Stunden einschätzen. Die
Antworten liegen schon vor: jedes Netz hat seine 168 Ausgaben gespeichert (`colony_outputs`);
`colony.ahead_calls()` liest den Slot `j = Stunde − baseHour − 1`. Liegt eine Stunde hinter Slot 168
(die letzten Stunden der Epoche, siehe CONCEPT_BTC_PREDICTION §8), gibt es keinen Tipp, das Icon
bleibt gestrichelt leer. Die Seite ordnet die Tipps über die Stundennummer zu, so steht nach einem
Stundenwechsel nie ein Tipp unter der falschen Stunde. Gezeichnet wie offene Tipps oben: Pfeil in
der Farbe der Richtung, Kasten leer, denn ausgewertet ist noch nichts.

**Offen (Stufe 2):** die offizielle Zählung des Cores daneben. Die Phase läuft (seit Tick
92.275.481, 612 qualifiziert), aber Nachricht 84 beantwortete am 27.11. die Identität unseres
besten Netzes nicht. Zu klären: Request-Format, und ob der Core Computor- statt Miner-Identitäten
zählt. Dann alle Identitäten abfragen und als eigene Zeilen bzw. eigene Box zeigen.


## 11. Core v1.315.0, Epoche 242: strengere Regeln, und ein eingefrorener Bob (v0.17.9, 2026-12-02)

**Was der Core geändert hat** (`public_settings.h`, `doc/ant_colony_mining.md` §2.4a, Release v1.315.0,
Pflicht-Update, nicht nahtlos, Tick 92.700.000):

| Regel | v1.314.0 (Epoche 241) | v1.315.0 (Epoche 242) |
|---|---|---|
| Umschalten in die Vorhersage | 226 Computoren qualifiziert | **der erste Computor** |
| Wer antwortet / sich qualifiziert | Shift ≥ 1 oder Shift 0 mit ≤ 3504 Fehlern | **nur ≤ 3504 Fehler im eigenen Fenster**, Shift egal |
| Frist für Stunde H | 30 min vor H | **51 min vor H** (also H−1:09) |
| Nach Trefferquote gerankt ab | 12 Treffern | **50 Treffern** |

Das Nachrichtenformat 82–85 ist unverändert. Die Lücke am Epochenende bleibt (der Core antwortet nur
für `baseHour+1…+168`). Epoche 242 hat schon in Tick 92.701.397 umgeschaltet (`first_hour` 40658).

**Nachricht 84 antwortet jetzt.** Live am 02.12. abgefragt mit Computor-Identitäten (60 Zeichen →
32-Byte-Schlüssel): 9 der ersten 40 Computoren waren drei Stunden nach Epochenbeginn qualifiziert,
jede Antwort mit `answers[168]` (0 runter, 1 hoch, 2 keine) und den offiziellen Zählern. Die offene
Frage aus §10 (Nachricht 84 beantwortete am 27.11. unser bestes Netz nicht) ist damit für Computoren
geklärt. Für Miner-Identitäten ist sie noch offen.

**Zur 51-Minuten-Frist:** Der Preis von H−1 ist gegen H−1:05 on-chain gespeichert, die Frist endet um
H−1:09. Laut qubic/core#1095 bringt das reine Ablesen des Preises dann etwa 65 % Treffer. Unsere
Regel bleibt deshalb: Es zählt nur ein Tipp, der vor Beginn der Stunde feststeht. Die offizielle
Quote ist also mit unserer nicht direkt vergleichbar.

**Warum die Seite ab Epochenbeginn keine Tipps zeigte:** Der Grund war nicht der Core. bob.qubic.li
blieb in Epoche 241 stehen (Tick 92.275.110, Bob 1.5.18), beantwortete aber weiter jede Anfrage. Der
Tracker nahm ihn, weil er antwortete. Sein Indexstand begrenzte den Scan auf einen Tick vor Beginn
von Epoche 242, und so lautete der Status `no-solutions`. bob.qubic.global (1.5.20) war die ganze
Zeit aktuell. Derselbe Node hat auch Epoche 241 beim Abschluss ohne Endlog gelassen: Sie wurde über
Saldodifferenzen versiegelt (2,83 Bio. QU, 201 Computoren über dem Limit). bob.qubic.global liefert
das richtige Endlog: 676 von 676 bezahlt, 180,56 Mrd. QU.

**Was v0.17.9 ändert:** Ein Bob-Node zählt erst, wenn er selbst die gebrauchte Epoche verarbeitet.

- **Tracker:** meldet `bob-behind` und fragt den nächsten Node.
- **Watch-Schleife:** wählt den Node bei jedem Durchlauf neu (`bob.pick_bob`), also auch nach einem
  Epochenwechsel.
- **Abschluss einer Epoche:** fragt die übrigen Nodes, bevor Saldodifferenzen sie bekommen.
- **Reparatur:** Eine versiegelte Epoche ohne Bob-Endlog (eine der letzten 4) wird stündlich neu abgeleitet, sobald ein
  Node das vollständige Log hat (`pipeline.repair_revenue`). So heilt Epoche 241 aus dem Image
  heraus. Die alte Rechnung bleibt daneben gespeichert.
- **Feste Werte:** `antnode.PREDICTION_SWITCH_COMPUTORS` = 1 und `PREDICTION_MIN_CORRECT` = 50. Die
  Antwort auf Nachricht 82 enthält diese beiden Werte nicht, sie müssen dem Core von Hand folgen.

## 12. Die offizielle Zählung neben unserer (v0.18.0, 2026-12-03)

**Anlass:** Martis fragte am 3. Dez. auf Discord, ob die Seite für einen Tipp eine 55-%-Mehrheit
braucht und ob unsere Tipps für die nächste Stunde gelten statt für die laufende mit Frist X:09.
Antwort: keine Mehrheit, keine Schwelle (die „55" auf der Seite sind die Minuten Vorlauf), und ja,
unsere Tipps gelten für die nächste Stunde. Der Core zählt mit einer anderen Frist. Beides ist
richtig gemessen, es misst aber Verschiedenes. Deshalb stehen jetzt beide nebeneinander.

| | Diese Seite | Core v1.315.0 |
|---|---|---|
| Für welche Stunde | die nächste | die laufende |
| Fest ab | ~55 Min. vor Beginn der Stunde | H−1:09, 9 Min. nach Beginn der Bewegung |
| Was schon bekannt ist | nichts von der Bewegung | der Preis zu ihrem Start (~65 % allein laut #1095) |
| Einheit | ein Netz, nach Bilanz gewählt | jede qualifizierte Identität |

**Lesen:** Nachricht 84 für jeden der 676 Computoren der Epoche, kurz nach jeder Frist (X:10:30)
und spätestens alle 30 Minuten (`scripts/ingest.py`, Thread `prediction-reader`). Gemessen am
3. Dez.: 676 von 676 antworten, 149 qualifiziert, 17–78 s pro Durchlauf mit 8 Verbindungen
gleichzeitig. Die Identitäten der Lösungen sind Computoren: Die vier Identitäten des Boards waren
alle in der Computor-Liste, und Nachricht 84 antwortete für alle (die offene Frage aus §10 ist damit
geklärt). Abschalten mit `QDR_PREDICTION=0`.

**Speichern:** `prediction_identities`, eine Zeile je qualifizierter Identität und Epoche, bei jedem
Lesen überschrieben, dazu `prediction_reads` (Phase, gefragt, geantwortet). Die Antworten
geschlossener Stunden ändern sich nicht mehr. Die neueste Antwort enthält also die endgültigen
Antworten jeder Stunde, die vor dem Lesen geschlossen wurde. Eine Antwort, die vor der Frist einer
Stunde gelesen wurde, zählt für diese Stunde nicht (`read` < `participants`).

**Nachrechnen (`qdr/prediction.py`):** Aus den Antworten und den gespeicherten BTC-Stunden ergibt
sich für jede geschlossene Stunde:

- **Abstimmung:** ▲/▼/keine Antwort aller teilnehmenden Identitäten. Die Mehrheit ist unsere
  Zusammenfassung; der Core selbst stimmt nicht ab. Gleichstand: kein Tipp.
- **Offizielle Nr. 1:** die Identität, die beim Schließen der Stunde die Trefferquoten-Rangliste des
  Cores anführte (ab 50 Treffern; höhere Quote, dann mehr gezählte Stunden). Ihre Zähler ergeben sich
  aus ihren Antworten auf den Stunden davor. Der Core bricht weitere Gleichstände nach Shift, Fehlern
  und Tick der besten Lösung; Nachricht 84 nennt nur die gerade antwortende Lösung, deshalb steht ihr
  Tick dafür.
- **Prüfung:** Die ersten `hours` gezählten Stunden jeder Identität müssen aus unseren Daten genau
  ihre `correct` ergeben. Erster Lauf: **149 von 149** stimmen.

Erster Stand (Epoche 242, 30 Stunden): Computor-Abstimmung 17 von 30 (56,7 %); auf denselben 17
Stunden wie unsere Tipps beide 11 von 17. Eine Nr. 1 nach Trefferquote gibt es noch nicht, die beste
Identität hat 22 von 30. Mit gut 50 % braucht es rund 100 Stunden bis 50 Treffer, also gegen Ende
der Epoche.

**API:** `/v1/btc` → `official` mit `ranking` (die Rangliste jetzt, aus den Zählern der Node, mit
den Antworten für die laufende und die nächste Stunde), `hours` (jede geschlossene Stunde), `open`,
`stats` (`leader`, `majority`, `vs_leader`, `vs_majority`: unsere Tipps und die des Cores auf
denselben Stunden) und `check`.

**Seite:** Unter jedem Slot der Tipp-Karte eine Zeile „Core: ▲ x · ▼ y von n Computoren" mit
endgültig/offen bis. Dazu eine eigene Karte „Die offizielle Zählung (Core)" unter den besten
Computoren: Chips, die Vergleichstabelle auf denselben Stunden und die Rangliste des Cores. Unsere
Tipps und Quoten bleiben unverändert: nichts aus der offiziellen Zählung fließt in sie ein.

**Nachtrag v0.18.1 (2026-12-03): die 55-%-Marke.** Martis' „55 %" stammt von qubic.church
(BPP9000 Terminal): Deren Vergleichswert „Training votes" nimmt die Stimmen des Jetski ANN
Explorers (gezählt etwa um :50, mitten in der Stunde) und wertet eine Stunde nur, wenn mindestens
55 % der Stimmen auf einer Seite liegen; darunter „No consensus", kein Tipp. Es ist keine Regel des
Cores. qubic.church' eigener Tipp („Maria") ist die Mehrheit der offiziellen Antworten um :09, seit
3. Dez. 08:00 die Antwort der Nr. 1 des Cores. Die Seite zeigt jetzt neben der einfachen Mehrheit
`agree` (Anteil der Stimmen auf der Mehrheitsseite; keine Antwort ist keine Stimme) und
`consensus` (nur ab `prediction.AGREEMENT` = 55 %), angewandt auf die offiziellen Antworten zur
Frist des Cores; `stats.consensus` zählt die Stunden ohne Konsens als `unsure`. Erster Stand:
9 von 30 Stunden erreichen die Marke, 5 davon richtig.

---

## 13. Discord-Fragen zu Fenster, Ensemble und der offiziellen Nr. 1 (2026-12-05)

**Anlass:** Am 5. Dez. kamen auf Discord mehrere Fragen zur BTC-Seite. Dieser Abschnitt hält fest,
was gefragt wurde, was wir nachgerechnet haben, was wir geantwortet haben und wo wir uns
korrigieren mussten. Geändert wurde am Code nichts.

### Die Fragen (Discord, 15:27–15:38)

- **neener neener:** Eine bestimmte ID sieht gut aus. Nur unsere Seite könnte sie nach vorn bringen,
  aber sie wählt nach den 48-Stunden-Besten, und diese ID wurde nie berücksichtigt und hat nie einen
  Tipp gemacht. Vorschlag: „switch to 24 hours or whatever the stats show“. Dazu: „traders can do
  ensemble to stay out, if conservative“.
- **odbashWizard:** bat uns, das zu prüfen.
- **QubicMaxi:** Welche Trefferquote? (neener: „61.7% for the epoch without staying out“.) Sagt sie
  jede Stunde voraus? Wie viele Vorhersagen in dieser Epoche?

Gemeint war die offizielle Nr. 1 des Cores, **PZCSNDXJJLZAMETMUXOQATPCCOFAKXCWLQWFHSDBLHDFMFLMXDCMABCHFFKB**
(56 von 77 Stunden, 72,7 %). Die 61,7 % passen auf mehrere IDs mit 47 von 76; eine bestimmte ließ
sich nicht zuordnen.

### Nachgerechnet

**Daten:** Nachricht 84 für alle 676 Computoren der Epoche 242, davon 155 qualifiziert, Stunden
40658–40734 (77 Stunden, BTC 28-mal rauf, 49-mal runter). Unsere Rechnung ergab für alle 155 genau
die `correct`-Zähler des Cores.

**Fenster:** Stunde für Stunde nachgespielt: „Folge der Identität mit der besten Bilanz der letzten
X Stunden“. Für Stunde H zählen nur Stunden bis H−2 (die beim Wählen bekannt waren), Rang nach
Wilson-Untergrenze, mindestens 12 bewertete Stunden (bei 12 h: 6). Bewertet auf 63 Stunden:

| Fenster | 12 h | 24 h | 36 h | 48 h | 72 h | ganze Phase |
|---|---|---|---|---|---|---|
| Treffer | 32/63 (50,8 %) | 35/63 (55,6 %) | 40/63 (63,5 %) | 40/63 (63,5 %) | 40/63 (63,5 %) | 40/63 (63,5 %) |

Kürzere Fenster sind schlechter. **Wir bleiben bei 48 h.**

**Ensemble:** 21 Varianten (die besten 5, 9, 15 oder alle; Tipp nur ab 50–80 % Einigkeit, sonst
aussetzen; Fenster 24 h, 48 h, ganze Phase). Ergebnis 47–59 % auf den abgegebenen Stunden; eine
Variante 69 %, aber nur auf 26 Stunden. Bei 21 Versuchen ist das kein belastbares Ergebnis. **Kein
Ensemble.**

**Grenzen dieser Rechnung:** Sie läuft auf den offiziellen Antworten, nicht auf unseren eigenen
Netzen. Deren Ausgaben liegen nur in der Datenbank des Servers. Und 63–77 Stunden zeigen eine
Tendenz, keinen Beweis. Vor einer Änderung von `QDR_COLONY_WINDOW_H` neu rechnen, immer mit „immer
runter / immer rauf“ auf denselben Stunden daneben.

### Unsere erste Antwort und was daran falsch war

Wir haben die Zahlen gepostet (Fenster, Ensemble, unsere 38 von 64 Tipps = 59,4 %, der Spitzenreiter
hat alle 77 Stunden beantwortet). Über PZCS schrieben wir: Sie sagte in 60 von 77 Stunden „runter“,
„immer runter“ allein schafft 63,6 %, ihre Quote sei also „teils Glück, teils Abwärtswette“, und sie
profitiere wie alle offiziellen Antworten von der Frist 9 Minuten nach Beginn der Bewegung.

**QubicChurch widersprach (19:26–19:34):** Die ID nutzt die 9 Minuten nicht. Ihre Antworten seien seit
2. Dez. fast unverändert („164 of 166 never changed“), sie habe die Woche im Voraus geschrieben. Und
ihre Up-Tipps seien 12 von 17 richtig, in einer Woche mit nur 28 Up-Stunden von 77; „immer runter“
könne das nicht. Wahrscheinlichkeit „<1%“. Dazu der Link https://qubic.church/bpp9000/research.

**Geprüft:**

- Up-Tipps 12 von 17 richtig, Down-Tipps 44 von 60. Stimmt.
- Zwei Lesungen im Abstand von etwa einer Stunde: Nur 6 von 168 Antworten änderten sich, alle für
  Stunden 2–3 Tage in der Zukunft (40783 und später). Die Lösung wechselte dabei (Tick 92919238 →
  92919971), die nahen Antworten blieben gleich. Das stützt QubicChurch. „164 von 166 seit 2. Dez.“
  können wir nicht prüfen, so alte Stände haben wir nicht.
- 56 von 77 gegen reine Münzwürfe: Selbst die Beste von 155 IDs käme nur in etwa 0,6 % der Fälle so
  weit. Sein „<1 %“ stimmt.
- Berücksichtigt man, dass sie meist auf „runter“ setzt (17 rauf, 60 runter), ist ihr Timing einzeln
  betrachtet selten (p ≈ 0,0014). Weil sie aber als Beste von 155 ausgewählt wurde, liegt es grob bei
  1 zu 5. Vielversprechend, nicht bewiesen.
- Die Seite qubic.church/bpp9000/research lädt ihre Daten erst im Browser; ohne JavaScript steht dort
  nur die Methode („Compare with luck“, „Write it down, then wait … only the hours after it count“).

**Korrektur gepostet:** QubicChurch hat recht. Die ID trifft auch bei „rauf“, sie ist also nicht
„immer runter“, und soweit wir sehen, nutzt sie die zusätzlichen Minuten nicht. Ob Können oder
Glückssträhne, zeigen die nächsten Tage.

### Warum diese ID bei uns nie einen Tipp gemacht hat

neener fragte (19:30), warum die ID nie Kandidat für unsere Tipps wurde, bei gleicher Tipp-Zeit (55
Minuten vor der Stunde). Unsere erste Antwort, die Seite wähle „by score, not by hit rate“, war
**falsch formuliert**; neener hatte es aus dem Gespräch mit CFB (Abschnitt 1) richtig verstanden.

Richtig ist, und so gepostet (20:21):

1. Wir können nur wenige Netze nachbauen (`QDR_COLONY_LINES` = 4 Linien). Welche, entscheidet der
   Score: `store.best_ant_solutions_per_identity`, sortiert nach dem niedrigsten Fehler.
2. Unter den nachgebauten Netzen macht dasjenige den Tipp, das in den letzten 48 Stunden am besten
   getroffen hat (Abschnitt 3).

PZCS war nie unter den nachgebauten Linien, ihre Trefferquote wurde deshalb nie mit unseren
verglichen.

**Offen (Entscheidung steht aus):** die offiziellen Antworten als zusätzliche Kandidaten aufnehmen.
Dafür müssten sie vor unserer Tipp-Zeit gelesen und nur auf eigenen, vor der Stunde gespeicherten
Ständen bewertet werden. Rückwirkend geht das nicht; die Bewertung beginnt mit der Auslieferung.
Bis dahin gilt Abschnitt 12: nichts aus der offiziellen Zählung fließt in unsere Tipps.

### Der Test danach

Die Antworten von PZCS für die Stunden **40736–40823** (88 Stunden: 22 rauf, 66 runter) haben wir am
5. Dez. gegen 18:35 UTC gelesen und gespeichert, bevor die erste dieser Stunden begann. Die letzte
dieser Stunden ist die letzte Tipp-Stunde der Epoche 242; ausgewertet wird am **9. Dez. ab etwa
13:05 Uhr deutscher Zeit**, Ergebnis auf Discord, mit „immer runter“ auf denselben Stunden daneben.
Das ist der Test, den auch qubic.church beschreibt: aufschreiben, dann warten.

---

## 14. Core v1.316.0, Epoche 243: Frist vor der Stunde, Kandidaten, 24-Stunden-Bester (v0.19.0, 2026-12-08)

**Anlass:** Come-from-Beyond schrieb am 6. Dez. 2026 auf Discord (20:19) und markierte QubicChurch,
AndyQus und Pomm3sgab3l:

> Next epoch we are improving our approach:
> 1. Predictions will be accepted only not later than 60 min before the predicted result (51 min now).
> 2. Instead of ensemble we will be taking most accurate model (based on last 24 hours).
> 3. Candidates will be used too, now they are ignored.

**Was im Core steht (geprüft im Code, `develop` am 8. Dez., Version v1.316.0, Epoche 243 ab Tick
93210000, Beginn 9. Dez. 12:00 UTC):**

| | Epoche 242 (v1.315.0) | Epoche 243 (v1.316.0) | Quelle |
|---|---|---|---|
| Frist für Stunde H | 3060 s vor dem Ende von H (H−1:09) | 3600 s, streng davor: spätestens H−1:00 minus 1 ms | PR #1101 |
| Schwelle zum Antworten/Qualifizieren | höchstens 3504 Fehler | 8760, der ganze Rahmen: jede angenommene Lösung | PR #1101 |
| Wer sich qualifiziert | Computoren und Kandidaten | unverändert; der Core rankt beide Gruppen getrennt | Doc 2.4a |
| Neuer Befehl 22 (Score-Rangliste mit Vorhersage) | – | nur für Node-Betreiber (signiert) | PR #1094 |
| Nachrichten 82–85 | – | Aufbau unverändert | |

Punkt 1 von CFB steht damit im Core. Die ganze Bewegung von H−1:00 bis H:00 liegt nach der Frist, die
offiziellen Antworten sind also echte Vorhersagen. Punkt 3 passt zur neuen Schwelle: Jede angenommene
Lösung qualifiziert, auch die von Kandidaten. **Punkt 2 steht nicht im Core**, weder in v1.316.0 noch
in einem offenen Branch. Das „genaueste Modell der letzten 24 Stunden“ berechnet der Core nicht selbst.

Ebenfalls in v1.316.0, für uns ohne Folgen: eine neue Einnahmen-Berechnung (PR #1102), die nur im
Schattenmodus läuft; die Auszahlung bleibt gleich.

**Was die Seite umstellt (v0.19.0):**

- **Frist:** Unser Code nimmt die Frist aus der Antwort der Node (Nachricht 83), nicht aus einer festen
  Zahl. Neu ist: Bei einer Frist vor dem Speichern von H−1 (~H−1:05) zählt die Rangliste beim Schließen
  von H nur die Stunden bis H−2 (`prediction.known_before`). Der Leser folgt der Frist der Node und liest
  kurz nach X:00 statt nach X:09.
- **Kandidaten:** Neben den 676 Computoren liest der Worker Nachricht 84 auch für jede andere Identität,
  die in der Epoche eine Lösung veröffentlicht hat (aus den ANT_SOLU-Logs), die mit dem besten Score
  zuerst, höchstens `QDR_PREDICTION_CANDIDATES` (2000). Gespeichert mit `computor` = 0. Die
  Computor-Abstimmung und die offizielle Nr. 1 bleiben bei den Computoren, wie die Rangliste des Cores.
- **24-Stunden-Bester (unsere Umsetzung von Punkt 2):** Für jede Stunde H die Identität, Computor oder
  Kandidat, mit den meisten Treffern auf den letzten 24 gezählten Stunden, die beim Schließen von H
  bekannt waren. Eine ausgelassene Stunde zählt als falsch, auch eine, in der die Identität noch nicht
  teilnahm. Bei Gleichstand wird weiter zurückgeschaut: 25 Stunden, dann 26, 27 … Erst wenn es über
  die ganze Phase gleich bleibt, entscheidet der kleinere Tick der Lösung (unsere Wahl). Ihre Antwort
  für H ist der Tipp des 24-Stunden-Besten. Er steht auf der Seite
  neben Abstimmung und Nr. 1, mit eigener Quote und im Vergleich mit unseren Tipps auf denselben Stunden.
- **Texte:** Seite und Docs nennen die Frist nicht mehr fest als „9 Minuten nach Beginn“.

**Offen:** Wie Qubic Punkt 2 genau umsetzt (Mindeststunden, Gleichstände, wo die Vorhersage
veröffentlicht wird), wissen wir nicht. Sobald es bekannt ist, passen wir unsere Regel an oder übernehmen
die Zahlen von dort. Unser Test aus Abschnitt 13 (Epoche 242) zeigte für „folge dem Besten der letzten
24 Stunden“ 55,6 % gegen 63,5 % bei 48 Stunden, damals noch mit der Frist H−1:09 und nur 63 Stunden.
Das ist eine Tendenz, kein Beweis.

**Zeitplan für den Wechsel:** Am 9. Dez. ab etwa 10:00 Uhr deutscher Zeit prüfen, ob die veröffentlichte
v1.316.0 diesem Stand entspricht, dann vor 13:00 Uhr (Beginn von Epoche 243) ausliefern.

**Nachtrag 2026-12-08 (21:27): CFBs Antworten.** Wir fragten auf Discord, wo die Vorhersage nach Punkt 2
berechnet oder veröffentlicht wird, ob es das Modell mit den meisten Treffern der letzten 24 Stunden
ist und ob es alle 24 beantwortet haben muss, und wer bei Gleichstand gewinnt. CFB:

> 1. Dunno, ask core devs
> 2. Skipped prediction should be treated as wrong answer
> 3. You check 25 hours then, 26, 27, 28...

Umgesetzt wie oben beschrieben: Ausgelassen heißt falsch, statt die Identität auszuschließen;
Gleichstand über ein längeres Fenster. Offen bleibt Frage 1; die Antwort kommt von den Core-Entwicklern.

**Nachtrag 2026-12-08 (21:36): Frage 1.** Wir fragten die Core-Entwickler im Kanal #price-discussion, wo
diese Vorhersage berechnet wird und ob sie veröffentlicht wird. CFB antwortete:

> Core sorts ANNs according accuracy during whole epoch, 24 hours are included into that period, so
> maybe core code may be used.

Der Core rechnet also keine eigene 24-Stunden-Wertung. Er sortiert nach der Trefferquote über die ganze
Epoche, das ist die offizielle Rangliste (Abschnitt 12). Die 24-Stunden-Wertung lässt sich aus seinen
Antworten berechnen. Genau das tut diese Seite; keine Code-Änderung.

**Prüfung am 2026-12-09:** v1.316.0 ist um 08:59 UTC erschienen. Frist (3600 s), Schwelle (8760),
50 Treffer, Epoche 243 und Tick 93210000 entsprechen dem Stand vom 8. Dez.; seitdem kamen nur QBay und
die Einnahmen im Schattenmodus dazu.

## 15. Die letzten 100 Stunden (v0.20.0, 2026-12-09)

**Der Hinweis (Discord, 2026-12-09, 20:44, Come-from-Beyond, an AndyQus, Pomm3sgab3l und QubicChurch):**

> ANNs are retrained, so take this into account don't output accuracy for whole epoch, only last 100
> candles should be taken

Eine Kerze ist eine Stunde des BTC-Kurses. Während einer Epoche veröffentlichen die Identitäten immer
neue Lösungen, und jede neue ersetzt das Netz, das antwortet. Eine Trefferquote über die ganze Epoche
mischt deshalb alte und neue Netze.

**Was geprüft wurde:** qubic/core hat nach v1.316.0 (2026-12-08) keinen neuen Commit. Der Core sortiert
weiter nach der Trefferquote über die ganze Epoche (Abschnitt 14, Nachtrag 21:36). Der Hinweis betrifft
also die Anzeige der Seiten, nicht die offizielle Zählung.

**Was gebaut wurde:** ein eigenes Panel „Die letzten 100 Stunden“ unter der offiziellen Zählung. Es
zeigt die 10 besten Identitäten, Computors und Kandidaten, nach ihren Treffern in den letzten 100
gezählten Stunden, deren Frist vorbei ist. Berechnet aus denselben gespeicherten Antworten des Cores wie
die offizielle Zählung (`qdr/prediction.py`, `last_window`; API `/v1/btc` → `official.last100`). Die Regeln:

- eine ausgelassene Stunde, ohne Antwort oder vor der Teilnahme, zählt als falsch (CFB, 2026-12-08),
  so wird jede Identität auf denselben Stunden gemessen;
- bei Gleichstand steht die kleinere Lösungs-Tick-Nummer vorn;
- solange noch keine 100 Stunden gezählt sind, zählen alle bisherigen, und das Panel zeigt „x von 100“.

**Was bewusst nicht geändert wurde:** unsere Tipps, die Trefferquoten-Regel (48 Stunden), die offizielle
Zählung, der 24-Stunden-Beste und die Treffertabelle bleiben, wie sie waren. Das Panel zeigt nur an; es
fließt nirgends ein.

**Nachtrag 2026-12-09 (20:48–20:49): Neustart jede Epoche.** Im selben Gespräch kam die Frage „so
basically, even if it works, in the future we can trade "only" from sunday to wednesday?“. CFB antwortete:

> Yes, because we reset models. But after IPO it will be deployed for permanent retraining

Auf die Frage nach dem IPO-Termin: „14th April“. Eine Epoche beginnt am Mittwoch mit neuen Modellen;
100 Stunden später, etwa am Sonntag, ist das Fenster des Panels voll. Nach dem IPO prüfen, ob das Fenster
noch nötig ist. Keine Code-Änderung.

**Nachtrag 2026-12-16 (21:40 MEZ): Die ersten 24 Stunden sind Vortraining.** Auf Discord, als Antwort auf
unseren Beitrag auf X, dass die BTC-Seite in Epoche 244 wieder Tipps zeigt, schrieb CFB:

> First 24 hours are just pretraining

Die Antworten der Netze in den ersten 24 Stunden einer Epoche sind also noch nicht als Vorhersage
gemeint. Zusammen mit dem Nachtrag oben gilt: nutzbar ab etwa 24 Stunden nach dem Epochenwechsel, das
100-Stunden-Fenster ist ab etwa Sonntag voll.

**Was gebaut wurde (v0.21.0):** Die Seite markiert diese Stunden als „Vortraining“ — eine Zeile unter
jedem Tipp oben, solange seine Stunde hineinfällt, und ein oranger Rand an der Zelle der Stunde im
Stundenstreifen, jeweils mit dem Zitat als Tooltip. Das Fenster rechnet die Seite aus dem nominellen
Epochenstart (Mittwoch 12:00 UTC = `epoch.ends_at` − 7 Tage) bis 24 Stunden danach; eine Stunde gehört
dazu, wenn sie darin beginnt. **Bewusst nicht geändert:** Die Stunden werden weiterhin angezeigt,
getippt und in allen Trefferquoten, der offiziellen Zählung und den Panels gezählt; es ist eine
Markierung, kein Filter.

## 16. Core v1.318.0, Epoche 245: neue Rechenregel, Schwelle der Kandidaten, Verdrängung (v0.22.0, 2026-12-23)

**Der Hinweis (Discord, 2026-12-23, 09:24 MEZ, Come-from-Beyond, an AndyQus, Pomm3sgab3l und QubicChurch):**

> next epoch we are testing a new design of Intelligent Tissue, your call selection methods may stop
> working
>
> Even if they don't stop there may be a significant change in their efficiency

Sinngemäß: In der nächsten Epoche wird ein neues Design getestet; unsere Methoden zur Auswahl des Tipps
könnten nicht mehr funktionieren, und selbst wenn doch, kann sich ihre Treffsicherheit deutlich ändern.

**Was geprüft wurde:** qubic/core v1.318.0 erschien am selben Morgen (07:57 UTC) für Epoche 245
(12:00 UTC). Gegenüber v1.317.1 betreffen drei Änderungen diese Seite; die vollständige Liste, auch mit
dem, was keine Änderung brauchte, steht in `docs/CORE_RELEASES.de.md`.

1. **Das Netz rechnet anders (PR #1109).** Bisher wurde in jedem Schritt jedes Neuron aus den Werten des
   vorigen Schritts berechnet. Jetzt werden die Neuronen in aufsteigender Reihenfolge überschrieben, ein
   Neuron liest also von einem Nachbarn mit kleinerer Nummer schon den neuen Wert. Das ist das „neue
   Design“. Dasselbe Netz liefert damit andere Ausgaben und andere Fehler; der alte Nachbau hätte jeden
   protokollierten Fehler verfehlt, und die Seite hätte keinen Tipp gezeigt, wie zu Beginn von Epoche 244.
2. **Schwelle der Kandidaten (PR #1113).** Die Lösung eines Kandidaten antwortet nur noch mit höchstens
   4100 Fehlern (`BPP9000_PREDICTION_CANDIDATE_THRESHOLD`); für Computoren bleibt 8760. Die Node meldet
   nur den Wert der Computoren.
3. **Verdrängung (PR #1113).** Sind die Plätze der Kandidaten in der Vorhersage-Tabelle voll, übernimmt
   ein Kandidat mit einer echt besseren Lösung den Platz des schlechtesten Kandidaten, der dabei seine
   Antworten und gezählten Stunden verliert. Computoren werden nie verdrängt. Die Tabelle fasst jetzt
   32.768 Identitäten (PR #1112), das sollte also selten vorkommen.

Unverändert: die Frist (60 Minuten), das Umschalten, 50 richtige Stunden, die Nachrichten 82–85 und die
168 Slots (die Lücke am Epochenende bleibt).

**Was umgesetzt wurde (v0.22.0):**

- `tools/replayer` folgt v1.318.0 und hat die neuen Referenzwerte des Cores exakt getroffen (Ketten 0,
  5, 11, 23, Tiefe 0–3: jeder Fehler und Shift).
- Die Schwelle der Kandidaten wird von Hand geführt (`qdr/antnode.py`, ab Epoche 245) und auf der Seite
  genannt.
- Ein verdrängter Kandidat behält die Stunden, an denen er teilgenommen hat; nach seiner letzten
  gespeicherten Antwort nimmt er an nichts mehr teil (`prediction_identities.evicted_after`). Die schon
  gezeigten Stunden ändern sich also nachträglich nicht. Jeder gespeicherte Kandidat wird bei jedem
  Lesen erneut gefragt. Meldet eine Node einen bekannten Computor als nicht qualifiziert, wird nichts
  markiert (Computoren können nicht verdrängt werden, dem Stand dieser Node wird also nicht getraut).

**Nicht geändert:** unsere Tipp-Regel (Trefferquote über 48 Stunden), der 24-Stunden-Beste, das
100-Stunden-Panel und die offizielle Zählung. Ob sich die Trefferquoten mit dem neuen Design ändern,
zeigen erst die Daten, etwa ab Sonntag (Abschnitt 15: die ersten 24 Stunden sind Vortraining, das
100-Stunden-Fenster ist nach etwa vier Tagen voll).

## 17. Stunden im Stillstand und CFBs eigenes Netz für die Tipps (v0.25.0, 2026-12-26)

**Anlass (Discord, 26. Dez.).** Am 25. Dez. stand das Netzwerk stundenlang still. Come-from-Beyond am
nächsten Morgen:

> Exclude missing hours from any result, otherwise it will taint it making the result useless from scientific point of view

> We cannot include hours past hour 123 into our statistics and we cannot use 25 hours because 7 of them
> were missing or picked up by EXP formula. This epoch result is ruined

**Woran eine solche Stunde erkannt wird.** Nach einem Neustart speichert das Oracle die vergangenen Stunden
direkt hintereinander. In der Preisreihe der Epochen 240–245 (931 Stunden, von einem Node gelesen) liegen sie
10–15 Ticks auseinander, alle anderen Stunden mindestens 985. Eine Stunde, die weniger als 100 Ticks nach der
vorigen gespeichert wurde, gilt als Stillstandsstunde (`antask.standstill_hours`). In Epoche 245 sind das die
Stunden 41210–41216, 25. Dez. 13:00 bis 20:00 UTC: 7, die Zahl, die auch CFB nennt. Drei weitere liegen am
Start der Preisreihe am 18. Nov.

**Umgesetzt.** Diese Stunden zählen in nichts, was diese Seite berechnet: unsere Tipps und ihre
Trefferquoten, das 48-Stunden-Fenster zur Auswahl des Netzes, die Abstimmung, der Konsens, die Trefferquoten
der offiziellen Nr. 1 und des 24-Stunden-Besten, die letzten 100 Stunden, die Warnzeichen. Die Fenster
reichen dafür weiter zurück. Eine Serie endet an einer solchen Stunde weiterhin, denn sie meint Stunden
hintereinander.

**Was bleibt.** Der Core hat diese Stunden gezählt, mit Antworten, die niemand erneuern konnte. Seine
Rangliste und Zähler stehen da, wie der Node sie meldet, und der Abgleich unseres Nachbaus mit dem Node
enthält die Stunden. Stunde 41217 (20:00 bis 21:00 UTC) zählt weiter: Das Netzwerk lief den größten Teil
davon wieder, auch wenn ihr Annahmeschluss in den Stillstand fiel. Auch die ersten 24 Stunden und die Stunden
nach 123 zählen weiter; CFB lässt sie aus seiner Statistik weg, diese Seite markiert nur das Vortraining
(Abschnitt 15).

**CFBs Netz für die Tipps.** Am selben Morgen schrieb er: „Let's use Intelligent Tissue for post-processing of computors' models answers and let that IT derive the calls“, später: „Computors produce raw data which need to be interpreted to generate colony's call. So far we have been using different formulas. I'm coding ANN now which will be doing that instead.“ Zum Testtraining bat er um
Epoche 244, Stunden 24–123, nur Computoren: 676 × 100 Antworten (0 rauf, 1 runter, 2 keine) und 100
Kursbewegungen (0 rauf, 1 runter um mindestens 0,5 %, sonst 2). QubicChurch lieferte beides. Unsere eigenen
Tabellen, gebaut aus den am 23. Dez. gesicherten PRED_ANS-Logs und den on-chain gespeicherten Kursen, stimmen
in allen 100 Kursbewegungen und bei den 14 Computoren ohne Netz überein. Die ganze Antworttabelle wurde nicht
verglichen, weil uns davon nur ein Bild vorliegt. 28 der 100 Stunden bewegten sich um mindestens 0,5 % (12
rauf, 16 runter); es gibt also 28 Beispiele mit Richtung bei 676 Eingängen. Ob ein solches Netz etwas
vorhersagt, muss sich an Stunden zeigen, mit denen es nicht trainiert wurde.

**Nebenbei gefunden.** Die beiden öffentlichen Bob-Nodes, die wir nutzen, lieferten die Logs der Epoche 244
am 26. Dez. nicht mehr; am 23. Dez. taten sie es noch. Daten einer Epoche müssen vor oder kurz nach ihrem
Ende gesichert werden.

## 18. Epoche 246: Bleiben unsere Formeln bei Münzwürfen auf 50 %? (v0.26.1, 2026-12-30)

**CFB, 30. Dez.** Die Netze der Epoche 246 rechnen nur noch linear (Core v1.319.0, siehe
[CORE_RELEASES.de.md](CORE_RELEASES.de.md)). Er erwartet, dass sie die Fähigkeit zur Extrapolation
verlieren, und schreibt: „if your explorers show anything far from 50% accuracy then there is an unidentified mechanism in your colony prediction formula which requires a closer look“.

**Die Prüfung.** Die Antworten aller Netze wurden durch Münzwürfe ersetzt und durch die echten Formeln der
Seite geschickt, für 63 simulierte Epochen:

| Formel | Trefferquote bei Münzwürfen |
|---|---|
| Abstimmung | 49,8 % |
| 24-Stunden-Bester | 50,2 % |
| Offizielle Nr. 1 | 51,0 % |
| Unser Tipp | 50,8 % |

Keine davon verschiebt die Trefferquote von sich aus nach oben oder unten. An den Formeln wurde nichts
geändert.

**Wie Epoche 246 zu lesen ist.** Eine Epoche hat rund 160 Tipps. Bei dieser Zahl ergibt allein der Zufall
etwa 42 bis 58 % (95 % aller Fälle). Erst eine Quote außerhalb davon am Ende der Epoche wäre ein Grund,
genauer hinzusehen; einzelne Stunden oder ein Tag sagen nichts aus.

**Bestenlisten sind anders.** Wer aus Hunderten Identitäten die besten aussucht, sucht auch die mit dem
meisten Glück aus. Im selben Test kam der erste Platz von „Die letzten 100 Stunden“ auf etwa 67 %. Das Panel
und das Benutzerhandbuch sagen das seit v0.26.1 dazu; es ist Auswahl, keine Fähigkeit und kein Fehler in der
Zählung.
