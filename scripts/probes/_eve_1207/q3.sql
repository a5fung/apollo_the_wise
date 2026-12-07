SET default_transaction_read_only = on;
SELECT substr(summary, position($$0.25xADR chain$$ in summary)) FROM mi_audit_log WHERE event_type='delayed_entry_shadow_recorded' AND created_at > now() - interval '8 hours';
