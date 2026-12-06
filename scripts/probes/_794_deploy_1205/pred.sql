SET default_transaction_read_only = on;
SELECT 'predicate', (SELECT CASE WHEN to_regclass('mi_delayed_entry_chain') IS NULL THEN 0
            ELSE (SELECT COUNT(DISTINCT c.campaign_trigger_id)
                  FROM mi_delayed_entry_chain c
                  JOIN mi_delayed_entry_trigger t ON t.id = c.campaign_trigger_id
                  WHERE c.rung = 'ep_low_reclaim' AND c.chain_arm = 'trail'
                    AND c.chain_version = 'chain025_v1'
                    AND c.chain_next IN ('exit', 'no_reentry', 'capped')
                    AND COALESCE(c.window_blind, 0) = 0
                    AND t.fire_date >= DATE '2026-09-02'
                    AND t.realized_r_trail IS NOT NULL AND t.realized_r_trail_075 IS NOT NULL
                    AND NOT EXISTS (SELECT 1 FROM mi_delayed_entry_chain u
                                    WHERE u.campaign_trigger_id = c.campaign_trigger_id
                                      AND u.chain_arm = c.chain_arm
                                      AND u.realized_r_trail IS NULL)) END);
SELECT 'seeds', COUNT(*), MIN(t.fire_date), MAX(t.fire_date) FROM mi_delayed_entry_trigger t
WHERE t.reentry_shape = 'first' AND t.rung = 'ep_low_reclaim' AND t.stop_price_025 IS NOT NULL AND t.ep_adr20_dollar IS NOT NULL
AND EXISTS (SELECT 1 FROM mi_ep_alerts a WHERE a.ticker = t.ticker AND a.alert_date = t.ep_date AND COALESCE(a.source, 'live') = 'live');
