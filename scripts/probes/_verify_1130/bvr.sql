SET default_transaction_read_only = on;
SELECT to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') t, event_type, left(summary,300) FROM mi_audit_log WHERE created_at >= '2026-11-30 17:00-05' AND event_type ILIKE '%breakout_variant%' ORDER BY created_at;
