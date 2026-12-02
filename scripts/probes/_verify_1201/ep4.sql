SET default_transaction_read_only = on;
SELECT id, ticker, ep_score, ep_score_scale, score_tier, alert_time AT TIME ZONE 'America/New_York' FROM mi_ep_alerts WHERE alert_date='2026-12-01';
SELECT column_name FROM information_schema.columns WHERE table_name='mi_ep_alerts' AND (column_name ILIKE '%score%' OR column_name ILIKE '%grade%' OR column_name ILIKE '%letter%');
SELECT to_char(created_at AT TIME ZONE 'America/New_York','HH24:MI') t, event_type, left(summary,220) FROM mi_audit_log WHERE created_at >= '2026-12-01 09:00-05' AND created_at < '2026-12-01 11:00-05' AND (summary ~ '\m(CBRS|MSTR)\M') AND event_type NOT ILIKE '%provenance%' ORDER BY created_at LIMIT 40;
