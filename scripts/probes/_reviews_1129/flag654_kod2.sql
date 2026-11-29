SET default_transaction_read_only = on;
SELECT scan_date, stage, reason, pivot_high_date, base_age, breakout_close, post_breakout_from, days_since_breakout, universe_sources FROM mi_flag_candidates WHERE ticker IN ('KOD','IOVA') AND (scan_date >= '2026-11-20' OR scan_date BETWEEN '2026-09-11' AND '2026-09-22') ORDER BY ticker, scan_date;
