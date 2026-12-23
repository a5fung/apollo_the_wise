SET default_transaction_read_only = on;
\echo === now
SELECT now() AT TIME ZONE 'America/New_York';
\echo === models since the 5.6 deploy (21:20 ET 12-21)
SELECT model, caller, count(*) n, max(output_tokens) mx, sum((stop_reason='max_tokens')::int) cut, round(sum(cost_usd)::numeric,3) usd, string_agg(DISTINCT stop_reason, ',') stops FROM api_usage WHERE created_at >= TIMESTAMPTZ '2026-12-21 21:20:00-05' GROUP BY 1,2 ORDER BY 1,2;
\echo === 798 missed rows since deploy
SELECT created_at AT TIME ZONE 'America/New_York' et, left(summary,300), left(detail,500) FROM mi_audit_log WHERE event_type='jobs_missed' AND created_at >= TIMESTAMPTZ '2026-12-17 00:00:00-05' ORDER BY 1;
\echo === jobs not ok since the 5.6 deploy
SELECT job_id, started_at AT TIME ZONE 'America/New_York' et, status, left(error_message,250) FROM mi_job_runs WHERE started_at >= TIMESTAMPTZ '2026-12-21 21:20:00-05' AND status NOT IN ('success','succeeded','ok') ORDER BY 2;
\echo === job status counts since the 5.6 deploy
SELECT status, count(*) FROM mi_job_runs WHERE started_at >= TIMESTAMPTZ '2026-12-21 21:20:00-05' GROUP BY 1;
\echo === 789
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,260), left(detail,700) FROM mi_audit_log WHERE event_type IN ('mna_filter_released','mna_pin_unreadable','news_blocked_price_unread') AND created_at >= TIMESTAMPTZ '2026-12-21 12:00:00-05' ORDER BY 1;
\echo === spend per ET day, by model, 10 days
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, model, count(*) n, sum(output_tokens) outtok, round(sum(cost_usd)::numeric,3) usd FROM api_usage WHERE created_at > now()-interval '10 days' AND caller <> 'model_replay' GROUP BY 1,2 ORDER BY 1,2;
\echo === Sonnet spend by caller per ET day, 8 days
SELECT caller, (created_at AT TIME ZONE 'America/New_York')::date d, model, count(*) n, sum(output_tokens) outtok, round(sum(cost_usd)::numeric,3) usd FROM api_usage WHERE created_at > now()-interval '8 days' AND model ILIKE '%sonnet%' AND caller <> 'model_replay' GROUP BY 1,2,3 ORDER BY 1,2;
