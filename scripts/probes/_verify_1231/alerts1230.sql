SET default_transaction_read_only = on;
-- Two pages of Wed 12-30: "Theme graduation RAN but wrote 0 rows" and "ep_scan ran but mi_ep_alerts got < 1 rows for 3 runs". NOT RUN until his OK.
\echo == G1 graduation per night since 12-01, with the zero-row page
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,220) summary FROM mi_audit_log
 WHERE created_at >= '2026-12-01' AND event_type IN ('shadow_themes_promoted','shadow_promotion_silent_failure','shadow_promotion_failed') ORDER BY id;
\echo == G2 full detail of tonight and the two nights before
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,220) summary, left(detail::text,3500) detail FROM mi_audit_log
 WHERE created_at >= '2026-12-28 20:00+00' AND (event_type IN ('shadow_themes_promoted','shadow_promotion_silent_failure','promote_member_skipped','theme_renamed_for_continuity','theme_canonicalize_blocked_mass_evicted') OR event_type ILIKE 'theme_birth%') ORDER BY id;
\echo == G3 shadow cohorts in the 7-day window (3+ stocks) and any theme row tonight with the same name or the same stocks
WITH c AS (SELECT DISTINCT ON (name) name, tickers, source, run_date FROM mi_theme_candidates_shadow WHERE run_date >= DATE '2026-12-30' - 7 ORDER BY name, run_date DESC)
SELECT c.run_date, c.source, c.name, c.tickers, t.name live_name, t.stage, t.source live_source, t.parent_theme, t.days_active, (t.name = c.name) same_name
  FROM c LEFT JOIN mi_themes t ON t.theme_date = '2026-12-30' AND (t.name = c.name OR (t.tickers @> c.tickers AND t.tickers <@ c.tickers))
 WHERE cardinality(c.tickers) >= 3 ORDER BY c.source, c.run_date DESC, c.name;
\echo == G4 candidates written and themes by source per night
SELECT run_date, source, count(*) n, count(*) FILTER (WHERE cardinality(tickers) >= 3) n3 FROM mi_theme_candidates_shadow WHERE run_date >= '2026-12-14' GROUP BY 1,2 ORDER BY 1,2;
SELECT theme_date, source, count(*) FILTER (WHERE stage <> 'Retired') live, count(*) FILTER (WHERE stage = 'Retired') retired FROM mi_themes WHERE theme_date >= '2026-12-14' GROUP BY 1,2 ORDER BY 1,2;
\echo == E1 EP alerts per day since 11-02 and earlier no-alert pages
SELECT alert_date, count(*) n, string_agg(ticker || ' ' || score_tier, ', ' ORDER BY ticker) names FROM mi_ep_alerts WHERE alert_date >= '2026-11-02' GROUP BY 1 ORDER BY 1;
SELECT created_at AT TIME ZONE 'America/New_York' et, left(summary,200) summary FROM mi_audit_log WHERE event_type = 'health_job_liveness_flagged' AND created_at >= '2026-10-01' ORDER BY id;
\echo == E2 EP scan rows per day, by the last stage that turned them away
SELECT scan_date, count(*) scan_rows, count(DISTINCT ticker) names, count(DISTINCT scan_time_et) scans, min(scan_time_et) AT TIME ZONE 'America/New_York' a, max(scan_time_et) AT TIME ZONE 'America/New_York' b FROM mi_ep_scan_log WHERE scan_date >= '2026-12-16' GROUP BY 1 ORDER BY 1;
SELECT scan_date, coalesce(reject_stage,'-') stage, count(DISTINCT ticker) names, count(*) FILTER (WHERE ep_score IS NOT NULL) scored_rows FROM mi_ep_scan_log WHERE scan_date >= '2026-12-21' GROUP BY 1,2 ORDER BY 1,3 DESC;
\echo == E3 the names that got furthest on 12-28..12-30
SELECT DISTINCT ON (scan_date, ticker) scan_date, ticker, scan_time_et AT TIME ZONE 'America/New_York' et, round(gap_pct::numeric,1) gap, reject_stage, left(filter_reason,140) why, round(ep_score::numeric,1) score, round(ep_bar::numeric,1) bar, score_tier, llm_catalyst_quality, round((quality_adv_dollar/1e6)::numeric,1) adv_m
  FROM mi_ep_scan_log WHERE scan_date >= '2026-12-28' AND ep_score IS NOT NULL ORDER BY scan_date, ticker, scan_time_et DESC;
\echo == E4 every stock that opened 8%+ higher with $20m+ traded and price $5+, and what the scan last said (independent of the scan)
WITH d AS (SELECT trade_date, ticker, open_price, close, volume, lag(close) OVER (PARTITION BY ticker ORDER BY trade_date) pc FROM mi_daily_closes WHERE trade_date >= '2026-12-22'),
     g AS (SELECT * FROM d WHERE trade_date >= '2026-12-28' AND pc > 0 AND open_price / pc >= 1.08 AND close >= 5 AND close * volume >= 2e7)
SELECT g.trade_date, g.ticker, round((100*(g.open_price/g.pc-1))::numeric,1) gap, round((100*(g.close/g.pc-1))::numeric,1) day_pct, round((g.close*g.volume/1e6)::numeric) usd_m, s.n, s.reject_stage, left(s.filter_reason,140) why, round(s.ep_score::numeric,1) score, s.llm_catalyst_quality
  FROM g LEFT JOIN LATERAL (SELECT count(*) OVER () n, reject_stage, filter_reason, ep_score, llm_catalyst_quality FROM mi_ep_scan_log l WHERE l.scan_date = g.trade_date AND l.ticker = g.ticker ORDER BY scan_time_et DESC NULLS LAST LIMIT 1) s ON true
 ORDER BY 1, 3 DESC;
\echo == E5 EP errors, failures and judge decisions since 12-28
SELECT created_at::date d, event_type, count(*) n, left(min(summary),200) example FROM mi_audit_log WHERE created_at >= '2026-12-28 05:00+00' AND (event_type ILIKE 'ep\_%' OR event_type ILIKE 'api_failure%' OR event_type ILIKE '%ep_grade%') GROUP BY 1,2 ORDER BY 1,3 DESC;
SELECT job_id, status, count(*) n, max(left(error_message,160)) err FROM mi_job_runs WHERE job_id IN ('ep_scan','nightly_data_pull','theme_synthesis') AND started_at >= '2026-12-28 05:00+00' GROUP BY 1,2 ORDER BY 1,2;
