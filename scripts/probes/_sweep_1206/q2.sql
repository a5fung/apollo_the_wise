SET default_transaction_read_only = on;
\pset format unaligned
\pset tuples_only on
SELECT summary FROM mi_system_reviews WHERE review_date='2026-12-06';
SELECT '=====SUGG'; SELECT jsonb_pretty(suggestions) FROM mi_system_reviews WHERE review_date='2026-12-06';
