SET default_transaction_read_only = on;
SELECT event_type, count(*), max(created_at) FROM mi_audit_log WHERE created_at >= '2026-12-02 12:30-05'
 AND event_type IN ('mna_filter_released','mna_pin_unreadable','news_blocked_price_unread',
  'stop_breach_sale_deferred_extended_hours','stop_deferral_retry','stop_deferred_raise_retried') GROUP BY 1;
SELECT event_type, count(*) FROM mi_audit_log WHERE created_at >= '2026-12-02 12:30-05' AND (event_type ILIKE '%defer%' OR event_type ILIKE '%refus%') GROUP BY 1;
