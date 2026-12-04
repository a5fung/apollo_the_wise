SET default_transaction_read_only = on;
SELECT created_at, summary, left(detail,400) FROM mi_audit_log WHERE created_at >= '2026-12-02 12:30-05' AND event_type='mna_filter_released' ORDER BY 1;
