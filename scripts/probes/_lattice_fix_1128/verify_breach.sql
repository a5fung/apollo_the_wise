SET default_transaction_read_only = on;
-- #736 trigger (b) prev-close breach-day read (_lattice_prev_close_breach_days), run for the
-- 2026-11-27 evening, real parameters: $1='ep_candidate_parse_error' $2=2026-10-22
-- $3=2026-11-27. The module keeps only days with n_missing >= 1000.
-- EXPECT: parses; 2026-11-27 n_missing 2414 (the only day >= 1000); 2026-10-07 139 if in span.
SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d,
       max(substring(summary from '(\d+) with prev_close 0/missing')::int) AS n_missing
FROM mi_audit_log
WHERE event_type = 'ep_candidate_parse_error'
  AND created_at >= (DATE '2026-10-22')::timestamp AT TIME ZONE 'America/New_York'
  AND created_at <  (DATE '2026-11-27' + 1)::timestamp AT TIME ZONE 'America/New_York'
GROUP BY 1
ORDER BY 1;
