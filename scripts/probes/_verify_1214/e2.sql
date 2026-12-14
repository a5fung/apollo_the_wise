SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York' et, left(detail::text,700) FROM mi_audit_log WHERE event_type='mna_filter_released' AND summary ILIKE '%price is FREE%' AND created_at >= TIMESTAMPTZ '2026-12-02 00:00:00-05' ORDER BY 1;
