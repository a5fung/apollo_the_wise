SET default_transaction_read_only = on;
WITH u AS (SELECT DISTINCT c.ticker FROM mi_daily_closes c JOIN mi_security_types t USING (ticker) WHERE t.security_type IN ('CS','ADRC') AND c.trade_date='2026-12-15' AND c.close>=1)
SELECT count(*) uni, count(o.ticker) have_row, count(NULLIF(o.industry,'')) have_ind FROM u LEFT JOIN mi_ticker_overrides o USING (ticker);
