SET default_transaction_read_only = on;
SELECT to_regclass('mi_delayed_entry_chain') AS tbl;
SELECT COUNT(*) FROM mi_delayed_entry_chain;
