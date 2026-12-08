SET default_transaction_read_only = on;
SELECT id, created_at AT TIME ZONE 'America/New_York' et, event_type, left(detail,400) FROM mi_audit_log
 WHERE created_at >= DATE '2026-11-19' AND id <> 79200
   AND (event_type IN ('partial_exit_sell_failed','partial_exit_rollback_failed','naked_position_detected','entry_fill_stop_remediated','stop_placement_failed_after_partial')
     OR (event_type='partial_exit_aborted' AND COALESCE(detail::json->>'stage','') NOT IN ('place_new_stop','dedup_pending_exit','verify_shares_free'))
     OR (event_type='partial_exit_committed' AND COALESCE((detail::json->>'new_remaining')::numeric,0)<0))
 ORDER BY id;
SELECT id, created_at AT TIME ZONE 'America/New_York' et, event_type, left(detail,300) FROM mi_audit_log
 WHERE created_at >= TIMESTAMPTZ '2026-11-20 05:00:00+00'
   AND (event_type='telegram_send_retried' OR (event_type='telegram_send_failed' AND (detail ILIKE '%Timeout%' OR detail ILIKE '%ConnectError%')))
 ORDER BY id;
