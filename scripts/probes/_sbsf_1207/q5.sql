SET default_transaction_read_only = on;
SELECT detail FROM mi_audit_log WHERE event_type='breakout_pp_stop_to_fill_after_third' AND created_at > now() - interval '1 day' AND summary ILIKE '%QLYS%';
