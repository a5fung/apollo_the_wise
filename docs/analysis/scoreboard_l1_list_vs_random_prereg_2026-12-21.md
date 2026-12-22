# Scoreboard L1 — our list against random breakouts on every day, 2017-21: pre-registration (2026-12-21)

**Scoreboard row:** L1, layer: selection — on `docs/analysis/breakout_scoreboard.md`, the first row of the WIDE frame. #710.
**Status: REGISTERED before any outcome on the 1,063 other days is read.** Research only: no strategy, entry, stop, exit, size or safeguard changes (THE LINE).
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
- **The test leans toward the list.** The 4.25% daily-range floor was chosen on outcomes of these years (2021 included) and the ranking was fitted on
  Qullamaggie's 2017-20 buys. So a FAIL is strong evidence against the list, and a pass is weak evidence for it.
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
