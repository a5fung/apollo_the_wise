-- his "yes, mark the RPD row" 2026-12-27 KST. Undo: UPDATE mi_ep_alerts SET source='live' WHERE id=12586;
\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE n int;
BEGIN
  UPDATE mi_ep_alerts SET source='market_holiday' WHERE id=12586 AND ticker='RPD' AND alert_date=DATE '2026-12-25' AND source='live';
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 1 THEN RAISE EXCEPTION 'expected 1 row, got %', n; END IF;
END $$;
COMMIT;
SELECT id, ticker, alert_date, score_tier, source FROM mi_ep_alerts WHERE id=12586;
SELECT source, COUNT(*) FROM mi_ep_alerts GROUP BY 1 ORDER BY 1;
SELECT 'rows blocking RPD now', COUNT(*) FROM mi_ep_alerts WHERE ticker='RPD' AND alert_date >= CURRENT_DATE-60 AND COALESCE(source,'live')='live';
