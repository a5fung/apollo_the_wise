SET default_transaction_read_only = on;
\echo == audit cols
SELECT column_name FROM information_schema.columns WHERE table_name='mi_audit_log';
\echo == 734 orb_duplicate since deploy
SELECT created_at AT TIME ZONE 'America/New_York', left(detail::text,200) FROM mi_audit_log WHERE event_type='orb_duplicate' AND created_at > '2026-11-25 21:16-05' ORDER BY created_at;
\echo == 734 sizing rows since deploy
SELECT created_at AT TIME ZONE 'America/New_York', event_type, left(detail::text,140) FROM mi_audit_log WHERE event_type LIKE 'sizing%' AND created_at > '2026-11-25 21:16-05' ORDER BY created_at;
\echo == 738 flag scan states 11-30..12-01
SELECT column_name FROM information_schema.columns WHERE table_name ILIKE '%flag%' AND column_name IN ('state','stage','scan_date','ticker') ORDER BY table_name;
SELECT table_name FROM information_schema.tables WHERE table_name ILIKE '%flag%';
