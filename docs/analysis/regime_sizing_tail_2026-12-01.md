# Regime sizing vs the tail — read 2 (2026-12-01)

Review `regime_sizing_vs_tail_recheck` (#571/#508). Previous read: 2026-10-31 (resolution in `data_gated_reviews.yaml`).
Data: prod read-only, `scripts/probes/_reviews_1201/regime_sizing/` (one pull, `*.pulled_at`). Regime tags: bear phase (his 11-21 note) — momentum is expected to underperform; nothing here is a verdict on a setup.

## Method and population
- **Trades:** every closed live MAGNA53 trade with a `mi_sell_discipline_records` row (peak_r, realized_r), regime = `mi_live_trades.regime` stamped at entry (his 08-08 basis), split at 2026-08-16 (the stop change redefined R). n = 44 trades in all; 22 in the 2R-stop era tabled below (`q1_trades.out`, both eras).
- **Alerts:** every `mi_alert_rank_shadow` row with alert_date after 2026-08-16 (n = 112 rows, the shadow's whole out-of-sample life), 5-day best high from the EP-day open (`mi_daily_closes`) in ADR20 multiples; regime = `mi_market_regime` on the alert date; matured = 6+ sessions of bars (n = 101). Same measure and filter as the 10-31 read; script `q2_scarcity.py`.

## Trades taken (live MAGNA53, regime stamped at entry), 2R-stop era (from 2026-08-16)

| Regime | Trades | Reached +1.5R | Best peak | Avg kept |
|---|---|---|---|---|
| Bull | 4 | 2 | 5.13R | +0.35R |
| Choppy | 7 | 2 | 2.57R | −0.23R |
| Correcting | 8 | 2 | 8.06R | −0.11R |
| Crisis | 3 | 1 | 11.52R | +2.34R |

## Alerts (the scarcity half): 5-day best high from the EP-day open, in ADR multiples, regime on the alert date

| Regime | Alerts | Filled | Matured | 3x+ ADR | 8x+ |
|---|---|---|---|---|---|
| Bull | 12 | 5 | 12 | 4 of 12 (33%) | 1 |
| Choppy | 34 | 7 | 34 | 6 of 34 (18%) | 1 |
| Correcting | 25 | 6 | 25 | 4 of 25 (16%) | 1 |
| Crisis | 41 | 5 | 30 | 6 of 30 (20%) | 0 |

## Reading
- Big runs come about half as often outside Bull at the alert stage, and a smaller share of non-Bull alerts get filled.
- The non-Bull trades that were taken ran as far or further (VICR 11.52R in Crisis, KOD 8.06R in Correcting), and the regime multiplier sized exactly those down.
- Every cell holds 1–6 events, and the Bull cell has not grown since October. This is not a basis for any change.

## What this does not answer
- Whether the multipliers cost or saved money overall: no dollar replay of the sizing was run, and with 1–6 events per cell one runner decides it.
- Whether non-Bull winners are genuinely rarer, or just rarer in this bear stretch: the Bull cell (n = 12 alerts) is all from August–October.
- Why fewer non-Bull alerts fill (ORB entry, safeguards, breaker): conversion is counted, not explained.

## The fork (his, THE LINE)
Keep the multipliers (Bull 1.00 / Choppy 0.75 / Correcting 0.50 / Crisis 0.25) until the Bull cell can be compared, or revisit them now on directional evidence. Recommendation: keep; re-read when the Bull alert cell reaches about 20 (it is 12) or on 2027-01-29.
