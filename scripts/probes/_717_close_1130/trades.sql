SET default_transaction_read_only = on;
SELECT t.id, t.ticker, t.status, t.entry_price, t.stop_price, t.partial_taken, t.created_at::date, t.closed_at::date, t.exits::text, t.breakout_day0_pp::text
FROM mi_live_trades t WHERE t.exit_rule='breakout_pp' AND t.account_mode='paper' AND (t.partial_taken OR t.id IN (SELECT (detail::jsonb->>'trade_id')::int FROM mi_audit_log WHERE event_type IN ('breakout_pp_stop_to_fill_after_third','breakout_pp_stall_cut'))) ORDER BY t.id;
SELECT created_at, event_type, detail FROM mi_audit_log WHERE event_type IN ('breakout_pp_stop_to_fill_after_third','breakout_pp_stall_cut') ORDER BY created_at;
