SET default_transaction_read_only = on;
\echo == 728/730 stop events today
SELECT to_char(created_at AT TIME ZONE 'America/New_York','HH24:MI') t, event_type, left(summary,160), left(detail::text,240) FROM mi_audit_log WHERE created_at >= '2026-12-02 09:00-05' AND (event_type LIKE 'stop_%' OR event_type ILIKE '%deferr%' OR detail::text ILIKE '%price_only_replace%') ORDER BY created_at LIMIT 60;
