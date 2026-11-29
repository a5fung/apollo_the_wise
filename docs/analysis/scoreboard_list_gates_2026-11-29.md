# Scoreboard row G — which list gates drop Qullamaggie's 2017-20 buys (2026-11-29)

**Scoreboard row:** G — layer: selection, on docs/analysis/breakout_scoreboard.md

Outcome-free. No fill, R, return or bar after the watch night is read. Fit years 2017-2020 only; no 2021+ night built, 2025-26 not opened. Research only: nothing here changes or proposes a list rule, size or safeguard (THE LINE).

## In plain words

- **Answer:** of the 250 buys our list loses, the daily-range floor (ADR20 >= 4%) is the biggest single cause: 70 of 250 fail it, and for 34 it is the only thing wrong.
- **Narrow reading:** the other 71 are on the list and fail only the narrow test; their ratios run 0.60-0.99 (median 0.69) against the 0.6 line, so 38 of 71 sit within 0.1 over it.
- **Everything else is small:** the other single blockers are 9 (price/dollar-volume floors), 7 (base depth below the band), 4 (falling-trend check), 3 (50-day check), 2 (21-day EMA), 2 (security type), 1 (strength rank), 1 (prior move).
- **Why not the ranking or the other gates:** no gate other than ADR and narrow frees more than 9 buys.
- **Prior tables:** none on the current rules. `consolidation_breakout.md` §head to head and `_717_qm_confidence_1111/13_head_to_head*.out` are on the 11-02 / 11-11 rules (before the 4% ADR floor of 11-12, the context checks of 11-14 and the narrow reading of 11-25); recomputed, not reused.
- **Action from him: none.** Whether any floor should move is his call (his 11-12 "aligned" set the 4% ADR floor); this doc proposes nothing.

## Method and population

