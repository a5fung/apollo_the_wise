SET default_transaction_read_only = on;
-- #805: the scan ran on an ordinary session (compare 12-23 / 12-24)
SELECT 'scan', scan_date, count(*), count(DISTINCT ticker), min(scan_time_et) AT TIME ZONE 'America/New_York', max(scan_time_et) AT TIME ZONE 'America/New_York' FROM mi_ep_scan_log WHERE scan_date >= DATE '2026-12-22' GROUP BY 2 ORDER BY 2;
SELECT 'alert', id, ticker, alert_date, source FROM mi_ep_alerts WHERE alert_date >= DATE '2026-12-23' ORDER BY id;
-- #736: first morning after a holiday (fill rows; parse errors were 37 rows / 3,482 dropped on 11-27)
SELECT 'fill', created_at AT TIME ZONE 'America/New_York', summary, left(detail::text, 500) FROM mi_audit_log WHERE event_type = 'ep_prev_close_fill_summary' AND created_at > now() - interval '8 days' ORDER BY created_at;
SELECT 'parse', (created_at AT TIME ZONE 'America/New_York')::date AS d, count(*), max(left(summary, 200)) FROM mi_audit_log WHERE event_type = 'ep_candidate_parse_error' AND created_at > now() - interval '35 days' GROUP BY 2 ORDER BY 2;
-- Polygon holiday fix: no refusals, and the 15:45 ET jobs ran
SELECT 'polyfail', (created_at AT TIME ZONE 'America/New_York')::date AS d, count(*) FROM mi_audit_log WHERE event_type = 'api_failure_polygon' AND created_at > now() - interval '8 days' GROUP BY 2 ORDER BY 2;
SELECT 'jobs', * FROM mi_job_runs WHERE started_at BETWEEN TIMESTAMPTZ '2026-12-28 15:40 America/New_York' AND TIMESTAMPTZ '2026-12-28 16:50 America/New_York' ORDER BY started_at LIMIT 40;
