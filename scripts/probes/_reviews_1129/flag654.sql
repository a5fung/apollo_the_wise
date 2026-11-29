SET default_transaction_read_only = on;
SELECT ticker, scan_date, stage, base_high, low_after_breakout, failed_at FROM mi_flag_candidates WHERE stage='TRIGGERED' AND scan_date >= DATE '2026-10-17' ORDER BY scan_date;
