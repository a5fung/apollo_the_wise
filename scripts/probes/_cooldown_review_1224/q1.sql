SET default_transaction_read_only = on;
-- cooldown_admission_unassumed (2026-11-27): one row per cooldown-suppressed ticker-day, its
-- features (earliest + max-gap tick), the prior LIVE alert it was suppressed by, whether that
-- prior alert was traded and won, and forward close-to-close + 20-session MFE from mi_daily_closes.
-- Prepared but NOT yet run: prod read was denied by the permission system on 2026-11-27.
WITH cd AS (
  SELECT ticker, scan_date,
         MAX(gap_pct) gap_max, MIN(scan_time_et) first_tick, COUNT(*) ticks,
         MAX(prev_close) prev_close, MAX(rel_volume) rel_volume, MAX(pm_rvol) pm_rvol,
         MAX(adv) adv, MAX(market_cap) market_cap, MAX(extension_pct) extension_pct,
         MAX(days_since_prior_alert) dsince, MAX(rank_by_gap) rank_by_gap
    FROM mi_ep_scan_log
   WHERE filter_reason ILIKE 'EP cooldown%'
   GROUP BY ticker, scan_date
), prior AS (
  SELECT cd.ticker, cd.scan_date,
         (SELECT a.alert_date FROM mi_ep_alerts a
           WHERE a.ticker = cd.ticker AND a.alert_date < cd.scan_date
             AND a.alert_date >= cd.scan_date - 60 AND COALESCE(a.source,'live') = 'live'
           ORDER BY a.alert_date DESC LIMIT 1) prior_alert,
         (SELECT a.catalyst_quality FROM mi_ep_alerts a
           WHERE a.ticker = cd.ticker AND a.alert_date < cd.scan_date
             AND a.alert_date >= cd.scan_date - 60 AND COALESCE(a.source,'live') = 'live'
           ORDER BY a.alert_date DESC LIMIT 1) prior_cq
    FROM cd
), traded AS (
  SELECT p.ticker, p.scan_date,
         BOOL_OR(t.status IN ('filled','closed')) prior_traded,
         SUM(t.total_pnl) FILTER (WHERE t.status IN ('filled','closed')) prior_pnl
    FROM prior p LEFT JOIN mi_live_trades t
      ON t.ticker = p.ticker AND t.alert_date = p.prior_alert
   GROUP BY p.ticker, p.scan_date
), fwd AS (
  SELECT cd.ticker, cd.scan_date,
         (SELECT d.open_price FROM mi_daily_closes d WHERE d.ticker=cd.ticker AND d.trade_date=cd.scan_date) o0,
         (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=cd.ticker AND d.trade_date=cd.scan_date) c0,
         (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=cd.ticker AND d.trade_date>cd.scan_date ORDER BY d.trade_date OFFSET 4 LIMIT 1) c5,
         (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=cd.ticker AND d.trade_date>cd.scan_date ORDER BY d.trade_date OFFSET 19 LIMIT 1) c20,
         (SELECT MAX(x.high_price) FROM (SELECT high_price FROM mi_daily_closes d WHERE d.ticker=cd.ticker AND d.trade_date>=cd.scan_date ORDER BY d.trade_date LIMIT 20) x) hi20,
         (SELECT d.close FROM mi_daily_closes d WHERE d.ticker=cd.ticker AND d.trade_date<cd.scan_date ORDER BY d.trade_date DESC OFFSET 49 LIMIT 1) c_50ago
    FROM cd
)
SELECT cd.*, p.prior_alert, p.prior_cq, tr.prior_traded, tr.prior_pnl,
       f.o0, f.c0, f.c5, f.c20, f.hi20, f.c_50ago
  FROM cd JOIN prior p USING (ticker, scan_date)
          JOIN traded tr USING (ticker, scan_date)
          JOIN fwd f USING (ticker, scan_date)
 ORDER BY cd.scan_date, cd.ticker;
