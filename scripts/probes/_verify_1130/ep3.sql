SET default_transaction_read_only = on;
SELECT scan_date, reject_stage, score_tier, count(*), max(ep_score) FROM mi_ep_scan_log WHERE scan_date IN ('2026-11-24','2026-11-30') AND ep_score IS NOT NULL GROUP BY 1,2,3 ORDER BY 1,5 DESC;
SELECT ticker, ep_score, reject_stage, score_tier, left(filter_reason,120), left(score_breakdown::text,200) FROM mi_ep_scan_log WHERE scan_date='2026-11-30' AND ep_score IS NOT NULL ORDER BY ep_score DESC LIMIT 6;
