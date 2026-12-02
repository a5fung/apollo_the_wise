SET default_transaction_read_only = on;
SELECT scan_date, stage, runup_pct, runup_start_date, pivot_high_date, base_age
FROM mi_flag_candidates WHERE ticker = 'CDNA' AND scan_date >= '2026-10-20' ORDER BY scan_date;
