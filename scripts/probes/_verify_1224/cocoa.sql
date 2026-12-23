SET default_transaction_read_only = on;
\echo === price tables with futures
SELECT table_name, string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns WHERE table_name ILIKE '%cot%' OR table_name ILIKE '%futures%' GROUP BY 1;
\echo === past no_price_data in audit
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, detail::jsonb->'no_price_data' npd, detail::jsonb->'catch_up'->'no_price_data' cnpd FROM mi_audit_log WHERE event_type IN ('cot_daily','cot_weekly') AND detail ILIKE '%no_price_data%' ORDER BY 1 DESC LIMIT 40;
