SET default_transaction_read_only = on;
SELECT outcome, count(*), count(*) FILTER (WHERE meets_3r), round(sum(realized_r)::numeric,2), count(distinct ticker), max(updated_at) FROM mi_lowcap_lane_replays GROUP BY 1;
