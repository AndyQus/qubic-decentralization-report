# Concept: showing the computors' warning signs (BTC page, "tracker")

As of 2026-12-23 (evening, after CFB's answers, §1a) · **Stage 1 built in v0.23.0** (panel "Warning signs" on the BTC page); stage 2 open. · 2026-12-24: link direction (§4b) built in v0.24.0.
Builds on `docs/CONCEPT_BTC_RANKING.md` (official count §12, last 100 hours §15).

**Deutsche Fassung:** [CONCEPT_BTC_TRACKER.de.md](CONCEPT_BTC_TRACKER.de.md). Both versions say
the same; a change to one is made to the other.

---

## 1. Occasion (Discord, 2026-12-23)

MrUnHappyX asked Come-from-Beyond (CFB) how computors are to be kept from cheating in BPP-9000. CFB:

> Don't need to prevent cheating, BPP explorers should filter out cheaters

> We cannot include anti-cheat into core code

> But we ignore cheaters' data / So predictions won't be affected

CFB also showed a picture: 9 computors keep sending the same model. QubicChurch pointed to its own
tracker (https://qubic.church/bpp9000/tracker).

**What follows for us:** the core will neither detect nor punish cheating. Seats and revenue stay as
they are. What an explorer can do: show warning signs and leave the data of flagged identities out of
its own summaries.

## 1a. CFB's questions and answers (2026-12-23)

We posted the measurement from §4. Only CFB answered; nobody else from the channel did.

- He asked what "picking the answer from outside" means (explained in §2, kind B), and what "fixed a
  day ahead" means. Answer: a network sets its answers for up to 168 hours when it is created; if an
  identity publishes nothing new, the answer counted comes from an older network.
- Then CFB:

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

**What follows:**

1. **A hit rate over the whole week per computor says nothing.** According to CFB it is near 50 %
   anyway. So the panel shows windows (24 h, 48 h, 100 h), not an epoch total.
2. **CFB's open question "how long is a winning streak?" can be measured with our data** (§4a). It
   becomes a display of its own: it helps CFB and shows which window is any use at all.
3. **Measure 4 (fresh against old) per ID loses weight.** If a single model sits at 50 % over a week,
   a per-ID test needs very many hours. It stays as a line for the whole network, and per ID only with
   a strict limit.
4. **CFB's picture (9 computors sending the same model) is about kind A** (not training). So kind A
   comes first.

## 2. What "cheating" can mean here

| Kind | What happens | What can be seen |
|---|---|---|
| **A. Not training** | The computor sends its old network again and again, or never improves it. | same answers as before, no better error counts |
| **B. Picking the answer from outside** | Since v1.316.0 *every* accepted solution of a computor replaces its answers for the open hours, a weaker one too (threshold 8760 = all). Whoever finds many solutions publishes only the one whose next-hour answer matches a chart, a bot or the like. | fresh answers are right much more often than old ones |
| **C. Copying** | The leader's answers are public (message 84). One looks for a solution that answers the same. | same answers as the leader, but handed in later |

The core doc (`doc/ant_colony_mining.md` §2.4a) says itself: *"publish only a network whose answers
you want"*. A network has no inputs; its answers are just a row of up/down. **Where someone got them
can never be proven.** So the page shows warning signs, not a verdict.

In epoch 245 (v1.318.0) a candidate needed at most 4100 errors to answer; computors stay at 8760. That made
kind B harder for candidates, not for computors. From epoch 246 (v1.319.0) candidates answer with every
accepted solution again, so the note on answers above 4100 errors is shown for epoch 245 only.

## 3. What data there is (checked on 2026-12-23)

| Source | Content | backwards? |
|---|---|---|
| Bob log `PRED_ANS` (custom message 255) | per hour and identity: answer, **tick and index of the answering solution** | yes, whole epoch |
| Bob log `PRED_RES` | per hour: the right direction (2 = no price) | yes |
| Bob log `ANT_SOLU` (already stored, `ant_solutions`) | every accepted solution with error count and tick | yes |
| Message 84 (already read) | all 168 answers of an identity at the time of reading | no, only from storing on |

Measured on bob.qubic.global: all `PRED_ANS` of an hour sit in **one** tick (about 3200 ticks between
two hours), about 8178 entries per hour (computors and candidates). One query round per hour is enough;
epoch 244 loaded in about 25 minutes. Layout after the 8-byte tag: 32-byte public key, then `hour`,
`solutionTick`, `solutionIndexInTick`, `answer` as uint32 (little endian).

## 4. First measurement: fresh against old answers (epoch 244)

131 judged hours (41013–41158; BTC up 66, down 65), all identities, about 1 million answers. "Fresh" =
the answering solution came in the hour before the deadline. No answer counts as wrong, as in the core.

| Answer fixed | right |
|---|---|
| in the last hour before the deadline | 50.5 % |
| 1 to 23 hours before | 49.4 % |
| at least 24 hours before | 49.5 % |

- Compared hour by hour: fresh on average 0.7 points **worse**, better in 52 of 115 hours.
- Best single fresh rate: 31 of 39 (79 %). With 2509 identities having at least 30 fresh answers,
  pure chance reaches about 78 % on average. No ID stands out.
- Hours 40994–41012 are missing (Bob stopped with HTTP 520); they lie in the pretraining.

**Reading:** kind B does not pay in epoch 244, or nobody does it. The test still matters: it is the
only one that measures kind B directly, and it has to run again every epoch.

## 4a. How long does a winning streak last? (epoch 244)

For each hour H, the identities ranked by their right hours in the last X hours (only hours up to H−2,
known at the deadline; no answer = wrong), then checked whether they had H right.

| Window X | 2 h | 4 h | 8 h | 12 h | 24 h | 48 h | 72 h | 100 h |
|---|---|---|---|---|---|---|---|---|
| best 1 %, next hour right | 49.2 % | 49.5 % | 50.3 % | 49.4 % | 48.8 % | 49.8 % | 51.0 % | 50.3 % |

The single best ID and the majority of the best 10 were at 42–59 % depending on the window, on 40–117
hours: noise. **In epoch 244 no streak, of whatever length, carries into the next hour.** Limits: one
epoch; what is measured are identities, which change their network in between; CFB's own filters are
not known to us.

## 4b. Link direction (CFB, 2026-12-24)

**Occasion (Discord, 24 Dec).** Come-from-Beyond, addressed to us, Pomm3sgab3l and QubicChurch:
"One of the ways to detect cheating models: almost all links from one neuron to another will be going to
the neighbor with LOWER/HIGHER (depends on cheating method) index."

- **QubicChurch:** checked 1172 models of epochs 239–245, one best per ID, including 59 IDs from CFB's
  8 Dec list: "in all of them links go both ways, roughly half and half", none with almost all in one
  direction; asked for one solution hash as a reference.
- **CFB:** "I don't see it, just saying it may be used to detect some cheating tricks".

**Why it matters only from epoch 245.** Each of the 128 neurons reads 2 others. Since qubic/core v1.318.0
(PR #1109) a step updates the neurons in place, in ascending order: a link to a lower index reads this
step's value, one to a higher index the previous step's. Before (epochs ≤ 244) all neurons read the
previous step, and the direction meant nothing. Which cheating trick CFB means he does not say; a network
wired almost only one way is in effect a pure pass-through chain or a pure delay line, not a learned net.

**Our check (24 Dec, epoch 245).** 1.70 M accepted solutions, 15,847 identities. We rebuilt the best
network of the 25 best identities (by error) with tools/replayer, 1655 walks, every one matching its
logged error. Both readings of CFB's sentence:

| Measure | Range over the 25 | Random wiring |
|---|---|---|
| links to a lower index (of those to another neuron) | 44.0 – 53.6 %, mean 50.1 % | ~50 % (± ~3 points per net) |
| links to exactly k−1 / k+1 (of 256) | 0 – 5 each | ~2 each |

The first network of each lineage (depth 1) looks the same. Nothing suspicious; it confirms QubicChurch's
finding for the epoch in which the direction counts.

**Built (v0.24.0).** Every network the colony tracker rebuilds anyway (qdr/colony.py: the best lineages
and the side lines) has its links counted from its dump — no extra walk. The panel shows the best one per
identity: how many identities, the range of the share to a lower index, the most links to k−1 / k+1, and
every network with a note: *almost all links one way* (≥ 90 % to lower or to higher) or *almost all to the
neighbour* (≥ 90 % of the links to exactly k−1 or k+1). API: `tracker.links` in `/v1/btc`.

**Limits.** Only identities whose lineage the tracker rebuilds (the best computors), not all of them; the
threshold of 90 % is our choice ("almost all"); a note is a warning sign, not proof.

## 5. What QubicChurch already shows

The tracker (as of 23 Dec, epoch 244) mainly measures kind A: new network or old one sent again ("An
old network sent again answers every hour ahead as before"), how many computors got better, solutions
per minute, answers changed after the open, hits of the last 100 calls, with a traffic-light verdict
and a table per ID. Basis: all 676 computors read from a node once an hour. The page says itself:
"We say what was sent and what was answered. We do not say why."

We don't simply copy it. We take kind A where it fits our data and add what is missing there.

## 6. Proposal: a "warning signs" panel on the BTC page

One row per computor (candidates optional, see §9), sorted by how much it stands out. Columns:

| # | Measure | Source | Kind | backwards |
|---|---|---|---|---|
| 1 | **New network or old one again** (last 24 h) | message 84: on a new `sol_tick`, compare the 168 answers with the previous ones; keep a hash of the answers per read | A | no, from building on |
| 2 | **Got better?** lowest error now against 24 h ago | `ant_solutions` | A | yes |
| 3 | **Error of the answering network**; a note when a computor answers with more than 4100 errors (not allowed for a candidate) | `PRED_ANS` → `ant_solutions` | A/B | yes |
| 4 | **Fresh against old:** hit rate of answers from the last hour against those fixed ≥ 24 h ahead, with range (Wilson) | `PRED_ANS`, `PRED_RES` | B | yes |
| 5 | **Same as the leader, but later** (stage 2) | `PRED_ANS` of both IDs | C | yes |
| 6 | **Hit rate in windows** (24 h, 48 h, 100 h) instead of over the epoch (CFB, §1a) | `PRED_ANS`, `PRED_RES` | – | yes |

On top, two lines for the whole network, always with "always up / always down" on the same hours
beside them:

- **fresh against old** (as in §4);
- **streak test** (as in §4a): do the best of the last X hours carry into the next hour? One number per
  window, running for the current epoch.

**Order (after CFB's answers):**

- **Stage 1:** measures 1, 2, 3, 6 and the two network lines.
- **Stage 2:** measure 4 per ID, measure 5, the switch "without flagged IDs".

**"Stands out" only beyond chance:** measure 4 only when the lower bound of the fresh rate lies above
the upper bound of the old one *and* the gap is larger than what the best of N identities reaches by
chance. The exact limits are agreed with the channel. The word on the page is "stands out" with the
reason, never "cheater".

**What we can do better than an hourly snapshot:**

1. Official data: `PRED_ANS` is exactly the answer that was counted, with the solution behind it.
2. Backwards for the whole epoch (except measure 1), and checkable by anyone (tick numbers).
3. Measures 4 and 5 exist nowhere else.
4. **Doing CFB's "ignore cheaters' data":** a switch that computes the vote, the 24-hour leader and
   "The last 100 hours" also **without** the flagged IDs. Both versions side by side. Our own calls stay
   untouched (§12 of the ranking doc).

## 7. Implementation (sketch)

- **Reading:** a new worker step after each hour close: one `qubic_getLogs` window around the expected
  close tick (previous close + last gap, window ±300 ticks, wider if needed). On start, missing hours of
  the running epoch are fetched. Bob chosen by epoch (`bob.pick_bob`), the next node on error.
- **Storing:** `prediction_answers(epoch, hour, pubkey, answer, sol_tick, sol_index)` and
  `prediction_targets(epoch, hour, target)`. All identities: about 1.4 million rows per epoch; computors
  only: about 115,000. Keep two epochs.
- **Measure 1:** `answers_hash` and the previous hash in `prediction_identities`; count "old network
  again" from them.
- **Computing:** `qdr/tracker.py`, read-only; result in the worker status, API `/v1/btc` → `tracker`. Link direction (§4b): `qdr/colony.py` (`link_directions`, `links_summary`), columns `links_*` in `colony_outputs`, API `/v1/btc` → `tracker.links`.
- **Page:** a panel of its own below "The last 100 hours"; texts DE/EN; link to this concept.
- **Switch off:** `QDR_TRACKER=0`.

## 8. Limits

- No proof. Whoever fixes their answers days ahead cannot be detected, wherever they come from.
- Honest miners send new solutions often too; the models are retrained (CFB, 9 Dec), and the first 24
  hours of an epoch are pretraining (CFB, 16 Dec). These hours are marked.
- Measure 4 needs many hours; early in the epoch it shows "not enough data yet".
- Bob nodes can freeze or return errors (see ranking doc §11); missing hours are shown, not estimated.

## 9. Open questions

Apart from CFB, nobody in the channel answered. So we decide ourselves:

1. Computors only, or candidates too? Proposal: computors (115,000 rows per epoch instead of 1.4
   million); the network lines are computed from all identities in one pass, without storing them all.
2. The limit for "stands out" in measure 4: set in stage 2, with the data of two epochs.
3. The switch "without flagged IDs": only once stage 1 shows whether any IDs stand out at all.
