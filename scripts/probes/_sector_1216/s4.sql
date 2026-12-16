SET default_transaction_read_only = on;
SELECT count(*) uni, count(o.ticker) have_row, count(NULLIF(o.industry,'')) have_ind FROM (SELECT DISTINCT ticker FROM mi_stock_scores WHERE score_date=(SELECT max(score_date) FROM mi_stock_scores)) u LEFT JOIN mi_ticker_overrides o USING (ticker);
