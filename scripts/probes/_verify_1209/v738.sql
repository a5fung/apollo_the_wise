SET default_transaction_read_only = on;
SELECT count(*) n, count(*) FILTER (WHERE minutes IS NOT NULL) with_min, max(created_at) last FROM mi_htf_variant_path;
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, event_type, count(*) FROM mi_audit_log
 WHERE (event_type LIKE 'htf_variant%' OR event_type LIKE '%htf_variant_recorder%') AND created_at > now() - interval '10 days' GROUP BY 1,2 ORDER BY 1;
SELECT run_date, status, count(*) FROM mi_job_runs WHERE job_name='htf_variant_recorder' AND run_date > current_date - 10 GROUP BY 1,2 ORDER BY 1;
SELECT scan_date, state, count(*) FROM mi_flag_stage WHERE scan_date > current_date - 10 GROUP BY 1,2 ORDER BY 1,2;
