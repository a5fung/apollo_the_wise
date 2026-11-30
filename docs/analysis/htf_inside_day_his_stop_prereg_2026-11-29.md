# HTF inside-day buy with Leif Soreide's own stop: four stops on the same fill, against our flag-high buy (prereg FROZEN before any result; RESULT: NULL)

**Scoreboard row:** none on the 236-call frame — layer: exit (the initial stop only; entry and the rest of the exit held fixed). High tight flag is a separate setup from the breakout rows on `docs/analysis/breakout_scoreboard.md`; its fixed frame is the candidate population and the frozen Arm-S fill of `docs/analysis/htf_inside_day_entry_prereg_2026-11-29.md`. The scoreboard file is not edited.

- **His ask (2026-11-29):** *"How about the variation on buy points, I think early buys inside days would be considered."* The earlier study bought Leif Soreide's inside day but stopped at the inside day's own low (median 3.6% wide), and 38% of buys hit that stop on the entry day. That stop is not his: his guide says about 5%, below a recent low, never past 8% (`docs/methodology/operator_shared_notes.md`, the two 2026-11-29 Leif Soreide entries). This run keeps his entry and gives it his stop.
- **Status:** rules below are frozen in this commit, together with the probe `scripts/probes/_htf_inside_day_stop_1129/run.py`. No outcome of the three new stops has been computed or seen. Before the freeze only the probe's outcome-free `structure` stage ran: it rebuilt the entries and matched ticker, entry date, fill and stop against the earlier study's per-trade files (123 of 123 for our entry, 110 of 110 for the inside-day entry; no R column read).
- **Already known, disclosed:** the earlier study's results for the inside-low stop and for our flag-high entry in BOTH eras (inside-day −0.28R fit / −0.09R confirm, ours −0.03R / −0.06R, the 38% same-day stops, and the as-shipped read without the entry-day rule). The confirm era is therefore not blind for those two rows. It is blind for the three new stops.
- **THE LINE:** read-only evidence, $0. Nothing in `agents/` changes. A new entry or stop would be a new named setup needing his sign-off and CHANGE_PROCESS regardless of the result.

## Method and population

- **Population:** the earlier study's candidates, unchanged — every (ticker, day) the shipped detector reads TIGHTENING or COILED, from the stored scan `<scratchpad>/htf_inside/out/scan.pkl` (not re-run), bars `mi_daily_closes` pulled read-only 2026-11-29, n = 14.2M rows, 2021-09-07 to 2026-11-27. Entries before the 12-forward-session rule: n = 111 inside-day fills and n = 123 flag-high breaks, all eras.
- **Entry (frozen, not changed):** the Arm-S fill of the earlier prereg, built by importing `arm_s_trades` from `scripts/probes/_htf_inside_day_1129/run.py` — dead-volume inside day inside the flag, buy-stop at its high for 3 sessions, filled at max(open, inside high), first fill per flag. The order is still cancelled by a session that trades under the inside day's low without filling (part of the entry, identical for every stop arm).
- **Arm B (ours, baseline):** the earlier Arm B, imported unchanged — first takeable, fillable break of the flag high, stop from `prepare_htf_breakout_order`.
- **Era:** by ENTRY date. Fit 2021-09-07 .. 2024-12-31. Confirm 2025-01-01 .. latest, read ONCE after the fit verdict is committed (the probe refuses the confirm era without that commit's sha). Only the asked era's entries are settled.
- **A trade counts** only with 12 or more forward sessions after its entry day.

### Stop arms — same fill, one layer changed

| arm | stop | judged? |
|---|---|---|
| S0 | the inside day's low, capped at 8% (the earlier study's stop) | reference only; must reproduce the earlier numbers |
| S5 | the lowest low of the 5 sessions ending on the inside day ("a recent low"). If that is less than 3% below the fill: fill × 0.95. If more than 8% below: fill × 0.92. Exactly 3% and exactly 8% keep the low | judged |
| S5b | fill × 0.95 ("about 5%") | judged |
| SF | the flag's low so far: the lowest low from the session after the pivot through the inside day (the detector's `base_low` on the inside day's row, which stops the day before, taken with the inside day's own low). If more than 8% below the fill: fill × 0.92. No floor | judged |

