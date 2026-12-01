SET default_transaction_read_only = on;
SELECT COUNT(DISTINCT scan_date) FROM mi_breakout_v1_list WHERE scan_date > DATE '2026-11-27' AND grade IS NOT NULL;
