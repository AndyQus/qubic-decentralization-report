# Concept: choosing the network for the call by how well it predicts (BTC page)

As of 2026-11-24 · implemented in **v0.17.0**, live from epoch 241 (change on 2026-11-25; epoch 240 was the test epoch)
Builds on `docs/CONCEPT_BTC_PREDICTION.de.md` (rebuilding the networks, stage 2).

**Deutsche Fassung:** [CONCEPT_BTC_RANKING.de.md](CONCEPT_BTC_RANKING.de.md). Both versions say
the same; a change to one is made to the other.

This document records **why** the BTC page chooses its network the way it does. It rests on the
exchange with Come-from-Beyond (CFB) on 2026-11-24. Anyone changing something later finds here
what CFB said, what we made of it, and which values are still open.

---

## 1. The exchange with CFB (2026-11-24, Discord)

### CFB's hint (19:56)

> "Hi. I heard you use top 1 model for predictions. You should use another rating to get which
> model is top 1. Instead of best score -- use model which predicts the most accurate. Score
> based on historical data is a kludge, we use it only until we see which model predicts the
> best."

**What he means:** The score is a network's error count over the year-long frame (8,760 hours
plus the shift). It measures how well a network reproduces a **known** sequence. That is curve
fitting. With 1,024 neurons and thousands of mutations per hour, the network that fits best wins,
not the one that predicts best. Qubic uses the score for mining only until it can be seen which
networks really get it right.

**What we did up to v0.16.14:** `Tracker._step` in `qdr/colony.py` took
`best_ant_solutions(epoch, 1)`, the network with the lowest logged error. It rebuilt that
network's lineage, and this one network made the call. That is exactly the "top 1 by score" CFB
means.

### Our reply with the proposal (20:27)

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

### CFB's answers (20:30)

> 1. I don't know, we cannot use whole epoch because models are retrained, pick some number from
>    practice
> 2. Abstention
> 3. Core will do that because need it for correct list of future computors

### What follows from it

| Question | CFB's answer | Our decision |
|---|---|---|
| 1. Window | Not the whole epoch, because the models are retrained. The number should come from practice. | **Rolling window of 48 live hours** as a starting value, configurable (`QDR_COLONY_WINDOW_H`). To be checked against the data after the first epochs (section 6). |
| 2. "?" (trit 2) | Abstention | "?" counts as neither hit nor miss, **in the ranking and in every rate on the page**. Up to v0.16.14 it counted as a miss. |
| 3. Ranking in the core | The core will do it, because it needs it for the correct list of future computors. | Our ranking is an interim solution and later a **cross-check**. As soon as the core publishes it (new message types ≥ 82, see the skill `pruefe-btc-vorhersage`), we take the data from there. |

Notable about answer 3: prediction quality is to help decide who becomes a computor. So the
ranking is not only a question for our page but for the protocol.

---

## 2. The insight that makes it feasible

The networks have **no inputs**. `calls()` in `tools/replayer/replay_bpp9000.cpp` runs the
network from its start state and never reads the targets. A network's output for every hour is
therefore fixed **as soon as the network exists**.

It follows that for every rebuilt network we can work out **after the fact and still honestly**
how it would have called every hour it did not know when it was made. We do not have to wait
days to have a record. And whoever rebuilds a lineage gets every ancestor with it. Each node is a
network of its own, verified, and so a candidate.

```
 hour h:           h1    h2    h3    h4    h5    h6    h7
 stored in:       1000  1010  1020  1030  1040  1050  1060   (tick)
 network born in tick 1015
   hour h counts if h-2 was stored AFTER the birth:
   h-2 = h3 (1020) → h5 counts;  h6, h7 … count too;  h1-h4 do not
```

**The rule in detail** (`net_record`): An hour *h* counts for a network only if hour *h−2* was
stored in a tick **after** the network's tick. The oracle stores an hour at the earliest 300 s
after it ends. So *h−2* is stored a few minutes after *h−1* begins, and the network certainly
existed before *h* began. This boundary is stricter than "after the anchor tick" from the message
to CFB. It also stops a miner who already knows the Binance price from submitting a fitting
network just before an hour is stored. The price for it is one hour of record per network.

## 3. The rule

1. **Candidates:** every rebuilt and verified network of the running epoch, i.e. every node of
   the rebuilt lineages.
2. **Lineages:** the best lineage by score (as before) and the best lineages of the next
   identities, each identity's best tree. Together that is `QDR_COLONY_LINES` = 4.
3. **Record:** hits and misses on the hours from section 2, only within the last 48 live hours.
   "?" or a missing output is an abstention.
4. **Rank:** the lower bound of the 95 % Wilson interval of the hit rate. That way 5 of 5 (lower
   bound 57 %) does not automatically beat 60 of 100 (50 %), and small samples are penalised.
   On a tie the network with more hours wins, then the higher shift, then fewer errors, then the
   newer one.
5. **Minimum sample:** a network needs 12 decided hours (hits + misses) to be chosen
   (`QDR_COLONY_MIN_DECIDED`).
6. **Fallback:** as long as no network has 12 hours, roughly the first 14 hours of each epoch,
   the best-score network calls. The call is stored as `fallback` and the page says so.

### Both rules run side by side

Every hour **two** calls are stored. Both are fixed before their hour and never changed.

| Rule | Table | Network |
|---|---|---|
| `score` | `btc_calls` (unchanged since v0.16.0) | the fully rebuilt network with the best score |
| `accuracy` | `btc_calls_accuracy` (new) | the network with the best record, else the score network (`fallback` = 1); plus `net_hits`, `net_decided` and `net_abstained` at the time of the choice |

The page shows the call of the `accuracy` rule. For hours before v0.17.0 there are only calls by
score. Below the hit rate, both rules stand side by side on **the same** hours.

**Why side by side:** If something goes wrong with the new rule, the old one keeps running
unchanged and the data has no gap. And we can show whether CFB's rule really calls better. That
is also the answer we can give CFB later.

