SET default_transaction_read_only = on;
SELECT now() AT TIME ZONE 'America/New_York';
\d mi_model_resolution
SELECT * FROM mi_model_resolution ORDER BY 1 DESC LIMIT 60;
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,300) FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-21 21:17:00-05' ORDER BY 1;