- Every stop uses only bars up to the inside day, plus the fill price.
- **R is per each arm's own stop width.** Each table states the median width. **Mean % return per trade** = R × that trade's stop width (fraction of the fill price), for every arm including B on its own stop — so a wide stop is not flattered by a smaller R unit.

### Buyout-pinned names

- **Rule:** a flag is pinned when 5 or more of its sessions — from the session after the pivot through the arm's own signal day (the inside day for the S arms, the parent day for B; nothing later) — have (high − low) / close under 1%. Any five, not necessarily consecutive.
- Applied identically to every S arm and to Arm B. **The judged set excludes pinned flags.** The all-flags tables and the pinned flags alone are reported, not judged. Structure count before any result: 10 of 111 inside-day fills and 9 of 123 flag-high breaks, all eras.
- S0's reproduction of the earlier study is checked on the all-flags set (the earlier study had no such rule).

### Exits — identical for every arm, unchanged

- **E1:** shipped `_htf_settle_from_bars`, +3R / −1R, 12 sessions.
- **E2 (primary):** shipped `_htf_management_replay` (#396), 1,000 shares, 120-session cap, open trades marked at the last close, and the entry-day rule: entry-day low <= that arm's stop books −1R. Imported as the earlier probe's `settle()`.
- Reported, not judged: E2 as shipped, without the entry-day rule.

### Metrics

- Per arm × exit × era: n, mean R, mean %, median R, win rate (R > 0), same-day stop rate (entry-day low <= the arm's stop), share and count >= +3R and >= +5R, mean R without the top 5 trades, best trade, median stop width.
- How each stop was set: for S5 the count on the 5% floor, on the 8% cap and on the real 5-session low; for SF the count capped. If most S5 trades sit on the floor it is S5b under another name, and that will be said.
- A bootstrap 95% interval on each judged arm's mean-% gap to Arm B (10,000 resamples, seed 1129) — reported, not part of the bar.
- **Hand-check:** 3 fit-era trades of the winning arm (the highest fit mean R if several win; S5 if none wins), judged set, drawn with `random.Random(1129).sample` over the trades sorted by entry date then ticker; the first three of that shuffle. If none of the three is a non-stop-out (E2 ended by the trail exit or still open), the third is replaced by the next non-stop-out in the same shuffle. Stop, 5-session low, partial sale, breakeven move and exit are recomputed from raw bars.

## The bar (frozen)

- **WIN (fit era, E2, judged set):** the arm's mean R >= +0.25 AND n >= 30 AND its mean % return per trade beats Arm B's by >= +1 percentage point.
- **HOLDS (confirm era, E2, judged set):** a fit WIN, and confirm mean R > 0, and its mean % still ahead of Arm B's.
- Anything else is a null and is written as one. Three arms are judged (S5, S5b, SF), so one of three passing by chance is more likely than one of one. S0 is not judged.
- **Stop rule for the run:** if S0 on the all-flags fit set does not reproduce n = 63, mean −0.28R, 38% same-day stops, the run stops there and no other arm is read.

## What this does not answer

- **Which came first on the entry day.** Daily bars cannot say whether the low or the fill came first; the entry-day rule books the worst case. Wider stops shrink that question (fewer entry days reach the stop) but do not remove it; the count per arm is reported and only minute bars would settle it.
- Whether these candidates are real high tight flags by Soreide's own definition (flag 3–5 weeks, 50/150/200-day stack, pole from a clear base). That was read separately (`a249101a`: too few trades) and is not repeated here.
- His exits. He sells some into strength and rides the 21-day EMA; the exits here are ours, held fixed so that only the stop changes.
- His judgement on WHICH recent low, and "blending two stops": S5 and SF are two mechanical readings of "below a recent low", S5b is the flat 5%.
- A stop placed exactly on a low is hit by a tie; no buffer under the low is modelled.
- Wider stops change the +3R target in E1 (it moves further away) and the size of the partial sale's R in E2; that is why mean % is in the bar next to mean R.
- The pinned rule is a daily-range proxy for a buyout; no news or deal data is read. It is evaluated at each arm's own signal day, so one flag can be pinned for one arm and not yet for the other.
- Arm B abstains on a gap over its entry and refuses a stop wider than 8%; the S arms fill a gap at the open and cap the stop. The arms share candidates, not the same traded flags.
- Fit-era trades entered late in 2024 use 2025 bars for their exits.
- Regime: the operator expects momentum not to work in the late-2026 bear phase; a confirm-era loss is not a verdict that the setup is dead.

## RESULT

### Fit era 2021-09-07 .. 2024-12-31 — NULL for all three judged stops (written before the confirm era was read)

- **Verdict against the frozen bar: NULL.** With his stop the inside-day buy still loses money per trade, in R and in %, and is not ahead of our flag-high buy. Needed: mean R >= +0.25 and % return at least 1 point ahead of ours. Read: −0.21R / −0.22R / −0.17R, and 0.2 to 0.5 points BEHIND ours.
- **What his stop did change:** same-day stop-outs fell from 39% of buys to 12–14% (26% on the flat 5%), and winners rose from 18% to 30% of trades. **What it did not change:** the money. The average trade lost 0.8% of the buy price under the inside-low stop and 0.8% under the 5-session-low stop and the flag-low stop (1.1% under the flat 5%). The tight stop was not what was losing. Of the 22 buys the inside-low stop lost on the entry day, the 5-session-low stop still loses 8 that day and 7 at the wider stop later, and 7 leave through the partial sale and trail; as a group they lose 2.9% of the buy price instead of 3.4% (n = 22). The other 35 trades give that back: +0.5% each instead of +0.8%, because their losers now lose more.
- **Tail:** no stop arm produced the big winners. Trades of +3R or more: 1 of 57 (5-session low), 3 of 57 (flat 5%), 1 of 57 (flag low); +5R or more: 0, 1, 0. Best trade +4.8R / +7.7R / +4.8R. Without the top five trades every arm is between −0.44R and −0.60R.
- Reproduction check passed before anything else was read: the inside-low stop on all flags gives n = 63, −0.28R, 38% same-day stops, and ours n = 55, −0.03R — the earlier study exactly.

Judged set (buyout-pinned flags excluded), fit era:

| arm | exit | n | mean R | mean % | median R | win (R>0) | same-day stop | >=3R | >=5R | mean R without top 5 | best | median stop width |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B (ours) | E2 (primary) | n = 49 | −0.10 | −0.6% | −0.56 | 29% | 22% | 2% (1) | 2% (1) | −0.48 | +9.6 | 6.1% |
| S0 (inside low) | E2 (primary) | n = 57 | −0.29 | −0.8% | −1.00 | 18% | 39% | 4% (2) | 2% (1) | −0.75 | +10.3 | 3.8% |
| S5 (5-session low) | E2 (primary) | n = 57 | −0.21 | −0.8% | −0.38 | 30% | 14% | 2% (1) | 0% (0) | −0.49 | +4.8 | 7.3% |
| S5b (flat 5%) | E2 (primary) | n = 57 | −0.22 | −1.1% | −1.00 | 23% | 26% | 5% (3) | 2% (1) | −0.60 | +7.7 | 5.0% |
| SF (flag low) | E2 (primary) | n = 57 | −0.17 | −0.8% | −0.30 | 30% | 12% | 2% (1) | 0% (0) | −0.44 | +4.8 | 8.0% |
| B (ours) | E1 (+3R/−1R) | n = 49 | −0.31 | −1.9% | −1.00 | 22% | 22% | 10% (5) | 0% (0) | −0.69 | +3.0 | 6.1% |
| S0 (inside low) | E1 (+3R/−1R) | n = 57 | −0.18 | −0.3% | −1.00 | 23% | 39% | 18% (10) | 0% (0) | −0.48 | +3.0 | 3.8% |
| S5 (5-session low) | E1 (+3R/−1R) | n = 57 | −0.24 | −0.9% | −1.00 | 30% | 14% | 9% (5) | 0% (0) | −0.55 | +3.0 | 7.3% |
| S5b (flat 5%) | E1 (+3R/−1R) | n = 57 | −0.31 | −1.5% | −1.00 | 23% | 26% | 12% (7) | 0% (0) | −0.62 | +3.0 | 5.0% |
| SF (flag low) | E1 (+3R/−1R) | n = 57 | −0.17 | −0.8% | −1.00 | 33% | 12% | 9% (5) | 0% (0) | −0.47 | +3.0 | 8.0% |

Not judged — all flags, pinned kept, fit era, E2:

| arm | n | mean R | mean % | median R | win (R>0) | same-day stop | >=3R | >=5R | mean R without top 5 | best |
|---|---|---|---|---|---|---|---|---|---|---|
| B (ours) | n = 55 | −0.03 | −0.5% | −0.29 | 33% | 20% | 2% (1) | 2% (1) | −0.38 | +9.6 |
| S0 (inside low) | n = 63 | −0.28 | −0.7% | −1.00 | 19% | 38% | 5% (3) | 2% (1) | −0.69 | +10.3 |
| S5 (5-session low) | n = 63 | −0.19 | −0.7% | −0.19 | 32% | 13% | 2% (1) | 0% (0) | −0.43 | +4.8 |
| S5b (flat 5%) | n = 63 | −0.20 | −1.0% | −0.45 | 25% | 24% | 5% (3) | 2% (1) | −0.53 | +7.7 |
| SF (flag low) | n = 63 | −0.11 | −0.7% | −0.28 | 30% | 13% | 2% (1) | 0% (0) | −0.36 | +4.8 |

- **Bar inputs (judged set, E2):** 5-session low −0.214R, −0.85% against ours −0.61% (gap −0.24 points); flat 5% −0.223R, −1.11% (gap −0.51); flag low −0.173R, −0.83% (gap −0.22). Bootstrap 95% ranges on the % gaps run from about −3.9 to +2.9 points across the three arms: none is shown better or worse than ours, and none makes money.
- **How the stops were actually set (judged set, n = 57):** 5-session low — 28 on the real low, 23 on the 8% cap, 6 on the 5% floor, so it is its own arm and not the flat 5% under another name. Flag low — 34 on the 8% cap, 23 on the real flag low, so it is mostly a flat 8% stop. Our entry's stop was the 10-day average on 47 of 49.
- **The minute-bar question remains, smaller.** Entry days whose low reached the stop (booked −1R, order of fill and low unknown): 22 of 57 on the inside low, 8 on the 5-session low, 15 on the flat 5%, 7 on the flag low, 11 of 49 for ours. With the shipped replay as it is (no entry-day rule, not judged) the three stops read −0.19R / −0.14R / −0.16R against ours +0.06R: still a null, so minute bars could not turn this result.
- **Pinned flags:** 6 of 63 inside-day fills and 6 of 55 of our breaks in the fit era. Alone they read near zero in % (+0.3% or less in every arm, stops under 1% wide on the inside low so their R is inflated); removing them moves no verdict.
- Not judged, as shipped (no entry-day rule), judged set: B +0.06R, S0 −0.08R, S5 −0.19R, S5b −0.14R, SF −0.16R.

Three fit-era trades of the 5-session-low arm (no arm won, so the frozen default), `random.Random(1129)`, first three of the shuffle; stop, partial sale, breakeven move and exit recomputed from raw bars by a separate script with no probe import (`<scratchpad>/htf_inside/out_stop/handcheck.py`) — all three agree with the probe to four decimals:

| ticker | inside day | fill | stop (rule) | what happened | R |
|---|---|---|---|---|---|
| SEI | 2024-12-26 (29.00 / 27.83 inside 29.0007 / 27.82) | 2024-12-27 at the open 29.08 | 26.7536 — the 5-session low 25.80 is 11.3% below, so the 8% cap | day 3 (2025-01-02) sold 40% at 29.45, stop to breakeven; 2025-01-10 closed 28.64 under the buy price, out at the close | −0.05R, n = 1 |
| EWTX | 2024-10-07 (28.02 / 26.795 inside 28.56 / 26.66) | 2024-10-08 at 28.02 | 26.11 — the 5-session low (2024-10-03), 6.8% below | day 3 (2024-10-11) sold 40% at 31.92; 2024-10-30 closed 33.32 under the 10-day EMA 33.92, out at the close | +2.48R, n = 1 |
| MARA | 2023-07-28 (16.785 / 16.121 inside 17.33 / 15.875) | 2023-07-31 at the open 17.00 | 15.76 — the 5-session low (2023-07-24), 7.3% below | 2023-08-07 low 14.15 through the stop before any partial | −1.00R, n = 1 |

- Under the inside-low stop the same SEI trade was a −1R stop-out on 2025-01-02 (earlier study's hand-check); here it survives that day and ends about flat. Two of the three are non-stop-outs, so the partial-sale and trail-exit path is hand-checked this time.

### Confirm era 2025-01-01 .. 2026-11-27 — read once, after the fit verdict was committed (`9069d02f`)

- **Final verdict against the frozen bar: NULL.** No stop won the fit era, so there is nothing to hold. The inside-day buy with his stop is not shown to beat our flag-high buy, and neither is shown to make money.
- **The confirm era on its own reads better, and it is one trade.** With the 5-session-low stop and the flag-low stop the average trade made +0.15R / +1.4% of the buy price against ours at −0.07R / +0.4%, winners were 41% of trades, and no buy hit its stop on the entry day (0 of 44; the inside-low stop had 14 of 44). But one trade carries it: AAOI, bought 2026-02-19, +9.8R, about +78% on the position. Without that one trade the 5-session-low arm averages −0.07R and about −0.4% per trade (n = 43); without the top five it reads −0.30R. No other trade in either arm reached +3R (two more reached +2R on the 5-session low, one on the flag low).
- **Both eras together (arithmetic on the two tables, not judged):** 5-session low n = 101, about −0.05R and +0.1% per trade; flag low n = 101, about −0.03R and +0.1%; flat 5% n = 101, about −0.09R and −0.5%; ours n = 114, about −0.08R and 0.0%. All four sit at roughly break-even, inside each other's noise.
- **What is solid in both eras:** his stop removes most same-day stop-outs (39% to 12–14% in the fit era, 32% to 0% in the confirm era) and lifts the share of winners (18% to 30%, 23% to 41%). That is a real change in how the trade behaves. It has not yet turned into money that survives removing one trade.
- The earlier inside-low and our-entry numbers reproduce exactly on all flags: n = 47, −0.09R and n = 68, −0.06R.

Judged set (buyout-pinned flags excluded), confirm era:

| arm | exit | n | mean R | mean % | median R | win (R>0) | same-day stop | >=3R | >=5R | mean R without top 5 | best | median stop width |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B (ours) | E2 (primary) | n = 65 | −0.07 | +0.4% | −1.00 | 20% | 31% | 5% (3) | 3% (2) | −0.60 | +13.1 | 6.1% |
| S0 (inside low) | E2 (primary) | n = 44 | −0.03 | +0.4% | −1.00 | 23% | 32% | 5% (2) | 2% (1) | −0.70 | +16.5 | 3.7% |
| S5 (5-session low) | E2 (primary) | n = 44 | +0.15 | +1.4% | −0.15 | 41% | 0% | 2% (1) | 2% (1) | −0.30 | +9.8 | 8.0% |
| S5b (flat 5%) | E2 (primary) | n = 44 | +0.08 | +0.4% | −0.95 | 30% | 11% | 2% (1) | 2% (1) | −0.54 | +15.7 | 5.0% |
| SF (flag low) | E2 (primary) | n = 44 | +0.15 | +1.4% | −0.11 | 41% | 0% | 2% (1) | 2% (1) | −0.27 | +9.8 | 8.0% |
| B (ours) | E1 (+3R/−1R) | n = 65 | −0.14 | −0.4% | −1.00 | 26% | 31% | 14% (9) | 0% (0) | −0.40 | +3.0 | 6.1% |
| S0 (inside low) | E1 (+3R/−1R) | n = 44 | −0.09 | −0.1% | −1.00 | 23% | 32% | 23% (10) | 0% (0) | −0.49 | +3.0 | 3.7% |
| S5 (5-session low) | E1 (+3R/−1R) | n = 44 | +0.29 | +2.4% | −1.00 | 43% | 0% | 18% (8) | 0% (0) | −0.05 | +3.0 | 8.0% |
| S5b (flat 5%) | E1 (+3R/−1R) | n = 44 | −0.03 | −0.1% | −1.00 | 32% | 11% | 16% (7) | 0% (0) | −0.42 | +3.0 | 5.0% |
| SF (flag low) | E1 (+3R/−1R) | n = 44 | +0.36 | +2.9% | −0.34 | 48% | 0% | 18% (8) | 0% (0) | +0.02 | +3.0 | 8.0% |

- **Bar inputs (judged set, E2):** 5-session low +0.155R, +1.42% against ours +0.42% (gap +1.00 points); flat 5% +0.083R, +0.41% (gap 0.00); flag low +0.149R, +1.39% (gap +0.97). Bootstrap 95% ranges on the % gaps run from about −5.1 to +6.6 points across the three arms. Two arms would have met the HOLDS conditions had they won the fit era; they did not.
- **The +3R / −1R bet (E1, not the primary exit) is the one place a stop arm reads clearly positive in the confirm era** — flag low +0.36R (n = 44, 8 trades reached +3R, still +0.02R without its top five), 5-session low +0.29R. In the fit era the same two read −0.17R and −0.24R. Not judged; one era of two.
- **How the stops were set (judged set, n = 44):** 5-session low — 19 on the real low, 22 on the 8% cap, 3 on the 5% floor. Flag low — 31 on the cap, 13 on the real flag low. In this era both are mostly a flat 8% stop, which is why they read alike.
- **The minute-bar question is gone for the two wide stops in this era** (0 entry-day stops of 44) and small for the flat 5% (5 of 44). It still decides our own entry's reading: 20 of 65 entry-day stops, and as shipped without the entry-day rule ours reads +1.26R (the AMSC / ODD trades the earlier study flagged) against +0.15R / +0.19R / +0.15R for the three stops.
- **Pinned flags:** 3 inside-day fills and 3 of our breaks in the confirm era; all flags kept, the rows read S5 n = 47, +0.14R, +1.3%; ours n = 68, −0.06R, +0.4%. No verdict moves.
- One confirm-era inside-day fill had fewer than 12 forward sessions and is not counted.
- Regime: the operator expects momentum not to work in the late-2026 bear phase; these confirm-era numbers span 2025 through November 2026 and are not split by regime here.

### Crashes and changes after the freeze

- None. The probe ran once per era as frozen; no rule or constant changed after `be1078bc`.
- Files: per-trade `<scratchpad>/htf_inside/out_stop/trades_fit.csv` and `trades_confirm.csv`; run logs `read_fit.txt`, `read_confirm.txt`, `structure.txt`; the hand-check script and its output `handcheck.py`, `handcheck_fit.txt`.

### What is left untested

- **Minute bars on the entry day** for the flat-5% arm and for our own entry (the arms where the entry-day rule still moves the number).
- **His exits with his entry and stop** (sell into strength, 21-day EMA): entry and stop are now his, the exit is still ours. That is the one layer not yet his.
- **Whether the confirm-era lift is real or AAOI:** more trades are the only answer; the detector's candidates give about 20 inside-day buys a year (111 in 5.2 years).
