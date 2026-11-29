# Trigger (b) replay — 2026-08-24..2026-11-27 (#736, built 2026-11-28)

Flip date used: 2026-08-24 (shadow acting record). Windows/threshold imported from health_checks.py. Data: history.out, breach.out.

## Days that fire (replay vs the real audit rows)

| day | trading day | real audit row | OLD | NEW-A | NEW-B | NEW-C | NEW-ALL | OLD: recent HIGH/supply vs prior | NEW-ALL: recent HIGH/supply vs prior |
|---|---|---|---|---|---|---|---|---|---|
| 2026-09-04 | y | - | - | FIRE | - | - | FIRE | 3/38 vs 69/537 | 3/28 vs 69/256 drop 60.2% |
| 2026-09-15 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 2/53 vs 31/291 drop 64.6% | 2/24 vs 31/114 drop 69.4% |
| 2026-09-16 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 2/49 vs 27/279 drop 57.8% | 2/23 vs 27/103 drop 66.8% |
| 2026-09-17 | y | - | - | FIRE | - | - | FIRE | 4/87 vs 23/262 | 4/34 vs 23/90 drop 54.0% |
| 2026-09-18 | y | - | FIRE | FIRE | FIRE | FIRE | FIRE | 4/88 vs 17/175 drop 53.2% | 4/36 vs 17/71 drop 53.6% |
| 2026-09-19 | - | PAGE | outside replay span | | | | | | |
| 2026-09-21 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 2/106 vs 8/126 drop 70.3% | 2/45 vs 8/40 drop 77.8% |
| 2026-09-22 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 3/111 vs 8/126 drop 57.4% | 3/48 vs 8/40 drop 68.8% |
| 2026-09-23 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 3/119 vs 7/112 drop 59.7% | 3/49 vs 7/32 drop 72.0% |
| 2026-09-24 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 1/89 vs 6/87 drop 83.7% | 1/43 vs 6/20 drop 92.2% |
| 2026-09-25 | y | - | FIRE | FIRE | FIRE | FIRE | FIRE | 2/90 vs 3/65 drop 51.9% | 2/44 vs 3/7 drop 89.4% |
| 2026-09-29 | y | - | - | FIRE | - | - | FIRE | 2/54 vs 19/299 | 2/33 vs 19/146 drop 53.4% |
| 2026-09-30 | y | - | - | FIRE | - | - | FIRE | 2/50 vs 19/292 | 2/31 vs 19/146 drop 50.4% |
| 2026-10-05 | y | - | - | FIRE | - | - | FIRE | 2/57 vs 15/264 | 2/39 vs 15/130 drop 55.6% |
| 2026-10-15 | y | PAGE | FIRE | - | FIRE | FIRE | - | 1/43 vs 14/285 drop 52.7% | 1/14 vs 14/150 |
| 2026-10-16 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 0/34 vs 15/287 drop 100.0% | 0/13 vs 15/148 drop 100.0% |
| 2026-11-10 | y | PAGE | FIRE | FIRE | FIRE | FIRE | FIRE | 8/242 vs 21/297 drop 53.2% | 8/119 vs 21/146 drop 53.3% |
| 2026-11-11 | y | PAGE | FIRE | - | FIRE | FIRE | - | 9/276 vs 24/315 drop 57.2% | 9/109 vs 24/152 |
| 2026-11-12 | y | PAGE | FIRE | - | FIRE | FIRE | - | 7/251 vs 24/357 drop 58.5% | 7/77 vs 24/183 |
| 2026-11-23 | y | PAGE | FIRE | FIRE | - | FIRE | - | 5/556 vs 29/582 drop 82.0% | 3/11 vs 29/249 |
| 2026-11-24 | y | PAGE | FIRE | FIRE | - | FIRE | - | 6/564 vs 30/587 drop 79.2% | 4/12 vs 30/253 |
| 2026-11-25 | y | PAGE | FIRE | FIRE | - | FIRE | - | 6/601 vs 28/563 drop 79.9% | 4/8 vs 28/253 |
| 2026-11-26 | NO | PAGE | FIRE | FIRE | - | FIRE | - | 4/586 vs 30/575 drop 86.9% | 2/7 vs 30/251 |
| 2026-11-27 | y | PAGE | FIRE | FIRE | FIRE | FIRE | - | 4/625 vs 28/554 drop 87.3% | 2/6 vs 28/248 |

