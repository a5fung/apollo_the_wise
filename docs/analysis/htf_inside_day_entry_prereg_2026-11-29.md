# HTF entry: Leif Soreide's inside-day buy against our flag-high breakout, same candidates (prereg, FROZEN before any result)

**Scoreboard row:** none on the 236-call frame — layer: entry (the one layer changed). High tight flag is a separate setup from the breakout rows on `docs/analysis/breakout_scoreboard.md`; its fixed frame is the #610 candidate population below, held identical across arms. The scoreboard file is not edited.

- **His ask (2026-11-29):** our high-tight-flag entry (buy the break of the flag high) shows no edge; `docs/analysis/610_htf_replay_2026-09-10.md` says an entry inside the flag was never tested. Test Leif Soreide's entry (source: `docs/methodology/operator_shared_notes.md`, the two 2026-11-29 Leif Soreide entries) against ours.
- **Status:** rules below are frozen in this commit, together with the probe `scripts/probes/_htf_inside_day_1129/run.py`. No outcome has been computed or seen. Before the freeze the probe was only compiled and its inside-day state machine run on 12 made-up bars.
- **THE LINE:** read-only evidence, $0. Nothing in `agents/` changes. A new entry would be a new named setup needing his sign-off and CHANGE_PROCESS regardless of the result.

## Method and population

- **Population:** every (ticker, day) the shipped detector (`flag_detector.compute_flag_metrics`, shipped constants, repo HEAD `fb145737`) reads TIGHTENING or COILED, produced by the #610 replay chain (`scripts/probes/_610_htf_replay.py::replay_ticker`, imported, not edited; same universe gates, same state threading). Bars: `mi_daily_closes` pulled read-only 2026-11-29, n = 14.2M rows, 2021-09-07 to the latest bar.
- **Flag identity (both arms):** ticker + the detector's pivot date. At most one trade per flag per arm.
- **Era:** by ENTRY date. Fit 2021-09-07 .. 2024-12-31. Confirm 2025-01-01 .. latest. The probe keeps only the asked era's entries before settling anything; the confirm era is read once, after the fit verdict is committed.
- **A trade counts** only with 12 or more forward sessions after its entry day (the shipped settle window), in both exits.

### Arm B — ours (baseline)

