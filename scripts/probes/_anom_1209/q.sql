SET default_transaction_read_only = on;
SELECT 'cd', theme_name, COUNT(*) FROM mi_validation_cooldowns WHERE (removed_at AT TIME ZONE 'America/New_York')::date = (now() AT TIME ZONE 'America/New_York')::date GROUP BY 2 ORDER BY 3 DESC LIMIT 15;
SELECT 'cdhist', (removed_at AT TIME ZONE 'America/New_York')::date d, COUNT(*) FROM mi_validation_cooldowns WHERE removed_at > now()-interval '10 days' GROUP BY 2 ORDER BY 2;
SELECT 'ev', event_type, to_char(min(created_at AT TIME ZONE 'America/New_York'),'HH24:MI'), to_char(max(created_at AT TIME ZONE 'America/New_York'),'HH24:MI'), COUNT(*) FROM mi_audit_log WHERE (created_at AT TIME ZONE 'America/New_York')::date=(now() AT TIME ZONE 'America/New_York')::date AND event_type IN ('theme_move_rejected_by_description','order_status_reconciled','ep_rt_declined_not_missed') GROUP BY 2;
SELECT 'fb', max(created_at) FROM mi_flag_breaks;
SELECT 'htf', max(created_at) FROM mi_htf_breakout_shadow;
SELECT 'stage', stage, max(scan_date), count(*) FROM mi_flag_candidates WHERE scan_date > current_date-30 GROUP BY 2;
