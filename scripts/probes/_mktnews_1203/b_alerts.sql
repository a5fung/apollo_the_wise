SET default_transaction_read_only = on;
SELECT alert_date, ticker, score_tier, ep_score, catalyst_quality FROM mi_ep_alerts
WHERE COALESCE(source,'live')='live' AND alert_date >= '2026-07-01' ORDER BY alert_date, ticker;
