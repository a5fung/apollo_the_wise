SET default_transaction_read_only = on;
SELECT 'LIVE', name, stage, theme_date FROM mi_themes WHERE name IN ('Gas-Fired Behind-the-Meter & Modular Power Equipment','Offshore Drilling & Oilfield Services Equipment','Defense Prime Contractors & Missile/Space Systems') ORDER BY theme_date DESC LIMIT 6;
SELECT 'ECOCOUNT', e.method, count(*) FROM mi_theme_ecosystems e WHERE e.theme_name IN (SELECT name FROM mi_themes WHERE theme_date=(SELECT max(theme_date) FROM mi_themes)) GROUP BY 2;
SELECT 'MANUAL', method, count(*), max(assigned_at) FROM mi_theme_ecosystems WHERE method NOT IN ('haiku','keyword','unassigned') GROUP BY 2;
