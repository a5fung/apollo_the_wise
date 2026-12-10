SET default_transaction_read_only = on;
WITH act AS (SELECT * FROM (SELECT DISTINCT ON (name) * FROM mi_themes WHERE theme_date >= CURRENT_DATE - 7 ORDER BY name, theme_date DESC) l WHERE stage <> 'Retired'),
lng AS (SELECT json_array_elements_text(detail::json->'rejected') tk FROM mi_audit_log WHERE event_type='theme_sector_cap_absorbed' AND created_at > now()-interval '20 hours' AND detail::json->>'source' LIKE 'LNG%')
SELECT 'homed', lng.tk, string_agg(act.name, '; ') FROM lng LEFT JOIN act ON lng.tk = ANY(act.tickers) GROUP BY lng.tk ORDER BY 3 NULLS FIRST;
SELECT 'lng_now', name, stage, theme_date FROM (SELECT DISTINCT ON (name) * FROM mi_themes WHERE name LIKE 'LNG%' ORDER BY name, theme_date DESC) x;
SELECT 'next_fomc', min(event_date) FROM mi_cot_calendar WHERE event_type='FOMC' AND event_date > current_date;