## Totals

| rule | weekday evenings firing | of those trading days | in 11-23..11-27 |
|---|---|---|---|
| OLD | 18 | 17 | 5 |
| NEW-A | 20 | 19 | 5 |
| NEW-B | 14 | 14 | 1 |
| NEW-C | 18 | 17 | 5 |
| NEW-ALL | 15 | 15 | 0 |

## Does OLD reproduce the real audit rows?

- real trigger-(b) audit rows in span: 17; OLD replay fires: 18; both: 16
- replay fires, no real row: ['2026-09-18', '2026-09-25']
- real row, replay silent: ['2026-09-19']

## Exclusion coverage in this data

- SPY open gap >= +2.0%: ['2026-11-23']
- breach days (>= 1000 rows prev_close missing): ['2026-11-27']; all breach days: {'2026-10-07': 139, '2026-11-27': 2414}


## Why OLD is not a perfect reproduction (16 of 17 real rows — read before trusting the rest)

- **09-18 fires in replay; the real row is dated 09-19 (Sat 11:34).** Same event. Every
  17:13-00:16 intelligence job on 09-18 died on a pool block (commit 84f537c4, #672) and
  Friday's audit was re-run on Saturday with the date pinned to 09-18. Evaluating 09-19 as
  its own day gives 4/88 vs 12/155 = no fire, so the Saturday row can only be the pinned
  09-18 run.
- **09-25 fires in replay at 51.9% (bar 50%), no real row. UNEXPLAINED, marginal.** 2/90 vs
  3/65. Four fewer gapping names in the recent window, or one more HIGH alert, and it does
  not fire. Both inputs can drift after the fact: tests/test_611 pins 08-31 supply as 3 as
  read on 09-01, and history.out reads 4 for the same day today. Late-arriving
  mi_daily_closes rows are the likely cause; not provable offline.
- Every other real trigger-(b) row is reproduced on its own date, incl. the 11-26 holiday.
- "Real audit row" is the audit log, not Telegram: a row whose revert was withheld is
  written but not sent (2026-09-23 noise gate), so rows over-count what he actually saw.

## What the replay says about each rule

- **NEW-A alone fires MORE, not less.** Counting only common stocks removes the fund noise
  but shrinks the denominator to single digits on quiet days, so one or two alerts swing the
  rate. It adds 09-04, 09-17, 09-29, 09-30, 10-05 and removes 10-15, 11-11, 11-12.
- **NEW-B is what silences 11-23..11-26.** SPY >= +2% hits 11-23 ONLY in this data (next
  largest SPY open gap: +1.28% on 11-27), so 2% is a line drawn on one observation.
- **NEW-C changes nothing on its own** (11-27 still fires on the 11-23 distortion); it is
  what silences 11-27 once B is applied. Only 11-27 clears 1000 rows; 10-07 (139) does not.
- **NEW-ALL is not a pure reduction** — the five NEW-A additions stay. See Totals.

## Next week under the SHIPPED rule B+C, all-ticker supply (arithmetic, not a forecast)

| run evening | recent days already traded and judged | their HIGH / supply (all tickers) | prior HIGH / supply (days traded so far) | stays silent only if |
|---|---|---|---|---|
| 2026-11-30 | 11-24, 11-25 (+1 new day(s)) | 2/58 | 28/537 | the new days' H HIGH alerts on S gapping tickers keep (2+H)/(58+S) >= 0.026 (about 1 HIGH per 38) |
| 2026-12-01 | 11-25 (+2 new day(s)) | 0/45 | 30/550 | the new days' H HIGH alerts on S gapping tickers keep (0+H)/(45+S) >= 0.027 (about 1 HIGH per 37) |
| 2026-12-02 | none (+3 new day(s)) | 0/0 | 30/587 | the new days' H HIGH alerts on S gapping tickers keep (0+H)/(0+S) >= 0.026 (about 1 HIGH per 39) |
| 2026-12-03 | none (+4 new day(s)) | 0/0 | 27/572 | the new days' H HIGH alerts on S gapping tickers keep (0+H)/(0+S) >= 0.024 (about 1 HIGH per 42) |
| 2026-12-04 | none (+5 new day(s)) | 0/0 | 25/556 | the new days' H HIGH alerts on S gapping tickers keep (0+H)/(0+S) >= 0.022 (about 1 HIGH per 44) |


## SHIPPED RULE (B+C)

All-ticker supply (exactly as on main) + drop SPY open gap >= +2% days + drop #736 breach days. NEW-A (common-stock-only supply) was dropped: it made the monitor fire MORE. Common-stock supply is reported only.

| day | trading day | real audit row | OLD | SHIPPED | OLD recent vs prior | SHIPPED recent vs prior |
|---|---|---|---|---|---|---|
| 2026-09-15 | y | PAGE | FIRE | FIRE | 2/53 vs 31/291 drop 64.6% | 2/53 vs 31/291 drop 64.6% |
| 2026-09-16 | y | PAGE | FIRE | FIRE | 2/49 vs 27/279 drop 57.8% | 2/49 vs 27/279 drop 57.8% |
| 2026-09-18 | y | - | FIRE | FIRE | 4/88 vs 17/175 drop 53.2% | 4/88 vs 17/175 drop 53.2% |
| 2026-09-21 | y | PAGE | FIRE | FIRE | 2/106 vs 8/126 drop 70.3% | 2/106 vs 8/126 drop 70.3% |
| 2026-09-22 | y | PAGE | FIRE | FIRE | 3/111 vs 8/126 drop 57.4% | 3/111 vs 8/126 drop 57.4% |
| 2026-09-23 | y | PAGE | FIRE | FIRE | 3/119 vs 7/112 drop 59.7% | 3/119 vs 7/112 drop 59.7% |
| 2026-09-24 | y | PAGE | FIRE | FIRE | 1/89 vs 6/87 drop 83.7% | 1/89 vs 6/87 drop 83.7% |
| 2026-09-25 | y | - | FIRE | FIRE | 2/90 vs 3/65 drop 51.9% | 2/90 vs 3/65 drop 51.9% |
| 2026-10-15 | y | PAGE | FIRE | FIRE | 1/43 vs 14/285 drop 52.7% | 1/43 vs 14/285 drop 52.7% |
| 2026-10-16 | y | PAGE | FIRE | FIRE | 0/34 vs 15/287 drop 100.0% | 0/34 vs 15/287 drop 100.0% |
| 2026-11-10 | y | PAGE | FIRE | FIRE | 8/242 vs 21/297 drop 53.2% | 8/242 vs 21/297 drop 53.2% |
| 2026-11-11 | y | PAGE | FIRE | FIRE | 9/276 vs 24/315 drop 57.2% | 9/276 vs 24/315 drop 57.2% |
| 2026-11-12 | y | PAGE | FIRE | FIRE | 7/251 vs 24/357 drop 58.5% | 7/251 vs 24/357 drop 58.5% |
| 2026-11-23 | y | PAGE | FIRE | - | 5/556 vs 29/582 drop 82.0% | 3/32 vs 29/582 |
| 2026-11-24 | y | PAGE | FIRE | - | 6/564 vs 30/587 drop 79.2% | 4/40 vs 30/587 |
| 2026-11-25 | y | PAGE | FIRE | - | 6/601 vs 28/563 drop 79.9% | 4/77 vs 28/563 |
| 2026-11-26 | NO | PAGE | FIRE | - | 4/586 vs 30/575 drop 86.9% | 2/62 vs 30/575 |
| 2026-11-27 | y | PAGE | FIRE | - | 4/625 vs 28/554 drop 87.3% | 2/58 vs 28/554 |

- SHIPPED fires: 13 weekday evenings (13 trading days); OLD fires: 18 (17).
- in 11-23..11-27: SHIPPED 0, OLD 5.
- added vs OLD: none; removed vs OLD: ['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27'].
- SHIPPED fires with no real audit row: ['2026-09-18', '2026-09-25']
