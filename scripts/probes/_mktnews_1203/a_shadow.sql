SET default_transaction_read_only = on;
SELECT scan_date, ticker, sector, sector_n, board_n, sector_share, sector_confirm, concrete_event, demotion_marker,
       live_quality_last, shadow_tier_last, live_side, rule_last, round(gap_pct_last::numeric,2) gap, live_ep_score, live_tier,
       round(rel_volume::numeric,2) relvol, expct_sched,
       regexp_replace(left(news_summary,600), E'[\\n\\r|]+', ' ', 'g') news,
       regexp_replace(left(claude_analysis,300), E'[\\n\\r|]+', ' ', 'g') why
FROM mi_catalyst_tier_shadow ORDER BY scan_date, ticker;
