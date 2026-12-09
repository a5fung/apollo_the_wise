SET default_transaction_read_only = on;
SELECT scan_date, stage, count(*), count(*) FILTER (WHERE pivot_high_date IS NOT NULL) with_pivot
  FROM mi_flag_candidates WHERE scan_date >= DATE '2026-11-25' GROUP BY 1,2 ORDER BY 1,2;
SELECT max(scan_date) last_tight FROM mi_flag_candidates WHERE stage IN ('TIGHTENING','COILED');
SELECT date_trunc('month', scan_date)::date m, count(*) FROM mi_flag_candidates WHERE stage IN ('TIGHTENING','COILED') AND scan_date > DATE '2026-06-01' GROUP BY 1 ORDER BY 1;
