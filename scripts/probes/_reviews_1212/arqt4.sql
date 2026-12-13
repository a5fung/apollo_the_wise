SET default_transaction_read_only = on;
SELECT id, event_type, created_at AT TIME ZONE 'America/New_York', left(summary,250), left(detail::text,400) FROM mi_audit_log WHERE created_at BETWEEN '2026-12-10 03:59-05' AND '2026-12-10 04:02-05' AND (summary LIKE '%ARQT%' OR detail::text LIKE '%ARQT%' OR detail::text LIKE '%3123%') ORDER BY created_at;
