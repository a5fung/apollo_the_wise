SET default_transaction_read_only = on;
\echo == liveness audit rows since 12-23
SELECT id, created_at AT TIME ZONE 'America/New_York' AS et, summary FROM mi_audit_log WHERE event_type='detector_liveness_check' AND created_at >= '2026-12-23' ORDER BY id;
\echo == details since 12-24
SELECT id, detail FROM mi_audit_log WHERE event_type='detector_liveness_check' AND created_at >= '2026-12-24' ORDER BY id;
\echo == job runs
SELECT job_id, started_at AT TIME ZONE 'America/New_York' AS et, status FROM mi_job_runs WHERE job_id='post_nightly_audit' AND started_at >= '2026-12-23' ORDER BY 2;
\echo == flag rows by night
SELECT scan_date, COUNT(*) FROM mi_flag_candidates WHERE scan_date >= DATE '2026-12-21' GROUP BY 1 ORDER BY 1;
