SET default_transaction_read_only = on;
\echo PAGES
SELECT * FROM mi_judge_named_pages WHERE trigger_date >= '2026-12-03' ORDER BY 1;
\echo SEEDBORN
SELECT column_name FROM information_schema.columns WHERE table_name='mi_themes' AND column_name='seed_born';
\echo F2ERR
SELECT count(*) FROM mi_audit_log WHERE event_type='ep_theme_sub_floor_filter_error';
\echo COT
SELECT * FROM mi_cot_news_watch WHERE created_at >= '2026-12-04' ORDER BY 1;
\echo NEWSERR
SELECT event_type, created_at, left(summary,200) FROM mi_audit_log WHERE created_at >= '2026-12-04' AND event_type ILIKE '%news_watch%' ORDER BY created_at;
