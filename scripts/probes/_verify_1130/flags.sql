SET default_transaction_read_only = on;
SELECT scan_date, stage, count(*) FROM mi_flag_candidates WHERE scan_date >= '2026-11-24' GROUP BY 1,2 ORDER BY 1,2;
SELECT max(created_at) AT TIME ZONE 'America/New_York' FROM mi_flag_candidates WHERE scan_date='2026-11-30';
