SET default_transaction_read_only = on;
SELECT COUNT(*) FROM mi_audit_log WHERE event_type IN ('drawdown_reduce_entered', 'drawdown_block_entered') AND summary LIKE 'live%' AND created_at >= TIMESTAMPTZ '2026-12-01 00:00:00-05';
