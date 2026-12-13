SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_live_trades' AND column_name ~ 'qty|share|exit|status|stop' ORDER BY 1;
SELECT min(low), max(high) FROM mi_minute_bars WHERE ticker='ARQT' AND ts AT TIME ZONE 'America/New_York' BETWEEN '2026-12-09 09:36' AND '2026-12-09 15:59';
SELECT order_id, purpose, status, stop_price, time_in_force, created_at AT TIME ZONE 'America/New_York', updated_at AT TIME ZONE 'America/New_York' FROM mi_live_orders WHERE trade_id=3123 ORDER BY created_at;
SELECT id, event_type, created_at AT TIME ZONE 'America/New_York', left(summary,250) FROM mi_audit_log WHERE detail::text LIKE '%3123%' AND created_at BETWEEN '2026-12-09 15:30-05' AND '2026-12-10 09:05-05' AND event_type NOT IN ('breakout_v1_list_run') ORDER BY created_at;
