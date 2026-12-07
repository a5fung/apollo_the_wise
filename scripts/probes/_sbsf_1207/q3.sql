SET default_transaction_read_only = on;
\echo === HISTORY stop_breach_sale_failed / market_sale by sale error
SELECT event_type, (created_at AT TIME ZONE 'America/New_York')::date d, detail::jsonb->>'account_mode' m, detail::jsonb->>'ticker' t, left(detail::jsonb->>'sale_error',90) e, detail::jsonb->>'site' s
FROM mi_audit_log WHERE event_type IN ('stop_breach_sale_failed') ORDER BY created_at;
\echo === successful sales count
SELECT detail::jsonb->>'account_mode' m, count(*) FROM mi_audit_log WHERE event_type='stop_breach_market_sale' GROUP BY 1;
\echo === telegram for QLYS 15:44-15:50
SELECT created_at AT TIME ZONE 'America/New_York', event_type, left(summary,200) FROM mi_audit_log
WHERE created_at BETWEEN (timestamp '2026-12-07 15:44' AT TIME ZONE 'America/New_York') AND (timestamp '2026-12-07 15:50' AT TIME ZONE 'America/New_York')
 AND event_type ILIKE '%telegram%' ORDER BY 1;
