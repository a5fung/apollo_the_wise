SET default_transaction_read_only = on;
\echo === 794 chain rows
SELECT attempt, count(*), sum((recorded_lag_sessions<=1)::int) live_lag, min(created_at AT TIME ZONE 'America/New_York') first_et FROM mi_delayed_entry_chain GROUP BY 1 ORDER BY 1;
\echo === 794 audit
SELECT created_at AT TIME ZONE 'America/New_York' et, left(summary,900) FROM mi_audit_log WHERE event_type IN ('delayed_entry_shadow_recorded','delayed_entry_shadow_error') AND created_at > now() - interval '8 hours' ORDER BY 1;
\echo === 793 seed/theme events today
SELECT event_type, count(*), max(created_at AT TIME ZONE 'America/New_York') last_et, left(max(summary),400) FROM mi_audit_log WHERE created_at > now() - interval '10 hours' AND (event_type ILIKE '%seed%' OR event_type ILIKE 'theme%') GROUP BY 1 ORDER BY 3;
\echo === 793 seed_born themes
SELECT id, name, stage, seed_born, created_at AT TIME ZONE 'America/New_York' FROM mi_themes WHERE seed_born IS TRUE ORDER BY created_at DESC LIMIT 10;
\echo === 789
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,300) FROM mi_audit_log WHERE event_type IN ('mna_filter_released','mna_pin_unreadable','news_blocked_price_unread') AND created_at >= TIMESTAMPTZ '2026-12-05 00:00:00-05' ORDER BY 1;
\echo === 730 deferral/refusal since 12-05
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, left(summary,250) FROM mi_audit_log WHERE created_at >= TIMESTAMPTZ '2026-12-05 00:00:00-05' AND (event_type ILIKE '%defer%' OR event_type ILIKE '%refus%' OR event_type ILIKE 'stop_breach%' OR event_type='stop_ack_timeout_remediated') ORDER BY 1;
