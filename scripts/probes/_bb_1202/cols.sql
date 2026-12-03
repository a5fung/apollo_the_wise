SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name = 'mi_live_trades' AND (column_name ILIKE '%strat%' OR column_name ILIKE '%signal%' OR column_name ILIKE '%mode%' OR column_name ILIKE '%setup%') ORDER BY 1;
