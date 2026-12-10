SET default_transaction_read_only = on;
SELECT 'th', id, stage, array_length(tickers,1), created_at::date, updated_at FROM mi_themes WHERE name='Offshore Drilling & Oilfield Services Equipment';
SELECT 'cd', string_agg(ticker, ' ' ORDER BY ticker) FROM mi_validation_cooldowns WHERE theme_name LIKE 'Offshore Drilling &%' AND removed_at > now()-interval '1 day';
SELECT 'chg', to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI'), event_type, left(detail::text,160) FROM mi_audit_log WHERE detail::text LIKE '%Offshore Drilling & Oilfield%' AND created_at > now()-interval '3 days' AND event_type <> 'theme_move_rejected_by_description' ORDER BY created_at LIMIT 12;
