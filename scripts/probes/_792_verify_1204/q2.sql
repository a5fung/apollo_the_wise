SET default_transaction_read_only = on;
SELECT detail::json->>'grade_prompt_version' v, count(*) FROM mi_audit_log WHERE event_type='ep_grade_decision' AND (created_at AT TIME ZONE 'America/New_York')::date='2026-12-04' GROUP BY 1;
SELECT s.ticker, s.gap_pct_last, s.live_quality_last, s.sector, a.detail::json->>'judge_grade' grade, left(a.detail::json->>'judge_grade_reason',160) reason
FROM mi_catalyst_tier_shadow s
LEFT JOIN LATERAL (SELECT detail FROM mi_audit_log WHERE event_type='ep_grade_decision' AND summary LIKE '%'||s.ticker||'%' AND (created_at AT TIME ZONE 'America/New_York')::date='2026-12-04' ORDER BY created_at DESC LIMIT 1) a ON true
WHERE s.scan_date='2026-12-04' ORDER BY s.live_quality_last, s.ticker;
