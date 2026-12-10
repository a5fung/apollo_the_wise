SET default_transaction_read_only = on;
SELECT 'ver', (created_at AT TIME ZONE 'America/New_York')::date, detail::json->>'grade_prompt_version' v, count(*) FROM mi_audit_log WHERE event_type='ep_grade_decision' AND created_at > '2026-12-10' GROUP BY 2,3 ORDER BY 2;
SELECT 'guard', event_type, count(*) FROM mi_audit_log WHERE event_type LIKE 'mna_grade_restored%' AND created_at > '2026-12-10' GROUP BY 2;
SELECT 'row', s.scan_date, s.ticker, s.gap_pct_last, s.live_quality_last, a.detail::json->>'judge_grade' grade, left(a.detail::json->>'judge_grade_reason',150) reason
FROM mi_catalyst_tier_shadow s
LEFT JOIN LATERAL (SELECT detail FROM mi_audit_log WHERE event_type='ep_grade_decision' AND summary LIKE '%'||s.ticker||'%' AND (created_at AT TIME ZONE 'America/New_York')::date=s.scan_date ORDER BY created_at DESC LIMIT 1) a ON true
WHERE s.scan_date = '2026-12-10' ORDER BY s.scan_date, s.live_quality_last, s.ticker;
SELECT 'base', live_quality_last, count(*) FROM mi_catalyst_tier_shadow WHERE scan_date BETWEEN '2026-12-04' AND '2026-12-09' GROUP BY 2;
SELECT 'why', ticker, live_quality_last, left(claude_analysis,260) FROM mi_catalyst_tier_shadow WHERE scan_date='2026-12-10' AND live_quality_last='strong';
