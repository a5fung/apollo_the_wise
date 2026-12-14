SET default_transaction_read_only = on;
SELECT id, attempt_no, ticker, stop_mult, chain_arm, reentry_shape, prior_chain_id, fire_date, stop_hit_date, outcome, realized_r, day0_minutes_fetched FROM mi_delayed_entry_chain WHERE ticker IN ('IONQ','NAVN') AND ep_date>='2026-12-03' ORDER BY ticker, attempt_no;
