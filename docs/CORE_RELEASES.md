# qubic/core releases and how this page followed them

*Deutsch: [`CORE_RELEASES.de.md`](CORE_RELEASES.de.md)*

The BTC page reads the ant colony and the core's prediction count straight from Qubic nodes, and
it rebuilds the mining networks with qubic/core's own reference code (`tools/replayer`). So a new
qubic/core release can change what the page has to do. Most releases start a new epoch on a Wednesday
at 12:00 UTC.

This file lists, release by release, **what changed in the core**, **what this page changed for
it**, and **what did not need a change**. Newest first. The general change log of the BTC page
(community requests and our own adaptations, by date) is in the README ("BTC page: changes") and at
the bottom of the BTC page. The full reasoning is in the concept documents
(`CONCEPT_BTC_RANKING.md`, `CONCEPT_BTC_PREDICTION.md`).

## Overview

| Core release | Released (UTC) | Epoch | What changed for this page | Our version |
|---|---|---|---|---|
| [v1.319.0](#v13190--epoch-246) | 2026-12-30 07:41 | 246 | Networks without lookup tables, 50,000 mutations per solution; acceptance at 4110 errors; candidates without a threshold of their own | v0.26.0 |
| [v1.318.0](#v13180--epoch-245) | 2026-12-23 07:57 | 245 | Network update rule (in place); candidates' threshold 4100; candidate eviction | v0.22.0 |
| [v1.317.0 / v1.317.1](#v13170--v13171--epoch-244) | 2026-12-16 09:25 / 12:07 | 244 | New network design (128 neurons, 2 neighbours, no start state) | v0.20.2 |
| [v1.316.0](#v13160--epoch-243) | 2026-12-09 08:59 | 243 | Deadline 60 min before the hour, threshold 8760, candidates counted | v0.19.0 |
| [v1.315.0](#v13150--epoch-242) | 2026-12-02 09:04 | 242 | Switch at 1 computor, deadline 51 min, 50 correct hours, threshold 3504 | v0.17.9 |
| [v1.314.0](#v13140--epoch-241) | 2026-11-25 09:12 | 241 | The core counts BTC predictions itself (messages 82–85) | v0.17.3 |

## What is checked for every release

1. **The network** — `test/score_bpp9000_reference.h` and `src/mining/score_bpp9000.h` between the
   two tags. If the reference scorer changed, `tools/replayer` must follow, and it is checked against
   the core's golden values (`test/data/gt_ant_production.csv`) and after the epoch change against
   live solutions. Without that the page shows no call (on purpose, rather than a wrong one).
2. **The prediction rules** — `doc/ant_colony_mining.md` section 2.4a, `src/mining/prediction_phase.h`
   and the `BPP9000_PREDICTION_*` constants in `src/public_settings.h`. Values the node does not report
   must be followed by hand (`qdr/antnode.py`).
3. **The messages** — `src/network_messages/` for every message the page reads (76, 78, 80,
   82–85, revenue data).
4. **The epoch-end gap** — `BPP9000_SHIFT_CAP` (168): the core predicts only 168 hours from the
   epoch's base hour, so the last hours before each epoch change get no call.

---

## v1.319.0 — epoch 246

**Released** 2026-12-30 07:41 UTC (PR #1121), epoch 246 from tick 95,050,000 (2026-12-30 12:00 UTC).
**Our version:** v0.26.0, prepared on 2026-12-29 from commit `a0d2f25`. The release differs from it only by
PR #1120 (two thresholds); the network code and the golden values are the same.

**Announcement.** Come-from-Beyond on Discord, 2026-12-28, to AndyQus, Pomm3sgab3l and QubicChurch:

> Next epoch we are testing extrapolation capability of the colony by disabling it on individual level
>
> If colony doesn't possess extrapolation skill the predictions should collapse to coin flip

**What changed in the core**

| PR | Change | Concerns this page? |
|---|---|---|
| #1118 | **No lookup tables:** every neuron computes (a + b) % 3 of its two neighbours. A network is its wiring alone, 512 bytes instead of 1664. We take this to be the announced test; the PR gives no reason. | **Yes** — networks could not be rebuilt, the page would show no call. |
| #1118 | **50,000 mutations** per solution instead of 1,000 (`BPP9000_NUMBER_OF_MUTATIONS`). | **Yes** — the reference code needs about 260 s per solution. |
| #1120 | **Acceptance:** a solution needs at most 4110 errors (`BPP9000_SOLUTION_THRESHOLD_DEFAULT`) instead of 4350. | No: the page reads the value from the node. |
| #1120 | **Candidates' threshold** gone: a candidate answers with every accepted solution, like a computor (was 4100). | **Yes** — page texts and one warning sign; the value is kept by hand. |
| #1119 | **Eviction** follows the ranking order: a candidate ranked by accuracy is pushed out only when all are, the lowest accuracy first. | No: the page reads from the node who was pushed out. |
| #1115 | Room for 50 million solutions per epoch (already in v1.318.1, released 2026-12-28 for the running epoch 245). | No. |

**Unchanged:** `BPP9000_SHIFT_CAP` = 168 (the epoch-end gap stays), deadline (3600 s), 50 correct hours, the
computors' prediction threshold (8760), the threshold for the shift (3504) and the messages.
Answers UP/DOWN/UNKNOWN, announced for "in a few epochs", are not in the code.

**What this page changed (v0.26.0)**

- **`tools/replayer`** — one source, two builds. `build.sh` sees whether the core's reference has lookup
  tables. The image carries `qdr-replay` (epoch 246 on) and `qdr-replay-lut` (v1.318.0, for the rest of epoch
  245), and `qdr/colony.py` picks by epoch.
- **`fastwalk.h`** — a trit is two bits, so 256 networks are computed at once. The next 256 steps are tried on
  the current network, and the first accepted one counts, so the order of decisions is the reference's.
  *Verified:* `check_fastwalk.cpp` compares it with the reference walk (40 walks: every number of changes per
  step, sliding frames, time-outs), and the core's golden values match in error, shift and network hash (chains
  0, 5, 11 and 23, 7 solutions, AVX2 and portable build). 10-30 s per solution on a desktop PC.
- **Time per step** — rebuilding stops after 300 s (best-score lineage) and 120 s (the others), so that the
  call for the next hour does not wait.
- **Link directions** (warning signs) — read the shorter network format.
- **Candidates' threshold** — `candidate_threshold()` gives 4100 for epoch 245 only. The texts say so, and the
  note "answers with more than 4100 errors" is left out in every other epoch.

**To check after the epoch change:** live solutions of epoch 246, the speed on the server.

---

## v1.318.0 — epoch 245

**Released** 2026-12-23 07:57 UTC (PR #1114), epoch 245 from tick 94,400,000 (2026-12-23 12:00 UTC).
**Our version:** v0.22.0 (2026-12-23). Concept: `CONCEPT_BTC_RANKING.md` section 16.

**Announcement.** Come-from-Beyond on Discord, 2026-12-23 09:24 CET, to AndyQus, Pomm3sgab3l and
QubicChurch:

> next epoch we are testing a new design of Intelligent Tissue, your call selection methods may stop
> working
>
> Even if they don't stop there may be a significant change in their efficiency

**What changed in the core**

| PR | Change | Concerns this page? |
|---|---|---|
| #1109 | **Neurons are updated in place.** A step used to compute every neuron from the previous step's values. Now it overwrites them in ascending index order: neuron *n* reads the **new** value of a neighbour with a lower index and the previous value of one with a higher index. The reference scorer and the golden files were regenerated. | **Yes** — the rebuilt networks would no longer match the errors the nodes log, so the page would show no call. |
| #1113 | **Candidates' threshold:** a candidate's solution answers predictions only with at most `BPP9000_PREDICTION_CANDIDATE_THRESHOLD` = 4100 errors. Computors keep 8760 (`BPP9000_PREDICTION_THRESHOLD`). The node's phase reply (message 83) carries only the computors' value. | **Yes** — page texts; the value is kept by hand. |
| #1113 | **Eviction:** when the candidate entries of the prediction table are full, a new candidate with a strictly better solution replaces the worst candidate (ranked by accuracy or not). The evicted one loses its answers and its counted and correct hours; if it comes back, it starts as a new identity. Computors are never evicted. | **Yes** — the page's rebuild of the official count. |
| #1112 | `MAX_NUMBER_OF_MINERS` 8192 → 32768: room for 32,092 candidates instead of 7,516. | Only indirectly: eviction becomes rare. |
| #1108 | Revenue: the per-period TX factor is now used for payment; the revenue data reply gets a fourth array (`tickTxFactor`). | No: our reader takes the first three arrays and accepts a longer reply. |
| #1110 | The node is built for AVX-512 only. | No: concerns the node build, not the replayer. |
| #1107, #1111 | Asset-name fix, `qpi.payDividend()`. | No. |

**Unchanged:** deadline (3600 s), switch at the first computor, 50 correct hours for the accuracy
ranking, the wire format of messages 82–85, and `BPP9000_SHIFT_CAP` = 168 (the epoch-end gap stays).

**What this page changed (v0.22.0)**

- **`tools/replayer`** — built from tag v1.318.0 (`build.sh`, `Dockerfile`). The rollout in
  `replay_bpp9000.cpp` (`calls()`, which reads the network's call for the coming hours) now updates in
  place, line for line like `score()` in the reference scorer.
  *Verified:* the replayer walked chains 0, 5, 11 and 23 of the new golden file (16 solutions, depths
  0–3) and hit every error and shift exactly (chain 0: 4215 at every depth; chain 11: 4252, 4221, 4220,
  4220). The AVX2 and the portable build give the same bytes, and `calls` returns 168 calls.
- **Candidates' threshold** — `qdr/antnode.py`: `PREDICTION_CANDIDATE_THRESHOLD` = 4100 from epoch 245
  (`candidate_threshold()`), in the API as `prediction.candidate_threshold` and
  `official.candidate_threshold`. The page names it in the phase tooltip and the "qualified" tooltip.
- **Eviction** — `qdr/prediction.py`: a candidate the node answers for but no longer names as qualified
  is marked as evicted (`prediction_identities.evicted_after`). It keeps its stored answers, so the
  hours it took part in stay exactly as they were (vote, 24-hour leader, hit rates). From the hour
  after its last stored reply on, it takes part in nothing, and it leaves the "last 100 hours" panel.
  Every stored candidate is asked again in each read, also one that dropped out of the list of the
  best solutions, because only its reply can tell. Safety rule: computors are never evicted, so if a
  node reports a known computor as not qualified, its state is not trusted and nothing is marked in
  that read. The page shows how many candidates were pushed out in the "qualified" tooltip
  (`official.evicted`).
- **Change logs** — README (EN + DE), the card at the bottom of the BTC page, this file.

**Not changed:** our call rule (accuracy over 48 hours), the 24-hour leader, the official count's
rules and the panels. Whether the new network design changes the hit rates can only be seen in the
data; per Come-from-Beyond's earlier notes, from about Sunday (first 24 hours pretraining, 100-hour
window full after about four days).

---

## v1.317.0 / v1.317.1 — epoch 244

**Released** v1.317.0 2026-12-16 09:25 UTC, v1.317.1 12:07 UTC (the same day, before the epoch
change), epoch 244 from tick 93,750,000. **Our version:** v0.20.2 (2026-12-16).
Concept: `CONCEPT_BTC_PREDICTION.md` (box under the network sketch).

**What changed in the core:** PR #1104 rebuilt the mining network: 128 neurons instead of 1024, 2
neighbours with a 9-entry LUT instead of 3, no start state (every neuron starts at UNKNOWN), neuron 0
is the output, no control neuron, and only the wiring is mutated. v1.317.1 added: prediction slots
reserved for computors, and a fix for a full ant head map.

**What this page changed:** the page's rebuilt networks no longer matched the logged errors, so from
the epoch change on it showed no call (`call.reason = mismatch`). v0.20.2 ported `tools/replayer` to
v1.317.1; it matched the core's golden values (chain 0: 4248/4242/4242/4242, chain 11:
4256/4246/4218/4218) and a live epoch-244 lineage of 36 solutions.

**Lesson:** since then the network code is compared between tags for every release (step 1 above),
before the epoch change.

---

## v1.316.0 — epoch 243

**Released** 2026-12-09 08:59 UTC, epoch 243 from tick 93,210,000. **Our version:** v0.19.0
(prepared 2026-12-08, live 2026-12-09 before the epoch change). Concept: `CONCEPT_BTC_RANKING.md`
section 14.

**What changed in the core:** PR #1101 — the answer for an hour must be in 3600 s (60 minutes) before
it ends, strictly, i.e. before the move begins (was 3060 s); the prediction threshold went from 3504 to
8760, the whole frame, so every accepted solution qualifies. PR #1094 — special command 22
(operator-only). Candidates (miners without a computor seat) are counted too.

**What this page changed:** follows the node's deadline, reads candidates as well (from the stored
ant-colony solutions), and shows the 24-hour leader beside the vote and the official #1 — announced
by Come-from-Beyond on 2026-12-06. The core does not compute a separate 24-hour prediction (his note
of 2026-12-08), so the 24-hour leader is this page's reading.

---

## v1.315.0 — epoch 242

**Released** 2026-12-02 09:04 UTC, epoch 242 from tick 92,700,000. **Our version:** v0.17.9
(2026-12-02). Concept: `CONCEPT_BTC_RANKING.md` section 11.

**What changed in the core:** the epoch switches to the prediction phase when the first computor has
qualified (was 226); the deadline moved to 51 minutes before the hour ends (H-1:09); an identity is
ranked by accuracy from 50 correct hours (was 12); only solutions with at most 3504 errors qualify and
answer. The wire format of messages 82–85 stayed the same.

**What this page changed:** the switch and ranking constants the node does not report
(`qdr/antnode.py`), and the texts that named them.

---

## v1.314.0 — epoch 241

**Released** 2026-11-25 09:12 UTC, epoch 241. **Our version:** v0.17.3 (2026-11-25). Concept:
`CONCEPT_BTC_RANKING.md` section 9.

**What changed in the core:** PR #1077 — the core counts BTC predictions itself: per identity
correct/counted hours, ranked by accuracy, computor seats from that ranking. New messages 82/83
(phase) and 84/85 (identity), special command 21. `ANT_MAX_NODES` raised to 12.5 million.

**What this page changed:** reads the prediction phase (82/83) and has a parser for 84/85; the BTC page
explains the last hours of an epoch (no call past the 168 slots). From v0.18.0 (2026-12-03) the core's
official count is shown beside our calls, never mixed in.
