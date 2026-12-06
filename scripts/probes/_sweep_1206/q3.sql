SET default_transaction_read_only = on;
\pset format unaligned
SELECT metrics->'paper_trades' AS paper_trades FROM mi_system_reviews WHERE review_date='2026-12-06';
SELECT metrics->'paper_trades' AS paper_trades_prev FROM mi_system_reviews WHERE review_date='2026-11-29';
SELECT id,ticker,account_mode,strategy,status,stop_order_id IS NULL AS stop_null,entry_order_id IS NULL AS entry_null,confirmed_at,closed_at,exit_reason FROM mi_live_trades WHERE ticker IN ('SN','CBRS') AND created_at>'2026-11-25' AND status='closed';
SELECT account_mode, count(*) FILTER (WHERE status='closed' AND closed_at>now()-interval '7 days') c7, count(*) FILTER (WHERE status='closed' AND stop_order_id IS NULL) closed_null_stop, count(*) FILTER (WHERE status='closed') closed_all FROM mi_live_trades GROUP BY 1;
