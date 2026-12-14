SET default_transaction_read_only = on;
SELECT t.id, t.ticker, t.fire_date, t.entry_price, t.stop_price, t.realized_r_trail, t.outcome_trail, t.stop_hit_date, t.stop_price_075, t.outcome_trail_075, t.realized_r_trail_075, t.stop_width_pct_075 FROM mi_delayed_entry_trigger t WHERE t.id IN (SELECT DISTINCT campaign_trigger_id FROM mi_delayed_entry_chain);
