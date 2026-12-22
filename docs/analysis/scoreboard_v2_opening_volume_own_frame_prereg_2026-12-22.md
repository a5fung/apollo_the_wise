# Breakout scoreboard V2 — only buy when the first five minutes are busy, on Apollo's own buys: pre-registration (2026-12-22)

**Scoreboard row:** V2, layer: selection — on `docs/analysis/breakout_scoreboard.md`, first rule row of the OWN-BUYS frame. #710.
**Status: RUN ONCE (2026-12-22): FAIL on bar 1 of 5, STOPPED, 2021 not read. Registered before any outcome was joined to opening volume on this frame.** Research only: no strategy, entry, stop, exit, size or safeguard changes (THE LINE).

## In plain words
- **Question:** of the names Apollo's list buys, do the ones that trade fast in the first five minutes make more than the slow ones?
- **Why this rule, and why again:** V1 (2026-12-21) read +0.239R on the old frame, 95% [-0.021, +0.544]: too few trades to tell. V1 stays stopped there. This frame sees 0.11R (row A0).
- **It can be known in time:** the first order goes out at 9:36, after the five minutes are complete.

## Method and population
- **Population:** row A0's no-slot book, 2017-20: n = 16,385 fills from 39,706 breaks (`walk_2017_2018_2019_2020.tsv.gz`). Entry, stop, exit and costs unchanged.
- **The one feature:** `pace5` = shares traded 9:30-9:34 divided by the 20-session average daily volume (V1's definition; equals L1's capture on 10,352 of 10,353 shared rows).
- **The one cut:** FAST = `pace5` of 0.033 or more. Chosen blind: it is where the top third of all breaks starts, and that point is steady by year (0.0329, 0.0332, 0.0319, 0.0343; n = 39,580). No search.
  Corrected before any outcome was read: 14 half-day rows were missing (prints after the 1:00 pm close); now n = 39,594. The cut stays.
- **Deciding days:** the days Qullamaggie made no call (V1 already joined opening volume to results on his call days). His call days are printed beside.
- **Difference:** day-matched, FAST minus SLOW mean R on days with both, weighted by that day's FAST fills. Interval: whole months, 2,000 draws, seed 702. Primary R: `cut_rs_2c`, as A0.

## The bars, 2017-20. PASS needs all five
1. The 95% interval of FAST minus SLOW is above 0.
2. The difference stays above 0 with the best trade removed from each side.
3. It is above 0 in at least 3 of the 4 years.
4. FAST itself makes money after costs: mean R above 0, also without its best trade.
5. It does not throw away Qullamaggie's names: the share of his filled calls that are FAST is at least the share of all fills that are FAST.

**Pass:** 2021 is released and read once with the same cut (difference and FAST mean both above 0). **Fail:** STOPPED; opening volume is closed as a selection rule on both frames.

## Known before the run
- A0's leads (`leads.txt`): fills by rank, minute, stop width and number of breaks that day. The recount saw that fills in minutes with under $20k traded do worse; that is related to, not the same as, this feature.
- Every fill's R exists in the walk file; no script has joined it to `pace5`.

## What this does not answer
- Whether another cut or another volume measure works. One feature, one cut.
- The paper book: the 5-slot result is printed beside and decides nothing (A0: it rests on one trade).
- 2021 and later, and the fill prices the simulator approximates (row A0's table).

## RESULT (2026-12-22; `scripts/probes/_scoreboard_own_1221/v2.txt`, recomputed a second way in `v2_recheck.txt`)
**FAIL, narrowly, on a test too weak to tell: busy names made more in all four years, but the interval touches zero.**

| 2017-20 | n FAST / SLOW | Mean R FAST / SLOW | Difference, day-matched [95%, months] | Without the best trade each side |
|---|---|---|---|---|
| **days without a Qullamaggie call (deciding)** | 3,162 / 8,621 | +0.122 / -0.051 | **+0.215 [-0.042, +0.511]** | +0.184 |
| his call days (already used by V1) | 1,308 / 3,294 | +0.556 / +0.164 | +0.357 [-0.016, +0.737] | +0.289 |
| every day | 4,470 / 11,915 | +0.249 / +0.009 | +0.257 [+0.047, +0.532] | +0.234 |

| Bar | Result |
|---|---|
| 1. interval above 0 | **NO** (4.8% of draws at or below 0; the bar allows 2.5%) |
| 2. without the best trades | yes, +0.184 |
| 3. at least 3 of 4 years | yes, 4 of 4: +0.33, +0.39, +0.11, +0.15 |
| 4. FAST makes money | yes, +0.122, +0.083 without its best; but only in 2017 and 2020 (2018 -0.01, 2019 -0.10) |
| 5. keeps his names | yes: 23 of his 39 filled calls are FAST (59%) against 27% of all fills |

- "Every day" clears zero, but it holds the call days V1 already read: it does not count as a pass.
- It does not help the paper book as seated (FAST +0.009, n = 427; SLOW +0.084, n = 667). That book rests on one trade.
- A0's "sees 0.11R" was for an even split; with 27% of the trades on one side and day-matching this test sees about 0.4R 8 times in 10 by month resampling (0.29R by shuffling labels within the day; 1.0% of shuffles read as high as V2). My mistake in calling the frame strong enough for this rule.
- By the registration opening volume is closed as a rule. 2021 stays unread: it is this frame's one check year, kept for a rule that passes.
