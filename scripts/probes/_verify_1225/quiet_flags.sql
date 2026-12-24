SET default_transaction_read_only = on;
\echo == flags the break scan could watch, per scan night since 11-20
SELECT scan_date, count(*) scanned, count(*) FILTER (WHERE stage IN ('TIGHTENING','COILED','TRIGGERED')) watchable, string_agg(ticker||':'||stage, ',') FILTER (WHERE stage IN ('TIGHTENING','COILED','TRIGGERED')) names FROM mi_flag_candidates WHERE scan_date >= '2026-11-20' GROUP BY 1 ORDER BY 1;
\echo == each watchable flag against the NEXT session: did it trade over the base high, and on how much volume
WITH s AS (SELECT DISTINCT trade_date d FROM mi_daily_closes WHERE trade_date >= '2026-11-20'),
f AS (SELECT c.*, (SELECT min(d) FROM s WHERE d > c.scan_date) nxt FROM mi_flag_candidates c WHERE scan_date >= '2026-11-20' AND stage IN ('TIGHTENING','COILED','TRIGGERED') AND base_high > 0)
SELECT f.scan_date, f.ticker, f.stage, round(f.base_high::numeric,2) base_high, f.nxt, dc.high_price, dc.close, dc.volume,
 (SELECT round(percentile_cont(0.5) WITHIN GROUP (ORDER BY volume)) FROM (SELECT volume FROM mi_daily_closes x WHERE x.ticker=f.ticker AND x.trade_date < f.nxt AND x.volume > 0 ORDER BY x.trade_date DESC LIMIT 20) v) adv20,
 EXISTS (SELECT 1 FROM mi_flag_breaks b WHERE b.ticker=f.ticker AND b.break_date=f.nxt) recorded
FROM f LEFT JOIN mi_daily_closes dc ON dc.ticker=f.ticker AND dc.trade_date=f.nxt ORDER BY 1,2;
\echo == did the scan run
SELECT job_id, status, count(*), max(started_at AT TIME ZONE 'America/New_York'), count(DISTINCT (started_at AT TIME ZONE 'America/New_York')::date) days FROM mi_job_runs WHERE job_id ILIKE '%flag%' AND started_at >= '2026-11-25' GROUP BY 1,2 ORDER BY 1;
