SET default_transaction_read_only = on;
SELECT review_date, created_at FROM mi_system_reviews ORDER BY created_at DESC LIMIT 2;
