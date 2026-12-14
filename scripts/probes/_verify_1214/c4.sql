SET default_transaction_read_only = on;
SELECT id, ticker, rung, chain_version, chain_next, resolution FROM mi_delayed_entry_chain WHERE id IN (81,166,165,168);
SELECT chain_next, count(*) FROM mi_delayed_entry_chain GROUP BY 1;
SELECT count(*) unscoreable_touched FROM mi_delayed_entry_chain WHERE (outcome='unscoreable' OR chain_next='unscoreable' OR resolution ILIKE '%unscor%') AND (stop_hit_date IS NOT NULL OR derived_touch);