- **Population:** his 462 fit-year breakout buys (n = 162 dated + 300 widened; `tests/fixtures/qm_breakout_scorecard/buys*.tsv`). Scoreboard S2 classified them on the capture of our live list (`breakout_v1.5-narrow`): 179 never on the list, 71 on the list but not narrow (reproduced exactly, asserted).
- **Night:** each session E of the buy's window, night D the session before. Primary = the window night with the FEWEST failing gates (ties earliest; the 71 only on nights it is listed). Sensitivity = the first window night (`gates_fit.txt`, second half): every count moves by at most 3.
- **Gates:** run through the live code (`bv.v1_gates`, its three context checks, `security_admitted`, `narrow_of`) on S2's store and driver. Only the RS-pool's silent drops are re-tested with the same functions, and asserted equal to live membership. The universe gate is the pool's RAW-close floors test (a $2 raw close and a $5M 20-day dollar volume); one name's stored close is split-adjusted and would misread. A name the pool never took gets the strength rank it would have had (counterfactual, added to that night's cross-section).
- **Self-check:** on all 250 buys and every window night, "listed by this evaluator" equals "on the S2 capture", and the narrow ratio matches, on every night.
- **Order used for "first failing":** security type, identity break, history, universe, pinned, adr, rs, prior_move, base_depth, ema21, then the three context checks, then narrow. The live code evaluates every gate (no short-circuit); the order only decides who gets the first-failing credit.
- **Files:** `scripts/probes/_scoreboard_gates_1129/` (`gates_core.py`, `gates_run.py`, `gates_table.py`, `gates_fit.txt`, `gates_fit_buys.tsv` = one row per buy).

## Miss table (n = 250 buys; first / any / sole-blocker counts of buys)

| gate | first failing (n) | failing at all (n) | sole blocker, narrow also must pass (n) | sole among list gates, narrow ignored (n) |
|---|---|---|---|---|
| security type / ticker (listable) | 9 | 9 | 2 | 3 |
| identity break | 3 | 3 | 0 | 0 |
| history (86 bars) | 16 | 16 | 0 | 0 |
| universe ($2 raw close, $5M dollar volume) | 25 | 27 (6 more short-history names fail it but live drops them at history first) | 9 | 13 |
| pinned (ADR20 >= 1%) | 0 | 0 | 0 | 0 |
| adr (ADR20 >= 4%) | 62 | 70 | 34 | 47 |
| rs (strength rank >= 35) | 15 | 20 | 1 | 1 |
| prior_move (>= 20%) | 12 | 33 | 1 | 2 |
| base_depth (1.51-11 ranges) | 16 | 22 | 7 | 15 |
| ema21 (>= -0.9 ranges) | 5 | 17 | 2 | 4 |
| sma50_falling_under | 8 | 42 | 3 | 3 |
| downtrend_6m | 8 | 57 | 4 | 5 |
| lower_line | 0 | 5 | 0 | 0 |
| narrow (ratio <= 0.6) | 71 | 124 | 71 | - |
| total (n = 250) | 250 | | 134 | 93 |

- Split: never listed n = 179 (first failing: adr 62, universe 25, base_depth 16, history 16, rs 15, prior_move 12, listable 9, sma50 8, downtrend 8, ema21 5, identity 3; sole blocker 63) and on the list but not narrow n = 71 (all narrow; sole 71). Per-population tables: `gates_fit.txt`.
- History-failed names (16) have the later gates unevaluated by the live code, so they earn no sole-blocker credit.
- "Sole blocker, narrow also must pass" = buys freed onto the narrow list if that gate alone were relaxed: 134 of 250 (71 + 63). "Narrow ignored" = freed onto the plain list: 93 (no narrow requirement; 0 of the 71 are in it by construction).

## How far off (sole blockers, his value at the buy's night vs the line)

| gate | n | his values | what a lower line would free |
|---|---|---|---|
| adr (>= 4%) | 34 | 2.1-4.0%, median 3.1% | 3.42% (75th pct) frees 9, a literal 3.4% frees 12, 3.1% frees 17, 2.7% frees 25, 2.1% frees all 34 |
| narrow (<= 0.6) | 71 | 0.60-0.99, median 0.69 | cut 0.65 frees 20, 0.70 frees 38, 0.75 frees 50, 0.80 frees 59, 0.90 frees 65 |
| universe | 9 | 7 under the $2 raw close ($0.69-$1.72), 6 under $5M dollar volume ($0.3M-$4.4M), 4 both | mostly sub-$2 stocks |
| base_depth | 7 | 0.13-1.47 ranges, all BELOW the 1.51 floor, none above 11 | shallow bases |
| downtrend_6m | 4 | six-month return -10% to -64% | falling 50-day plus down six months |
| sma50_falling_under | 3 | 4-7% under a falling 50-day | |
| ema21 | 2 | -1.6 and -3.0 ranges vs -0.9 | |

## What this does not answer

- **Not whether a dropped buy was worth buying:** no outcome is read, so a gate that frees many of his buys may free many losers too; row S1 showed the list's picks, not its gates, lose the big winners, and the gates' effect on the pool is untested here.
- **Not a recommendation:** no gate is proposed to move; every threshold is operator-signed (ADR 4% = his 11-12 "aligned"; narrow = his 11-25 ruling). Any change goes through CHANGE_PROCESS with a backtest and his sign-off.
- **2017-20 only, 2021+ untouched:** S2's ranked base is 192 of 212 in 2020; the regime is mostly 2020 and cannot speak for 2021-24.
- **Widened buys have a window, not a day:** the night is chosen by fewest failing gates, which favours the buy (it understates failures); the first-night sensitivity moves each count by at most 3.
- **The counterfactual rs** for names the pool never took (n = 33 universe-failed, plus no 63-day return) is an estimate of the live rank, not a live reading.
- **One gate at a time:** "sole blocker" counts do not add up to what relaxing two gates frees.

## Follow-up 2026-11-29: is the 4% daily-range cut real? (his question: "Qullamaggie always says focus on high ADR stocks")

- **Formula is not the cause:** Qullamaggie's ADR (mean of high/low - 1) reads only 0.03-0.12 points above ours (mean of (h-l)/close) on the 34 buys the floor alone blocks.
- **Timing is:** the live gate measures the 20 sessions ending the night before the buy, which is the tight base itself, so the range is at its lowest. Over the 60 sessions before the base (D-80..D-21), on the live formula, 15 of the 34 are at or above 4% (TSLA 2020-10 ~7.1%, AMD 2020-06 6.0%, TTD 5.2%, JD 2020-07 5.0%). ⚠ CORRECTED: the first version said 17, a hand count on Qullamaggie's formula (h/l - 1, which reads higher); by code it is 16 on his formula, 15 on ours.
- **The rest are genuinely slower names** he bought anyway (EW 2.0%, BABA 2.4%, CCS 3.1%, MU 2019 3.1%).
- No outcomes read. Probe: `scripts/probes/_scoreboard_gates_1129/adr_window_probe.{py,out}`. Any change to where the range is measured is a gate change: his sign-off + CHANGE_PROCESS.
- **His window is 20 days** (Qullamaggie, stream 83-MQ0DIW34: "adr 20 days this is the code"; GAUMqB_R1bE: "the 20-day average of that"), so the before-the-base window is our departure from his definition. He also says he trades lower-range names because his accounts are big (EOp-P0wTFs4).
- **Ceiling check (S3, stopped before the freeze):** measuring before the base frees 15 buys but drops 9 listed ones (4 of them picked now); best case 21.0% → 23.4% of his buys in our top 5, too small to confirm on 2021-24. 2021-24 not spent. `adr_ceiling.{py,out}`.
