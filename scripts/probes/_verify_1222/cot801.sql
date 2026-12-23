SET default_transaction_read_only = on;
\echo === now
SELECT now() AT TIME ZONE 'America/New_York';
\echo === weeks (want 12-14, 12-16 and 12-21 as separate rows)
SELECT report_date, known_from, message_sent_at AT TIME ZONE 'America/New_York' sent_et FROM mi_cot_weeks WHERE report_date >= '2026-12-01' ORDER BY 1;
\echo === index rows per report
SELECT report_date, count(*) n, count(setup) main, count(close_setup) close FROM mi_cot_index_weekly WHERE report_date >= '2026-12-01' GROUP BY 1 ORDER BY 1;
\echo === set-ups on the last three reports
SELECT market, report_date, comm, lspec, sspec, setup, close_setup FROM mi_cot_index_weekly WHERE report_date >= '2026-12-14' AND (setup IS NOT NULL OR close_setup IS NOT NULL) ORDER BY 1,2;
\echo === alerts
SELECT id, alert_date, market, direction, kind, level, report_date FROM mi_cot_alerts WHERE alert_date >= '2026-12-16' ORDER BY 1;
\echo === cot audit rows
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,500), left(detail,3000) FROM mi_audit_log WHERE event_type ILIKE 'cot%' AND created_at >= TIMESTAMPTZ '2026-12-22 12:00:00-05' ORDER BY 1;
\echo === cot jobs
SELECT job_id, started_at AT TIME ZONE 'America/New_York' et, status, left(error_message,300) FROM mi_job_runs WHERE job_id ILIKE 'cot%' AND started_at >= TIMESTAMPTZ '2026-12-22 00:00:00-05' ORDER BY 2;
