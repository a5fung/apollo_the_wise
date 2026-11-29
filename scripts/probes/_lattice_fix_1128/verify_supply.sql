SET default_transaction_read_only = on;
-- #736 trigger (b) supply query (_lattice_supply_read), run for the 2026-11-27 evening, real
-- parameters: $1=2026-10-12 (span_start - 10d warm-up) $2=2026-11-27 $3=2026-10-22 $4=5.0
-- $5=50000 $6=10.0 $7={CS,ADRC} $8='SPY'.
-- EXPECT: parses; 2026-11-23 market_gap_pct ~5.00 (SPY), supply 524, supply_common_stock 244;
-- 2026-11-27 supply 43, supply_common_stock 12; no 2026-11-26 row (holiday).
WITH b AS (
    SELECT trade_date, ticker, open_price,
           lag(close)  OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_close,
           lag(volume) OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_volume
    FROM mi_daily_closes
    WHERE trade_date >= DATE '2026-10-12' AND trade_date <= DATE '2026-11-27'
)
SELECT trade_date,
       count(*) FILTER (WHERE open_price IS NOT NULL) AS rows_with_open,
       count(*) FILTER (
           WHERE open_price IS NOT NULL
             AND prev_close >= 5.0
             AND prev_volume >= 50000
             AND (open_price - prev_close) / NULLIF(prev_close, 0) * 100.0 >= 10.0
       ) AS supply,
       count(*) FILTER (
           WHERE open_price IS NOT NULL
             AND prev_close >= 5.0
             AND prev_volume >= 50000
             AND (open_price - prev_close) / NULLIF(prev_close, 0) * 100.0 >= 10.0
             AND s.security_type = ANY(ARRAY['CS','ADRC']::text[])
       ) AS supply_common_stock,
       max((open_price - prev_close) / NULLIF(prev_close, 0) * 100.0)
           FILTER (WHERE b.ticker = 'SPY') AS market_gap_pct
FROM b
LEFT JOIN mi_security_types s ON s.ticker = b.ticker
WHERE trade_date >= DATE '2026-10-22'
GROUP BY trade_date
ORDER BY trade_date;
