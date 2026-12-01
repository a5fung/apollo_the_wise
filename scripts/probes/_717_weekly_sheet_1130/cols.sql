SET default_transaction_read_only = on;
SELECT column_name, data_type FROM information_schema.columns WHERE table_name='mi_breakout_v1_list' ORDER BY ordinal_position;
SELECT scan_date, grade, count(*) FROM mi_breakout_v1_list WHERE scan_date BETWEEN '2026-11-23' AND '2026-11-27' GROUP BY 1,2 ORDER BY 1,2;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_daily_closes' ORDER BY ordinal_position;
