SET default_transaction_read_only = on;
SELECT COUNT(*) + 10 * (CURRENT_DATE >= DATE '2027-06-30')::int
  FROM (SELECT ticker, scan_date, MAX(prev_close) pc
          FROM mi_ep_scan_log
         WHERE filter_reason ILIKE 'EP cooldown%' AND scan_date >= DATE '2026-10-22'
         GROUP BY ticker, scan_date) b
 WHERE b.pc > 1.25 * (SELECT d.close FROM mi_daily_closes d
                       WHERE d.ticker = b.ticker AND d.trade_date < b.scan_date
                       ORDER BY d.trade_date DESC OFFSET 49 LIMIT 1)
   AND EXISTS (SELECT 1 FROM mi_daily_closes d
                WHERE d.ticker = b.ticker AND d.trade_date > b.scan_date
                ORDER BY d.trade_date OFFSET 19 LIMIT 1);
SELECT COUNT(*) AS no_maturity_and_from_april FROM (SELECT ticker, scan_date, MAX(prev_close) pc FROM mi_ep_scan_log WHERE filter_reason ILIKE 'EP cooldown%' GROUP BY 1,2) b WHERE b.pc > 1.25*(SELECT d.close FROM mi_daily_closes d WHERE d.ticker=b.ticker AND d.trade_date<b.scan_date ORDER BY d.trade_date DESC OFFSET 49 LIMIT 1) AND EXISTS (SELECT 1 FROM mi_daily_closes d WHERE d.ticker=b.ticker AND d.trade_date>b.scan_date ORDER BY d.trade_date OFFSET 19 LIMIT 1);
