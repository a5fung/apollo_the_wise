SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_delayed_entry_chain' ORDER BY ordinal_position;
SELECT attempt, count(*), max(created_at) FROM mi_delayed_entry_chain GROUP BY 1 ORDER BY 1;