- The #610 break proxy as shipped: parent row TIGHTENING/COILED with close <= flag high; next session's high > flag high and full-day volume >= the 20-session median.
- Order from `prepare_htf_breakout_order` unchanged: entry = flag high, stop = tightest of flag low / 10-day / 20-day average within 8%.
- Unit: the FIRST break of the flag. It is a trade only if that break is takeable (no would-reject) and fillable (break-day low <= entry — the shipped #667 rule; a gap over the entry is no trade).
- Not judged, reported: **B3** = the same with TRIGGERED parents also allowed (the exact #610 parent set), to anchor against the #610 by-year table.

### Arm S — Leif Soreide's inside-day entry

- **Signal day i** (its own detector row reads TIGHTENING/COILED, so the flag is 3–25 sessions old and unbroken):
  - INSIDE DAY: high(i) <= high(i−1) AND low(i) >= low(i−1). A double inside day is simply a qualifying inside day whose prior day was also inside; it is flagged, and its own (the latest) high arms the order.
  - close(i) <= flag high (the same not-yet-broken condition Arm B's parent uses).
  - DEAD VOLUME, over the flag's sessions pivot+1 .. i (pivot day excluded, day i included): volume(i) > 0, volume(i) < the median of those sessions, AND at most one of those sessions has strictly lower volume (lowest or second-lowest; ties count in its favour).
- **Order:** buy-stop at the inside day's high for the next 3 sessions. Fills on the first session whose high > inside high, at max(open, inside high) (a gap over fills at the open). No volume condition on the fill day.
- **One live order per ticker.** A newer qualifying inside day replaces a pending order. A session that trades below the inside day's low without triggering cancels it. If one session does both, the fill stands (and the entry-day stop rule below applies).
- **First fill per flag only.**
- **Stop:** the inside day's low; if that is more than 8% below the fill, fill × 0.92. Width recorded.

### Arm H — his hybrid

- Depth = 1 − flag low / pivot high, read on the parent row (Arm B) or the inside day's row (Arm S). Exactly 15% counts as shallow.
- Shallow (<= 15%): the Arm B trade whose parent depth is <= 15%. Deeper: Arm S run with signals allowed only on days the depth is > 15%.
- One entry per flag: the earlier entry date; Arm B on a same-day tie.

### Exits — identical for every arm

- **E1:** shipped `_htf_settle_from_bars` — +3R / −1R, entry bar included, 12 sessions, open trades marked at the window end.
- **E2 (primary):** shipped `_htf_management_replay` (#396: sell 40% on day 3–5, stop to breakeven, exit on a close under the higher of the 10/20-day EMA, hard stop at the initial stop), 1,000 shares in every arm, bars capped at 120 sessions after entry. Two added rules, both arms:
  - a trade still open at session 120 (or at the last bar) is marked at that close on the remaining shares;
  - **entry-day stop = −1R:** the shipped replay skips the entry day; if the entry day's low <= stop the trade is booked −1R (worst case, the order of high and low inside one daily bar is unknown).
- Reported, not judged: E2 exactly as shipped (no entry-day rule).

### Metrics

- Per arm × exit × era: n, mean R, median R, win rate (R > 0), share >= +3R, share >= +5R, sum R; the same split by depth (<= 15%, 15–25%).
- Not judged, reported: mean R without the top 5 trades; stop-width distribution per arm; mean % return per trade; Arm S split at a 2% stop width; counts of entry-day stops, gap fills, capped stops, double inside days, expired / cancelled / replaced orders; a bootstrap 95% interval on the E2 mean-R gap (10,000 resamples, seed 1129).
- Three hand-checked Arm-S trades, picked by position not outcome: the first, middle and last fit-era trade by entry date, verified against raw bars.

## The bar (frozen)

- **WIN (fit era, E2):** Arm S or Arm H mean R exceeds Arm B's by >= +0.25R AND its mean R > 0 AND its n >= 30.
- **HOLDS (confirm era, E2):** mean R > 0 AND the gap to Arm B has the same sign as in the fit era.
- Anything else is a null and is written as one. Two arms are judged (S and H), so one of two passing by chance is more likely than one of one.
- Reported, not judged: Soreide's claim that flags <= 15% deep break out better than 15–25% ones, read on Arm B.

## Deltas from the #610 chain (known before the run)

- Detector code is today's HEAD, not 09-10's; bars run to late November 2026. The 2022–24 B3 / E1 rows are printed against the #610 by-year table.
- Arm B parents exclude TRIGGERED (population is TIGHTENING/COILED); B3 restores it.
- Unfillable gap-over breaks are no trade in both exits (in #610 they stayed in the management readout).
- E2 uses 1,000 shares (not the order's sized shares), a 120-session cap (not 300), marks open trades, and adds the entry-day stop rule.
- No RS gate on the universe, as in #610.

## What this does not answer

- Whether these candidates are real high tight flags: the population is our detector's; Soreide's own definition (flag 3–5 weeks, 50/150/200-day stack, pole from a clear base) is not applied.
- Intraday truth: fills, the entry-day stop and "dead volume" are read from daily bars; his 5% stop "below a recent low" is approximated by the inside day's low.
- His judgement calls: wedging flags, overhead supply, earnings dates, market filter, re-buys after a failed breakout are not modelled.
- Arm B abstains on a gap over its entry while Arm S fills at the open: the arms differ in what a gap does.
- The arms share candidates, not the same traded flags: Arm B refuses a first break whose stop would be wider than 8% (101 of 234, all eras), while Arm S caps the stop at 8% and takes the flag.
- Narrow inside-day stops make R large for small moves; the width split and % return are there to show it, not to rescue a result.
- The shipped management replay has no EMA trail until 10 held closes exist and exits a gap-down at the stop price; kept as shipped for every arm.
- A pivot that re-anchors makes a new flag key, so one visual flag can yield more than one trade in either arm.
- Fit-era trades entered late in 2024 use 2025 bars for their exits.

## RESULT

### Fit era 2021-09-07 .. 2024-12-31 — NULL for both judged arms (written before the confirm era was read)

- **Verdict against the frozen bar: NULL.** Neither the inside-day entry nor the hybrid beat our flag-high entry; both lost money per trade and both read worse than ours.
- Arm S: mean −0.28R against Arm B −0.03R, gap −0.24R (needed +0.25R and a mean above zero). Arm H: −0.19R, gap −0.16R. The gaps' bootstrap 95% ranges (S −0.82..+0.35, H −0.76..+0.47) include zero: neither entry is shown to be better or worse, and none of the three makes money here.
- Why Arm S reads low: 24 of its 63 trades (38%) traded through the inside day's low on the entry day itself and are booked −1R by the frozen worst-case rule; Arm B has 11 of 55 (20%). Without that rule (the shipped replay as it is, not judged) Arm S is +0.03R and Arm B +0.11R: still no gap in his entry's favour.
- The big winners did not appear in either entry: one trade of +5R or more in each arm (best +10.3R for S, +9.6R for B); without the top five trades every arm is between −0.4R and −0.7R.

| arm | exit | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R |
|---|---|---|---|---|---|---|---|---|
| B (ours) | E2 (primary) | n = 55 | −0.03 | −0.29 | 33% | 2% | 2% | −1.8 |
| S (inside day) | E2 (primary) | n = 63 | −0.28 | −1.00 | 19% | 5% | 2% | −17.4 |
| H (hybrid) | E2 (primary) | n = 59 | −0.19 | −1.00 | 22% | 3% | 2% | −11.1 |
| B (ours) | E1 (+3R/−1R) | n = 55 | −0.18 | −1.00 | 27% | 9% | 0% | −10.1 |
| S (inside day) | E1 (+3R/−1R) | n = 63 | −0.13 | −1.00 | 24% | 19% | 0% | −8.0 |
| H (hybrid) | E1 (+3R/−1R) | n = 59 | −0.18 | −1.00 | 25% | 12% | 0% | −10.7 |

Depth split, fit era, E2 (E1 in brackets):

| arm | flags <= 15% deep | flags 15–25% deep |
|---|---|---|
| B (ours) | n = 24, mean −0.17R (−0.15R) | n = 31, mean +0.07R (−0.21R) |
| S (inside day) | n = 28, mean −0.37R (−0.03R) | n = 35, mean −0.20R (−0.21R) |
| H (hybrid) | n = 24, mean −0.17R (−0.15R) | n = 35, mean −0.20R (−0.21R) |

- Soreide's claim that shallow flags break out better (not judged): not visible on our candidates in the fit era. Under Arm B shallow flags read −0.17R against +0.07R for deeper ones on E2 and −0.15R against −0.21R on E1; n = 24 and 31, too few to call either way.
- Not judged, fit era: stop width median 5.9% for B and 3.6% for S; Arm S with a stop under 2% wide n = 14, mean −0.34R, and 2% or wider n = 49, mean −0.26R (narrow stops are not what moves the result); mean % return per trade −0.5% for B, −0.7% for S, −1.3% for H; 13 of 63 Arm-S fills were gaps filled at the open, 9 were double inside days, none hit the 8% cap.
- Order flow, all eras, counted before any settle: 178 inside-day signals, 57 cancelled by a trade under the inside low, 9 replaced by a newer inside day; Arm B 234 first breaks, 101 rejected for a stop wider than 8%, 10 gap-overs with no fill.
- Anchor to #610 (B3, E1, by year): 2022 n = 19 mean −0.11R (the #610 table: 19, −0.11R); 2023 n = 19, −0.47R (20, −0.49R); 2024 n = 24, +0.09R (26, +0.32R). The differences are the gap-over breaks the settler now refuses (#667) and detector changes since 09-10.

Three Arm-S trades checked by hand against the raw bars (first, middle and last by entry date; all agree with the probe). All three were stop-outs, so the scale-out and trail-exit path was not hand-checked:

| ticker | inside day (high / low, volume rank in flag) | fill | stop | exit |
|---|---|---|---|---|
| VYGR | 2022-04-06 (9.08 / 8.66 inside 9.21 / 8.55; lowest of 10 sessions) | 2022-04-07 at 9.08 (open 8.92, high 9.38) | 8.66, 4.6% wide | 2022-04-08 low 8.01, stopped, −1R |
| JOBY | 2023-07-17 (10.36 / 9.8102 inside 10.57 / 9.77; lowest of 11) | 2023-07-18 at 10.36 (open 10.10, high 10.68) | 9.8102, 5.3% wide | same day low 9.62, entry-day stop, −1R |
| SEI | 2024-12-26 (29.00 / 27.83 inside 29.0007 / 27.82; second-lowest of 10) | 2024-12-27 at the open 29.08 (gap over 29.00) | 27.83, 4.3% wide | 2025-01-02 low 27.64, stopped, −1R |

### Crashes and changes after the freeze

- One crash, in the scan stage, before any outcome existed: the #610 worker reads a field the settler no longer returns for a gap-over break (#667, shipped after 09-10). Fixed in the probe by handing the #610 worker an empty result for that one shape (`_FdForThe610Worker`); the #610 file and the detector are untouched, and the worker's outcome fields are dropped anyway. No frozen rule changed.
- One constant: the 15% depth line got a 1e-9 tolerance for float noise, before the freeze commit.
- The fit run printed the all-era order-flow counts above (signals, rejects) — counts, no outcomes.

### Confirm era 2025-01-01 .. 2026-11-27 — read once, after the fit verdict was committed (`84919531`)

- **Nothing to hold: the fit era was a null, and the confirm era agrees.** All three entries lose a little per trade and are indistinguishable: Arm S −0.09R, Arm H −0.09R, Arm B −0.06R on the sourced management (gaps −0.04R, bootstrap 95% about −0.9..+0.9).
- **Final verdict against the frozen bar: NULL.** On our detector's candidates, buying the break of a dead-volume inside day inside the flag is not better than buying the flag high, and neither makes money.

| arm | exit | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R |
|---|---|---|---|---|---|---|---|---|
| B (ours) | E2 (primary) | n = 68 | −0.06 | −1.00 | 21% | 4% | 3% | −4.0 |
| S (inside day) | E2 (primary) | n = 47 | −0.09 | −1.00 | 21% | 4% | 2% | −4.4 |
| H (hybrid) | E2 (primary) | n = 64 | −0.09 | −1.00 | 20% | 5% | 3% | −6.0 |
| B (ours) | E1 (+3R/−1R) | n = 68 | −0.11 | −1.00 | 28% | 13% | 0% | −7.8 |
| S (inside day) | E1 (+3R/−1R) | n = 47 | −0.15 | −1.00 | 21% | 21% | 0% | −7.0 |
| H (hybrid) | E1 (+3R/−1R) | n = 64 | −0.24 | −1.00 | 22% | 16% | 0% | −15.5 |

Depth split, confirm era, E2 (E1 in brackets):

| arm | flags <= 15% deep | flags 15–25% deep |
|---|---|---|
| B (ours) | n = 32, mean −0.30R (−0.48R) | n = 36, mean +0.15R (+0.21R) |
| S (inside day) | n = 15, mean −0.53R (−0.47R) | n = 32, mean +0.11R (0.00R) |
| H (hybrid) | n = 32, mean −0.30R (−0.48R) | n = 32, mean +0.11R (0.00R) |

- **Depth: Soreide's claim that shallow flags break out better is not visible on our candidates.** On the sourced management the deeper flags (15–25%) read better than the shallow ones in both eras for Arm B (the pre-registered read) and Arm S, with Arm H flat in the fit era (−0.17R against −0.20R); on the +3R/−1R bet the same holds in the confirm era, while in the fit era shallow reads slightly better (Arm B −0.15R against −0.21R). Not judged, and no cell is clearly above zero.
- The entry-day stop rule matters a great deal for Arm B in this era and is why it was frozen first: with the shipped replay as it is, Arm B reads +1.21R, but +44R of its +82R total is one trade (AMSC 2025-06-23) whose stop sat 1% under the entry and whose entry-day low went through it, and +14R is another of the same kind (ODD 2025-05-22, stop 0.5% under). Under either reading Arm S (+0.25R as shipped) does not beat Arm B.
- Entry-day stops: 20 of 68 for B, 17 of 47 for S. One Arm-S entry had fewer than 12 forward sessions and is not counted.
- Per-trade files: `<scratchpad>/htf_inside/out/trades_fit.csv` and `trades_confirm.csv`; run logs `read_fit.txt`, `read_confirm.txt`, `scan_log.txt` (and the crash, `scan_log_crash1.txt`) beside them.

### What is left untested (for whoever picks HTF up next)

- Soreide's flag definition (3–5 weeks long, his trend stack) on top of his entry: our candidates' flags are as short as 3 sessions, so "an inside day near the right side of the flag" is often day 4 of a young flag.
- An intraday read of the entry day: 36–38% of inside-day entries trade through the inside low the same day; minute bars would say which came first.
- The stop: his is about 5% below a recent low; the inside day's own low is tighter (median 3.5%).
