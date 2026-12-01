SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_live_trades' AND (column_name ILIKE '%partial%' OR column_name ILIKE '%exit%' OR column_name ILIKE '%pp%') ORDER BY 1;
SELECT event_type, count(*), min(created_at)::date, max(created_at)::date FROM mi_audit_log WHERE event_type ILIKE 'breakout_pp%' OR event_type ILIKE 'breakout%partial%' OR event_type ILIKE 'breakout%third%' GROUP BY 1 ORDER BY 1;
