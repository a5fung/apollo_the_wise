SET default_transaction_read_only = on;
SELECT id, account_mode, ticker, status, entry_price, stop_price, shares, stop_order_id, entry_time AT TIME ZONE 'America/New_York', exit_time AT TIME ZONE 'America/New_York', exit_reason FROM mi_live_trades WHERE id=3123;
SELECT id, event_type, created_at AT TIME ZONE 'America/New_York' AS et, left(summary,250), left(detail::text,400)
FROM mi_audit_log WHERE (detail::text LIKE '%3123%' OR summary LIKE '%ARQT%')
  AND created_at BETWEEN '2026-12-09 14:00-05' AND '2026-12-10 12:00-05' ORDER BY created_at;
