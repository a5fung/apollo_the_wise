SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_catalyst_tier_shadow' ORDER BY ordinal_position;
SELECT event_type, count(*), max(created_at) FROM mi_audit_log WHERE event_type LIKE 'mna_grade_restored%' AND created_at > now()-interval '2 days' GROUP BY 1;
