SET default_transaction_read_only = on;
SELECT d.ticker, d.trade_date, d.open_price, d.high_price, d.low_price, d.close FROM mi_daily_closes d WHERE d.ticker IN (SELECT DISTINCT ticker FROM mi_delayed_entry_chain) AND d.trade_date >= DATE '2026-08-25';
