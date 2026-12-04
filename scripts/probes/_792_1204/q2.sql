SET default_transaction_read_only = on;
SELECT CASE WHEN detail LIKE '{%' THEN detail::jsonb->>'grade_prompt_version' END AS ver, count(*) FROM mi_audit_log
 WHERE event_type='ep_grade_decision' AND created_at >= '2026-12-04 00:00-05' GROUP BY 1;
SELECT created_at, summary FROM mi_audit_log WHERE event_type='mna_grade_restored_signed_target' AND created_at >= '2026-12-03 21:00-05';
SELECT summary FROM mi_audit_log WHERE event_type='ep_grade_decision' AND created_at >= '2026-12-04 00:00-05' AND summary ILIKE 'S:%' LIMIT 3;
