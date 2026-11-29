SET default_transaction_read_only = on;
SELECT trade_date, close, low_price FROM mi_daily_closes WHERE ticker='KOD' AND trade_date >= '2026-11-20' ORDER BY 1;
