SET default_transaction_read_only = on;
SELECT scan_date, ticker, grade, level, pick_score FROM mi_breakout_v1_list WHERE scan_date BETWEEN '2026-11-30' AND '2026-12-04' AND grade IN ('A+','B','C') ORDER BY scan_date, ticker;
