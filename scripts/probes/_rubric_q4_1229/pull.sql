SET default_transaction_read_only = on;
-- Quarterly news-grade review. Prereg: docs/analysis/catalyst_rubric_quarterly_prereg_2026-12-28.md. READ-ONLY, one run.
\echo === GRADED
SELECT scan_date, ticker, to_char(first_seen_et AT TIME ZONE 'America/New_York','HH24:MI') AS first_et, to_char(last_seen_et AT TIME ZONE 'America/New_York','HH24:MI') AS last_et,
       live_quality_first, live_quality_last, shadow_tier_first, shadow_tier_last, rule_first, rule_last, live_side, regrade_count,
       expct_sched, expct_combined, expct_beat, demotion_marker, concrete_event, sector_confirm,
       round(gap_pct_first::numeric,2) AS gap_first, round(gap_pct_last::numeric,2) AS gap_last, round(adv_dollar::numeric,0) AS adv_dollar,
       round(rel_volume::numeric,3) AS rel_volume, round(projected_vol_multiple::numeric,2) AS proj_vol, live_ep_score, live_tier, grounded_len, deal_role, deal_status,
       translate(left(COALESCE(claude_analysis,''),400), E'|\n\r', '/  ') AS analysis
  FROM mi_catalyst_tier_shadow WHERE scan_date >= DATE '2026-08-22' ORDER BY scan_date, ticker;
\echo === ALERTS
SELECT id, ticker, alert_date, COALESCE(source,'live') AS source, round(gap_pct::numeric,2) AS gap_pct, ep_score, score_tier, baseline_floor_tier, judge_tier, judge_grade,
       catalyst_quality, catalyst_type, rubric_version, setup_class
  FROM mi_ep_alerts WHERE alert_date >= DATE '2026-08-22' ORDER BY alert_date, ticker, id;
\echo === RUBRIC
SELECT a.id, to_char(a.created_at AT TIME ZONE 'America/New_York','YYYY-MM-DD HH24:MI') AS created_et, a.event_type, a.detail::jsonb->>'ticker' AS ticker,
       a.detail::jsonb->>'alert_date' AS alert_date, a.detail::jsonb->>'from_quality' AS from_quality, a.detail::jsonb->>'reason' AS reason,
       a.detail::jsonb->'rubric'->>'composite_scaled' AS composite, a.detail::jsonb->'rubric'->>'label' AS label,
       translate(COALESCE((a.detail::jsonb->'rubric'->'caps_applied')::text,''), E'|\n\r', '/  ') AS caps,
       translate(COALESCE((a.detail::jsonb->'rubric'->'axes_scored')::text,''), E'|\n\r', '/  ') AS axes,
       a.detail::jsonb->>'q_revenue_yoy_pct' AS rev_yoy, a.detail::jsonb->>'kept_quality' AS kept_quality
  FROM mi_audit_log a
 WHERE a.created_at >= '2026-08-22' AND a.detail LIKE '{%'
   AND a.event_type IN ('catalyst_rubric_passed','catalyst_earnings_revenue_weak_downgrade','catalyst_downgrade_carveout_applied','catalyst_extraction_failed_grade_kept')
 ORDER BY a.id;
\echo === METRICS
SELECT ticker, alert_date, q_revenue_yoy_pct, extraction_quality, (yoy_recovered_json IS NOT NULL) AS recovered FROM mi_ep_catalyst_metrics WHERE alert_date >= DATE '2026-08-22' ORDER BY alert_date, ticker;
\echo === CLOSES
WITH t AS MATERIALIZED (SELECT DISTINCT ticker FROM mi_catalyst_tier_shadow WHERE scan_date >= DATE '2026-08-22' UNION SELECT DISTINCT ticker FROM mi_ep_alerts WHERE alert_date >= DATE '2026-08-22')
SELECT c.trade_date, c.ticker, c.open_price, c.high_price, c.low_price, c.close, c.volume, s.split_from, s.split_to, s.adjustment_applied
  FROM t JOIN mi_daily_closes c ON c.ticker = t.ticker LEFT JOIN mi_splits s ON s.ticker = c.ticker AND s.execution_date = c.trade_date
 WHERE c.trade_date >= DATE '2026-07-01' ORDER BY c.ticker, c.trade_date;
