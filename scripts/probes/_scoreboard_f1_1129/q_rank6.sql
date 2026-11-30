SET default_transaction_read_only = on;
SELECT t.alert_date, t.ticker, t.status, t.account_mode,
  (SELECT l.list_rank FROM mi_breakout_v1_list l WHERE l.ticker=t.ticker AND l.scan_date < t.alert_date ORDER BY l.scan_date DESC LIMIT 1) list_rank
 FROM mi_live_trades t WHERE t.signal_type ILIKE '%breakout%' AND t.created_at > now() - interval '21 days' AND t.status <> 'skipped' ORDER BY 1 DESC LIMIT 30;
