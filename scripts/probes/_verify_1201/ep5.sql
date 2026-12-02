SET default_transaction_read_only = on;
SELECT id, ticker, ep_score, theme_gated_score, judge_grade, score_tier, grade_engine_authority FROM mi_ep_alerts WHERE alert_date='2026-12-01';
SELECT column_name FROM information_schema.columns WHERE table_name='mi_ep_scan_log' AND column_name ILIKE '%score%';
SELECT id, ticker, ep_score, ep_score_scale, score_tier, alert_date FROM mi_ep_alerts WHERE alert_date >= '2026-11-23' ORDER BY id;
