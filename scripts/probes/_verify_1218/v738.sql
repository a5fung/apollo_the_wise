SET default_transaction_read_only = on;
SELECT ticker, status, daily_n, (minutes IS NOT NULL) AS has_min, updated_at FROM mi_htf_variant_path ORDER BY ticker, updated_at;
