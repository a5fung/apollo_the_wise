SET default_transaction_read_only = on;
SELECT scan_date, stage, base_high, low_after_breakout, failed_at, created_at FROM mi_flag_candidates WHERE ticker='KOD' AND scan_date >= '2026-11-20' ORDER BY scan_date;
