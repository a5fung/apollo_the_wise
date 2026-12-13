SET default_transaction_read_only = on;
SELECT event_type, count(*), max(created_at AT TIME ZONE 'America/New_York') FROM mi_audit_log WHERE created_at > '2026-12-07 21:16-05' AND event_type IN ('stop_breach_sale_retried','stop_breach_sale_failed','stop_breach_market_sale','stop_breach_sale_deferred_extended_hours','deferred_stop_raise_retried') GROUP BY 1;
SELECT count(*) FROM mi_audit_log WHERE created_at > '2026-12-07 21:16-05' AND (summary ILIKE '%traceback%' OR event_type ILIKE '%error%') AND (summary ILIKE '%stop%');
