SET default_transaction_read_only = on;
SELECT CASE WHEN scan_date < '2026-12-04' THEN 'pre_v5' ELSE 'v5' END era, live_quality_last, count(*) FROM mi_catalyst_tier_shadow WHERE scan_date >= '2026-10-01' AND (news_summary ILIKE '%upgrade%' OR claude_analysis ILIKE '%upgrade%') AND claude_analysis NOT ILIKE '%earnings%' GROUP BY 1,2 ORDER BY 1,2;
