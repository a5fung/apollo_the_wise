SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York' et, detail::jsonb->>'account_mode' m, detail::jsonb->>'ticker' t, detail::jsonb->>'site' s FROM mi_audit_log WHERE event_type='stop_breach_market_sale' ORDER BY 1;
