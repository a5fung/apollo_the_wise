SET default_transaction_read_only = on;
SELECT detail::text FROM mi_audit_log WHERE created_at >= '2026-12-03 05:00+00' AND event_type IN ('catalyst_earnings_revenue_weak_downgrade','catalyst_earnings_boost') AND summary ILIKE 'NTSK%';
