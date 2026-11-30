SET default_transaction_read_only = on;
\echo == event counts by day
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, event_type, count(*) FROM mi_audit_log WHERE created_at >= '2026-11-25' AND event_type IN ('breakout_v1_entry_order','breakout_v1_original_would_buy','breakout_v1_entry_day','breakout_v1_narrow_missing') GROUP BY 1,2 ORDER BY 1,2;
\echo == 11-30 orders vs narrow pass on the 11-27 list
SELECT a.detail::jsonb->>'ticker' t, l.gates->'narrow'->>'pass' pass, l.gates->'narrow'->>'ratio' ratio FROM mi_audit_log a LEFT JOIN mi_breakout_v1_list l ON l.ticker=a.detail::jsonb->>'ticker' AND l.scan_date='2026-11-27' WHERE a.event_type='breakout_v1_entry_order' AND a.created_at >= '2026-11-30 09:00-05';
\echo == 11-30 would-buy rows
SELECT a.detail::jsonb->>'ticker' t, a.detail::jsonb->>'reason' r, l.gates->'narrow'->>'pass' pass, l.gates->'narrow'->>'ratio' ratio FROM mi_audit_log a LEFT JOIN mi_breakout_v1_list l ON l.ticker=a.detail::jsonb->>'ticker' AND l.scan_date='2026-11-27' WHERE a.event_type='breakout_v1_original_would_buy' AND a.created_at >= '2026-11-30 09:00-05' ORDER BY a.created_at;
\echo == 11-30 day row
SELECT left(summary,300), left(detail::text,700) FROM mi_audit_log WHERE event_type='breakout_v1_entry_day' AND created_at >= '2026-11-30 09:00-05';
