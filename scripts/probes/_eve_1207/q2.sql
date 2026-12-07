SET default_transaction_read_only = on;
SELECT attempt_no, count(*), sum((recorded_lag_sessions<=1)::int) live_lag FROM mi_delayed_entry_chain GROUP BY 1 ORDER BY 1;
SELECT substr(summary, position('0.25xADR chain' in summary), 700) FROM mi_audit_log WHERE event_type='delayed_entry_shadow_recorded' AND created_at > now() - interval '8 hours';
SELECT count(*) FILTER (WHERE outcome IS NULL) open_, count(*) FILTER (WHERE outcome ILIKE '%unscoreable%') unscoreable FROM mi_delayed_entry_chain;
SELECT created_at AT TIME ZONE 'America/New_York', detail::text FROM mi_audit_log WHERE event_type='mna_filter_released' AND created_at >= TIMESTAMPTZ '2026-12-07 00:00:00-05' AND created_at < TIMESTAMPTZ '2026-12-07 12:00:00-05';
