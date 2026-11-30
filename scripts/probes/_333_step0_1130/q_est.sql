SET default_transaction_read_only = on;
-- #333 STEP-0 estimates: EVERY stored row, raw. The honest window (valid_from_date <=
-- alert_date AND as_of_date >= alert_date, earliest read per (period_type, period_end_date,
-- source)) and the n_analysts < 3 rule are applied in analyze.py, never here, so the read
-- rule lives in one tested place. Run: psql -A -F '|' -f q_est.sql > q_est_out.txt
SELECT ticker,
       as_of_date,
       anchor_filing_date,
       valid_from_date,
       period_type,
       period_end_date,
       revenue_avg,
       revenue_high,
       revenue_low,
       num_analysts_revenue,
       analyst_count_available,
       source,
       recorder_version,
       period_label_method
FROM mi_analyst_estimates
ORDER BY ticker, period_type, period_end_date, source, as_of_date;
