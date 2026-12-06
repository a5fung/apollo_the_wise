SET default_transaction_read_only = on;
SELECT created_at, event_type, position('FFIV' in detail::text) AS pos, substr(detail::text, greatest(position('FFIV' in detail::text)-400,1), 800) FROM mi_audit_log WHERE created_at >= '2026-12-03' AND created_at < '2026-12-05' AND event_type ILIKE 'judge_named%' ORDER BY created_at;
SELECT name, stage, updated_at::date FROM mi_themes WHERE tickers::text LIKE '%FFIV%' ORDER BY updated_at DESC LIMIT 10;
