SET default_transaction_read_only = on;
SELECT min(created_at), max(created_at), count(*) FILTER (WHERE shelf_dmin IS NOT NULL) shelf_rows, count(*) FROM mi_ep_slot_rank_shadow WHERE created_at > '2026-11-21';
