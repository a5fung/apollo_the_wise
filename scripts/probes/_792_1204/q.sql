SET default_transaction_read_only = on;
SELECT details::jsonb->>'grade_prompt_version' AS ver, count(*) FROM mi_audit_log
 WHERE event_type='ep_grade_decision' AND created_at >= '2026-12-04 00:00-05' GROUP BY 1;
SELECT ticker, live_quality_first, live_quality_last, shadow_tier_last, sector FROM mi_catalyst_tier_shadow WHERE scan_date='2026-12-04' ORDER BY ticker;
SELECT created_at, details FROM mi_audit_log WHERE event_type='mna_grade_restored_signed_target' AND created_at >= '2026-12-03 21:00-05';
