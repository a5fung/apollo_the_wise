SET default_transaction_read_only = on;
SELECT detail::jsonb->'pin_release' FROM mi_audit_log WHERE created_at >= '2026-12-04 14:30+00' AND event_type='mna_filter_released';
