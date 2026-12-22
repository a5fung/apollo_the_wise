# Scoreboard L1 — our list against random breakouts on every day, 2017-21: pre-registration (2026-12-21)

**Scoreboard row:** L1, layer: selection — on `docs/analysis/breakout_scoreboard.md`, the first row of the WIDE frame. #710.
**Status: RUN ONCE (2026-12-21): READ 1 FAIL, READ 2 FAIL. Result at the end. Registered in 03ea163c, population corrected in b75a4aba, both before any outcome on the other days was read.** Research only: no strategy, entry, stop, exit, size or safeguard changes (THE LINE).
His ruling: asked *"Shall I replace the one-test-set rule with this wider set and run that first test?"*, he answered *"ok"* (chat, 2026-12-21).

## In plain words
- **Question:** do the breakouts on our list make more than the other breakouts of the same day?
- **Why first:** if the list does not beat same-day breakouts, adding a rule on top of it is pointless; the list is the thing to fix.

## Method and population
- **Population:** every candidate row of `cb702_pre_v2/out/candidates_tl_com.tsv` with a breakout day 2017-03-02 .. 2021-12-31, walkable (minutes fetched,
  no identity break): 80,930 rows on 1,218 days, 57,096 of them on the 1,062 other days. The one 2022 day is left out.
  **Corrected before any outcome was read (2026-12-21):** the first text said about 130,000 rows. The file holds two breakout definitions (`K` = `tl` and `com`);
  row 0 and its control use `tl` only, and so does this row. The bars and the reads are unchanged.
- **LIST by year (rows / days / LIST names a day):** 2017 6,260 / 211 / 5.8 · 2018 8,743 / 251 / 7.2 · 2019 12,317 / 252 / 7.6 · 2020 29,978 / 252 / 36.6 · 2021 23,632 / 252 / 27.7.
- **Parity:** passed, 23,834 call-day rows equal on all 11 fields. Eight days have under 300 sessions of history (none under 252); they stay in and are counted.
- **Three day sets, always reported apart:** his 156 call days (already read by rows 0, S1 and V1: not new); the OTHER days 2017-20 (deciding); the other days 2021.
- **LIST** = on our list the night before (`breakout_v1.5-narrow`), narrow, walkable. **REST** = every other walkable candidate row of that day.
- **Entry, stop, exit, account:** row 0's, imported (`walk_event` ORH5, `p33_s3_t10`, `simulate` primary). `cb702/` is never opened (the driver raises).
- **Parity before outcomes:** on the 156 call days the wide capture must equal `_scoreboard_tail_1221/capture.tsv` field for field.
- **Date-matched difference:** on each day with fills on both sides, LIST mean R minus REST mean R, weighted by that day's LIST fills.
- **Interval:** 2,000 resamples of whole calendar MONTHS (trades overlap for weeks, so days are not independent), seed 702. Whole-day resampling beside.

## The bars
**Read 1, the list (deciding), other days 2017-20. "The list earns its place" needs all four:**
1. The 95% interval of LIST minus REST is above 0.
2. The difference stays above 0 with the best trade removed from each side.
3. It is above 0 in at least 3 of the 4 years 2017-20.
4. On the other days of 2021 it is above 0.

**Read 2, the order:** the day's top 5 of LIST by the live ranking (5 = the paper lane's slots) minus the rest of LIST. Same interval; "the ranking adds" needs (1) and (2).

**Beside, deciding nothing:** the account of the top 5 a day against 200 random draws of 5 a day from all walkable rows (seed 702); LIST and REST by year with
the best trade and the share at 5R and 10R; the same reads on his call days; how many of his 236 calls sit in LIST and in the top 5.

