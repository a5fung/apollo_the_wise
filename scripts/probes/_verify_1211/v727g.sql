SET default_transaction_read_only = on;
SELECT event_date, event_type, market, bond_close::text FROM mi_cot_news_watch WHERE bond_close IS NOT NULL ORDER BY event_date, market LIMIT 20;
