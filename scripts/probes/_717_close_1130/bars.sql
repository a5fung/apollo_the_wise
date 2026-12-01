SET default_transaction_read_only = on;
SELECT ticker, trade_date, open_price, high_price, low_price, close, volume FROM mi_daily_closes WHERE ticker IN ('CBRL','CAKE') AND trade_date BETWEEN '2026-07-01' AND '2026-11-30' ORDER BY ticker, trade_date;
SELECT ticker, scan_date, gates->>'adr20' FROM mi_breakout_v1_list WHERE ticker IN ('CBRL','CAKE') AND scan_date BETWEEN '2026-11-10' AND '2026-11-17' ORDER BY 1,2;
