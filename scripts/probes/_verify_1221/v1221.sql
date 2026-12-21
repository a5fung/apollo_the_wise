SET default_transaction_read_only = on;
\echo === now
SELECT now() AT TIME ZONE 'America/New_York';
\echo === model events since 12-15
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,300), left(detail,900) FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-18 00:00:00-05' AND (event_type ILIKE 'model_%' OR event_type ILIKE 'llm_request_rewrite%' OR event_type ILIKE '%judge_eval%') ORDER BY 1;
\echo === model refresh job runs
SELECT job_id, started_at AT TIME ZONE 'America/New_York' et, finished_at AT TIME ZONE 'America/New_York', status, rows_written, left(error_message,300) FROM mi_job_runs WHERE job_id='model_resolution_refresh' ORDER BY started_at DESC LIMIT 4;
\echo === model replay spend today
SELECT * FROM api_usage WHERE created_at >= TIMESTAMPTZ '2026-12-21 18:00:00-05' AND model ILIKE '%5-6%' ORDER BY created_at DESC LIMIT 15;
\echo === 798 missed rows since deploy
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,300), left(detail,500) FROM mi_audit_log WHERE event_type='jobs_missed' AND created_at >= TIMESTAMPTZ '2026-12-07 00:00:00-05' ORDER BY 1;
\echo === 798 evening jobs 17:00-17:20 today
SELECT job_id, started_at AT TIME ZONE 'America/New_York' et, duration_s, status FROM mi_job_runs WHERE started_at BETWEEN TIMESTAMPTZ '2026-12-21 16:55:00-05' AND TIMESTAMPTZ '2026-12-21 17:25:00-05' ORDER BY started_at;
\echo === 727 opec rows
SELECT * FROM mi_cot_calendar WHERE event_type ILIKE 'OPEC%' AND event_date >= '2026-11-20' ORDER BY event_date;
\echo === 727 cot audit today
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,400), (detail ILIKE '%opec table%') AS opec_table_error FROM mi_audit_log WHERE event_type ILIKE 'cot%' AND created_at >= TIMESTAMPTZ '2026-12-21 12:30:00-05' ORDER BY 1;
\echo === 789
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,260), left(detail,700) FROM mi_audit_log WHERE event_type IN ('mna_filter_released','mna_pin_unreadable','news_blocked_price_unread') AND created_at >= TIMESTAMPTZ '2026-12-14 12:00:00-05' ORDER BY 1;
