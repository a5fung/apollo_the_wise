SET default_transaction_read_only = on;
\echo === rehome judged by day
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, count(*) n, sum((summary ILIKE '%did not place%')::int) not_placed, sum((summary NOT ILIKE '%stays%')::int) not_stays FROM mi_audit_log WHERE event_type='theme_rehome_judged' AND created_at > now()-interval '16 days' GROUP BY 1 ORDER BY 1;
\echo === other wordings
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, left(summary,200) FROM mi_audit_log WHERE event_type='theme_rehome_judged' AND created_at > now()-interval '16 days' AND summary NOT ILIKE '%did not place%' ORDER BY created_at LIMIT 25;
\echo === theme audit events by day (17:00-18:30 ET)
SELECT event_type, sum((d='2026-12-14')::int) d14, sum((d='2026-12-15')::int) d15, sum((d='2026-12-16')::int) d16, sum((d='2026-12-17')::int) d17, sum((d='2026-12-18')::int) d18, sum((d='2026-12-21')::int) d21, sum((d='2026-12-22')::int) d22, sum((d='2026-12-23')::int) d23 FROM (SELECT event_type, (created_at AT TIME ZONE 'America/New_York')::date d FROM mi_audit_log WHERE event_type LIKE 'theme%' AND created_at > now()-interval '11 days' AND (created_at AT TIME ZONE 'America/New_York')::time BETWEEN '16:55' AND '18:30') x GROUP BY 1 ORDER BY 1;
