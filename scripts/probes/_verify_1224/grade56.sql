SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York' et, caller, model, output_tokens, stop_reason FROM api_usage WHERE created_at >= TIMESTAMPTZ '2026-12-21 21:20:00-05' AND model ILIKE '%opus%' ORDER BY 1;
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,350) FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-23 00:00:00-05' AND (event_type ILIKE '%grade%' OR event_type ILIKE '%judge%') ORDER BY 1 LIMIT 40;
