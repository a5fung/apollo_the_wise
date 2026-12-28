SET default_transaction_read_only = on;
-- Why do the airline theme's two names swap every night (12-18..12-24) when its four stocks never change?
-- NOT RUN YET: needs his OK (a new query, outside the 12-28 approval).
\echo == every row of the three names, retired rows included
SELECT theme_date, name, stage, source, days_active, cardinality(tickers) AS n, parent_theme, left(description, 160) AS note
  FROM mi_themes
 WHERE theme_date >= '2026-12-10'
   AND name IN ('Major US Passenger Airlines', 'Major U.S. Passenger Airlines Laggard Cohort', 'U.S. Passenger Airlines Correlated Rebound')
 ORDER BY theme_date, name;
\echo == what the engine did to them
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 220) AS summary, left(detail::text, 300) AS detail
  FROM mi_audit_log
 WHERE created_at >= '2026-12-17' AND created_at < '2026-12-26'
   AND event_type LIKE 'theme%'
   AND (summary ILIKE '%Passenger Airlines%' OR detail::text ILIKE '%Passenger Airlines%')
 ORDER BY id LIMIT 80;
\echo == the 23 high-churn pairs, and how many are only a retired row coming and going
WITH s AS (SELECT theme_date, name, stage, tickers, LAG(tickers) OVER w AS prev, LAG(stage) OVER w AS prev_stage FROM mi_themes WHERE theme_date >= '2026-12-19' WINDOW w AS (PARTITION BY name ORDER BY theme_date)),
e AS (SELECT name, t.ticker, (prev_stage = 'Retired') AS tomb FROM s, unnest(tickers) AS t(ticker) WHERE prev IS NOT NULL AND theme_date >= '2026-12-20' AND NOT (t.ticker = ANY(prev))
 UNION ALL SELECT name, t.ticker, (stage = 'Retired') FROM s, unnest(prev) AS t(ticker) WHERE prev IS NOT NULL AND theme_date >= '2026-12-20' AND NOT (t.ticker = ANY(tickers)))
SELECT name, ticker, count(*) AS events, count(*) FILTER (WHERE tomb) AS from_retired_rows FROM e GROUP BY 1, 2 HAVING count(*) >= 2 ORDER BY 1, 2;
