SET default_transaction_read_only = on;
\echo == G1 close message: sections per day
SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d, detail FROM mi_audit_log WHERE event_type='market_close_digest_sent' AND created_at >= TIMESTAMPTZ '2026-11-30 00:00 America/New_York' ORDER BY created_at;
\echo == G2 breaches and anomalies by key
SELECT summary, count(*), max((created_at AT TIME ZONE 'America/New_York')::date) FROM mi_audit_log WHERE event_type='anomaly_detected' AND created_at >= TIMESTAMPTZ '2026-11-30 00:00 America/New_York' GROUP BY 1 ORDER BY 2 DESC;
\echo == G3 docs drift: new findings per day
SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d, left(summary,150) FROM mi_audit_log WHERE event_type='drift_check_snapshot' AND created_at >= TIMESTAMPTZ '2026-12-14 00:00 America/New_York' ORDER BY created_at;
\echo == G4 check summaries whose verdict decides a send
SELECT event_type, left(summary,110) AS s, count(*) FROM mi_audit_log WHERE event_type IN ('cost_watchdog_check','row_count_drift_sweep','delayed_entry_population_check','book_concentration_snapshot','strength_spread_alert_check','theme_synthesis_run','flag_digest_sent','llm_truncation_check') AND created_at >= TIMESTAMPTZ '2026-12-14 00:00 America/New_York' GROUP BY 1,2 ORDER BY 1,3 DESC LIMIT 90;
