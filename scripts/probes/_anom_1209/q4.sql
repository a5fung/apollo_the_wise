SET default_transaction_read_only = on;
SELECT 'osr', to_char(created_at AT TIME ZONE 'America/New_York','HH24:MI'), left(detail::text,200) FROM mi_audit_log WHERE event_type='order_status_reconciled' AND created_at > now()-interval '14 hours' ORDER BY created_at;
