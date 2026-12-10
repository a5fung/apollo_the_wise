SET default_transaction_read_only = on;
SELECT scan_date, ticker, live_quality_first, live_quality_last, concrete_event, left(news_summary,140) news, left(claude_analysis,260) ca FROM mi_catalyst_tier_shadow WHERE scan_date BETWEEN '2026-12-07' AND '2026-12-09' AND (live_quality_last='strong' OR ticker IN ('MGY','SWBI')) ORDER BY 1,2;
