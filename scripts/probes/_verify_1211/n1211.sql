SET default_transaction_read_only = on;
SELECT 'SEEDS', to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') t, event_type, left(summary,220) FROM mi_audit_log WHERE event_type LIKE 'theme_weekly_seeds%' AND created_at > '2026-12-07' ORDER BY created_at;
SELECT 'SEEDBORN', id, name, stage, is_active, to_char(created_at AT TIME ZONE 'America/New_York','MM-DD') born FROM mi_themes WHERE seed_born IS TRUE ORDER BY created_at;
SELECT 'CAP', to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') t, event_type, left(detail::text,300) FROM mi_audit_log WHERE event_type IN ('theme_sector_cap_absorbed','theme_sector_cap_kept_distinct') AND created_at > '2026-12-10 12:00-05' ORDER BY created_at;
SELECT 'KEPT', name, stage, is_active FROM mi_themes WHERE name IN ('Aircraft MRO','Offshore Drilling','Gas-Fired Power','Refiners','Satellite','Midstream');
SELECT 'LASTRUN', event_type, to_char(max(created_at) AT TIME ZONE 'America/New_York','MM-DD HH24:MI') FROM mi_audit_log WHERE event_type LIKE 'theme_%' AND created_at > now()-interval '30 hours' GROUP BY 2 ORDER BY 3 DESC LIMIT 15;
