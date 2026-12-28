SET default_transaction_read_only = on;
-- (1) NUAI 12-23: HIGH alert, "ORB window unfilled". Did price reach the buy level before the 10:00 ET cancel?
\echo == nuai trade
SELECT id, account_mode, status, skip_reason, orb_high, orb_low, entry_price, stop_price, entry_shares, proposed_at AT TIME ZONE 'America/New_York' AS prop_et, confirmed_at AT TIME ZONE 'America/New_York' AS conf_et FROM mi_live_trades WHERE ticker='NUAI' AND alert_date='2026-12-23' ORDER BY id;
\echo == nuai orders
SELECT o.id, o.trade_id, o.order_type, o.status, o.stop_price, o.limit_price, o.submitted_at AT TIME ZONE 'America/New_York' AS sub_et, o.cancelled_at AT TIME ZONE 'America/New_York' AS can_et, o.exit_reason FROM mi_live_orders o WHERE o.ticker='NUAI' AND o.submitted_at >= '2026-12-23' ORDER BY o.id;
\echo == nuai audit
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary,260) FROM mi_audit_log WHERE created_at >= '2026-12-23' AND created_at < '2026-12-24' AND summary ILIKE '%NUAI%' ORDER BY id LIMIT 40;
\echo == nuai minutes 09:30-10:05
SELECT bar_time AT TIME ZONE 'America/New_York' AS et, open, high, low, close, volume FROM mi_intraday_bars WHERE ticker='NUAI' AND bar_time >= TIMESTAMPTZ '2026-12-23 09:30 America/New_York' AND bar_time < TIMESTAMPTZ '2026-12-23 10:05 America/New_York' ORDER BY 1;
\echo == daily bars
SELECT ticker, trade_date, open_price, high_price, low_price, close, volume FROM mi_daily_closes WHERE ticker IN ('NUAI','AGLT','IAM') AND trade_date >= '2026-12-14' ORDER BY 1,2;
-- (2) AGLT, IAM: filtered names that moved. Which gate, on what inputs?
\echo == scan log (last reading per ticker, day, reason)
SELECT DISTINCT ON (ticker, scan_date, filter_reason) ticker, scan_date, scan_time_et AT TIME ZONE 'America/New_York' AS et, filter_reason, gap_pct, prev_close, rel_volume, pm_rvol, projected_vol_multiple, ep_score, score_tier, catalyst_quality FROM mi_ep_scan_log WHERE ticker IN ('AGLT','IAM') AND scan_date >= '2026-12-14' ORDER BY ticker, scan_date, filter_reason, scan_time_et DESC;
\echo == alerts
SELECT id, ticker, alert_date, source FROM mi_ep_alerts WHERE ticker IN ('AGLT','IAM','NUAI') AND alert_date >= '2026-12-14' ORDER BY id;
-- (3) airline theme churn: the review's query stops at 20 rows, so "held at 20" is a cap; count without it (same window, 12-19..12-27)
\echo == airline snapshots
SELECT theme_date, name, stage, source, created_at AT TIME ZONE 'America/New_York' AS et, tickers FROM mi_themes WHERE theme_date >= '2026-12-17' AND tickers && ARRAY['AAL','ALK','DAL','UAL'] ORDER BY name, theme_date;
\echo == uncapped churn
WITH s AS (SELECT theme_date, name, tickers, LAG(tickers) OVER (PARTITION BY name ORDER BY theme_date) AS prev FROM mi_themes WHERE theme_date >= '2026-12-19'),
e AS (SELECT s.theme_date, s.name, t.ticker, 'add' AS ev FROM s, unnest(s.tickers) AS t(ticker) WHERE s.prev IS NOT NULL AND s.theme_date >= '2026-12-20' AND NOT (t.ticker = ANY(s.prev))
 UNION ALL SELECT s.theme_date, s.name, t.ticker, 'remove' FROM s, unnest(s.prev) AS t(ticker) WHERE s.prev IS NOT NULL AND s.theme_date >= '2026-12-20' AND NOT (t.ticker = ANY(s.tickers))),
p AS (SELECT ticker, name, count(*) AS n FROM e GROUP BY 1,2 HAVING count(*) >= 2)
SELECT count(*) AS pairs, count(DISTINCT name) AS themes, max(n) AS worst FROM p;
\echo == themes per night
SELECT theme_date, count(*), min(created_at) AT TIME ZONE 'America/New_York' FROM mi_themes WHERE theme_date >= '2026-12-17' GROUP BY 1 ORDER BY 1;
