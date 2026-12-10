SET default_transaction_read_only = on;
SELECT 'trade', id, ticker, account_mode, status, stop_order_id, stop_price, remaining_shares FROM mi_live_trades WHERE id IN (2979,3123,3139);
SELECT 'after', to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI'), event_type, left(detail::text,140) FROM mi_audit_log WHERE created_at > now()-interval '16 hours' AND (detail::text LIKE '%trade_id=2979%' OR detail::text LIKE '%"trade_id": 2979%') ORDER BY created_at;
