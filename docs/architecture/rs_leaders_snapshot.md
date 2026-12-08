# RS Leaders snapshot (`apollo_rs_leaders_snapshot.json`)

Read-only nightly export for portfolio-app2's **RS Leaders** page: the 50 strongest stocks by price return over 1 week / 1 month / 3 months / 6 months. Display only — no trade, grade, alert or sizing reads the FILE. (Since 2026-12-03 the theme engine computes the same 1-week list itself from `mi_daily_closes` — `db.get_rs_weekly_leaders`, parity-tested against this SQL — to seed new-theme discovery behind toggle `theme_weekly_seeds`, ships OFF; it never reads this file or the dashboard repo. SSoT: `theme_engine.md` change log 2026-12-03. Change the 1-week rules here AND in `db._WEEKLY_LEADERS_SQL`, or `tests/test_weekly_seed_pool.py` fails.)

| | |
|---|---|
| SQL | `scripts/export_rs_leaders_snapshot.sql` (one SELECT) |
| Run | `scripts/auto_export_snapshots.sh`, guarded like the breadth export (ON_ERROR_STOP, 300 s timeout, 200-byte floor; a failure keeps the last published file and never blocks the others) |
| Test | `tests/test_rs_leaders_export_sql.py` (static SQL checks + the shell guard); the SQL was also run on embedded Postgres against a 3,010-stock synthetic fixture and every ranking recomputed independently in Python (2026-11-15) |

## Rules
- Sessions, `as_of`, universe: the breadth export's (see `market_breadth_snapshot.md`): 3,000-row CS/ADRC session from the data, close >= 1.00, NaN never counts.
- **Liquidity floor: 20-session median dollar volume (close x volume) >= $5,000,000, on >= 15 of 20 sessions.** Median so one huge day cannot lift a dead stock; the floor keeps untradeable thin names off the board.
- Return = newest close / close 5 / 21 / 63 / 126 sessions earlier - 1. No bar on the base session = not ranked for that period. Ranked high to low, ties by ticker; top 50 each.
- `pct_from_high` = close vs the highest daily high of the last 252 sessions (<= 0). `adr20` = 100 x (mean high/low over 20 sessions - 1). `dollar_volume` = the 20-session median.
- `sector`: newest full RS run's sector, else `mi_ticker_overrides.sector`, else null. `name`: `mi_security_types.name`, else `mi_ticker_overrides.company_name`. `themes`: active-theme names holding the stock (newest row per theme within 7 days of as_of, not Retired).

## JSON contract
`version`, `generated_at`, `as_of`, `universe` {`n`, `n_liquid`, `min_dollar_volume`, `n_deal_pinned`}, `periods` {`1w`,`1m`,`3m`,`6m`} each {`sessions`, `n_ranked`, `rows`[]}, `definitions`, then LAST: `composite` (optional, see below).
Row: `rank`, `ticker`, `name`, `close`, `ret`, `pct_from_high`, `adr20`, `dollar_volume`, `sector`, `themes`[].

## Go-live
Server `git pull` (the cron script reads the SQL from the repo checkout); first night publishes the file. Page: portfolio-app2 `pages/RS_Leaders.py`.

## Deal-pinned names are left out (operator 2026-11-16)

He spotted BRZE on the board: "looks like a buy out? Do we filter m&a?" It was a buyout (up 52% on 33x volume 10-20, then inside 1% a day). The export now drops a stock held at a deal price, with the SAME free two-leg rule every RS pool already uses (`db.get_deal_pinned_tickers`; keep the two in step): each of the last 4 sessions inside 2% of the close, AND within 180 calendar days one day up >= 15% on >= 10x its trailing 21-day average volume. `universe.n_deal_pinned` counts them; the `deal_pinned` definition states the rule. On 2026-11-16 it removed SLN, SGRY, BRZE, ADT, BMBL and PCRX from the top 50s (53 pinned names prod-wide). A deal on a lower-volume announcement (ITGR-class, 6x) is not caught: it stays on the board, the fail-open side.

## Composite block: the Telegram HUD's RS Leaders list (2026-12-07)

The dashboard's RS page ranks plain price returns, so the HUD's list ("RS LEADERS: Top N by RS composite") could not be reproduced there. The nightly script now splices it in as the file's LAST key, `composite`: `as_of` (the score date), `rows`[] of `rank`, `ticker`, `rs` (int, as the HUD shows it), `desc` (HUD description: `universe.get_description(ticker)` or the sector), `sector`, and `definition` (plain words). Display only.
- Source = the HUD's own code path: `db.get_rs_leaders(today, limit=30)` (liquid filter $10+ and $10M/day, sector filter, deal-pin exclusion, ties by ticker), sliced to the HUD's top 10 (`briefing._format_evening_briefing` renders `rs_leaders[:10]`, #479; the Tue-Fri delta brief is composed separately by `brief_composer`), after the same ticker-override refresh the briefing runs. Module `agents/market_intelligence/rs_composite_export.py` (`--splice`, stdin = the RS JSON, stdout = same bytes plus the key); change the slice or limit in `briefing.py` and here together.
- FAIL-SAFE, like the breadth export's LIQUIDITY block: any failure (non-zero exit, hang past `RS_COMPOSITE_TIMEOUT_S`, short output, changed byte prefix, missing key) is logged and the RS file is published without `composite`; the page then says "RS score list not published yet". Never last night's list as today's.
- Tests: `tests/test_rs_composite_export.py` (splice + rows, fake `get_rs_leaders`), `tests/test_rs_leaders_export_sql.py` (shell behaviour, ok / fail / empty / altered).
- `composite`, `rank`, `rs`, `desc`, `definition` are the contract keys; the dashboard renders them in `rs_leaders_view.py`.
