SET default_transaction_read_only = on;
SELECT c.* FROM mi_delayed_entry_chain c WHERE c.rung='ep_low_reclaim' AND c.chain_arm='trail' AND c.chain_version='chain025_v1' ORDER BY campaign_trigger_id, attempt_no;
