SET default_transaction_read_only = on;
SELECT id, ticker, entry_shares, remaining_shares FROM mi_live_trades WHERE id IN (785,788);
