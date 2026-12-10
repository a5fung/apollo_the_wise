SET default_transaction_read_only = on;
SELECT market, event_date, news_class, verdict, left(read,70) AS read, bond_close, to_char(judged_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') j, to_char(updated_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') u FROM mi_cot_news_watch WHERE event_type='FOMC' AND event_date >= '2026-12-01' ORDER BY market;
SELECT 'old_text', count(*) FROM mi_cot_news_watch WHERE event_type='FOMC' AND read LIKE 'US Fed rate decision:%';
