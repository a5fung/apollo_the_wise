SET default_transaction_read_only = on;
SELECT scan_date, count(*) AS n, count(*) FILTER (WHERE grade IS NULL) AS null_grade, count(*) FILTER (WHERE grade='A+') AS a_plus FROM mi_breakout_v1_list WHERE scan_date >= '2026-11-16' GROUP BY 1 ORDER BY 1;
