SET default_transaction_read_only = on;
\echo === TRADE
SELECT id, ticker, account_mode, status, qty, entry_price, stop_price, stop_order_id, closed_at AT TIME ZONE 'America/New_York' AS closed_et, exit_price, exit_reason FROM mi_live_trades WHERE id=2355;
\echo === AUDIT for QLYS since 15:00 ET
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary,300) FROM mi_audit_log
WHERE created_at > (timestamp '2026-12-07 15:00' AT TIME ZONE 'America/New_York') AND (summary ILIKE '%QLYS%' OR detail::text ILIKE '%"QLYS"%') ORDER BY created_at;
