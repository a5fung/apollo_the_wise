SET default_transaction_read_only = on;
SELECT now() AT TIME ZONE 'America/New_York';
SELECT to_char(judged_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') judged, market, event_type, news_class, (settle_check IS NOT NULL) has_settle, settle_check::text FROM mi_cot_news_watch WHERE judged_at >= '2026-12-14 00:00-05' ORDER BY judged_at, market;
SELECT to_char(created_at AT TIME ZONE 'America/New_York','MM-DD HH24:MI') et, left(summary,200), detail::jsonb->'news_watch'->'settle_audit' FROM mi_audit_log WHERE event_type='cot_daily' AND created_at >= '2026-12-17 00:00-05' ORDER BY created_at;
\echo === no_price_data, newest runs
SELECT created_at AT TIME ZONE 'America/New_York' et, event_type, detail::jsonb->'no_price_data' npd, detail::jsonb->'catch_up'->'no_price_data' cnpd FROM mi_audit_log WHERE event_type IN ('cot_daily','cot_weekly') AND created_at >= '2026-12-21' ORDER BY 1 DESC LIMIT 12;
