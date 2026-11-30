SET default_transaction_read_only = on;
SELECT p.scan_date, count(*) paths, (SELECT count(*) FROM mi_breakout_v1_list l WHERE l.scan_date=p.scan_date) list_rows FROM mi_breakout_variant_path p GROUP BY 1 ORDER BY 1;
