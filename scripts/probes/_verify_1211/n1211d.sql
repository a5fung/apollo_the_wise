SET default_transaction_read_only = on;
WITH s AS (SELECT theme_date, name, unnest(tickers) t FROM mi_themes WHERE seed_born IS TRUE AND theme_date>='2026-12-08' AND stage<>'Retired'),
 o AS (SELECT theme_date, name, unnest(tickers) t FROM mi_themes WHERE seed_born IS NOT TRUE AND theme_date>='2026-12-08' AND stage<>'Retired')
SELECT 'OVERLAP', s.theme_date, left(s.name,40), s.t, left(o.name,50) FROM s JOIN o ON s.t=o.t AND s.theme_date=o.theme_date ORDER BY 2;
SELECT 'ERR', count(*) FROM mi_audit_log WHERE event_type='theme_weekly_seeds_error' AND created_at > '2026-12-05';
