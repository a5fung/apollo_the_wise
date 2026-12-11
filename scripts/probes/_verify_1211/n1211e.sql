SET default_transaction_read_only = on;
WITH m AS (SELECT name, created_at, unnest(tickers) t FROM mi_themes WHERE theme_date='2026-12-11' AND stage<>'Retired')
SELECT 'MULTI', count(DISTINCT t) FILTER (WHERE c>1), count(DISTINCT t) FROM (SELECT t, count(*) OVER (PARTITION BY t) c FROM m) x;
SELECT 'NYS', min(theme_date), left(name,70), (SELECT tickers FROM mi_themes y WHERE y.name=x.name ORDER BY theme_date DESC LIMIT 1) FROM mi_themes x WHERE name ILIKE 'New York Sports%' GROUP BY name;
SELECT 'NYS_MSGR_FIRST', min(theme_date) FROM mi_themes WHERE name ILIKE 'New York Sports%' AND 'MSGR' = ANY(tickers);
