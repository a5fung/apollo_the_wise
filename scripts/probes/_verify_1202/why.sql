SET default_transaction_read_only = on;
\pset format unaligned
\t on
SELECT row_to_json(t) FROM (SELECT scan_time_et, ep_score, score_tier, score_breakdown, score_side, ep_bar,
                   catalyst_quality, gap_pct, adv, prev_close, projected_vol_multiple,
                   rel_volume, float_shares, vol_percentile
            FROM mi_ep_scan_log
            WHERE ticker = 'ARGX' AND scan_date = '2026-12-02'::date AND ep_score IS NOT NULL
            ORDER BY (score_breakdown IS NULL),
                     CASE WHEN 58.8::float::float8 IS NOT NULL THEN ABS(ep_score - 58.8::float::float8) END
                         ASC NULLS LAST,
                     ep_score DESC, scan_time_et DESC NULLS LAST, id DESC
            LIMIT 1) t;
