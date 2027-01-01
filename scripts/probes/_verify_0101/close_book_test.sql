SET default_transaction_read_only = on;
-- The seven reads of agents/market_intelligence/close_book.py, on the last session day, counts only.
\echo == T1 trade update run
SELECT status, rows_written IS NOT NULL AS has_count FROM mi_job_runs WHERE job_id='live_position_update' AND started_at >= '2026-12-31 00:00 America/New_York'::timestamptz AND started_at < '2027-01-01 00:00 America/New_York'::timestamptz ORDER BY started_at DESC LIMIT 1;
\echo == T2 totals by book
SELECT account_mode, COUNT(*) FILTER (WHERE status NOT IN ('skipped','cancelled','order_failed')) AS total, COUNT(*) FILTER (WHERE status='closed' AND total_pnl > 0) AS winners, COUNT(*) FILTER (WHERE status='closed' AND total_pnl <= 0) AS losers, COALESCE(SUM(total_pnl) FILTER (WHERE status='closed'),0) IS NOT NULL AS pnl_ok FROM mi_live_trades GROUP BY 1;
\echo == T3 open rows
SELECT account_mode, count(*) AS n, count(entry_price) AS with_entry, count(stop_price) AS with_stop, count(hold_days) AS with_days, count(partial_taken) AS with_partial FROM mi_live_trades WHERE status='filled' AND remaining_shares > 0 GROUP BY 1;
\echo == T4 closes, entries, skips on 12-31
SELECT (SELECT count(*) FROM mi_live_trades WHERE status='closed' AND (closed_at AT TIME ZONE 'America/New_York')::date = DATE '2026-12-31') AS closes, (SELECT count(entry_shares) FROM mi_live_trades WHERE alert_date = DATE '2026-12-31' AND status IN ('filled','order_placed')) AS entries, (SELECT count(skip_reason) FROM mi_live_trades WHERE alert_date = DATE '2026-12-31' AND status IN ('skipped','cancelled','order_failed')) AS skips;
\echo == T5 account snapshot dates
SELECT DISTINCT ON (account_mode) account_mode, snapshot_date, equity IS NOT NULL AS ok FROM mi_account_equity_snapshots WHERE snapshot_date <= DATE '2026-12-31' ORDER BY account_mode, snapshot_date DESC;
\echo == T6 last minute bar for each open position
SELECT t.account_mode, count(*) AS open_rows, count(b.bar_time) AS with_bar, min(b.bar_time AT TIME ZONE 'America/New_York') AS oldest_bar FROM mi_live_trades t LEFT JOIN LATERAL (SELECT bar_time FROM mi_intraday_bars WHERE ticker=t.ticker AND bar_time >= '2026-12-31 09:30 America/New_York'::timestamptz AND bar_time < '2026-12-31 16:00 America/New_York'::timestamptz ORDER BY bar_time DESC LIMIT 1) b ON true WHERE t.status='filled' AND t.remaining_shares > 0 GROUP BY 1;
\echo == T7 concentration rows
SELECT count(*), max((created_at AT TIME ZONE 'America/New_York')::date) FROM mi_audit_log WHERE event_type='book_concentration_snapshot' AND created_at >= '2026-12-14'::timestamptz;
