SET default_transaction_read_only = on;
-- the full text behind the 12-27 weekly review message (its "4 observations to check Monday")
SELECT review_date, created_at AT TIME ZONE 'America/New_York' AS created_et, length(summary) FROM mi_system_reviews WHERE window_days = 7 ORDER BY review_date DESC LIMIT 2;
SELECT summary FROM mi_system_reviews WHERE window_days = 7 ORDER BY review_date DESC LIMIT 1;
SELECT jsonb_pretty(suggestions) FROM mi_system_reviews WHERE window_days = 7 ORDER BY review_date DESC LIMIT 1;
