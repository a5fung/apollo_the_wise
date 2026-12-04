SET default_transaction_read_only = on;
SELECT t.ticker, t.fire_date, t.realized_r_trail, t.realized_r_trail_075, t.realized_r_trail_100, t.stop_width_pct, t.stop_width_pct_075, t.stop_width_pct_100, t.in_active_theme
FROM mi_delayed_entry_trigger t
WHERE t.rung='ep_low_reclaim' AND t.reentry_shape='first' AND t.fire_date >= DATE '2026-09-02'
  AND t.realized_r_trail IS NOT NULL AND t.realized_r_trail_075 IS NOT NULL AND t.realized_r_trail_100 IS NOT NULL
  AND (SELECT COUNT(*) FROM mi_daily_closes d WHERE d.ticker='SPY' AND d.trade_date > t.fire_date) >= 20
ORDER BY t.fire_date, t.ticker;
