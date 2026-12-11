# #644 forward test, read 2026-12-11 (pre-registered 2026-09-11, bar unchanged)

Bar: high half (cohort resilience > 0.005, frozen) holds >= 60% AND gap >= 10 points, n >= 60 per side.
Same pipeline as _644_forward_1128 (portfolio-app2 clone pulled 12-11; real `db.get_down_day_resilience`, lookback 20; closes through 12-10).
Population: entrants week_start >= 2026-09-14, 175 entrants, 175 scored, 159 scorable (next week on file).

## Verdict: FAIL (readable: high n = 63, low n = 96)
| side | n | holds next week | rate |
|---|---|---|---|
| high (> 0.005) | 63 | 35 | 55.6% |
| low (<= 0.005) | 96 | 51 | 53.1% |
| gap | | | +2.5 points |
All forward 86/159 = 54.1% (the ~55% base rate). Forward median 0.0037 (frozen cutoff kept).
The 50-60% WOULD-FAIL-IF band holds: the fourth idea that reads right and does not survive.

## Robustness
- Week 12-07's board was read as of Thu 12-10 (week not closed), which decides the 11-30 entrants (high 4, 1 holds). Excluding week 11-30: high 34/59 = 57.6%, low 47/86 = 54.7%, gap +2.9. Even if all 4 high 11-30 entrants held: 38/63 = 60.3% vs 53.1%, gap +7.2 < 10 -> still FAIL.
- Eras: pre-10-05 high 4/10 vs low 18/26; 10-05..10-12 5/6 vs 12/21; post-10-12 26/47 = 55.3% vs 21/49 = 42.9% (descriptive only; the bar reads the pool).
