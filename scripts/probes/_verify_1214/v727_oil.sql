SET default_transaction_read_only = on;
SELECT event_date, event_type, market, read, news_class, verdict, judged_at AT TIME ZONE 'America/New_York' AS judged_et, fed_read::text
FROM mi_cot_news_watch WHERE event_date = DATE '2026-12-14' ORDER BY event_type, market;
SELECT job_name, status, started_at AT TIME ZONE 'America/New_York' s, finished_at AT TIME ZONE 'America/New_York' f
FROM mi_job_runs WHERE job_name ILIKE '%cot%' AND started_at > NOW() - INTERVAL '12 hours' ORDER BY started_at;
