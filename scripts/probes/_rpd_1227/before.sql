SET default_transaction_read_only = on;
SELECT id, ticker, alert_date, score_tier, ep_score, gap_pct, source, detected_at FROM mi_ep_alerts WHERE ticker='RPD' AND alert_date >= DATE '2026-10-25' ORDER BY alert_date;
SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid='mi_ep_alerts'::regclass;
SELECT source, COUNT(*) FROM mi_ep_alerts GROUP BY 1;
SELECT ticker, alert_date, score_tier, source FROM mi_ep_alerts WHERE alert_date IN (DATE '2026-11-26', DATE '2026-12-25');
SELECT 'live_trades', COUNT(*) FROM mi_live_trades WHERE ticker='RPD' AND alert_date=DATE '2026-12-25';
SELECT tgname FROM pg_trigger WHERE tgrelid='mi_ep_alerts'::regclass AND NOT tgisinternal;
SELECT data_type, character_maximum_length FROM information_schema.columns WHERE table_name='mi_ep_alerts' AND column_name='source';
