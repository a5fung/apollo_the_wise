SET default_transaction_read_only = on;
\echo == calendar 11-28..12-12
SELECT * FROM mi_cot_calendar WHERE event_date BETWEEN '2026-11-28' AND '2026-12-12' ORDER BY event_date, event_type;
\echo == news watch 12-07..12-12
SELECT * FROM mi_cot_news_watch WHERE event_date BETWEEN '2026-12-07' AND '2026-12-12' ORDER BY event_date, market;
\echo == latest weeks
SELECT * FROM mi_cot_weeks ORDER BY 1 DESC LIMIT 2;
