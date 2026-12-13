SET default_transaction_read_only = on;
SELECT status, entry_shares, remaining_shares, stop_price, exit_rule, left(exits::text,300) FROM mi_live_trades WHERE id=3123;
SELECT * FROM mi_live_orders WHERE trade_id=3123 ORDER BY 1;
SELECT id, event_type, created_at AT TIME ZONE 'America/New_York', left(summary,250), left(detail::text,300) FROM mi_audit_log WHERE (detail::text LIKE '%1dc5bf04%' OR summary LIKE '%1dc5bf04%') ORDER BY created_at;
