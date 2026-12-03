SET default_transaction_read_only = on;
SELECT d.ticker, d.trade_date, d.open_price, d.high_price, d.low_price, d.close, d.volume
FROM mi_daily_closes d
WHERE d.trade_date >= '2026-07-01' AND d.ticker IN (SELECT DISTINCT ticker FROM mi_catalyst_tier_shadow)
ORDER BY d.ticker, d.trade_date;
