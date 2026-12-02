SET default_transaction_read_only = on;
SELECT scan_date, list_rank, grade, round(level::numeric, 2) AS level, round(close::numeric, 2) AS close, ranked_by
FROM mi_breakout_v1_list WHERE ticker = 'BB' AND scan_date >= '2026-11-01' ORDER BY scan_date;
SELECT scan_date, count(*) AS names FROM mi_breakout_v1_list WHERE scan_date >= '2026-11-27' GROUP BY 1 ORDER BY 1;
SELECT id, strategy, status, entry_price, created_at FROM mi_paper_trades WHERE ticker = 'BB' AND created_at >= '2026-11-01' ORDER BY created_at;
SELECT scan_date, stage, reason FROM mi_flag_candidates WHERE ticker = 'BB' AND scan_date >= '2026-11-20' ORDER BY scan_date;
