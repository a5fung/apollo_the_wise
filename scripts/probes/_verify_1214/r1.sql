SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_delayed_entry_trigger' AND (column_name ILIKE '%075%' OR column_name IN ('id','ticker','fire_date','entry_price','stop_price','realized_r_trail','outcome_trail','stop_hit_date','rung','reentry_shape','recorded_lag_sessions','ep_adr20_dollar')) ORDER BY ordinal_position;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_daily_closes' ORDER BY ordinal_position;
