SET default_transaction_read_only = on;
SELECT attempt_no, count(*), max(created_at)::date last FROM mi_delayed_entry_chain GROUP BY 1 ORDER BY 1;
-- attempt-2 rows whose own attempt-1 was a LIVE fire (lag <=1)
SELECT a2.ticker, a2.ep_date, a1.fire_date a1_fire, a1.recorded_lag_sessions a1_lag, a1.outcome a1_out, a1.stop_hit_date a1_stop, a2.fire_date a2_fire, a2.recorded_lag_sessions a2_lag, a2.outcome a2_out, a2.created_at::date
FROM mi_delayed_entry_chain a2 JOIN mi_delayed_entry_chain a1 ON a2.prior_chain_id=a1.id
WHERE a2.attempt_no=2 AND a1.recorded_lag_sessions<=1 ORDER BY a2.created_at;
-- unscoreable where stop touched
SELECT count(*) FILTER (WHERE outcome IS NULL AND stop_hit_date IS NOT NULL) unscoreable_touched, count(*) FILTER (WHERE recorded_lag_sessions<=1 AND attempt_no=1) live_a1 FROM mi_delayed_entry_chain;
