SET default_transaction_read_only = on;
\echo === lag<=1 rows
SELECT id, ticker, ep_date, attempt_no, fire_date, recorded_lag_sessions, outcome, stop_hit_date, prior_chain_id FROM mi_delayed_entry_chain WHERE recorded_lag_sessions<=1 ORDER BY attempt_no;
\echo === attempt2 vs incumbent trigger stop: fired on/before trigger stop_hit_date or trigger not stopped
SELECT count(*) total2,
 count(*) FILTER (WHERE c.fire_date <= t.stop_hit_date OR t.outcome IS DISTINCT FROM 'stop') own_armed
FROM mi_delayed_entry_chain c JOIN mi_delayed_entry_trigger t ON t.id=c.campaign_trigger_id WHERE c.attempt_no=2;
\echo === unscoreable with touch
SELECT count(*) FROM mi_delayed_entry_chain WHERE outcome ILIKE '%unscoreable%' AND day0_minutes_fetched IS NOT TRUE AND day_low <= stop_price;
