SET default_transaction_read_only = on;
SELECT event_date, market, direction, news_class, close_z, verdict, strict FROM mi_cot_news_watch WHERE close_z IS NOT NULL AND event_date >= '2026-11-13' ORDER BY 1,2;
