SET default_transaction_read_only = on;
SELECT t.id,t.ticker,t.ep_date,t.fire_date,t.entry_price,t.stop_price,t.stop_price_025,t.stop_price_075,t.adr20_pct,t.day_low,t.day_close,
 t.outcome_trail,t.realized_r_trail,t.realized_r,t.outcome_trail_025,t.realized_r_trail_025,t.realized_r_025,t.outcome_trail_075,t.realized_r_trail_075,t.realized_r_075,
 t.day0_resolved,t.settled_at,t.settled_at_025,
 (SELECT COUNT(*) FROM mi_daily_closes d WHERE d.ticker='SPY' AND d.trade_date>t.fire_date) spy_after
FROM mi_delayed_entry_trigger t
WHERE t.rung='ep_low_reclaim' AND t.reentry_shape='first' AND t.fire_date>=DATE '2026-09-02'
ORDER BY t.fire_date,t.ticker;
