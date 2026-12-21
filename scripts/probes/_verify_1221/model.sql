SET default_transaction_read_only = on;
SELECT job_id, started_at AT TIME ZONE 'America/New_York' et, finished_at AT TIME ZONE 'America/New_York' fin, status, rows_written, left(error_message,400) FROM mi_job_runs WHERE job_id='model_resolution_refresh' ORDER BY started_at DESC LIMIT 1;
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, summary, left(detail,6000) FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-21 18:07:30-05' AND (event_type ILIKE 'model_%' OR event_type ILIKE 'llm_request_rewrite%' OR event_type ILIKE '%judge_eval%') ORDER BY 1;
SELECT model, caller, count(*), sum(output_tokens) outtok, round(sum(cost_usd)::numeric,3) usd, string_agg(DISTINCT stop_reason, ',') FROM api_usage WHERE created_at >= TIMESTAMPTZ '2026-12-21 18:07:30-05' GROUP BY 1,2;
