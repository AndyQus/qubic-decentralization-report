# Konzept: Auffälligkeiten der Computors zeigen (BTC-Seite, „Tracker“)

Stand: 2026-12-23 (abends, nach CFBs Antworten, §1a) · **Stufe 1 umgesetzt in v0.23.0** (Panel „Warnzeichen“ auf der BTC-Seite); Stufe 2 offen. · 2026-12-24: Verbindungsrichtung (§4b) umgesetzt in v0.24.0.
Baut auf `docs/CONCEPT_BTC_RANKING.de.md` auf (offizielle Zählung §12, letzte 100 Stunden §15).

**English version:** [CONCEPT_BTC_TRACKER.md](CONCEPT_BTC_TRACKER.md). Beide Fassungen sagen
dasselbe; eine Änderung an der einen wird auch in der anderen gemacht.

---

## 1. Anlass (Discord, 2026-12-23)

MrUnHappyX fragte Come-from-Beyond (CFB), wie verhindert werden soll, dass Computors bei BPP-9000
schummeln. CFB:

> Don't need to prevent cheating, BPP explorers should filter out cheaters

> We cannot include anti-cheat into core code

> But we ignore cheaters' data / So predictions won't be affected

Dazu zeigte CFB ein Bild: 9 Computors schicken immer wieder dasselbe Modell. QubicChurch verwies auf
den eigenen Tracker (https://qubic.church/bpp9000/tracker).

**Daraus folgt für uns:** Der Core wird Schummeln weder erkennen noch bestrafen. Sitze und Einnahmen
bleiben, wie sie sind. Was ein Explorer tun kann: Auffälligkeiten zeigen und die Daten auffälliger
Identitäten aus den eigenen Auswertungen herausnehmen.

## 1a. Rückfragen und Antworten von CFB (2026-12-23)

Wir haben die Messung aus §4 gepostet. Geantwortet hat nur CFB, sonst niemand aus dem Kanal.

- Er fragte, was „Antwort von außen aussuchen“ heißt (Erklärung: §2, Art B), und was „einen Tag
  vorher festgelegt“ heißt. Antwort: Ein Netz legt bei seiner Erstellung die Antworten für bis zu
  168 Stunden fest; schickt eine Identität nichts Neues, stammt die gezählte Antwort von einem
  älteren Netz.
- Dann CFB:

> Our models cannot predict correct all the time, there are periods of right predictions and of
> wrong predictions. We do colony hoping that at any point of time there are more right predictions
> than wrong predictions. If you analyze whole week for a specific computor then its accuracy will be
> near 50%.
>
> It's still unclear how long winning streaks are, 4 hours? 2 days?
>
> (Winning streak is NOT correct all the time, its winning rate is just noticeably above 50% in
> analyzed period) When we get a colony call some models which has contributed into it are in the
> middle of winning streak, some are in the end. Models in the beginning of winning streak don't
> affect the decision, we filter them out with our methods.

**Was daraus folgt:**

1. **Eine Trefferquote über die ganze Woche pro Computor sagt nichts.** Sie liegt laut CFB ohnehin
   bei etwa 50 %. Das Panel zeigt deshalb Fenster (24 h, 48 h, 100 h), keine Epochensumme.
2. **CFBs offene Frage „wie lange dauert eine Gewinnsträhne?“ lässt sich mit unseren Daten
   messen** (§4a). Das wird eine eigene Anzeige: Sie hilft CFB und zeigt, welches Fenster überhaupt
   etwas taugt.
3. **Kennzahl 4 (frisch gegen alt) pro ID verliert an Gewicht.** Wenn ein einzelnes Modell über eine
   Woche bei 50 % liegt, braucht ein Test pro ID sehr viele Stunden. Sie bleibt als Zeile für das
   ganze Netz und pro ID nur mit strenger Grenze.
4. **CFBs Bild (9 Computors schicken dasselbe Modell) betrifft Art A** (nicht trainieren). Art A
   kommt deshalb zuerst.

## 2. Was „Schummeln“ hier heißen kann

| Art | Was passiert | Was man davon sieht |
|---|---|---|
| **A. Nicht trainieren** | Der Computor schickt sein altes Netz immer wieder oder verbessert es nie. | gleiche Antworten wie vorher, keine besseren Fehlerzahlen |
| **B. Antwort von außen aussuchen** | Seit v1.316.0 ersetzt *jede* angenommene Lösung eines Computors seine Antworten für die offenen Stunden, auch eine schlechtere (Schwelle 8760 = alle). Wer viele Lösungen findet, veröffentlicht nur die, deren Antwort für die nächste Stunde zu einem Chart, Bot o. Ä. passt. | frische Antworten treffen deutlich öfter als alte |
| **C. Abschreiben** | Die Antworten des Spitzenreiters sind öffentlich (Nachricht 84). Man sucht eine Lösung, die dasselbe antwortet. | gleiche Antworten wie der Spitzenreiter, aber später abgegeben |

Die Core-Doku (`doc/ant_colony_mining.md` §2.4a) sagt selbst: *„publish only a network whose answers
you want“*. Ein Netz hat keine Eingänge; seine Antworten sind nur eine Reihe von hoch/runter.
**Woher jemand sie hat, lässt sich nie beweisen.** Die Seite zeigt deshalb Auffälligkeiten, kein Urteil.

In Epoche 245 (v1.318.0) brauchten Kandidaten höchstens 4100 Fehler, damit sie antworten; für Computors
bleibt 8760. Art B wurde damit für Kandidaten schwerer, für Computors nicht. Ab Epoche 246 (v1.319.0)
antworten Kandidaten wieder mit jeder angenommenen Lösung, der Hinweis auf Antworten über 4100 Fehlern
erscheint deshalb nur für Epoche 245.

## 3. Welche Daten es gibt (geprüft am 2026-12-23)

| Quelle | Inhalt | rückwirkend? |
|---|---|---|
| Bob-Log `PRED_ANS` (Custom-Message 255) | pro Stunde und Identität: Antwort, **Tick und Index der antwortenden Lösung** | ja, ganze Epoche |
| Bob-Log `PRED_RES` | pro Stunde: richtige Richtung (2 = kein Preis) | ja |
| Bob-Log `ANT_SOLU` (haben wir schon, `ant_solutions`) | jede angenommene Lösung mit Fehlerzahl und Tick | ja |
| Nachricht 84 (lesen wir schon) | alle 168 Antworten einer Identität im Moment des Lesens | nein, nur ab dem Speichern |

Gemessen auf bob.qubic.global: Alle `PRED_ANS` einer Stunde stehen in **einem** Tick (Abstand
zwischen zwei Stunden etwa 3200 Ticks), etwa 8178 Einträge pro Stunde (Computors und Kandidaten).
Eine Abfrage-Runde pro Stunde reicht; Epoche 244 war in rund 25 Minuten geladen.
Layout nach den 8 Bytes Kennung: 32 Byte Public Key, dann `hour`, `solutionTick`,
`solutionIndexInTick`, `answer` als uint32 (little endian).

## 4. Erste Messung: frische gegen alte Antworten (Epoche 244)

131 bewertete Stunden (41013–41158; BTC 66 × hoch, 65 × runter), alle Identitäten, rund 1 Mio.
Antworten. „Frisch“ = die antwortende Lösung kam in der Stunde vor dem Annahmeschluss.
Keine Antwort zählt als falsch, wie im Core.

| Antwort stand fest | richtig |
|---|---|
| in der letzten Stunde vor Schluss | 50,5 % |
| 1 bis 23 Stunden vorher | 49,4 % |
| mindestens 24 Stunden vorher | 49,5 % |

- Stunde für Stunde verglichen: frisch im Mittel 0,7 Punkte **schlechter**, besser in 52 von 115 Stunden.
- Beste einzelne frische Quote: 31 von 39 (79 %). Bei 2509 Identitäten mit mindestens 30 frischen
  Antworten erreicht reiner Zufall im Mittel etwa 78 %. Keine ID fällt heraus.
- Es fehlen die Stunden 40994–41012 (Bob brach mit HTTP 520 ab); sie liegen im Vortraining.

**Lesart:** Art B lohnt sich in Epoche 244 nicht, oder niemand tut es. Der Test bleibt wichtig: Er
ist der einzige, der Art B direkt misst, und er muss jede Epoche neu laufen.

## 4a. Wie lange hält eine Gewinnsträhne? (Epoche 244)

Für jede Stunde H die Identitäten nach ihren richtigen Stunden in den letzten X Stunden geordnet
(nur Stunden bis H−2, die beim Annahmeschluss bekannt waren; keine Antwort = falsch), dann geprüft,
ob sie H richtig hatten.

| Fenster X | 2 h | 4 h | 8 h | 12 h | 24 h | 48 h | 72 h | 100 h |
|---|---|---|---|---|---|---|---|---|
| beste 1 %, nächste Stunde richtig | 49,2 % | 49,5 % | 50,3 % | 49,4 % | 48,8 % | 49,8 % | 51,0 % | 50,3 % |

Die einzelne beste ID und die Mehrheit der besten 10 lagen je nach Fenster bei 42–59 %, auf 40–117
Stunden: Rauschen. **In Epoche 244 trägt keine Strähne, gleich welcher Länge, in die nächste Stunde.**
Grenzen: eine Epoche; gemessen werden Identitäten, die zwischendurch ihr Netz wechseln; CFBs eigene
Filter kennen wir nicht.

## 4b. Verbindungsrichtung (CFB, 2026-12-24)

**Anlass (Discord, 24. 12.).** Come-from-Beyond, an uns, Pomm3sgab3l und QubicChurch: „One of the ways
to detect cheating models: almost all links from one neuron to another will be going to the neighbor with
LOWER/HIGHER (depends on cheating method) index.“

- **QubicChurch:** hat 1172 Modelle der Epochen 239–245 geprüft, das beste je ID, darunter 59 IDs aus
  CFBs Liste vom 8. 12.: „in all of them links go both ways, roughly half and half“, keins mit fast allen
  in eine Richtung; bat um einen Lösungs-Hash als Beispiel.
- **CFB:** „I don't see it, just saying it may be used to detect some cheating tricks“.

**Warum erst ab Epoche 245.** Jedes der 128 Neuronen liest 2 andere. Seit qubic/core v1.318.0 (PR #1109)
aktualisiert ein Schritt die Neuronen nacheinander in aufsteigender Reihenfolge: Eine Verbindung zu einer
kleineren Nummer liest den Wert dieses Schritts, eine zu einer größeren den des vorigen. Vorher
(Epochen ≤ 244) lasen alle Neuronen den vorigen Schritt, die Richtung bedeutete nichts. Welchen Trick CFB
meint, sagt er nicht; ein Netz, das fast nur in eine Richtung verdrahtet ist, ist praktisch eine reine
Durchreich-Kette oder ein reiner Speicher, kein gelerntes Netz.

**Unsere Prüfung (24. 12., Epoche 245).** 1,70 Mio. angenommene Lösungen, 15.847 Identitäten. Das beste
Netz der 25 besten Identitäten (nach Fehlern) mit tools/replayer nachgebaut, 1655 Schritte, jeder passend
zu seinem geloggten Fehler. Beide Lesarten von CFBs Satz:

| Maß | Spanne über die 25 | Zufällige Verdrahtung |
|---|---|---|
| Verbindungen zu kleinerer Nummer (von denen zu einem anderen Neuron) | 44,0 – 53,6 %, Schnitt 50,1 % | ~50 % (± ~3 Punkte je Netz) |
| Verbindungen genau zu k−1 / k+1 (von 256) | je 0 – 5 | je ~2 |

Das erste Netz jeder Kette (Tiefe 1) sieht genauso aus. Nichts Auffälliges; es bestätigt QubicChurchs
Befund für die Epoche, in der die Richtung zählt.

**Umgesetzt (v0.24.0).** Bei jedem Netz, das der Kolonie-Tracker ohnehin nachbaut (qdr/colony.py: die
besten Abstammungsketten und die Nebenlinien), werden die Verbindungen aus seinem Abzug gezählt — kein
zusätzlicher Nachbau. Das Panel zeigt das beste je Identität: wie viele Identitäten, die Spanne des Anteils
zu kleinerer Nummer, die meisten Verbindungen zu k−1 / k+1 und jedes Netz mit Hinweis: *fast alle
Verbindungen in eine Richtung* (≥ 90 % nach unten oder nach oben) oder *fast alle zum direkten Nachbarn*
(≥ 90 % der Verbindungen genau zu k−1 oder k+1). API: `tracker.links` in `/v1/btc`.

**Grenzen.** Nur Identitäten, deren Kette der Tracker nachbaut (die besten Computors), nicht alle; die
Schwelle 90 % ist unsere Wahl („fast alle“); ein Hinweis ist ein Warnzeichen, kein Beweis.

## 5. Was QubicChurch schon zeigt

Der Tracker (Stand 23. 12., Epoche 244) misst vor allem Art A: neues Netz oder altes erneut geschickt
(„An old network sent again answers every hour ahead as before“), wie viele Computors besser wurden,
Lösungen pro Minute, Antworten nach dem Schluss geändert, Treffer der letzten 100 Calls, mit
Ampel-Urteil und Tabelle pro ID. Grundlage: einmal pro Stunde alle 676 Computors von einem Node.
Die Seite sagt selbst: „We say what was sent and what was answered. We do not say why.“

Wir bauen das nicht einfach nach. Wir übernehmen Art A, wo es zu unseren Daten passt, und ergänzen,
was dort fehlt.

## 6. Vorschlag: ein Panel „Auffälligkeiten“ auf der BTC-Seite

Eine Zeile pro Computor (Kandidaten optional, siehe §9), sortiert nach Auffälligkeit. Spalten:

| # | Kennzahl | Quelle | Art | rückwirkend |
|---|---|---|---|---|
| 1 | **Neues Netz oder altes erneut** (letzte 24 h) | Nachricht 84: bei neuer `sol_tick` die 168 Antworten mit den vorigen vergleichen; dafür einen Hash der Antworten pro Lesen behalten | A | nein, ab Einbau |
| 2 | **Besser geworden?** niedrigste Fehlerzahl jetzt gegen vor 24 h | `ant_solutions` | A | ja |
| 3 | **Fehler des antwortenden Netzes**; Hinweis, wenn ein Computor mit mehr als 4100 Fehlern antwortet (einem Kandidaten wäre das nicht erlaubt) | `PRED_ANS` → `ant_solutions` | A/B | ja |
| 4 | **Frisch gegen alt:** Trefferquote der Antworten aus der letzten Stunde gegen die mit ≥ 24 h Vorlauf, mit Bereich (Wilson) | `PRED_ANS`, `PRED_RES` | B | ja |
| 5 | **Gleich wie der Spitzenreiter, aber später** (Stufe 2) | `PRED_ANS` beider IDs | C | ja |
| 6 | **Trefferquote in Fenstern** (24 h, 48 h, 100 h) statt über die Epoche (CFB, §1a) | `PRED_ANS`, `PRED_RES` | – | ja |

Oben dazu zwei Zeilen für das ganze Netz, immer mit „immer hoch / immer runter“ auf denselben
Stunden daneben:

- **frisch gegen alt** (wie §4);
- **Strähnen-Test** (wie §4a): tragen die Besten der letzten X Stunden in die nächste Stunde? Je
  Fenster eine Zahl, laufend für die aktuelle Epoche.

**Reihenfolge (nach CFBs Antworten):**

- **Stufe 1:** Kennzahlen 1, 2, 3, 6 und die beiden Netz-Zeilen.
- **Stufe 2:** Kennzahl 4 pro ID, Kennzahl 5, der Schalter „ohne auffällige IDs“.

**„Auffällig“ nur, wenn es über Zufall hinausgeht:** Kennzahl 4 erst, wenn die untere Grenze der
frischen Quote über der oberen Grenze der alten liegt *und* der Abstand größer ist als das, was der
Beste von N Identitäten durch Zufall erreicht. Die genauen Grenzen werden mit dem Kanal abgestimmt.
Das Wort auf der Seite ist „auffällig“ mit dem Grund, nie „Betrüger“.

**Was wir besser machen können als ein stündlicher Schnappschuss:**

1. Offizielle Daten: `PRED_ANS` ist genau die Antwort, die gezählt wurde, mit der Lösung dahinter.
2. Rückwirkend für die ganze Epoche (außer Kennzahl 1) und für jeden nachprüfbar (Tick-Nummern).
3. Kennzahl 4 und 5 gibt es sonst nicht.
4. **CFBs „ignore cheaters' data“ umsetzen:** ein Schalter, der Mehrheit, 24-Stunden-Spitzenreiter
   und „Die letzten 100 Stunden“ auch **ohne** die auffälligen IDs rechnet. Beide Fassungen stehen
   nebeneinander. Unsere eigenen Calls bleiben unberührt (§12 der Ranking-Doku).

## 7. Umsetzung (Skizze)

- **Lesen:** neuer Schritt im Worker nach jedem Stundenschluss: ein `qubic_getLogs`-Fenster um den
  erwarteten Schluss-Tick (vorheriger Schluss + letzter Abstand, Fenster ±300 Ticks, sonst breiter).
  Beim Start werden fehlende Stunden der laufenden Epoche nachgeholt. Bob nach Epoche wählen
  (`bob.pick_bob`), bei Fehler den nächsten Node.
- **Speichern:** `prediction_answers(epoch, hour, pubkey, answer, sol_tick, sol_index)` und
  `prediction_targets(epoch, hour, target)`. Alle Identitäten: rund 1,4 Mio. Zeilen pro Epoche;
  nur Computors: rund 115 000. Zwei Epochen behalten.
- **Kennzahl 1:** in `prediction_identities` zusätzlich `answers_hash` und den vorigen Hash; daraus
  „altes Netz erneut“ zählen.
- **Rechnen:** `qdr/tracker.py`, rein lesend; Ergebnis im Worker-Status, API `/v1/btc` → `tracker`. Verbindungsrichtung (§4b): `qdr/colony.py` (`link_directions`, `links_summary`), Spalten `links_*` in `colony_outputs`, API `/v1/btc` → `tracker.links`.
- **Seite:** eigenes Panel unter „Die letzten 100 Stunden“; Texte DE/EN; Link auf dieses Konzept.
- **Abschalten:** `QDR_TRACKER=0`.

## 8. Grenzen

- Kein Beweis. Wer seine Antworten Tage vorher festlegt, ist nicht zu erkennen, egal woher sie kommen.
- Ehrliche Miner schicken auch oft neue Lösungen; die Modelle werden neu trainiert (CFB, 9. 12.), und
  die ersten 24 Stunden einer Epoche sind Vortraining (CFB, 16. 12.). Diese Stunden werden markiert.
- Kennzahl 4 braucht viele Stunden; früh in der Epoche zeigt sie „noch zu wenig Daten“.
- Bob-Nodes können hängen oder Fehler liefern (siehe Ranking-Doku §11); fehlende Stunden werden
  gezeigt, nicht geschätzt.

## 9. Offene Fragen

Aus dem Kanal kam außer von CFB keine Antwort. Wir entscheiden deshalb selbst:

1. Nur Computors oder auch Kandidaten? Vorschlag: Computors (115 000 Zeilen pro Epoche statt 1,4 Mio.);
   die Netz-Zeilen rechnen mit allen Identitäten aus einem Lauf, ohne alles zu speichern.
2. Grenze für „auffällig“ bei Kennzahl 4: erst in Stufe 2 festlegen, mit den Daten von zwei Epochen.
3. Schalter „ohne auffällige IDs“: erst, wenn Stufe 1 zeigt, ob überhaupt IDs auffallen.
