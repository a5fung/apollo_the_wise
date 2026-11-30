SET default_transaction_read_only = on;
\echo == 717a list rows stamped
SELECT scan_date, count(*), count(*) FILTER (WHERE gates->>'setup_version' IS NOT NULL) stamped, min(gates->>'setup_version') v FROM mi_breakout_v1_list WHERE scan_date >= '2026-11-27' GROUP BY 1 ORDER BY 1;
\echo == 717b trades since 11-27
SELECT id, ticker, account_mode, signal_type, created_at AT TIME ZONE 'America/New_York' et, setup_version, status FROM mi_live_trades WHERE created_at >= '2026-11-27' ORDER BY id;
\echo == 738 htf variant path
SELECT count(*) n, count(*) FILTER (WHERE minutes IS NOT NULL) with_min, count(*) FILTER (WHERE truncated) trunc, max(daily_n) max_daily_n, min(daily_n) min_daily_n FROM mi_htf_variant_path;
SELECT to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') t, event_type, left(summary,200) FROM mi_audit_log WHERE created_at >= '2026-11-30 12:00-05' AND event_type ILIKE '%htf_variant%' ORDER BY created_at;
\echo == 731 ep score scale today
SELECT 'scan' src, ep_score_scale, count(*) FROM mi_ep_scan_log WHERE scan_date = DATE '2026-11-30' GROUP BY 1,2
UNION ALL SELECT 'alert', ep_score_scale, count(*) FROM mi_ep_alerts WHERE alert_date = DATE '2026-11-30' GROUP BY 1,2;
\echo == 736 fill summary + catalyst monitor
SELECT to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') t, event_type, left(summary,220) FROM mi_audit_log WHERE created_at >= '2026-11-30 00:00-05' AND (event_type ILIKE '%prev_close%' OR event_type ILIKE '%catalyst%' OR summary ILIKE '%supply read failed%' OR summary ILIKE '%trigger (b)%') ORDER BY created_at LIMIT 30;
\echo == 728/730 stop events today
SELECT to_char(created_at AT TIME ZONE 'America/New_York','HH24:MI') t, event_type, left(summary,160), left(detail::text,200) FROM mi_audit_log WHERE created_at >= '2026-11-30 09:00-05' AND (event_type LIKE 'stop_%' OR event_type ILIKE '%deferr%' OR detail::text ILIKE '%price_only_replace%') ORDER BY created_at LIMIT 60;
