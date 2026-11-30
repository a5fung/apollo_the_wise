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
- Narrow inside-day stops make R large for small moves; the width split and % return are there to show it, not to rescue a result.
- The shipped management replay has no EMA trail until 10 held closes exist and exits a gap-down at the stop price; kept as shipped for every arm.
- A pivot that re-anchors makes a new flag key, so one visual flag can yield more than one trade in either arm.
- Fit-era trades entered late in 2024 use 2025 bars for their exits.

## RESULT

Not run yet.
