SET default_transaction_read_only = on;
SELECT market, report_date, comm, lspec, sspec, setup, close_setup FROM mi_cot_index_weekly WHERE report_date >= '2026-12-14' ORDER BY 1,2;
