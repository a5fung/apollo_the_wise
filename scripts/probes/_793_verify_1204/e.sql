SET default_transaction_read_only = on;
SELECT event_type, created_at, left(detail,600) FROM mi_audit_log WHERE created_at >= '2026-12-04 22:00+00' AND event_type='cot_daily';
SELECT count(*) FROM mi_audit_log WHERE created_at >= '2026-12-04 12:00+00' AND event_type ILIKE '%cot%' AND (event_type ILIKE '%error%' OR summary ILIKE '%error%');
