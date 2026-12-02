SET default_transaction_read_only = on;
SELECT table_name FROM information_schema.columns WHERE column_name='ep_score_scale';
SELECT alert_date, ep_score_scale, count(*), min(ep_score), max(ep_score) FROM mi_ep_alerts WHERE alert_date >= '2026-11-20' GROUP BY 1,2 ORDER BY 1,2;
SELECT ticker, ep_score, ep_score_scale, score_tier FROM mi_ep_alerts WHERE alert_date='2026-12-01' ORDER BY id;