## What a result means
- **The test leans toward the list.** The list's rules and ranking were built on Qullamaggie's buys of these years. (The first text here said a 4.25% range floor chosen on outcomes; it is 4%, from
  Qullamaggie's words and buy counts, change log 2026-11-12.) So a FAIL is strong evidence against the list, and a pass is weak evidence for it.
- 2021 is a consistency check here, not a holdout.
- **Fail:** the next row works on what is on the list, not on a rule added on top of it.
- **No result here opens the sealed 2025-26 data.** Its trigger is written on the old anchor; moving it to this frame is his ruling.

## Bridge to the 11-01 paper replay (before any result is reported)
- That replay ran the lane's own rules on all days: -0.245R a trade with 5 slots over 2017-24. Join its 2017-21 trades to this frame on (ticker, day) and state: how
  many are in this frame, the mean R of the shared trades under each engine, and what explains the rest. No result goes out while the two disagree unexplained.

## What this does not answer
- What to buy live: top 5 is picked among names that DID break out that day, and live does not know which will. Both sides share that hindsight.
- Whether another entry, stop or exit would change the answer. One layer only.
- Opening volume: `pace5` is captured and is NOT read here; V1 is stopped, and reopening it is its own row.
- Fund flags, types and industry codes are as of 2026. 2022 onward is not read.

## RESULT (2026-12-21; `scripts/probes/_scoreboard_wide_1221/l1.txt`)
| Read 1, LIST vs REST | n filled | mean R | day-matched difference [95%, months] | without the best trade each side |
|---|---|---|---|---|
| **other days 2017-20 (deciding)** | 7,978 / 24,940 | -0.011 / -0.021 | **+0.062 [-0.039, +0.145]** | +0.059 |
| other days 2021 | 3,510 / 8,417 | -0.077 / -0.173 | +0.087 [-0.098, +0.379] | +0.075 |
| his call days 2017-20 | 3,349 / 8,582 | +0.195 / +0.056 | +0.120 [-0.019, +0.227] | +0.111 |
| his call days 2021 | 2,039 / 4,460 | +0.242 / +0.189 | +0.052 [-0.207, +0.320] | +0.043 |

- By year, other days: 2017 -0.212 [-0.373, -0.082] (n = 936 / 3,770) · 2018 -0.034 (n = 1,447 / 5,344) · 2019 +0.074 (n = 1,492 / 7,932) · 2020 +0.155 [+0.023, +0.283] (n = 4,103 / 7,894).
- **Read 1 FAIL:** interval above 0 NO; without best YES; 3 of 4 years NO (2 of 4); 2021 above 0 yes, on the point estimate only.
- **Read 2 FAIL:** top 5 minus the rest of LIST, other days 2017-20, n = 2,867 / 5,111: +0.110 [-0.221, +0.413]; 2021 +0.024 (n = 776 / 2,734).
- Account, top 5 a day, all days: 1.975x with a 49% drawdown; 200 random draws: median 0.988x, 5-95% 0.537-2.266; 8% end at or above ours.
- His 236 calls: 147 on LIST, 83 in the day's top 5.

## Blind recount and break tests (`recount/`)
- Every figure matches. 25 random days (1,700 rows) rebuilt the list with 0 mismatches. No look-ahead found that favours a side; the exit walker was not audited.
- The recount read a zero difference against REST names with a daily range of 4% or more (-0.006 deciding days, -0.010 other days 2021) and called the edge "the range
  floor". **That reading does not hold:** 4,436 of those 7,744 REST names are our OWN listed names that failed the narrow rule. Split (after the fact, deciding nothing, `followup.txt`):

| Other days, day-matched | n filled 2017-20 | 2017-20 [95%] | n filled 2021 | 2021 [95%] |
|---|---|---|---|---|
| LIST vs off-list names at 4%+ | 7,978 / 2,727 | +0.276 [+0.133, +0.413] | 3,510 / 835 | -0.005 [-0.360, +0.322] |
| all listed vs off-list at 4%+ | 11,527 / 2,727 | +0.308 [+0.182, +0.445] | 5,764 / 835 | +0.032 [-0.271, +0.329] |
| LIST vs listed but not narrow | 7,978 / 3,549 | -0.181 [-0.371, +0.026] | 3,510 / 2,254 | +0.004 [-0.202, +0.278] |

- So the list's other gates may help and the narrow rule does not, on 2017-20; neither shows in 2021. A lead for a registered row, not a finding.
- Without 2020 the deciding days read -0.035. Trades capped at +10R: +0.039.
- Seen after the fact, not tested: the whole pool earned more on his call days than on other days of the same months (2020 +0.05R, 2021 +0.29R).

## Bridge to the 11-01 paper replay (`bridge.txt`)
- That replay, 2017-21, before costs: +0.070R (n = 3,895 fills); 5-slot book +0.012R (n = 1,020), -0.136R at 2c. LIST here, all days: +0.047R (n = 16,876), no exit cost. Both say about zero before costs.
- On identical fills and stops (n = 715) it reads +0.004R and this engine +0.139R: the sell rules differ (`pp` there, `p33_s3_t10` here).
- On the 181 shared fills where this engine buys at least 1% lower (median 2% lower, stop half as far, minute 10 against 33) it reads +1.18R against +0.31R there: this engine
  buys the trendline, the lane buys the list's level. **The two differ in entry as well as in names, and this entry flatters the result.**
- Its list was an older, shorter version (about 30 names a night), so 14,663 of the LIST fills here were never on it.

## The frame does not cover what Apollo buys (`live_coverage.txt`, `minute_coverage.txt`; no outcomes read)
- 40 random days, 8 a year: narrow list names traded above their own live level 2,119 times. **Only 27% of those are rows of this frame** (23% of those on 1.2x volume).
- Why: a row here is a break of a TRENDLINE (row 0's definition); live buys a break of the list's own level.
- **So "it matches live trading", told to him when he approved the wide frame, was wrong.** This result is about trendline breakouts of list names, not about Apollo's own buys.
- Backed by real lane fills: 941 of the 11-01 replay's 3,895 fills (24%) are rows here.
- Minute bars in the open store cover 35% of the live-level breaks. A frame of Apollo's own buys needs up to about 42,000 more name-days (53 breaks a day x 1,218 days x 65%).
  Some may sit in the minute folders under the sealed store, which this work does not open. Rows 0 to L1 are trendline trades and could not be compared with that frame;
  his 236 calls would have to be re-read at the new buy level.
