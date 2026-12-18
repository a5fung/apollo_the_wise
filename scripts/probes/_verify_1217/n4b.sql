SET default_transaction_read_only = on;
SELECT (created_at AT TIME ZONE 'America/New_York')::time, LEFT(summary,160) FROM mi_audit_log
WHERE event_type='theme_ecosystem_assigned' AND created_at > '2026-12-17 20:00+00' ORDER BY created_at;
