SET default_transaction_read_only = on;
SELECT * FROM mi_cot_news_watch WHERE updated_at >= '2026-12-04' ORDER BY 1;
SELECT event_type, created_at, left(summary,300) FROM mi_audit_log WHERE created_at >= '2026-12-04 20:00+00' AND (event_type ILIKE '%cot%' OR event_type ILIKE '%news%watch%' OR event_type ILIKE '%judge_named%') ORDER BY created_at;
