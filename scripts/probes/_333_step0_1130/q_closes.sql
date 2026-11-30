SET default_transaction_read_only = on;
-- #333 STEP-0 daily bars for every population ticker (20 prior sessions for the daily
-- range, the forward window for the outcome). Split rows ride along so an unadjusted
-- split is flagged, never read as a move.
-- Run: psql -A -F '|' -f q_closes.sql > q_closes_out.txt
SELECT c.trade_date,
       c.ticker,
       c.open_price,
       c.high_price,
       c.low_price,
       c.close,
       c.volume,
       s.split_from,
       s.split_to,
       s.adjustment_applied
FROM mi_daily_closes c
LEFT JOIN mi_splits s
       ON s.ticker = c.ticker AND s.execution_date = c.trade_date
WHERE c.trade_date >= DATE '2026-04-15'
  AND c.ticker IN (
      SELECT DISTINCT ticker FROM mi_ep_alerts
      WHERE COALESCE(source, 'live') = 'live' AND alert_date >= DATE '2026-06-01'
  )
ORDER BY c.ticker, c.trade_date;
