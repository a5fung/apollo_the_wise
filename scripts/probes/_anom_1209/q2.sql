SET default_transaction_read_only = on;
SELECT 'tight', scan_date, ticker, stage FROM mi_flag_candidates WHERE stage IN ('TIGHTENING','COILED') AND scan_date > current_date-30 ORDER BY 2;
SELECT 'cdrow', ticker, reason, to_char(removed_at AT TIME ZONE 'America/New_York','HH24:MI') FROM mi_validation_cooldowns WHERE theme_name LIKE 'Offshore Drilling%' AND removed_at > now()-interval '1 day' ORDER BY 2;
SELECT 'ev', left(detail::text,300) FROM mi_audit_log WHERE event_type='theme_move_rejected_by_description' AND created_at > now()-interval '1 day' LIMIT 3;
SELECT 'theme', name, stage, array_length(tickers,1) FROM mi_themes WHERE name LIKE 'Offshore Drilling%';
