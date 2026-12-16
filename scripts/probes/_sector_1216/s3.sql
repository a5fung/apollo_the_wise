SET default_transaction_read_only = on;
SELECT sector, industry, count(*) FROM mi_ticker_overrides WHERE industry<>'' GROUP BY 1,2 ORDER BY 1, 3 DESC;
