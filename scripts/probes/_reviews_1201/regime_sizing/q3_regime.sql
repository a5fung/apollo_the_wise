SET default_transaction_read_only = on;
SELECT regime_date, regime FROM mi_market_regime WHERE regime_date >= '2026-08-01' ORDER BY 1;
