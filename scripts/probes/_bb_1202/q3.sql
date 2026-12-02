SET default_transaction_read_only = on;
SELECT * FROM mi_live_trades WHERE ticker = 'BB' AND created_at >= '2026-11-01' ORDER BY created_at;
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 160) FROM mi_audit_log
WHERE created_at >= '2026-12-02 14:00+00' AND (summary LIKE '%BB%' OR detail::text LIKE '%"BB"%') ORDER BY created_at LIMIT 15;
