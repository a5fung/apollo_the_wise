SET default_transaction_read_only = on;
SELECT table_name, column_name FROM information_schema.columns WHERE column_name IN ('industry','sector','gics_industry','sub_industry') AND table_schema='public' ORDER BY 1;
