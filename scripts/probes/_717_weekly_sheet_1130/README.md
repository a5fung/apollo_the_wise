# #717 first weekly grade sheet (2026-11-30) — rule stated BEFORE drawing
Pool: mi_breakout_v1_list rows, list nights 2026-11-23..2026-11-27 (last week). Group A+ = grade 'A+'; group BC = grade in ('B','C').
One row per ticker per group (its earliest night). Rows sorted by (scan_date, ticker); numpy default_rng(1130) permutes each group,
taking the first 6 distinct tickers (A+ first; BC tickers also distinct from the A+ six). No outcome is looked at.
Chart: up to 189 daily bars ending on the list night (mi_daily_closes), log scale, EMA10 blue / EMA21 red / SMA50 green,
the list's buy level dashed. The 12 charts are shuffled (same rng) and titled #1..#12 only; ticker, night and grade go to
key_do_not_show.txt. He grades each ok / maybe / no; the read = his ok-rate on A+ vs on B/C.
