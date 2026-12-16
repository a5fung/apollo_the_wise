SET default_transaction_read_only = on;
SELECT count(*) total, count(NULLIF(industry,'')) with_ind, count(DISTINCT NULLIF(industry,'')) n_ind, count(DISTINCT NULLIF(sector,'')) n_sec FROM mi_ticker_overrides;
SELECT industry, count(*) FROM mi_ticker_overrides WHERE industry<>'' GROUP BY 1 ORDER BY 2 DESC LIMIT 25;
