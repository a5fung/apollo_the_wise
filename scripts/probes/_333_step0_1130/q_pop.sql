SET default_transaction_read_only = on;
-- #333 STEP-0 population (prereg: docs/analysis/durability_step0_prereg_2026-11-30.md, "Population").
-- Every LIVE-source EP alert since 2026-06-01, one row per (ticker, alert_date) (newest id:
-- mi_ep_alerts has no unique key on the pair). No safeguard, trade or tier filter.
-- No free-text column is selected. Run: psql -A -F '|' -f q_pop.sql > q_pop_out.txt
SELECT a.ticker,
       a.alert_date,
       a.id,
       round(a.gap_pct::numeric, 2)                          AS gap_pct,
       replace(coalesce(a.score_tier, ''), '|', ' ')         AS score_tier,
       replace(coalesce(a.judge_tier, ''), '|', ' ')         AS judge_tier,
       replace(coalesce(a.catalyst_type, ''), '|', ' ')      AS catalyst_type,
       m.q_revenue_yoy_pct                                   AS realized_q0_yoy_pct,
       replace(coalesce(m.extraction_quality, ''), '|', ' ') AS extraction_quality,
       f.flag_date                                           AS prior_flag_date,
       f.sales_yoy_latest                                    AS prior_sales_yoy_pct,
       f.next_earnings_date                                  AS prior_next_earnings_date  -- amended 2026-11-30: earnings-day proxy, unjudged lines only
FROM (
    SELECT DISTINCT ON (ticker, alert_date) *
    FROM mi_ep_alerts
    WHERE COALESCE(source, 'live') = 'live'
      AND alert_date >= DATE '2026-06-01'
    ORDER BY ticker, alert_date, id DESC
) a
LEFT JOIN mi_ep_catalyst_metrics m
       ON m.ticker = a.ticker AND m.alert_date = a.alert_date
LEFT JOIN LATERAL (
    SELECT flag_date, sales_yoy_latest, next_earnings_date
    FROM mi_fundamental_flags ff
    WHERE ff.ticker = a.ticker AND ff.flag_date < a.alert_date
    ORDER BY ff.flag_date DESC
    LIMIT 1
) f ON TRUE
ORDER BY a.alert_date, a.ticker;
