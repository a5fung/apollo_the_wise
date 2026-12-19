SET default_transaction_read_only = on;
SELECT 'JUDGED', to_char(judged_at AT TIME ZONE 'America/New_York','MM-DD'), market, event_type, news_class, (settle_check IS NOT NULL) has_settle, settle_check::text FROM mi_cot_news_watch WHERE judged_at >= '2026-12-14 00:00-05' ORDER BY judged_at, market;
