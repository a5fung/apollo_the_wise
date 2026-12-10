SET default_transaction_read_only = on;
SELECT 'path', ticker, status, daily_n, (minutes IS NOT NULL) has_min, to_char(updated_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') FROM mi_htf_variant_path ORDER BY updated_at DESC LIMIT 5;
SELECT 'audit', to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI'), event_type, left(detail::text,200) FROM mi_audit_log WHERE event_type LIKE 'htf_variant%' AND created_at > now()-interval '20 hours';
SELECT 'flag', scan_date, ticker, stage FROM mi_flag_candidates WHERE stage IN ('TIGHTENING','COILED') AND scan_date >= '2026-12-08';
