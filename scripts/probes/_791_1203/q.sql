SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,300), left(detail::text,1500) FROM mi_audit_log WHERE created_at >= '2026-12-03 21:00+00' AND (event_type ILIKE '%cot%' OR summary ILIKE '%cot_daily%' OR summary ILIKE '%australia%' OR detail::text ILIKE '%australia%') ORDER BY created_at;
SELECT job_name, status, started_at AT TIME ZONE 'America/New_York', left(coalesce(error,''),200) FROM mi_job_runs WHERE job_name ILIKE '%cot%' AND started_at >= '2026-12-03 20:00+00' ORDER BY started_at;
