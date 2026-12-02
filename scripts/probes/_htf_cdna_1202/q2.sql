SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name = 'mi_flag_candidates' ORDER BY ordinal_position;
SELECT scan_date, count(*) FROM mi_flag_candidates WHERE scan_date >= '2026-11-17' GROUP BY 1 ORDER BY 1;
SELECT * FROM mi_flag_candidates WHERE ticker = 'CDNA' AND scan_date = '2026-11-19';
