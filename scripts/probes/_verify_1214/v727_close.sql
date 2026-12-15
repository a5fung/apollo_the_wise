SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York', summary, (detail::jsonb)->'close_sources', (detail::jsonb)->'minute_errors'
FROM mi_audit_log WHERE event_type='cot_daily' AND created_at > NOW() - INTERVAL '14 hours' ORDER BY created_at;
