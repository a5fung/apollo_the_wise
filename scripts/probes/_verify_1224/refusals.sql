SET default_transaction_read_only = on;
\echo === ecosystem assignment refusals by day, 21 days
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, model, count(*) n, sum((stop_reason='refusal')::int) refused FROM api_usage WHERE created_at > now()-interval '21 days' AND caller='theme_ecosystem_assignment' GROUP BY 1,2 ORDER BY 1;
\echo === all refusals since the 5.6 deploy
SELECT created_at AT TIME ZONE 'America/New_York' et, caller, model, output_tokens FROM api_usage WHERE created_at >= TIMESTAMPTZ '2026-12-21 21:20:00-05' AND stop_reason='refusal' ORDER BY 1;
\echo === job columns
SELECT column_name FROM information_schema.columns WHERE table_name='mi_job_runs';
\echo === evening theme jobs on 12-16 and 12-23
SELECT job_id, started_at AT TIME ZONE 'America/New_York' st, status FROM mi_job_runs WHERE (started_at AT TIME ZONE 'America/New_York')::date IN ('2026-12-16','2026-12-23') AND (started_at AT TIME ZONE 'America/New_York')::time >= '16:30' AND job_id ILIKE '%theme%' ORDER BY 2;
\echo === last theme call each night
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, min(created_at AT TIME ZONE 'America/New_York')::time, max(created_at AT TIME ZONE 'America/New_York')::time FROM api_usage WHERE caller LIKE 'theme%' AND created_at > now()-interval '8 days' AND (created_at AT TIME ZONE 'America/New_York')::time > '16:30' GROUP BY 1 ORDER BY 1;
