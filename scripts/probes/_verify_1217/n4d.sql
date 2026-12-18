SET default_transaction_read_only = on;
SELECT t.theme_date, t.stage, COALESCE(e.method,'(none)'), t.name, (e.assigned_at AT TIME ZONE 'America/New_York')::timestamp(0)
FROM mi_themes t LEFT JOIN mi_theme_ecosystems e ON e.theme_name = t.name
WHERE t.theme_date = (SELECT MAX(theme_date) FROM mi_themes) AND t.stage <> 'Retired'
  AND (e.method IN ('keyword','unassigned') OR e.method IS NULL OR e.assigned_at > '2026-12-17 21:00+00')
ORDER BY 3,4;
SELECT MAX(theme_date), COUNT(*) FILTER (WHERE stage<>'Retired') FROM mi_themes WHERE theme_date=(SELECT MAX(theme_date) FROM mi_themes);
