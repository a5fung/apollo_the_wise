SET default_transaction_read_only = on;
\echo == JOB ROWS
SELECT job_id, to_char(started_at AT TIME ZONE 'America/New_York','Dy YYYY-MM-DD HH24:MI:SS') et, to_char(finished_at AT TIME ZONE 'America/New_York','HH24:MI:SS') fin, status, rows_written, error_message
FROM mi_job_runs WHERE job_id IN ('partial_exit_scan','partial_exit_scan_early_close') AND started_at >= '2026-11-30' ORDER BY started_at;
\echo == AUDIT ROWS
SELECT to_char(created_at AT TIME ZONE 'America/New_York','YYYY-MM-DD HH24:MI:SS') et, event_type, left(summary,300) s, left(replace(detail,E'\n',' '),500) d
FROM mi_audit_log WHERE created_at >= '2026-12-01' AND (event_type ILIKE '%stop_refresh%' OR summary ILIKE '%no stop%' OR detail ILIKE '%no stop on%' OR event_type ILIKE '%unprotected%' OR summary ILIKE '%unprotected%' OR event_type ILIKE '%covered_by_resting_exit%' OR summary ILIKE '%covered_by_resting_exit%' OR detail ILIKE '%covered_by_resting_exit%') ORDER BY created_at;
\echo == AUDIT EVENT COUNTS FOR THE SCAN
SELECT event_type, count(*), max(created_at AT TIME ZONE 'America/New_York') FROM mi_audit_log WHERE created_at >= '2026-12-01' AND event_type ILIKE '%partial_exit%' GROUP BY 1;
