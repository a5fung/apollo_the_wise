SET default_transaction_read_only = on;
SELECT count(*) n, count(*) FILTER (WHERE minutes IS NOT NULL) with_min, max(updated_at) last FROM mi_htf_variant_path;
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, left(detail::text, 300) FROM mi_audit_log
 WHERE event_type='htf_variant_recorder_run' AND created_at > now() - interval '10 days' ORDER BY 1;
