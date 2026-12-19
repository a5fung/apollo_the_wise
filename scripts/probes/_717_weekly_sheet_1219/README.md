# #717 weekly grade sheet 4 (2026-12-19) — rule stated BEFORE drawing
Same frozen rule as sheet 3 (`../_717_weekly_sheet_1212/README.md`): pool = mi_breakout_v1_list rows, list nights
2026-12-14..2026-12-18 (last week); group A+ = grade 'A+', group BC = grade in ('B','C'); one row per ticker per group
(its earliest night); rows sorted by (scan_date, ticker); numpy default_rng(1219) permutes each group, first 6 distinct
tickers (A+ first; BC distinct from the A+ six); the 12 shuffled with the same rng and titled #1..#12 only.
Tickers shown on sheets 1-3 (`exclude.txt`) are removed from the pool before the draw. No outcome is looked at.
Chart: up to 189 daily bars ending on the list night (mi_daily_closes), log scale, EMA10 blue / EMA21 red / SMA50 green,
buy level dashed. Key → key_do_not_show.txt (sha256 committed before he grades).
