SET default_transaction_read_only = on;
\echo == sizing row 11-30
SELECT created_at AT TIME ZONE 'America/New_York', summary FROM mi_audit_log WHERE event_type LIKE 'sizing%' AND created_at > '2026-11-25 21:16-05';
\echo == flag stages by scan_date
SELECT scan_date, stage, count(*) FROM mi_flag_candidates WHERE scan_date >= '2026-11-27' GROUP BY 1,2 ORDER BY 1,2;
