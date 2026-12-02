SET default_transaction_read_only = on;
SELECT 'scan' src, '-' s, count(*), max(ep_score) FROM mi_ep_scan_log WHERE scan_date >= '2026-11-30'
UNION ALL SELECT 'alert', coalesce(ep_score_scale::text,'NULL'), count(*), max(ep_score) FROM mi_ep_alerts WHERE alert_date >= '2026-11-30' GROUP BY 2;
