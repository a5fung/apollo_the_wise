SET default_transaction_read_only = on;
SELECT id, event_type, created_at AT TIME ZONE 'America/New_York' AS et, left(summary,300), left(detail::text,600)
FROM mi_audit_log
WHERE event_type IN ('naked_position_detected','stop_placement_failed_after_partial','entry_fill_stop_remediated')
  AND created_at > NOW() - INTERVAL '14 days' AND id NOT IN (79200, 98161);
