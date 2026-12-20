SET default_transaction_read_only = on;
SELECT ticker, scan_date, stage, excluded_reason, market_cap, cap_tier, created_at AT TIME ZONE 'America/New_York' AS created_et
FROM mi_parabolic_candidates WHERE stage = 'climax' AND scan_date >= '2026-11-01' ORDER BY scan_date;
SELECT created_at AT TIME ZONE 'America/New_York' AS run_et, left(detail::text, 400)
FROM mi_audit_log WHERE event_type = 'parabolic_short_shadow_run' AND created_at >= '2026-12-09' AND created_at < '2026-12-12' ORDER BY 1;
