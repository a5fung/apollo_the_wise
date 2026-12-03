# Theme Map (`theme_map` key of `apollo_themes_snapshot.json`)

Read-only, display only (no trade, grade, alert or sizing reads it). Feeds portfolio-app2's **Theme Map** view: each theme and ecosystem as one dot, 1-week return (y) against 3-month return (x), SPY as a reference point, dot size = member count, a short trail of the last weeks. Modelled on Marios Stamatoudis's theme scatter (operator ask 2026-12-03).

| | |
|---|---|
| SQL | `scripts/export_theme_snapshot.sql` (the `tm_*` CTEs + the new LAST key; every older key — `generated_at`, `window_weeks`, `score_date`, `themes`, `stock_scores` — is unchanged byte for byte) |
| Run | `scripts/auto_export_snapshots.sh`, nightly, same file |
| Verified | embedded Postgres + synthetic fixture, every number recomputed in Python: `scripts/probes/_theme_map_1203/` |

## Rules
- Sessions / `as_of`: a session = a date with >= 3,000 CS/ADRC bars, from the data, never the clock (breadth + RS-leaders rule). Returns count SESSIONS by global index (0 = as_of): 1w = 5, 3m = 63.
- Benchmark `spx` = **SPY** from `mi_daily_closes` (the same ETF the regime and pulse read). `null` when SPY has no bar on the base session.
- Themes = current (newest row per name within 7 days of as_of, then not Retired). Members = that row's `tickers`, de-duplicated.
- A member counts in `n_priced` only when it has a close on as_of AND on both base sessions; otherwise it is left out (never 0). `ret_1w` / `ret_3m` = **median** over the priced members, percent, 1 dp; no priced member = `null`.
- `ecosystem` = `mi_theme_ecosystems.e_code` for the theme name (ADR 0032); no row = `E-UNASSIGNED`. Names for codes live in `theme_ecosystems.yaml` / the breadth export's `ecosystems`.
- Ecosystem rows aggregate the UNIQUE tickers across their current themes (a stock in two sub-themes of one ecosystem counts once); `n_subthemes` = current themes filed under it.
- `trail`: weekly points at sessions 0 / 5 / 10 / 15 back, oldest first, the last equal to the row's own values. Each point measures that week's membership of the same theme name (newest row within 7 days up to that date) against its own 5 / 63-session bases. A week where the name had no non-Retired row is skipped.

## JSON contract
`theme_map` = `null` when no session can be found, else:
```
{"as_of": "2026-12-02", "benchmark": "SPY", "spx": {"ret_1w": 0.0, "ret_3m": -0.9},
 "themes": [{"name": "Alpha", "stage": "Rising", "ecosystem": "E-AISEMI", "n_members": 13, "n_priced": 11,
             "ret_1w": 1.9, "ret_3m": 9.5, "tickers": ["NVDA", ...],
             "trail": [{"date": "2026-11-11", "ret_1w": 3.1, "ret_3m": 7.0}, ... 4 points]}],
 "ecosystems": [{"ecosystem": "E-AISEMI", "n_subthemes": 2, "n_members": 18, "n_priced": 16,
                 "ret_1w": -0.2, "ret_3m": 4.1, "tickers": [...], "trail": [...]}]}
```
Open on prod after the first run: runtime (one pass over ~79 sessions of the member tickers + SPY), and a spot-check of one theme against `mi_daily_closes`.
