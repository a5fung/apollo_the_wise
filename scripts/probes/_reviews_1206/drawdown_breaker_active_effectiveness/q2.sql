SET default_transaction_read_only = on;
SELECT id,ticker,status,entry_price,entry_shares,stop_price,remaining_shares,total_pnl,confirmed_at FROM mi_live_trades WHERE id IN (1467,2057);
SELECT close FROM mi_daily_bars WHERE ticker='KYMR' ORDER BY date DESC LIMIT 1;
