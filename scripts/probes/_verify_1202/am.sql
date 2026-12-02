SET default_transaction_read_only = on;
\echo == 738 htf paths
SELECT ticker, status, (minutes IS NOT NULL) AS has_min, daily_n, created_at FROM mi_htf_variant_path ORDER BY created_at DESC LIMIT 10;
\echo == 738 audit
SELECT created_at AT TIME ZONE 'America/New_York', event_type, left(detail::text,200) FROM mi_audit_log WHERE event_type LIKE 'htf_variant%' AND created_at > now() - interval '3 days' ORDER BY created_at;
\echo == 734 orb_duplicate since deploy
SELECT created_at AT TIME ZONE 'America/New_York', ticker, left(detail::text,160) FROM mi_audit_log WHERE event_type='orb_duplicate' AND created_at > '2026-11-25 21:16-05' ORDER BY created_at;
\echo == 734 two-path races since deploy (ticker-days with >1 sizing row)
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, ticker, count(*) FROM mi_audit_log WHERE event_type LIKE 'sizing%' AND created_at > '2026-11-25 21:16-05' GROUP BY 1,2 HAVING count(*)>1 ORDER BY 1;
\echo == 731 latest alerts
SELECT ticker, alert_date, ep_score, ep_score_scale FROM mi_ep_alerts WHERE alert_date >= '2026-12-01' ORDER BY alert_date, ticker;
