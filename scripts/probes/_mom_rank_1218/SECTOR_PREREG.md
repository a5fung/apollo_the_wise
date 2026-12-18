# Sector ranking: plain N-day return vs Stockbee close / N-day average — pre-registered 2026-12-18, before any number

Operator 12-18: "let's compare and test before switching" (Market Breadth sector rows; display only, no money).
- Rows: the 36 rows of `sector_groups.yaml`; members = stocks whose CURRENT prod industry label (`labels.out`,
  mi_ticker_overrides) maps to a row. Bars: era A (`apollo_data/cb702_pre_v2`, 2016-2022). Caveat stated now: current
  labels only cover stocks alive in 2026, so dead names are missing (survivorship); both methods share it.
- Universe each night: raw close > $3 and min 3-session volume >= 100k (same as the stock test). A row needs >= 5 members.
- Methods, each a row score = equal-weight mean over the row's members that night:
  P = close / close N sessions back - 1 (what the page shows today); A = close / mean close of the last N sessions - 1.
  N = 21 primary (the page's 1M), 5 and 63 secondary.
- Yardsticks, nights every 5 sessions:
  (1) LEADERSHIP PERSISTS: the top-5 rows' mean forward 21-session return minus the all-row mean (excess), averaged.
  (2) WHIPSAW: share of top-5 entries that leave the top 5 within 5 sessions (a one-day spike reads as a whipsaw).
  (3) TURNOVER: mean number of top-5 rows replaced from one sampled night to the next.
- Switch rule: A replaces P on the page if, at N = 21, A's excess (1) is no worse than P's by more than 0.2 points AND A's
  whipsaw (2) is lower. Otherwise keep P and report.

## RESULT (one run, `sector_run.out`)
- N=21: A excess +0.40 vs P +0.27 points over the next 21 sessions (same 53.5% hit rate — a 0.13-point gap is noise), but A
  whipsaws MORE (77.4% of top-5 entries gone within 5 sessions vs 74.4%) and turns over more (2.45 vs 2.09 of 5) → rule FAILS, keep P.
- Why: a sector row already averages ~100 stocks, so one stock's spike barely moves it; close/average behaves like a SHORTER
  lookback (the average lags ~N/2), which adds churn. N=63: P is better on both (excess 0.92 vs 0.55).
