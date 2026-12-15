SET default_transaction_read_only = on;
SELECT 'SROW', market, event_type, event_date, to_char(judged_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI'), left(settle_check::text,400) FROM mi_cot_news_watch WHERE judged_at >= '2026-12-14 00:00-05' ORDER BY judged_at;
SELECT 'NARR', to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI'), event_type, left(summary,200) FROM mi_audit_log WHERE created_at > '2026-12-15 16:30-05' AND (summary ILIKE '%narrative%' OR event_type ILIKE '%narrative%' OR event_type ILIKE '%story%') ORDER BY created_at LIMIT 10;
SELECT 'LIVE', name, stage, is_active FROM mi_themes WHERE name IN ('Gas-Fired Behind-the-Meter & Modular Power Equipment','Offshore Drilling & Oilfield Services Equipment','Defense Prime Contractors & Missile/Space Systems');
SELECT 'ECOCOLS', column_name FROM information_schema.columns WHERE table_name='mi_theme_ecosystems';
