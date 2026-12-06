SET default_transaction_read_only = on;
SELECT created_at, event_type, left(detail::text, 1500) FROM mi_audit_log WHERE created_at >= '2026-12-03' AND created_at < '2026-12-05' AND event_type IN ('judge_named_page','judge_named_theme_candidates_evaluated') AND detail::text ILIKE '%FFIV%' ORDER BY created_at;
SELECT created_at::date, event_type, count(*) FROM mi_audit_log WHERE created_at >= '2026-12-03' AND created_at < '2026-12-05' AND event_type ILIKE 'judge_named%' GROUP BY 1,2 ORDER BY 1,2;
