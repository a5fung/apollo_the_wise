# #790 (a) — weekly reading, PRE-REGISTERED (2026-12-05, before any score)

Research only, $0, offline. No list gate, buy rule, exit, size or safeguard changes. Era-A bars only (< 2025 asserted); the sealed 2025-26 data and `apollo_data/cb702/` are not opened.

## Why this re-run
- 12-04 (`scripts/probes/_790_flat_base_1204/`): at the planned setting (k = 2 swing points, 12 weekly bars) 73% of list rows had no weekly value and BB read blank. Only a variant added after the result (k = 1) read BB.
- This file fixes the grid and the primary from COVERAGE alone, then commits, then scores.

## Frame (fixed, held from row B1 / N1)
- Qullamaggie's 462 fit-year buys 2017-20 (`s2_core.load_buys`, part = fit); the 266-night capture `scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet` (100,033 list rows).
- Buy's night = `s2_core.choose_night`; eligible = the reading passes AND the name fires on E; rank = the live pick model's order among eligible names; picked = rank <= 5.
- Bar = +10 points (>= 143 of 462 picked). Baseline must reproduce 97 picked, median eligible on buy nights 108.

## Rules written BEFORE the coverage pass ran
- Candidates: weekly window 12 / 16 / 20 / 26 weeks x swing width k = 1 / 2; slice = 200 sessions (the live list's `HISTORY_SESSIONS`).
- Unscored: WN (weekly swings ratio) = ratio is None; WF (weekly flat) = fewer than 2 swing highs or fewer than 2 swing lows. A row with no era-A bar at D counts unscored.
- Keep a (family, weeks, k) cell only when it leaves < 10% of the 100,033 list rows unscored.
- Thresholds (unchanged from 12-04): WN T in {0.4, 0.5, 0.6, 0.7}; WF band B in {0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0} mean weekly ranges.
- Primary per family: the kept cell at k = 2 (the module default) with the SHORTEST window (nearest BB's ~3-month base); if no k = 2 cell is kept, the kept k = 1 cell with the shortest window. Tie impossible (one cell per window).
- Plateau (unchanged from 12-04), per family / window / k, on the narrow-OR-reading rows: recov = his fit buys reaching the eligible list beyond today's 212; readm = share of NOT-narrow list rows the reading admits; lift = (recov / 71) / readm. Eligible cell: recov >= 10. On a plateau: every threshold neighbour eligible and its lift within +-15%. Chosen = plateau cell with the highest lift (ties -> tighter). No plateau cell = nothing chosen.
- Rows scored: each reading ALONE (replaces narrow) and narrow-OR-reading.
- BB: read AFTER scoring, from the allowed yfinance fixture `tests/fixtures/qm_breakout_scorecard/bb_bars_2026-12-01.psv`, at the frozen primary; if blank there, report "DoD not met on BB" — the primary is NOT re-picked.
- Disclosure: k = 1 at 12 and 16 weeks was already scored on 12-04 (post-hoc rows); only 20 / 26-week cells and k = 2 at 20 / 26 are unseen.

## Coverage result and the frozen grid
(filled in from `coverage.out.txt` below, before any score)
- Coverage (`coverage.out.txt`, list rows unscored of 100,033; slice 200; no score read). Bridge: the four 12-04 counts reproduce exactly (72917 / 39084 / 11749 / 2163).

| family | weeks | k | unscored | kept |
|---|---|---|---|---|
| WN | 12 | 1 | 11.75% | no |
| WN | 12 | 2 | 72.89% | no |
| WN | 16 | 1 | 2.16% | YES |
| WN | 16 | 2 | 39.07% | no |
| WN | 20 | 1 | 0.44% | YES |
| WN | 20 | 2 | 19.05% | no |
| WN | 26 | 1 | 1.01% | YES |
| WN | 26 | 2 | 5.70% | YES |
| WF | 12 | 1 | 34.95% | no |
| WF | 12 | 2 | 94.70% | no |
| WF | 16 | 1 | 9.83% | YES |
| WF | 16 | 2 | 73.93% | no |
| WF | 20 | 1 | 2.28% | YES |
| WF | 20 | 2 | 46.38% | no |
| WF | 26 | 1 | 1.12% | YES |
| WF | 26 | 2 | 18.37% | no |

### FROZEN
- WN grid: (16, k1), (20, k1), (26, k1), (26, k2); each x T in {0.4, 0.5, 0.6, 0.7}.
- WF grid: (16, k1), (20, k1), (26, k1); each x B in {0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0}.
- PRIMARY WN = 26 weeks, k = 2 (the only kept k = 2 cell). PRIMARY WF = 16 weeks, k = 1 (no k = 2 cell kept; shortest kept k = 1).
- Threshold inside each window = the plateau rule above; no plateau = nothing chosen at that window.
- Bars requirement (BB's 2026 list days cannot be checked in era A): 26 weekly bars + the current week for WN26 (~130 sessions), 16 weeks with a 10-week range unit for WF16 (~80 sessions); the live list loads 200 sessions, so both fit. Coverage of WF16 k1 (9.83%) sits just under the 10% line.
