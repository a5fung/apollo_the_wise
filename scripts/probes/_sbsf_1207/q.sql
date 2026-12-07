SET default_transaction_read_only = on;
\echo === EVENT
SELECT id, created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary,600) AS summary, left(detail::text,2500) AS detail
FROM mi_audit_log WHERE event_type='stop_breach_sale_failed' AND created_at > now() - interval '3 days' ORDER BY created_at;
