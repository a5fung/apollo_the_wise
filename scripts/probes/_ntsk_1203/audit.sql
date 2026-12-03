SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary,220), left(detail::text,600)
FROM mi_audit_log WHERE created_at >= '2026-12-03 05:00+00' AND (summary ILIKE '%NTSK%' OR detail::text ILIKE '%NTSK%')
AND event_type ILIKE ANY (ARRAY['%catalyst%','%downgrade%','%grade%','%ep_%'])
ORDER BY created_at LIMIT 40;
