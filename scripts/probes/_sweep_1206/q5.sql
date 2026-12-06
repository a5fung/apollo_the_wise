SET default_transaction_read_only = on;
SELECT ticker,total_pnl FROM mi_live_trades WHERE account_mode='paper' AND status='closed' AND closed_at IS NOT NULL AND (closed_at AT TIME ZONE 'America/New_York')::date >= DATE '2026-11-29' ORDER BY closed_at DESC;
