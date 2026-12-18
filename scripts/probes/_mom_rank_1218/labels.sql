SET default_transaction_read_only = on;
SELECT ticker, industry FROM mi_ticker_overrides WHERE btrim(COALESCE(industry,'')) <> '';
