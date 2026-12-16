SET default_transaction_read_only = on;
SELECT 'SETTLE', market, event_type, to_char(judged_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI'), left(settle_check::text,250) FROM mi_cot_news_watch WHERE judged_at >= '2026-12-15 00:00-05' AND judged_at < '2026-12-16 00:00-05' ORDER BY market;
