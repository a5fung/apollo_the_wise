SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_ep_scan_log' AND column_name ILIKE ANY (ARRAY['%score%','%reject%','%reason%','%pass%']);
SELECT scan_date, count(*) n, count(ep_score) scored, max(ep_score) mx, count(*) FILTER (WHERE ep_score >= 40) ge40 FROM mi_ep_scan_log WHERE scan_date >= '2026-11-16' GROUP BY 1 ORDER BY 1;