**Against fooling ourselves:** Whoever picks the network with the best record out of many often
catches the luckiest one (winner's curse). So what is judged is not the best record in hindsight
but the **selection rule**: every call of the rule is fixed before its hour.

## 4. Implementation (v0.17.0)

| Part | What |
|---|---|
| `qdr/colony.py` | `hour_points`, `net_record`, `wilson_low`, `select_network`. `Tracker._advance` rebuilds a lineage incrementally and stores the outputs of every verified network, `_side_lines` the other lineages in turn, `_rank` builds the ranking, `_call` writes both calls. A network on a side line that misses its error is set aside with its descendants. The score line does not stop for it. |
| `qdr/store.py` | Tables `colony_outputs` (168 trits per network) and `btc_calls_accuracy`. Plus `best_ant_solutions_per_identity`. |
| `judge`/`rate` | "?" is an abstention: `hit` = null, `abstained` = true. `rate.calls` counts only decided calls. |
| `/v1/btc` | `call.rule`, `call.fallback`, `call.network.record`; `call.rules` (both rules); `call.selection` (rule, window, ranking of the best 10, lineages); `stats.rules` (both rates on the same hours). |
| `dashboard/btc.html` | The sentence under the call names the network's record or the fallback. The ranking sits under "How the calls are made", the rule comparison under the hit rate. "?" is an abstention everywhere. |
| Tests | `tests/test_colony.py`: the "could not have known" boundary, the window, abstention, Wilson, selection and fallback, a second lineage, a side line with a wrong error, the API with both rules. |

## 5. Compute budget

One walk takes about 11 s on one core. The score line gets up to 25 walks per step, as before;
the other lineages share 10 (`QDR_COLONY_SIDE_WALKS`), with a different lineage first each time.
A new lineage is 100 to 150 nodes deep, so catching up takes a few hours. During that time its
nodes so far are already candidates. A network's outputs cost a single rollout (milliseconds).
In all, that is up to about half an hour of one core per hour.

## 6. Open and to watch

- **Window (48 h) and minimum sample (12):** both are starting values "from practice", as CFB
  wanted. Check after one or two epochs against `stats.rules` and the ranking: if the chosen
  network changes too often, the window is too short; if old networks that are long overtaken
  win, it is too long.
- **Number of lineages (4):** more lineages mean more candidates, but also more compute. Check
  that the side lines keep up (`call.selection.lines`, state `waiting`).
- **Core ranking:** as soon as the core publishes prediction quality itself (CFB, answer 3), take
  its data and show our ranking as a cross-check. It is coming with v1.314.0, see section 9.
- **Window and ensemble recomputed (2026-12-05):** 24 h worse than 48 h, no robust gain from an
  ensemble; open whether the official answers become candidates. See section 13.
- **Epoch 243 (v1.316.0):** deadline before the hour, candidates, the 24-hour leader as our reading
  of CFB's announcement; how Qubic does it exactly is open. See section 14.
- **Report back to CFB:** after the first full epoch, send the numbers "by record vs. by score".

---

## 7. First measurement: live test before the deploy (2026-11-24, epoch 240)

**Setup:** image v0.17.0 built locally, the tracker in the container with the real replayer
against the live network. The database was a throwaway file, the script lived in a scratch
folder. To keep the test short, the scan read only the first 6,000 ticks of the epoch, with 6 + 6
walks allowed per step. The lineages were therefore short, but every network was real and
verified.

**Result:**

| Step | Time | What happened |
|---|---|---|
| 0 | 278 s | 6 walks on the score line (depth 6 of 145), 6 walks on side line 2. Lines 3 and 4 `waiting`. Ranking built, **accuracy call by record** written (no fallback). |
| 1 | 272 s | Score line at depth 12. This time side line 3 went first, as intended. A new network at the top. The call for the same hour was **not** overwritten (`new: false`). |
| 2 | 20 s | `no-task`: a node did not answer the task query. Known, transient behaviour; the next step tries again. |

- 24 networks from 3 identities stored, each with exactly 168 trits.
- There was no score call, because the score line was not fully rebuilt yet. That is intended:
  the score call comes only from the complete leaf.
- The top of the ranking after step 1:

| Network (tick) | Depth | Errors (score) | Right | Rate | At least (Wilson) |
|---|---|---|---|---|---|
| 91,912,523 | 8 | 4146 | 34 / 46 (2 ?) | 73.9 % | 59.7 % |
| 91,912,518 | 7 | 4157 | 33 / 47 (1 ?) | 70.2 % | 56.0 % |
| 91,912,513 | 6 | 4170 | 31 / 47 (1 ?) | 66.0 % | 51.7 % |
| 91,911,185 | 1 | 4265 | 29 / 46 (2 ?) | 63.0 % | 48.6 % |

**What it shows:**

- Early networks with a **poor** score (over 4,100 errors; the lineage's leaf has 3,431) call the
  hours they did not know clearly better than 50 %. Score and prediction are not the same thing.
  That supports CFB's hint.
- **Caution:** with many candidates the best one almost always lies above 50 %, by luck as well
  (winner's curse). Whether the rule is really worth anything only shows in the comparison of
  both rules' calls fixed in advance (`stats.rules`), not in this ranking.
- A step with 12 walks took about 4.5 minutes, i.e. a little over 11 s per walk, as measured.

## 8. Operation: how it runs and how to tell

**One tracker step** (`scripts/ingest.py`, thread `colony-tracker`, about every minute or as
soon as the previous step is done):

1. Read the task and price series from the node, check `dataHash`.
2. Read new solutions from the Bob logs (`scan`).
3. Score line: up to 25 walks. Every verified network gets its 168 trits in `colony_outputs`.
4. Ranking from every stored network of the epoch (`_rank`).
5. Write both calls for the coming hour, provided it has not begun and the oracle does not know
   it yet.
6. Side lines: up to 10 walks together, a different one first each time. Their new networks join
   the ranking on the next step (since v0.17.2; before, the side lines came before the call).

**On deploy (restart):** the replayer starts afresh and loads, per lineage, the network saved last
(`colony_nets`). The score call therefore continues without a gap. Networks from before v0.17.0
have no trits yet. For the loaded network they are computed at once, for older ancestors not. The
side lines are rebuilt from the start, but their early networks already have a record.

**On the epoch change:** new spectrum digest → new pool (512 MB, as a file under `DATA_DIR/raw`),
replayer restart, old networks and trits are deleted (one epoch is kept). In the first roughly 14
hours no network has 12 judged hours. The accuracy rule then falls back to the score
(`fallback` = 1), and the page says so.

**How to tell it is running** (`GET /v1/btc`):

| Field | Healthy | If not |
|---|---|---|
| `call.tracker` | `tracking` or `catching-up` | reason in `call.reason` / `call.detail` |
| `call.rule` | `accuracy` | `score`: an hour before v0.17.0 or no call by the accuracy rule |
| `call.fallback` | `false`, once a network has 12 hours | `true` at the start of an epoch is normal |
| `call.selection.chosen` | a network with `decided` ≥ 12 | `null` = fallback to the score |
| `call.selection.lines[].state` | `tracking` / `catching-up` | `waiting` for good = too few walks; `mismatch` = lineage set aside; `lineage-incomplete` = ancestors missing from the logs |
| `stats.rules` | both rates on the same hours | `null` = no accuracy call yet |

**Settings** (environment variables; changed only through a new image, because we have no server
access): `QDR_COLONY_LINES`, `QDR_COLONY_SIDE_WALKS`, `QDR_COLONY_WINDOW_H`,
`QDR_COLONY_MIN_DECIDED`, see the README.

**Incident on the first deploy (v0.17.0, 2026-11-24):** on report.qubic.tools the new tracker
completed no step for over 30 minutes. There was no ranking and no call for the next hour. The
cause was the query "best tip per identity" (`best_ant_solutions_per_identity`): as a window
function it sorted every accepted solution of the epoch on every step, and an epoch holds millions
of them. Measured at 3 M rows: 54 s on a desktop, against 0.04 s for the old query. The live test
before had read only the first 6,000 ticks and could not show it. **Fixed in v0.17.2:** the query
reads the (epoch, score) index in score order and stops at the fourth identity (0.055 s, same
result). In addition the tracker now writes the calls **before** the side lines, so they can never
hold up the call. Side lines ask at most 5 nodes for tick data and read missing ancestors again
only once per line. **Lesson:** run live tests with the data volume of a full epoch, not only its
beginning.

**Incident at the epoch change (240 → 241, 2026-11-25):** from about 14:30 UTC the tracker
reported `mismatch`: a rebuilt network no longer hit its logged error. Calls came only from the last
verified, weak network (`fallback`). Cause: we read the price series from `base_hour` inclusive,
and `shift_limit_at` counted every point with an append tick before the anchor. In epoch 240 the
base hour came from the bootstrap file (append tick 0, skipped). In epoch 241 it had been stored
live in epoch 240 (tick 92239961) and was counted, so every shift limit was one too high. It only
showed once the first networks could have slid past the real limit. **Fixed in v0.17.4:**
`live_append_ticks` counts only hours after `base_hour` (doc §2.3a). Checked against the node
itself (message 80) at 8 anchors: new always equal, old always +1. **Lesson:** check assumptions
about the price series at the epoch edge against the node, not only against the first epoch.

**Way back:** push image v0.16.14 again. The new tables do not disturb the old version. The calls
of both rules stay stored.

---

## 9. Official count in the core from v1.314.0 (as of 2026-11-25)

**Occasion:** on 25 Nov QubicChurch asked on Discord whether we had seen the v1.314.0 update: the
core now keeps correct and counted hours per ID itself and ranks by accuracy from 12 correct, so
there is one official way to count.

**State of the code:** there is no v1.314.0 release yet, but `develop` holds PR #1077 "Bpp9000:
live feed with prediction" (merged 23 Nov) and the parameters for epoch 241 (tick 92260000).
Rules per `doc/ant_colony_mining.md` §2.4a:

- **Qualifying:** an identity with an accepted solution at shift ≥ 1, or at shift 0 with at most
  3504 errors.
- **Switch:** the epoch switches from training to prediction once 226 computors have qualified,
  but not when 24 hours or less are left. One switch per epoch.
- **Answer:** for each hour H the network's output at the position for H (the same 168 hours as
  ours). After the switch every accepted solution of the identity replaces its answers for the
  open hours, also a weaker one. Deadline: 30 minutes before the **end** of H.
- **Counting:** per identity, over the whole prediction phase. No answer (?) is counted but not
  correct. Ranked by accuracy from 12 correct hours. Ties: more counted hours, then shift, error,
  tick.
- **Seats are given from this ranking** (451 computors stay, 225 seats for the best of the
  remaining computors and candidates). From v1.314.0 on, who becomes a computor depends on
  prediction quality; that touches the main subject of this report.
- **Readable:** messages 82/83 (phase) and 84/85 (state of one identity: `hours`, `correct`),
  operator command 21 (whole ranking, not public), event logs `PRED_SWI`, `PRED_ANS` (answer per
  identity and hour, with the answering solution), `PRED_RES` (result per hour).

**Differences to our rule (v0.17):**

| | core v1.314.0 | ours v0.17 |
|---|---|---|
| Unit | identity, counters carry over network changes | single network |
| Period | whole prediction phase | last 48 hours |
| Threshold | 12 correct | 12 judged hours |
| "?" | counts as wrong | abstention (as CFB said on 24 Nov) |
| Deadline | 30 min before the hour ends, i.e. mid-move | before the hour begins |
| Who calls | every qualified identity | one network, chosen by record |

**Open question to the core devs:** the deadline lies in the middle of the hour whose move is
predicted. Since every new accepted solution replaces the open answers, a miner could publish at
:29 a network whose answer matches the first half hour. Is that intended? (Asked in the Discord
reply drafted on 25 Nov.)

**When we switch (recommendation):**

1. **Nothing now.** Until epoch 241 switches there are no official numbers; our tracker keeps
   running. After the epoch change, check that it starts cleanly under v1.314.0.
2. **Once epoch 241 has switched** (check message 82/83 live on a node; then there is real data
   to test against): read the official counters and show them on the page **next to** our
   ranking, as a cross-check. Add the seat question to the report.
   **Prepared in v0.17.3:** `antnode` reads message 82/83 (phase) and 84/85 (state of one
   identity), but only from epoch 241 on, because older nodes do not answer and every silent node
   would cost the full timeout. `/v1/btc` carries `prediction`; the page shows below the status
   line "in training: x of 226 computors qualified" or "in prediction since …", with a tooltip
   (de + en). Before the change (25 Nov, 09:50 UTC) no node answered yet (all v1.313), so the wire
   format is only checked live after 12:00 UTC.
3. **From the start of epoch 242:** the official top identity gives the page's call, our rule
   runs alongside as a cross-check. Switching at an epoch boundary keeps every epoch consistent in
   itself. Our deadline stays: what counts is the answer fixed before the hour began, not one
   handed in up to :30.
4. **Align "?":** count "?" as wrong in our rate like the core, or show both numbers. That goes
   against CFB's word of 24 Nov, which came before the core code. Decide with step 3.

## 10. "The best computors" on the page (v0.17.6, 2026-11-27)

**Occasion:** a user wrote that some computors are above 70 % and suggested putting the best ones on
the dashboard. The number was right: the best network stood at 34 of 48 = 70.8 % (Wilson lower bound
56.8 %). Two caveats belong with it, and the page shows both:

- **Hindsight is not a forecast.** Our own calls, each made by the network with the best record at
  that moment and fixed before its hour, hit clearly less over the same time (as of 27 Nov: 24 of 48
  per `stats.rules.measured`; the epoch rate of all calls 20 of 46). Whoever was best over 48 hours
  often is not afterwards: regression to the mean.
- **We do not see every computor.** The old ranking showed ten networks, all from the same identity.
  We rebuild `QDR_COLONY_LINES` = 4 lineages at a time and move on through the identities over the
  epoch; every rebuilt network stays stored. On 27 Nov that gathered ten computors (first live
  state after the deploy: 70.8 % down to 50.0 %), but never all 676.

**Implementation:**

- `colony.board()` keeps **one row per identity** (its best network by `rank_key`, the same rule
  that chooses), with `strip` – the verdict per hour of the window (`1` right, `0` wrong, `?`
  abstention, `.` not counted, from `net_strip()`, which uses the same rule as `net_record()`) –,
  `wilson`/`wilson_high` (95 % range) and the 60-letter identity (`antask.identity_from_pubkey`,
  checked against the null address `…FXIB`).
- The worker puts it into its status; `/v1/btc` delivers it under `call.selection.board`, with the
  window's hours and `always_up` on exactly those hours.
- The page shows the section as a panel of its own below the colony pulse: four chips on top (best record ·
  actually called · always up · coin toss), then per computor the hour strip and a dot plot of the
  rate with its range, against 50 % and "always up". The colours are those of the call icons. The
  old network table in the info section stays as detail.

**Addition v0.17.8 (2026-12-01): the open calls.** After the strip, each computor has two larger
icons: its call for the hour under way and for the next one – the same two hours as the call card
above. So one can see how the best computors read the coming hours. The answers already exist: every
network has its 168 outputs stored (`colony_outputs`); `colony.ahead_calls()` reads slot
`j = hour − baseHour − 1`. An hour past slot 168 (the epoch's last hours, see
CONCEPT_BTC_PREDICTION §8) has no call; the icon stays dashed and empty. The page matches calls by
hour number, so after the hour turns a call never sits under the wrong hour. Drawn like open calls
above: the arrow in the direction's colour, the box empty, as nothing is judged yet.

**Open (stage 2):** the core's official count beside it. The phase is running (since tick
92,275,481, 612 qualified), but on 27 Nov message 84 did not answer for our best network's
identity. To clarify: the request format, and whether the core counts computor rather than miner
identities. Then query every identity and show them as rows or a box of their own.


## 11. Core v1.315.0, epoch 242: stricter rules, and a frozen Bob (v0.17.9, 2026-12-02)

**What the core changed** (`public_settings.h`, `doc/ant_colony_mining.md` §2.4a, release v1.315.0,
mandatory non-seamless update, tick 92,700,000):

| Rule | v1.314.0 (epoch 241) | v1.315.0 (epoch 242) |
|---|---|---|
| Switch to prediction | 226 computors qualified | **the first computor** |
| Who answers / qualifies | shift ≥ 1, or shift 0 with ≤ 3504 errors | **only ≤ 3504 errors in its own frame**, any shift |
| Deadline for hour H | 30 min before H | **51 min before H** (i.e. H−1:09) |
| Ranked by accuracy from | 12 correct hours | **50 correct hours** |

The wire format of 82–85 is unchanged. The epoch-end gap stays (the core answers only for
`baseHour+1…+168`). Epoch 242 switched in tick 92,701,397 (`first_hour` 40658).

**Message 84 answers now.** Queried live on 2 Dec with computor identities (60 letters → 32-byte
key): 9 of the first 40 computors had qualified three hours into the epoch, each reply with
`answers[168]` (0 down, 1 up, 2 none) and the official counters. The open question from §10 (on
27 Nov message 84 did not answer for our best network) is settled for computors. For miner
identities it is still open.

**On the 51-minute deadline:** the H−1 price is stored on-chain at about H−1:05, and the deadline is
H−1:09. Per qubic/core#1095, reading the price alone then scores about 65 %. So our rule stays: only
a call fixed before the hour begins counts. The official rate is therefore not directly comparable
with ours.

**Why the page showed no calls from the epoch's start:** the cause was not the core. bob.qubic.li
froze in epoch 241 (tick 92,275,110, Bob 1.5.18) but kept answering every call. The tracker took it
because it answered. Its indexing tick capped the scan one tick before epoch 242 began, so the
state read `no-solutions`. bob.qubic.global (1.5.20) was current throughout. The same node also left
epoch 241 without its end-epoch log at the close: it was sealed by balance deltas (2.83 trillion QU,
201 computors over the cap). bob.qubic.global serves the real log: 676 of 676 paid, 180.56 billion QU.

**What v0.17.9 changes:** a Bob node counts only once it processes the epoch that is needed.

- **Tracker:** reports `bob-behind` and asks the next node.
- **Watch loop:** chooses the node anew on every pass (`bob.pick_bob`), so also after an epoch
  change.
- **Closing an epoch:** asks the other nodes before balance deltas get it.
- **Repair:** a sealed epoch without a Bob log (one of the last 4) is re-derived hourly once a node has the complete
  log (`pipeline.repair_revenue`). That heals epoch 241 from inside the image. The old computation
  stays stored beside it.
- **Hard-coded values:** `antnode.PREDICTION_SWITCH_COMPUTORS` = 1 and `PREDICTION_MIN_CORRECT` = 50.
  The reply to message 82 does not carry these two values, so they must follow the core by hand.

## 12. The official count beside ours (v0.18.0, 2026-12-03)

**Occasion:** on 3 Dec Martis asked on Discord whether the page needs a 55 % majority for a call,
and whether our calls are for the next hour rather than the running one with its X:09 deadline.
Answer: no majority, no threshold (the "55" on the page is the minutes of lead time), and yes, our
calls are for the next hour. The core counts with a different deadline. Both are measured
correctly, but they measure different things. So both are now shown side by side.

| | This page | core v1.315.0 |
|---|---|---|
| For which hour | the next one | the running one |
| Fixed from | ~55 min before the hour begins | H−1:09, 9 min into the move |
| Already known | nothing of the move | the price at its start (~65 % alone per #1095) |
| Unit | one network, chosen by record | every qualified identity |

**Reading:** message 84 for each of the epoch's 676 computors, shortly after every deadline
(X:10:30) and at least every 30 minutes (`scripts/ingest.py`, thread `prediction-reader`). Measured
on 3 Dec: 676 of 676 answer, 149 qualified, 17–78 s per pass with 8 connections at a time. The
identities of the solutions are computors: the board's four identities were all in the computor
list, and message 84 answered for all of them (the open question from §10 is settled). Switch off
with `QDR_PREDICTION=0`.

**Storing:** `prediction_identities`, one row per qualified identity and epoch, overwritten by every
read, plus `prediction_reads` (phase, asked, answered). Answers of closed hours never change. So the
newest reply holds the final answers of every hour closed before it was read. A reply read before an
hour's deadline does not count for that hour (`read` < `participants`).

**Rebuilding (`qdr/prediction.py`):** from the answers and the stored BTC hours, for every closed
hour:

- **Vote:** ▲/▼/no answer of all identities taking part. The majority is our summary; the core
  itself does not vote. A tie gives no call.
- **Official #1:** the identity leading the core's accuracy ranking when the hour closed (from 50
  correct hours; higher accuracy, then more counted hours). Its counters follow from its answers on
  the hours before. The core breaks further ties by shift, error and tick of the best solution;
  message 84 names only the solution answering now, so its tick stands in.
- **Check:** each identity's first `hours` counted hours must give exactly its `correct` from our
  data. First run: **149 of 149** match.

First state (epoch 242, 30 hours): computor vote 17 of 30 (56.7 %); on the same 17 hours as our
calls both 11 of 17. There is no #1 by accuracy yet; the best identity has 22 of 30. At a little over
50 % it takes about 100 hours to reach 50 correct, so towards the end of the epoch.

**API:** `/v1/btc` → `official` with `ranking` (the ranking now, from the node's counters, with the
answers for the running and the next hour), `hours` (every closed hour), `open`, `stats` (`leader`,
`majority`, `vs_leader`, `vs_majority`: our calls and the core's on the same hours) and `check`.

**Page:** under each slot of the call card a line "core: ▲ x · ▼ y of n computors" with final/open
until. Plus a card of its own, "The official count (core)", below the best computors: chips, the
comparison table on the same hours and the core's ranking. Our calls and rates stay unchanged:
nothing from the official count flows into them.

**Addendum v0.18.1 (2026-12-03): the 55 % mark.** Martis' "55 %" comes from qubic.church (BPP9000
Terminal): its comparison figure "Training votes" takes the votes of the Jetski ANN Explorer
(counted at about :50, mid-hour) and scores an hour only when at least 55 % of the votes are on one
side; below that "No consensus", no call. It is not a core rule. qubic.church's own call ("Maria")
is the majority of the official answers at :09, since 3 Dec 08:00 the answer of the core's #1. The
page now shows, beside the simple majority, `agree` (the share of the votes on the majority side;
no answer is no vote) and `consensus` (only from `prediction.AGREEMENT` = 55 %), applied to the
official answers at the core's deadline; `stats.consensus` counts the hours without consensus as
`unsure`. First state: 9 of 30 hours reach the mark, 5 of them right.

---

## 13. Discord questions on the window, an ensemble and the official #1 (2026-12-05)

**Occasion:** on 5 Dec several questions about the BTC page came up on Discord. This section records
what was asked, what we recomputed, what we answered and where we had to correct ourselves. Nothing
in the code was changed.

### The questions (Discord, 15:27–15:38)

- **neener neener:** one particular ID looks good. Only our page could push it, but it picks the
  48-hour leaders, and this ID was never considered and never made a call. Proposal: "switch to 24
  hours or whatever the stats show". Also: "traders can do ensemble to stay out, if conservative".
- **odbashWizard:** asked us to check.
- **QubicMaxi:** what accuracy? (neener: "61.7% for the epoch without staying out".) Does it predict
  every hour? How many predictions this epoch?

Meant was the core's official #1, **PZCSNDXJJLZAMETMUXOQATPCCOFAKXCWLQWFHSDBLHDFMFLMXDCMABCHFFKB**
(56 of 77 hours, 72.7 %). The 61.7 % fit several IDs at 47 of 76; no single one could be matched.

### Recomputed

**Data:** message 84 for all 676 computors of epoch 242, 155 of them qualified, hours 40658–40734
(77 hours, BTC up 28 times, down 49 times). Our computation gave exactly the core's `correct`
counters for all 155.

**Window:** replayed hour by hour: "follow the identity with the best record of the last X hours".
For hour H only hours up to H−2 count (those known when choosing), ranked by the Wilson lower bound,
at least 12 judged hours (6 for 12 h). Judged on 63 hours:

| Window | 12 h | 24 h | 36 h | 48 h | 72 h | whole phase |
|---|---|---|---|---|---|---|
| Hits | 32/63 (50.8 %) | 35/63 (55.6 %) | 40/63 (63.5 %) | 40/63 (63.5 %) | 40/63 (63.5 %) | 40/63 (63.5 %) |

Shorter windows are worse. **We stay at 48 h.**

**Ensemble:** 21 variants (best 5, 9, 15 or all; a call only from 50–80 % agreement, otherwise stay
out; window 24 h, 48 h, whole phase). Result 47–59 % on the hours called; one variant 69 %, but on
only 26 hours. Out of 21 tries that is not a robust result. **No ensemble.**

**Limits of this computation:** it runs on the official answers, not on our own networks, whose
outputs live only in the server's database. And 63–77 hours show a tendency, not proof. Recompute
before changing `QDR_COLONY_WINDOW_H`, always with "always down / always up" on the same hours beside
it.

### Our first answer and what was wrong with it

We posted the numbers (window, ensemble, our 38 of 64 calls = 59.4 %, the leader answered all 77
hours). About PZCS we wrote: it said "down" in 60 of 77 hours, "always down" alone scores 63.6 %, so
its rate was "part luck, part a down-market bet", and like all official answers it benefits from the
deadline 9 minutes into the move.

**QubicChurch objected (19:26–19:34):** the ID doesn't use the 9 minutes. Its answers have barely
changed since 2 Dec ("164 of 166 never changed"); it wrote the week in advance. And its up calls are
12 of 17 right, in a week with only 28 up hours of 77; "always down" can't do that. Probability
"<1%". Plus the link https://qubic.church/bpp9000/research.

**Checked:**

- Up calls 12 of 17 right, down calls 44 of 60. Correct.
- Two reads about an hour apart: only 6 of 168 answers changed, all for hours 2–3 days ahead (40783
  and later). The solution changed meanwhile (tick 92919238 → 92919971); the near answers stayed the
  same. This supports QubicChurch. "164 of 166 since 2 Dec" we cannot check; we have no states that
  old.
- 56 of 77 against pure coin flips: even the best of 155 IDs would get that far only about 0.6 % of
  the time. His "<1 %" holds.
- Allowing for it mostly calling down (17 up, 60 down), its timing alone is rare (p ≈ 0.0014). But it
  was picked as the best of 155, which makes it roughly 1 in 5. Promising, not proven.
- The page qubic.church/bpp9000/research loads its data in the browser; without JavaScript it shows
  only the method ("Compare with luck", "Write it down, then wait … only the hours after it count").

**Correction posted:** QubicChurch is right. The ID also gets its "up" calls right, so it isn't
"always down", and as far as we can see it doesn't use the extra minutes. Whether it is skill or a
lucky streak, the coming days will show.

### Why this ID never made a call on our page

neener asked (19:30) why the ID never became a candidate for our calls, with the call time unchanged
(55 minutes before the hour). Our first answer, that the page picks "by score, not by hit rate", was
**badly worded**; neener had understood the conversation with CFB (section 1) correctly.

What is right, and was posted (20:21):

1. We can rebuild only a few networks (`QDR_COLONY_LINES` = 4 lineages). The score decides which:
   `store.best_ant_solutions_per_identity`, sorted by the lowest error.
2. Among the rebuilt networks, the one that hit best over the last 48 hours makes the call
   (section 3).

PZCS was never among the rebuilt lineages, so its hit rate was never compared with ours.

**Open (decision pending):** taking the official answers as additional candidates. They would have
to be read before our call time and judged only on our own states stored before each hour. That
cannot be done backwards; the record starts with the release. Until then section 12 applies: nothing
from the official count flows into our calls.

### The test afterwards

PZCS's answers for hours **40736–40823** (88 hours: 22 up, 66 down) were read and stored on 5 Dec
around 18:35 UTC, before the first of these hours began. The last of them is the last call hour of
epoch 242; the evaluation is on **9 Dec from about 13:05 German time** (12:05 UTC), result on
Discord, with "always down" on the same hours beside it. It is the test qubic.church describes too:
write it down, then wait.

---

## 14. Core v1.316.0, epoch 243: deadline before the hour, candidates, 24-hour leader (v0.19.0, 2026-12-08)

**Occasion:** on 6 Dec 2026 Come-from-Beyond wrote on Discord (20:19), tagging QubicChurch, AndyQus
and Pomm3sgab3l:

> Next epoch we are improving our approach:
> 1. Predictions will be accepted only not later than 60 min before the predicted result (51 min now).
> 2. Instead of ensemble we will be taking most accurate model (based on last 24 hours).
> 3. Candidates will be used too, now they are ignored.

**What is in the core (checked in the code, `develop` on 8 Dec, version v1.316.0, epoch 243 from tick
93210000, starting 9 Dec 12:00 UTC):**

| | Epoch 242 (v1.315.0) | Epoch 243 (v1.316.0) | Source |
|---|---|---|---|
| Deadline for hour H | 3060 s before H ends (H−1:09) | 3600 s, strictly before: H−1:00 minus 1 ms at the latest | PR #1101 |
| Threshold to answer/qualify | at most 3504 errors | 8760, the whole frame: every accepted solution | PR #1101 |
| Who qualifies | computors and candidates | unchanged; the core ranks the two groups on their own | doc 2.4a |
| New command 22 (score ranking with prediction) | – | node operators only (signed) | PR #1094 |
| Messages 82–85 | – | layout unchanged | |

CFB's point 1 is in the core. The whole move from H−1:00 to H:00 lies after the deadline, so the
official answers are real forecasts. Point 3 fits the new threshold: every accepted solution
qualifies, candidates' too. **Point 2 is not in the core**, neither in v1.316.0 nor in an open branch.
The core does not compute "the most accurate model of the last 24 hours" itself.

Also in v1.316.0, without effect for us: a new revenue computation (PR #1102) that runs in shadow mode
only; the payout stays the same.

**What the page changes (v0.19.0):**

- **Deadline:** our code takes the deadline from the node's reply (message 83), not from a fixed
  number. New: with a deadline before H−1 is stored (~H−1:05), the ranking at H's close counts only
  the hours up to H−2 (`prediction.known_before`). The reader follows the node's deadline and reads
  shortly after X:00 instead of X:09.
- **Candidates:** besides the 676 computors the worker reads message 84 for every other identity that
  published a solution in the epoch (from the ANT_SOLU logs), best score first, at most
  `QDR_PREDICTION_CANDIDATES` (2000). Stored with `computor` = 0. The computor vote and the official
  #1 stay with the computors, like the core's ranking.
- **24-hour leader (our reading of point 2):** for each hour H the identity, computor or candidate,
  with the most correct hours over the last 24 counted hours known when H closed. A skipped hour
  counts as wrong, also one in which the identity did not take part yet. A tie is broken by looking
  further back: 25 hours, then 26, 27 … Only if it stays equal over the whole phase does the lower
  solution tick decide (our choice). Its answer for H is the 24-hour leader's call. The page shows it beside the vote and the #1, with its own rate and compared with our
  calls on the same hours.
- **Texts:** the page and the docs no longer state the deadline as a fixed "9 minutes into the hour".

**Open:** how exactly Qubic implements point 2 (minimum hours, ties, where the prediction is
published) we do not know. Once it is known, we adjust our rule or take the numbers from there. Our
test from section 13 (epoch 242) gave 55.6 % for "follow the best of the last 24 hours" against 63.5 %
for 48 hours, then still with the H−1:09 deadline and on only 63 hours. That is a tendency, not proof.

**Schedule for the switch:** on 9 Dec from about 10:00 German time, check that the released v1.316.0
matches this state, then release before 13:00 (start of epoch 243).

**Addendum 2026-12-08 (21:27): CFB's answers.** We asked on Discord where the prediction of point 2
is computed or published, whether it is the model with the most correct hours of the last 24 hours
and whether it must have answered all 24, and who wins a tie. CFB:

> 1. Dunno, ask core devs
> 2. Skipped prediction should be treated as wrong answer
> 3. You check 25 hours then, 26, 27, 28...

Built as described above: skipped means wrong, instead of leaving the identity out; a tie goes to a
longer window. Question 1 stays open; the answer has to come from the core developers.

**Addendum 2026-12-08 (21:36): question 1.** We asked the core developers in #price-discussion where
this prediction is computed and whether it is published. CFB answered:

> Core sorts ANNs according accuracy during whole epoch, 24 hours are included into that period, so
> maybe core code may be used.

So the core computes no separate 24-hour ranking. It sorts by the accuracy over the whole epoch, which
is the official ranking (section 12). The 24-hour ranking can be computed from its answers. That is
what this page does; no code change.

**Check on 2026-12-09:** v1.316.0 was released at 08:59 UTC. Deadline (3600 s), threshold (8760), 50
correct, epoch 243 and tick 93210000 match the state of 8 Dec; since then only QBay and the revenue in
shadow mode were added.

## 15. The last 100 hours (v0.20.0, 2026-12-09)

**The note (Discord, 2026-12-09, 20:44, Come-from-Beyond, to AndyQus, Pomm3sgab3l and QubicChurch):**

> ANNs are retrained, so take this into account don't output accuracy for whole epoch, only last 100
> candles should be taken

One candle is one hour of the BTC price. During an epoch the identities keep publishing new solutions,
and each new one replaces the network that answers. A hit rate over the whole epoch therefore mixes
old and new networks.

**What was checked:** qubic/core has no commit after v1.316.0 (2026-12-08). The core still ranks by
the accuracy over the whole epoch (section 14, addendum 21:36). The note is about what pages show, not
about the official count.

**What was built:** a panel of its own, "The last 100 hours", below the official count. It lists the
10 best identities, computors and candidates, by their correct hours among the last 100 counted hours
whose deadline has passed. It is computed from the same stored core answers as the official count
(`qdr/prediction.py`, `last_window`; API `/v1/btc` → `official.last100`). The rules:

- a skipped hour, with no answer or before the identity took part, counts as wrong (CFB, 2026-12-08),
  so every identity is measured on the same hours;
- on a tie, the lower solution tick comes first;
- before 100 hours are counted, all counted hours so far are used, and the panel says "x of 100".

**What was deliberately not changed:** our calls, the accuracy rule (48 hours), the official count,
the 24-hour leader and the hit table stay as they were. The panel only shows; it feeds nothing else.

**Addendum 2026-12-09 (20:48–20:49): reset every epoch.** In the same thread, asked "so basically, even
if it works, in the future we can trade "only" from sunday to wednesday?", CFB answered:

> Yes, because we reset models. But after IPO it will be deployed for permanent retraining

Asked for the date of the IPO: "14th April". An epoch begins on Wednesday with new models; 100 hours
later, about Sunday, the panel's window is full. After the IPO, check whether the window is still
needed. No code change.

**Addendum 2026-12-16 (21:40 CET): the first 24 hours are pretraining.** On Discord, replying to our post
on X that the BTC page shows calls again in epoch 244, CFB wrote:

> First 24 hours are just pretraining

So the networks' answers in the first 24 hours of an epoch are not yet meant as predictions. Together
with the addendum above, the usable time is roughly from 24 hours after the epoch change, and the
100-hour window is full from about Sunday.

**What was built (v0.21.0):** the page marks these hours as "pretraining" — a line under each call at
the top while its hour falls into them, and an amber edge on the hour's cell in the hour-by-hour tape,
each with the quote as tooltip. The window is computed in the page from the epoch's nominal start
(Wednesday 12:00 UTC = `epoch.ends_at` − 7 days) to 24 hours later; an hour belongs to it if it starts
inside. **Deliberately not changed:** the hours are still shown, called and counted in every hit rate,
the official count and the panels; it is a mark, not a filter.

## 16. Core v1.318.0, epoch 245: a new network rule, the candidates' threshold, eviction (v0.22.0, 2026-12-23)

**The note (Discord, 2026-12-23, 09:24 CET, Come-from-Beyond, to AndyQus, Pomm3sgab3l and QubicChurch):**

> next epoch we are testing a new design of Intelligent Tissue, your call selection methods may stop
> working
>
> Even if they don't stop there may be a significant change in their efficiency

**What was checked:** qubic/core v1.318.0 was released the same morning (07:57 UTC) for epoch 245
(12:00 UTC). Compared with v1.317.1, three changes concern this page; the full list, with what did not
need a change, is in `docs/CORE_RELEASES.md`.

1. **The network computes differently (PR #1109).** A step used to compute every neuron from the
   previous step's values. Now the neurons are overwritten in ascending index order, so a neuron reads
   the new value of a neighbour with a lower index. This is the "new design". The same network gives
   other outputs and other errors, so the old rebuild would have missed every logged error and the page
   would have shown no call, as at the start of epoch 244.
2. **The candidates' threshold (PR #1113).** A candidate's solution answers only with at most 4100
   errors (`BPP9000_PREDICTION_CANDIDATE_THRESHOLD`); computors keep 8760. The node reports only the
   computors' value.
3. **Eviction (PR #1113).** When the candidates' places in the prediction table are full, a candidate
   with a strictly better solution takes the place of the worst candidate, which loses its answers and
   counted hours. Computors are never evicted. The table now holds 32,768 identities (PR #1112), so
   this should be rare.

Unchanged: the deadline (60 minutes), the switch, 50 correct hours, messages 82–85, and the 168 slots
(the epoch-end gap stays).

**What was built (v0.22.0):**

- `tools/replayer` follows v1.318.0 and matched the core's new golden values exactly (chains 0, 5, 11,
  23, depths 0–3: every error and shift).
- The candidates' threshold is kept by hand (`qdr/antnode.py`, from epoch 245) and named on the page.
- An evicted candidate keeps the hours it took part in; after its last stored reply it takes part in
  nothing (`prediction_identities.evicted_after`), so the hours already shown do not change afterwards.
  Every stored candidate is asked again in each read. If a node reports a known computor as not
  qualified, nothing is marked (computors cannot be evicted, so that node's state is not trusted).

**Not changed:** our call rule (48-hour accuracy), the 24-hour leader, the 100-hour panel and the
official count. Whether the hit rates change with the new design can only be seen in the data, from
about Sunday (section 15: the first 24 hours are pretraining, the 100-hour window is full after about
four days).

## 17. Hours the network stood still in, and CFB's own network for the calls (v0.25.0, 2026-12-26)

**Occasion (Discord, 26 Dec).** On 25 Dec the network stood still for hours. Come-from-Beyond the next morning:

> Exclude missing hours from any result, otherwise it will taint it making the result useless from scientific point of view

> We cannot include hours past hour 123 into our statistics and we cannot use 25 hours because 7 of them
> were missing or picked up by EXP formula. This epoch result is ruined

**How such an hour is recognised.** After a restart the oracle stores the hours that passed one right
after the other. In the price series of epochs 240–245 (931 hours, read from a node) they lie 10–15 ticks
apart; the closest of all other hours are 985 apart. An hour stored less than 100 ticks after the one before
it is a standstill hour (`antask.standstill_hours`). In epoch 245 these are hours 41210–41216, 25 Dec 13:00
to 20:00 UTC: 7, the number CFB names. Three more lie at the start of the price feed on 18 Nov.

**What was built.** These hours count in nothing this page computes: our calls and their hit rates, the
48-hour window that chooses the network, the vote, the consensus, the official #1's and the 24-hour leader's
hit rates, the last 100 hours, the warning signs. Windows reach further back instead. A streak still ends at
such an hour, because it means hours in a row.

**What stays.** The core counted these hours, with answers nobody could renew. Its ranking and counters are
shown as the node reports them, and the check of our rebuild against the node includes the hours. Hour 41217
(20:00 to 21:00 UTC) stays counted: the network was running again for most of it, although its deadline
fell into the standstill. The first 24 hours and the hours after 123 stay counted too; CFB leaves them out
of his statistics, this page only marks the pretraining (section 15).

**CFB's network for the calls.** The same morning he wrote: "Let's use Intelligent Tissue for post-processing of computors' models answers and let that IT derive the calls", and later: "Computors produce raw data which need to be interpreted to generate colony's call. So far we have been using different formulas. I'm coding ANN now which will be doing that instead." For test training he
asked for epoch 244, hours 24–123, computors only: 676 × 100 answers (0 up, 1 down, 2 none) and 100 price
moves (0 up, 1 down by at least 0.5 %, 2 otherwise). QubicChurch delivered both. Our own tables, built from
the PRED_ANS logs saved on 23 Dec and the on-chain prices, agree in all 100 price moves and in the 14
computors without a network. The full answers table was not compared, because we have only a picture of it.
28 of the 100 hours moved by 0.5 % or more (12 up, 16 down), so there are 28 examples with a direction for
676 inputs. Whether such a network predicts anything has to be shown on hours it was not trained on.

**Limit found on the way.** The two public Bob nodes we use no longer served epoch 244's logs on 26 Dec; on
23 Dec they still did. Data of an epoch has to be saved before or soon after it ends.

## 18. Epoch 246: do our formulas stay at 50 % with coin tosses? (v0.26.1, 2026-12-30)

**CFB, 30 Dec.** The networks of epoch 246 compute only linearly (core v1.319.0, see
[CORE_RELEASES.md](CORE_RELEASES.md)). He expects them to lose their extrapolation skill, and writes:
"if your explorers show anything far from 50% accuracy then there is an unidentified mechanism in your colony prediction formula which requires a closer look".

**The check.** Every network's answers were replaced by coin tosses and sent through the page's real
formulas, for 63 simulated epochs:

| Formula | Hit rate with coin tosses |
|---|---|
| Vote | 49.8 % |
| 24-hour leader | 50.2 % |
| Official #1 | 51.0 % |
| Our call | 50.8 % |

None of them pushes the hit rate up or down by itself. Nothing was changed in the formulas.

**How to read epoch 246.** One epoch has about 160 calls. With that many, luck alone gives anything from
about 42 to 58 % (95 % of all cases). Only a rate outside that range at the end of the epoch would call for
a closer look; a few hours or a day say nothing.

**Lists of the best are different.** Whoever picks the best of hundreds of identities also picks the
luckiest. In the same test the first place of "The last 100 hours" reached about 67 %. The panel and the user
manual say so since v0.26.1; it is selection, not a skill and not a fault in the count.
