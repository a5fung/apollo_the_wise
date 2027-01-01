SET default_transaction_read_only = on;
-- How often each kind of event fired: 2026-11-30..2027-01-01, for the alert inventory. Counts only.
\echo == A1 audit events: total, days seen, busiest day, last seen
SELECT event_type, count(*) AS n, count(DISTINCT d) AS days, max(c) AS busiest_day, max(d) AS last_day
  FROM (SELECT event_type, (created_at AT TIME ZONE 'America/New_York')::date AS d, count(*) OVER (PARTITION BY event_type, (created_at AT TIME ZONE 'America/New_York')::date) AS c
          FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-11-30 00:00 America/New_York') x
 GROUP BY 1 ORDER BY 3 DESC, 2 DESC;
\echo == A2 EP alerts by tier and day
SELECT alert_date, score_tier, count(*) FROM mi_ep_alerts WHERE alert_date >= DATE '2026-11-30' GROUP BY 1, 2 ORDER BY 1, 2;
\echo == A3 scheduled jobs: runs and failures
SELECT job_id, count(*) AS runs, count(*) FILTER (WHERE status <> 'success') AS not_ok FROM mi_job_runs
 WHERE started_at >= TIMESTAMPTZ '2026-11-30 00:00 America/New_York' GROUP BY 1 ORDER BY 1;
\echo == A4 held or failed sends
SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d, event_type, left(summary, 160) FROM mi_audit_log
 WHERE created_at >= TIMESTAMPTZ '2026-11-30 00:00 America/New_York' AND event_type LIKE 'telegram%' ORDER BY created_at DESC LIMIT 60;
