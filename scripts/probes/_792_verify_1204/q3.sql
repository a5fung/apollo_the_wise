SET default_transaction_read_only = on;
SELECT ticker, live_quality_first, live_quality_last, shadow_tier_last, rule_last, expct_combined, expct_beat, demotion_marker, concrete_event, left(news_summary,120) news, left(claude_analysis,200) ca
FROM mi_catalyst_tier_shadow WHERE scan_date='2026-12-04' AND ticker IN ('DOCU','PD','ATRC','TTD','SWBI','S') ORDER BY ticker;
SELECT live_quality_last, count(*) FROM mi_catalyst_tier_shadow WHERE scan_date BETWEEN '2026-11-20' AND '2026-12-03' GROUP BY 1;
