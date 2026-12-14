SET default_transaction_read_only = on;
\echo === 789
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,300) FROM mi_audit_log WHERE event_type IN ('mna_filter_released','mna_pin_unreadable','news_blocked_price_unread') AND created_at >= TIMESTAMPTZ '2026-12-07 12:00:00-05' ORDER BY 1;
\echo === 730
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,250) FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-10 00:00:00-05' AND (event_type ILIKE '%defer%' OR event_type ILIKE '%refus%' OR event_type ILIKE 'stop_breach%' OR event_type='stop_ack_timeout_remediated') ORDER BY 1;
