SET default_transaction_read_only = on;
SELECT * FROM mi_paper_trades WHERE ticker = 'BB' AND created_at >= '2026-11-01' ORDER BY created_at;
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, summary FROM mi_audit_log
WHERE created_at >= '2026-12-02 13:00+00' AND summary ILIKE '%BB %' AND event_type ILIKE '%breakout%' ORDER BY created_at LIMIT 10;
