SET default_transaction_read_only = on;
-- cooldown_admission_unassumed (2026-11-27) second read. NOT RUN: prepared for the orchestrator.
-- Run:  ssh apollo@87.99.134.162 'docker exec -i apollo-postgres psql -U apollo -d apollo -A -F "|"' \
--         < q2_factors_control.sql > q2_factors_control.out
-- Feeds the cells docs/analysis/cooldown_admission_review_2026-11-27.md marks "pending q2".

-- (a) regime table shape + one row per cooldown scan_date (regime is a required review factor)
-- column names are not confirmed by q0, so dump the columns + the whole table (join locally)
SELECT column_name, data_type FROM information_schema.columns
 WHERE table_name = 'mi_market_regime' ORDER BY ordinal_position;
SELECT * FROM mi_market_regime ORDER BY 1;

-- (b) candidate-day fields q1 did not pull (catalyst read, score, 3-month change, float, ATR)
SELECT ticker, scan_date,
       MAX(catalyst_quality) cq, MAX(llm_catalyst_quality) llm_cq, MAX(score_tier) score_tier,
       MAX(ep_score) ep_score, MAX(prior_3m_change) prior_3m, MAX(float_shares) float_sh,
       MAX(atr_pct) atr_pct, BOOL_OR(in_active_theme) in_theme, MAX(quality_adv_dollar) adv_usd
  FROM mi_ep_scan_log WHERE filter_reason ILIKE 'EP cooldown%'
 GROUP BY ticker, scan_date ORDER BY scan_date, ticker;

-- (c) what armed the 54 blocks with no LIVE prior alert: any-source alerts in the 60-day window
SELECT s.ticker, s.scan_date, a.alert_date, a.source, a.score_tier
  FROM (SELECT DISTINCT ticker, scan_date FROM mi_ep_scan_log WHERE filter_reason ILIKE 'EP cooldown%') s
  JOIN mi_ep_alerts a ON a.ticker = s.ticker AND a.alert_date < s.scan_date AND a.alert_date >= s.scan_date - 60
 WHERE NOT EXISTS (SELECT 1 FROM mi_ep_alerts b WHERE b.ticker = s.ticker AND b.alert_date < s.scan_date
                     AND b.alert_date >= s.scan_date - 60 AND COALESCE(b.source,'live') = 'live')
 ORDER BY s.scan_date, s.ticker, a.alert_date;

-- (d) close on the prior-alert date (run SINCE the prior alert = the review's "still extended" axis),
--     day-0 low (a stop proxy), SPY + QQQ day-0 open and +20-session close (market-adjusted r20)
WITH cd AS (SELECT DISTINCT ticker, scan_date FROM mi_ep_scan_log WHERE filter_reason ILIKE 'EP cooldown%'),
pa AS (SELECT cd.ticker, cd.scan_date,
              (SELECT MAX(a.alert_date) FROM mi_ep_alerts a WHERE a.ticker=cd.ticker AND a.alert_date<cd.scan_date
                 AND a.alert_date>=cd.scan_date-60 AND COALESCE(a.source,'live')='live') prior_alert FROM cd)
SELECT pa.ticker, pa.scan_date, pa.prior_alert,
       (SELECT close FROM mi_daily_closes d WHERE d.ticker=pa.ticker AND d.trade_date=pa.prior_alert) c_prior_alert,
       (SELECT low_price FROM mi_daily_closes d WHERE d.ticker=pa.ticker AND d.trade_date=pa.scan_date) l0,
       (SELECT open_price FROM mi_daily_closes d WHERE d.ticker=m.t AND d.trade_date=pa.scan_date) mkt_o0,
       (SELECT close FROM mi_daily_closes d WHERE d.ticker=m.t AND d.trade_date>pa.scan_date ORDER BY d.trade_date OFFSET 19 LIMIT 1) mkt_c20,
       m.t mkt
  FROM pa CROSS JOIN (VALUES ('SPY'),('QQQ')) m(t)
 ORDER BY pa.scan_date, pa.ticker, m.t;

-- (e) CONTROL: every LIVE EP alert in the same window with the same forward columns as q1.
--     Tests whether low 50-session run-up separates ALL gappers (a generic EP trait, not a
--     cooldown-admission rule) or only the cooldown-suppressed ones.
SELECT a.ticker, a.alert_date, a.gap_pct, a.score_tier, a.catalyst_quality,
       (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=a.ticker AND d.trade_date<a.alert_date ORDER BY d.trade_date DESC LIMIT 1) prev_close,
       (SELECT d.open_price FROM mi_daily_closes d WHERE d.ticker=a.ticker AND d.trade_date=a.alert_date) o0,
       (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=a.ticker AND d.trade_date>a.alert_date ORDER BY d.trade_date OFFSET 4 LIMIT 1) c5,
       (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=a.ticker AND d.trade_date>a.alert_date ORDER BY d.trade_date OFFSET 19 LIMIT 1) c20,
       (SELECT MAX(x.high_price) FROM (SELECT high_price FROM mi_daily_closes d WHERE d.ticker=a.ticker AND d.trade_date>=a.alert_date ORDER BY d.trade_date LIMIT 20) x) hi20,
       (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=a.ticker AND d.trade_date<a.alert_date ORDER BY d.trade_date DESC OFFSET 49 LIMIT 1) c_50ago
  FROM mi_ep_alerts a
 WHERE COALESCE(a.source,'live')='live' AND a.alert_date BETWEEN DATE '2026-04-20' AND DATE '2026-12-23'
 ORDER BY a.alert_date, a.ticker;
