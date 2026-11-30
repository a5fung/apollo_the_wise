SET default_transaction_read_only = on;
SELECT width_bucket((detail::jsonb->>'list_rank')::int, ARRAY[1,6,11,21,51,101]) b, count(*) FROM mi_audit_log
 WHERE event_type='breakout_v1_missed_by_slots' AND created_at > now() - interval '21 days' GROUP BY 1 ORDER BY 1;
SELECT created_at::date, ticker, status, (SELECT (a.detail::jsonb->>'list_rank') FROM mi_audit_log a WHERE a.event_type='breakout_v1_entry_hold' AND a.detail::jsonb->>'ticker'=t.ticker AND a.created_at::date=t.created_at::date LIMIT 1) rank_if_held
 FROM mi_paper_trades t WHERE strategy_name ILIKE '%breakout%' AND created_at > now() - interval '21 days' ORDER BY 1 DESC LIMIT 25;
