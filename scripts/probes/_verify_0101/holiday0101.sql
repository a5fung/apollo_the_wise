SET default_transaction_read_only = on;
-- Fri 2027-01-01, after the 17:31 ET sweep: #805 (EP scan stands down on a market holiday), the 12-31
-- alert fix's first live test, and which newborn theme the 12-31 17:04:32 ET news 429 hit.
-- Approved 2027-01-01: "run the check after 2:31" (ONE read).
\echo == H1 EP scan rows per day (01-01 must be absent)
SELECT scan_date, count(*) AS scan_rows, count(DISTINCT ticker) AS names FROM mi_ep_scan_log WHERE scan_date >= DATE '2026-12-28' GROUP BY 1 ORDER BY 1;
\echo == H2 EP alerts since 12-30 (01-01 must be absent)
SELECT id, alert_date, ticker, score_tier, source FROM mi_ep_alerts WHERE alert_date >= DATE '2026-12-30' ORDER BY id;
\echo == H3 the jobs that ran today (the cron fires, the scan stands down)
SELECT job_id, status, count(*) AS runs, min(started_at AT TIME ZONE 'America/New_York') AS first_et, max(started_at AT TIME ZONE 'America/New_York') AS last_et
  FROM mi_job_runs WHERE started_at >= TIMESTAMPTZ '2027-01-01 00:00 America/New_York' GROUP BY 1, 2 ORDER BY 4;
\echo == H4 the produced-nothing sweep, 12-30 on (a flagged row naming ep_scan for 01-01 = the 12-31 fix is wrong)
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 300) AS summary, left(detail::text, 900) AS detail
  FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-30 12:00 America/New_York' AND event_type IN ('health_job_liveness_flagged', 'health_job_liveness_clean') ORDER BY id;
\echo == H5 open health flags
SELECT check_kind, target_key, first_flagged, last_alerted, updated_at AT TIME ZONE 'America/New_York' AS et FROM mi_health_open_flags WHERE status = 'open' ORDER BY 1, 2;
\echo == H6 provider refusals, by day
SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d, event_type, count(*), max(left(summary, 160)) AS example
  FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-28 00:00 America/New_York' AND event_type LIKE 'api_failure%' GROUP BY 1, 2 ORDER BY 1, 2;
\echo == H7 every audit event today, counted
SELECT event_type, count(*), max(left(summary, 200)) AS example FROM mi_audit_log
 WHERE created_at >= TIMESTAMPTZ '2027-01-01 00:00 America/New_York' GROUP BY 1 ORDER BY 1;
\echo == H8 graduation summaries since the deploy
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 260) AS summary FROM mi_audit_log
 WHERE created_at >= TIMESTAMPTZ '2026-12-31 16:00 America/New_York' AND event_type IN ('shadow_themes_promoted', 'shadow_promotion_silent_failure', 'shadow_promotion_failed') ORDER BY id;
\echo == N1 themes first seen on 12-31 (the failed news call came 9 s before these were scored)
SELECT t.id, t.created_at AT TIME ZONE 'America/New_York' AS et, t.name, t.stage, t.score, t.rs_avg, t.source, t.tickers, left(t.description, 400) AS description
  FROM mi_themes t WHERE t.theme_date = DATE '2026-12-31'
   AND NOT EXISTS (SELECT 1 FROM mi_themes p WHERE p.name = t.name AND p.theme_date < t.theme_date) ORDER BY t.id;
\echo == N2 existing themes whose 12-31 score fell 15 or more from the night before
SELECT t.name, p.score AS before, t.score AS after, p.stage AS stage_before, t.stage AS stage_after, left(t.description, 200) AS description
  FROM mi_themes t JOIN mi_themes p ON p.name = t.name AND p.theme_date = DATE '2026-12-30'
 WHERE t.theme_date = DATE '2026-12-31' AND t.score <= p.score - 15 ORDER BY t.score - p.score;
\echo == N3 news calls around the failure
SELECT created_at AT TIME ZONE 'America/New_York' AS et, caller FROM api_usage
 WHERE created_at BETWEEN TIMESTAMPTZ '2026-12-31 17:03:30 America/New_York' AND TIMESTAMPTZ '2026-12-31 17:05:00 America/New_York' ORDER BY created_at;
