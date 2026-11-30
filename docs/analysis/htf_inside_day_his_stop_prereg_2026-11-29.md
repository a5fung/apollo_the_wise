# HTF inside-day buy with Leif Soreide's own stop: four stops on the same fill, against our flag-high buy (prereg, FROZEN before any result)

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

Not yet run.
