# Breakout scoreboard V2 — only buy when the first five minutes are busy, on Apollo's own buys: pre-registration (2026-12-22)

**Scoreboard row:** V2, layer: selection — on `docs/analysis/breakout_scoreboard.md`, first rule row of the OWN-BUYS frame. #710.
**Status: registered at the commit that adds this file; no outcome joined to opening volume on this frame.** Research only: no strategy, entry, stop, exit, size or safeguard changes (THE LINE).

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
