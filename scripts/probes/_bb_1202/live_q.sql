SET default_transaction_read_only = on;
SELECT alert_date, status, entry_price, stop_price, total_pnl, skip_reason, closed_at, account_mode, signal_type AS strategy
FROM mi_live_trades WHERE ticker = 'BB' AND alert_date >= CURRENT_DATE - (180 || ' days')::interval ORDER BY alert_date DESC LIMIT 50;
