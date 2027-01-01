SET default_transaction_read_only = on;
\echo == E1 tonight's jobs on a closed day: expect evening_briefing success
SELECT job_id, status, started_at AT TIME ZONE 'America/New_York' AS et FROM mi_job_runs WHERE started_at >= '2027-01-01 16:30 America/New_York'::timestamptz AND job_id IN ('evening_briefing','close_digest','catalyst_downgrade_digest','parabolic_scan','friday_watchlist','monthly_backward_check_sweep') ORDER BY 3;
SELECT job_name, run_date, ran_at AT TIME ZONE 'America/New_York' AS et FROM mi_job_log WHERE run_date = DATE '2027-01-01' ORDER BY ran_at;
\echo == E2 stand-down rows, theme lines and any failed page today
SELECT event_type, left(summary,140) AS summary, created_at AT TIME ZONE 'America/New_York' AS et FROM mi_audit_log WHERE created_at >= '2027-01-01 16:30 America/New_York'::timestamptz AND (event_type IN ('job_stood_down_closed_day','evening_lines_stored','evening_lines_delivered','telegram_send_failed','job_failed_error','naked_position_page_delivered') OR event_type LIKE 'job_missing%') ORDER BY 3;
\echo == E3 how 12-31 filtered rows split by book, category and status
SELECT account_mode, status, split_part(coalesce(skip_reason,'(none)'),':',1)||':'||split_part(coalesce(skip_reason,''),':',2) AS reason, count(*) FROM mi_live_trades WHERE alert_date = DATE '2026-12-31' AND status IN ('skipped','cancelled','order_failed') GROUP BY 1,2,3 ORDER BY 1,4 DESC;
