SET default_transaction_read_only = on;
SELECT 'LIVE', theme_date, left(name,60), stage FROM mi_themes WHERE theme_date >= '2026-12-10' AND (name ILIKE 'Aircraft MRO%' OR name ILIKE 'Offshore Drilling%' OR name ILIKE 'Gas-Fired%' OR name ILIKE 'Independent Oil Refiners%' OR name ILIKE 'Satellite &%') ORDER BY 3,2;
SELECT 'SEEDBORN', theme_date, left(name,60), stage, tickers FROM mi_themes WHERE seed_born IS TRUE AND theme_date >= '2026-12-07' ORDER BY theme_date, name;
WITH s AS (SELECT theme_date, name, jsonb_array_elements_text(tickers::jsonb) t FROM mi_themes WHERE seed_born IS TRUE AND theme_date='2026-12-11'),
 o AS (SELECT theme_date, name, jsonb_array_elements_text(tickers::jsonb) t FROM mi_themes WHERE seed_born IS NOT TRUE AND theme_date='2026-12-11')
SELECT 'OVERLAP', left(s.name,50), s.t, left(o.name,50) FROM s JOIN o ON s.t=o.t AND s.theme_date=o.theme_date;
SELECT 'MAXDATE', max(theme_date), count(*) FILTER (WHERE theme_date=(SELECT max(theme_date) FROM mi_themes)) FROM mi_themes;
