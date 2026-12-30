# qubic/core-Versionen und wie diese Seite ihnen gefolgt ist

*English: [`CORE_RELEASES.md`](CORE_RELEASES.md)*

Die BTC-Seite liest die Ameisenkolonie und die Vorhersage-Zählung des Cores direkt von Qubic-Nodes
und baut die Mining-Netze mit dem Referenzcode von qubic/core nach (`tools/replayer`). Eine neue
qubic/core-Version kann deshalb ändern, was die Seite tun muss. Die meisten Versionen starten eine neue
Epoche, mittwochs um 12:00 UTC.

Diese Datei listet Version für Version auf, **was sich im Core geändert hat**, **was diese Seite
deshalb geändert hat** und **was keine Änderung brauchte**. Die neueste steht oben. Das allgemeine
Änderungsprotokoll der BTC-Seite (Wünsche aus der Community und eigene Anpassungen, nach Datum) steht in
der README („BTC page: changes“) und unten auf der BTC-Seite. Die ausführliche Begründung steht in den
Konzept-Dokumenten (`CONCEPT_BTC_RANKING.de.md`, `CONCEPT_BTC_PREDICTION.de.md`).

## Überblick

| Core-Version | Veröffentlicht (UTC) | Epoche | Was sich für diese Seite geändert hat | Unsere Version |
|---|---|---|---|---|
| [v1.319.0](#v13190--epoche-246) | 2026-12-30 07:41 | 246 | Netze ohne Rechentabellen, 50.000 Mutationen je Lösung; Annahme ab 4110 Fehlern; Kandidaten ohne eigene Schwelle | v0.26.0 |
| [v1.318.0](#v13180--epoche-245) | 2026-12-23 07:57 | 245 | Rechenregel der Netze (nacheinander statt gleichzeitig); Schwelle 4100 für Kandidaten; Verdrängung von Kandidaten | v0.22.0 |
| [v1.317.0 / v1.317.1](#v13170--v13171--epoche-244) | 2026-12-16 09:25 / 12:07 | 244 | Neues Netz-Design (128 Neuronen, 2 Nachbarn, kein Startzustand) | v0.20.2 |
| [v1.316.0](#v13160--epoche-243) | 2026-12-09 08:59 | 243 | Frist 60 Min. vor der Stunde, Schwelle 8760, Kandidaten werden gezählt | v0.19.0 |
| [v1.315.0](#v13150--epoche-242) | 2026-12-02 09:04 | 242 | Umschalten ab 1 Computor, Frist 51 Min., 50 Treffer, Schwelle 3504 | v0.17.9 |
| [v1.314.0](#v13140--epoche-241) | 2026-11-25 09:12 | 241 | Der Core zählt BTC-Vorhersagen selbst (Nachrichten 82–85) | v0.17.3 |

## Was bei jeder Version geprüft wird

1. **Das Netz** — `test/score_bpp9000_reference.h` und `src/mining/score_bpp9000.h` zwischen den
   beiden Tags. Hat sich der Referenz-Scorer geändert, muss `tools/replayer` folgen. Geprüft wird gegen
   die Referenzwerte des Cores (`test/data/gt_ant_production.csv`) und nach dem Epochenwechsel gegen
   echte Lösungen. Ohne das zeigt die Seite keinen Tipp (mit Absicht, statt eines falschen).
2. **Die Vorhersage-Regeln** — `doc/ant_colony_mining.md` Abschnitt 2.4a,
   `src/mining/prediction_phase.h` und die `BPP9000_PREDICTION_*`-Konstanten in
   `src/public_settings.h`. Werte, die die Node nicht meldet, werden von Hand nachgeführt
   (`qdr/antnode.py`).
3. **Die Nachrichten** — `src/network_messages/` für jede Nachricht, die die Seite liest (76, 78, 80,
   82–85, Revenue-Daten).
4. **Die Lücke am Epochenende** — `BPP9000_SHIFT_CAP` (168): Der Core sagt nur 168 Stunden ab der
   Basis-Stunde der Epoche vorher, die letzten Stunden vor jedem Epochenwechsel bekommen deshalb keinen
   Tipp.

---

## v1.319.0 — Epoche 246

**Veröffentlicht** 2026-12-30 07:41 UTC (PR #1121), Epoche 246 ab Tick 95.050.000 (2026-12-30 12:00 UTC).
**Unsere Version:** v0.26.0, vorbereitet am 2026-12-29 mit Commit `a0d2f25`. Die Veröffentlichung weicht davon
nur durch PR #1120 ab (zwei Schwellen); Netz-Code und Referenzwerte sind gleich.

**Ankündigung.** Come-from-Beyond auf Discord, 2026-12-28, an AndyQus, Pomm3sgab3l und QubicChurch:

> Next epoch we are testing extrapolation capability of the colony by disabling it on individual level
>
> If colony doesn't possess extrapolation skill the predictions should collapse to coin flip

Sinngemäß: In der nächsten Epoche wird getestet, ob die Kolonie als Ganzes extrapolieren kann, indem es den
einzelnen Netzen genommen wird. Kann sie es nicht, müssten die Vorhersagen zum Münzwurf werden.

**Was sich im Core geändert hat**

| PR | Änderung | Betrifft diese Seite? |
|---|---|---|
| #1118 | **Keine Rechentabellen mehr:** Jedes Neuron rechnet (a + b) % 3 aus seinen zwei Nachbarn. Ein Netz ist nur noch seine Verdrahtung, 512 statt 1664 Byte. Das ist vermutlich der angekündigte Test; eine Begründung nennt der PR nicht. | **Ja** — die Netze ließen sich nicht nachbauen, die Seite zeigte keinen Tipp. |
| #1118 | **50.000 Mutationen** je Lösung statt 1.000 (`BPP9000_NUMBER_OF_MUTATIONS`). | **Ja** — der Referenzcode braucht rund 260 s je Lösung. |
| #1120 | **Annahme:** Eine Lösung braucht höchstens 4110 Fehler (`BPP9000_SOLUTION_THRESHOLD_DEFAULT`) statt 4350. | Nein: Die Seite liest den Wert von der Node. |
| #1120 | **Schwelle für Kandidaten** entfällt: Ein Kandidat antwortet mit jeder angenommenen Lösung, wie ein Computor (vorher 4100). | **Ja** — Texte der Seite und ein Warnzeichen; der Wert wird von Hand geführt. |
| #1119 | **Verdrängung** nach der Rangliste: Ein nach Trefferquote gerankter Kandidat wird nur verdrängt, wenn alle gerankt sind, die niedrigste Quote zuerst. | Nein: Wer verdrängt wurde, liest die Seite von der Node. |
| #1115 | Platz für 50 Millionen Lösungen je Epoche (schon in v1.318.1, veröffentlicht am 2026-12-28 für die laufende Epoche 245). | Nein. |

**Unverändert:** `BPP9000_SHIFT_CAP` = 168 (die Lücke am Epochenende bleibt), Frist (3600 s), 50 richtige
Stunden, die Vorhersage-Schwelle der Computoren (8760), die Schwelle für den Shift (3504) und die Nachrichten.
Antworten UP/DOWN/UNKNOWN, angekündigt für „in a few epochs“, stehen noch nicht im Code.

**Was diese Seite geändert hat (v0.26.0)**

- **`tools/replayer`** — eine Quelle, zwei Programme. `build.sh` erkennt, ob die Referenz des Cores
  Rechentabellen hat. Das Image enthält `qdr-replay` (ab Epoche 246) und `qdr-replay-lut` (v1.318.0, für den
  Rest von Epoche 245), `qdr/colony.py` wählt nach Epoche.
- **`fastwalk.h`** — ein Trit sind zwei Bits, deshalb werden 256 Netze auf einmal gerechnet. Die nächsten 256
  Schritte werden am aktuellen Netz probiert, der erste angenommene zählt; die Reihenfolge der Entscheidungen
  ist damit die der Referenz. *Geprüft:* `check_fastwalk.cpp` vergleicht mit dem Walk der Referenz (40 Walks:
  jede Zahl von Änderungen je Schritt, wandernde Rahmen, Zeitüberschreitungen), und die Referenzwerte des Cores
  stimmen in Fehler, Shift und Netz-Hash (Ketten 0, 5, 11 und 23, 7 Lösungen, AVX2 und portabel). 10–30 s je
  Lösung auf einem Desktop-PC.
- **Zeit je Schritt** — der Nachbau hört nach 300 s (Linie mit dem besten Score) und 120 s (die anderen) auf,
  damit der Tipp für die nächste Stunde nicht wartet.
- **Verbindungsrichtung** (Warnzeichen) — liest das kürzere Netzformat.
- **Schwelle für Kandidaten** — `candidate_threshold()` gibt 4100 nur für Epoche 245. Die Texte sagen das, und
  der Hinweis „antwortet mit mehr als 4100 Fehlern“ entfällt in jeder anderen Epoche.

**Nach dem Epochenwechsel zu prüfen:** echte Lösungen der Epoche 246, die Geschwindigkeit auf dem Server.

---

## v1.318.0 — Epoche 245

**Veröffentlicht** 2026-12-23 07:57 UTC (PR #1114), Epoche 245 ab Tick 94.400.000
(2026-12-23 12:00 UTC). **Unsere Version:** v0.22.0 (2026-12-23). Konzept:
`CONCEPT_BTC_RANKING.de.md` Abschnitt 16.

**Ankündigung.** Come-from-Beyond auf Discord, 2026-12-23 09:24 MEZ, an AndyQus, Pomm3sgab3l und
QubicChurch:

> next epoch we are testing a new design of Intelligent Tissue, your call selection methods may stop
> working
>
> Even if they don't stop there may be a significant change in their efficiency

Sinngemäß: In der nächsten Epoche wird ein neues Design des „Intelligent Tissue“ getestet; unsere
Methoden zur Auswahl des Tipps könnten nicht mehr funktionieren, und selbst wenn doch, kann sich ihre
Treffsicherheit deutlich ändern.

**Was sich im Core geändert hat**

| PR | Änderung | Betrifft diese Seite? |
|---|---|---|
| #1109 | **Neuronen werden nacheinander aktualisiert.** Bisher wurde in jedem Schritt jedes Neuron aus den Werten des vorigen Schritts berechnet. Jetzt werden die Werte in aufsteigender Reihenfolge überschrieben: Neuron *n* liest von einem Nachbarn mit kleinerer Nummer schon den **neuen** Wert, von einem mit größerer Nummer noch den alten. Referenz-Scorer und Referenzwerte wurden neu erzeugt. | **Ja** — die nachgebauten Netze würden nicht mehr zu den Fehlerwerten der Nodes passen, die Seite zeigte keinen Tipp. |
| #1113 | **Schwelle für Kandidaten:** Die Lösung eines Kandidaten antwortet nur noch mit höchstens `BPP9000_PREDICTION_CANDIDATE_THRESHOLD` = 4100 Fehlern. Für Computoren bleibt 8760 (`BPP9000_PREDICTION_THRESHOLD`). Die Phasen-Antwort der Node (Nachricht 83) enthält nur den Wert der Computoren. | **Ja** — Texte der Seite; der Wert wird von Hand geführt. |
| #1113 | **Verdrängung:** Sind die Plätze für Kandidaten in der Vorhersage-Tabelle voll, ersetzt ein neuer Kandidat mit einer echt besseren Lösung den schlechtesten Kandidaten (egal ob schon nach Trefferquote gerankt). Der Verdrängte verliert seine Antworten und seine gezählten und richtigen Stunden; kommt er zurück, beginnt er als neue Identität. Computoren werden nie verdrängt. | **Ja** — der Nachbau der offiziellen Zählung auf dieser Seite. |
| #1112 | `MAX_NUMBER_OF_MINERS` 8192 → 32768: Platz für 32.092 statt 7.516 Kandidaten. | Nur indirekt: Verdrängung wird selten. |
| #1108 | Revenue: Der TX-Faktor je Periode wird jetzt für die Auszahlung verwendet; die Revenue-Antwort bekommt ein viertes Feld (`tickTxFactor`). | Nein: Unser Leser nimmt die ersten drei Felder und akzeptiert eine längere Antwort. |
| #1110 | Die Node wird nur noch für AVX-512 gebaut. | Nein: betrifft den Node-Build, nicht den Replayer. |
| #1107, #1111 | Fix bei Asset-Namen, `qpi.payDividend()`. | Nein. |

**Unverändert:** Frist (3600 s), Umschalten beim ersten Computor, 50 richtige Stunden für das Ranking
nach Trefferquote, das Format der Nachrichten 82–85 und `BPP9000_SHIFT_CAP` = 168 (die Lücke am
Epochenende bleibt).

**Was diese Seite geändert hat (v0.22.0)**

- **`tools/replayer`** — gebaut aus Tag v1.318.0 (`build.sh`, `Dockerfile`). Die Schleife in
  `replay_bpp9000.cpp` (`calls()`, sie liest den Tipp des Netzes für die kommenden Stunden) aktualisiert
  jetzt nacheinander, Zeile für Zeile wie `score()` im Referenz-Scorer.
  *Geprüft:* Der Replayer hat die Ketten 0, 5, 11 und 23 der neuen Referenzdatei nachgerechnet
  (16 Lösungen, Tiefe 0–3) und jeden Fehler und Shift exakt getroffen (Kette 0: 4215 in jeder Tiefe;
  Kette 11: 4252, 4221, 4220, 4220). Der AVX2- und der portable Build liefern dieselben Bytes, und
  `calls` liefert 168 Tipps.
- **Schwelle der Kandidaten** — `qdr/antnode.py`: `PREDICTION_CANDIDATE_THRESHOLD` = 4100 ab Epoche 245
  (`candidate_threshold()`), in der API als `prediction.candidate_threshold` und
  `official.candidate_threshold`. Die Seite nennt sie im Tooltip der Phase und im Tooltip
  „qualifiziert“.
- **Verdrängung** — `qdr/prediction.py`: Ein Kandidat, für den die Node antwortet, den sie aber nicht
  mehr als qualifiziert führt, wird als verdrängt markiert (`prediction_identities.evicted_after`). Er
  behält seine gespeicherten Antworten, die Stunden, an denen er teilgenommen hat, bleiben also genau,
  wie sie waren (Abstimmung, 24-Stunden-Bester, Trefferquoten). Ab der Stunde nach seiner letzten
  gespeicherten Antwort nimmt er an nichts mehr teil und verschwindet aus dem Panel „Die letzten 100
  Stunden“. Jeder gespeicherte Kandidat wird bei jedem Lesen erneut gefragt, auch einer, der aus der
  Liste der besten Lösungen gefallen ist, denn nur seine Antwort kann es zeigen. Sicherheitsregel:
  Computoren werden nie verdrängt. Meldet eine Node einen bekannten Computor als nicht qualifiziert, ist
  ihr Stand nicht vertrauenswürdig, und in diesem Durchgang wird nichts markiert. Wie viele Kandidaten
  verdrängt wurden, zeigt die Seite im Tooltip „qualifiziert“ (`official.evicted`).
- **Änderungsprotokolle** — README (EN + DE), die Karte unten auf der BTC-Seite, diese Datei.

**Nicht geändert:** unsere Tipp-Regel (Trefferquote über 48 Stunden), der 24-Stunden-Beste, die Regeln
der offiziellen Zählung und die Panels. Ob das neue Netz-Design die Trefferquoten verändert, zeigen erst
die Daten; nach Come-from-Beyonds früheren Hinweisen etwa ab Sonntag (die ersten 24 Stunden sind
Vortraining, das 100-Stunden-Fenster ist nach etwa vier Tagen voll).

---

## v1.317.0 / v1.317.1 — Epoche 244

**Veröffentlicht** v1.317.0 am 2026-12-16 um 09:25 UTC, v1.317.1 um 12:07 UTC (am selben Tag, vor dem
Epochenwechsel), Epoche 244 ab Tick 93.750.000. **Unsere Version:** v0.20.2 (2026-12-16).
Konzept: `CONCEPT_BTC_PREDICTION.de.md` (Kasten unter der Netz-Skizze).

**Was sich im Core geändert hat:** PR #1104 hat das Mining-Netz umgebaut: 128 statt 1024 Neuronen,
2 Nachbarn mit einer LUT von 9 Einträgen statt 3, kein Startzustand (alle Neuronen starten bei
UNBEKANNT), Neuron 0 ist die Ausgabe, kein Kontrollneuron, verändert wird nur noch die Verdrahtung.
v1.317.1 kam hinzu mit: Vorhersage-Plätze für Computoren reserviert, Fix für eine volle Ant-Head-Map.

**Was diese Seite geändert hat:** Die nachgebauten Netze passten nicht mehr zu den protokollierten
Fehlerwerten, deshalb zeigte die Seite ab dem Epochenwechsel keinen Tipp (`call.reason = mismatch`).
v0.20.2 hat `tools/replayer` auf v1.317.1 umgestellt; er traf die Referenzwerte des Cores (Kette 0:
4248/4242/4242/4242, Kette 11: 4256/4246/4218/4218) und eine echte Linie aus Epoche 244 mit 36
Lösungen.

**Lehre daraus:** Seitdem wird bei jeder Version der Netz-Code zwischen den Tags verglichen (Schritt 1
oben), und zwar vor dem Epochenwechsel.

---

## v1.316.0 — Epoche 243

**Veröffentlicht** 2026-12-09 08:59 UTC, Epoche 243 ab Tick 93.210.000. **Unsere Version:** v0.19.0
(vorbereitet am 2026-12-08, live am 2026-12-09 vor dem Epochenwechsel). Konzept:
`CONCEPT_BTC_RANKING.de.md` Abschnitt 14.

**Was sich im Core geändert hat:** PR #1101 — die Antwort für eine Stunde muss 3600 s (60 Minuten) vor
ihrem Ende feststehen, strikt, also bevor die Bewegung beginnt (vorher 3060 s); die
Vorhersage-Schwelle stieg von 3504 auf 8760, den ganzen Rahmen, damit qualifiziert jede angenommene
Lösung. PR #1094 — Sonderbefehl 22 (nur für Operatoren). Kandidaten (Miner ohne Computor-Platz) werden
mitgezählt.

**Was diese Seite geändert hat:** folgt der Frist der Node, liest auch Kandidaten (aus den
gespeicherten Lösungen der Ameisenkolonie) und zeigt den 24-Stunden-Besten neben der Abstimmung und der
offiziellen Nr. 1 — angekündigt von Come-from-Beyond am 2026-12-06. Der Core berechnet keine eigene
24-Stunden-Vorhersage (sein Hinweis vom 2026-12-08), der 24-Stunden-Beste ist also die Lesart dieser
Seite.

---

## v1.315.0 — Epoche 242

**Veröffentlicht** 2026-12-02 09:04 UTC, Epoche 242 ab Tick 92.700.000. **Unsere Version:** v0.17.9
(2026-12-02). Konzept: `CONCEPT_BTC_RANKING.de.md` Abschnitt 11.

**Was sich im Core geändert hat:** Die Epoche schaltet in die Vorhersagephase, sobald sich der erste
Computor qualifiziert hat (vorher 226); die Frist rückte auf 51 Minuten vor dem Ende der Stunde
(H-1:09); nach Trefferquote gerankt wird ab 50 richtigen Stunden (vorher 12); nur Lösungen mit
höchstens 3504 Fehlern qualifizieren sich und antworten. Das Format der Nachrichten 82–85 blieb gleich.

**Was diese Seite geändert hat:** die Konstanten für Umschalten und Ranking, die die Node nicht meldet
(`qdr/antnode.py`), und die Texte, die sie nannten.

---

## v1.314.0 — Epoche 241

**Veröffentlicht** 2026-11-25 09:12 UTC, Epoche 241. **Unsere Version:** v0.17.3 (2026-11-25). Konzept:
`CONCEPT_BTC_RANKING.de.md` Abschnitt 9.

**Was sich im Core geändert hat:** PR #1077 — der Core zählt BTC-Vorhersagen selbst: je Identität
richtige/gezählte Stunden, Ranking nach Trefferquote, Computor-Plätze nach diesem Ranking. Neue
Nachrichten 82/83 (Phase) und 84/85 (Identität), Sonderbefehl 21. `ANT_MAX_NODES` auf 12,5 Millionen
erhöht.

**Was diese Seite geändert hat:** liest die Vorhersagephase (82/83) und hat einen Parser für 84/85; die
BTC-Seite erklärt die letzten Stunden einer Epoche (kein Tipp nach den 168 Slots). Ab v0.18.0
(2026-12-03) steht die offizielle Zählung des Cores neben unseren Tipps, nie vermischt.
