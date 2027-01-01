SET default_transaction_read_only = on;
-- Thu 12-31 theme night (#806, night 3 of 3) + the baseline for the two alert fixes. NOT RUN until his OK.
\echo == B1 any theme holding the airlines, 12-23 on
SELECT theme_date, name, stage, days_active, tickers, parent_theme, source FROM mi_themes
 WHERE theme_date >= '2026-12-23' AND (tickers && ARRAY['AAL','ALK','DAL','UAL'] OR name ILIKE '%Passenger Airlines%') ORDER BY theme_date, name;
\echo == B2 renames, load state, churn since 12-29
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 220) AS summary, left(detail::text, 400) AS detail
  FROM mi_audit_log WHERE created_at >= '2026-12-29 05:00+00'
   AND event_type IN ('theme_renamed_for_continuity', 'theme_load_state', 'theme_constituent_churn') ORDER BY id;
\echo == B3 themes per night (expected 130-160 not retired)
SELECT theme_date, count(*) FILTER (WHERE stage <> 'Retired') AS live, count(*) FILTER (WHERE stage = 'Retired') AS retired
  FROM mi_themes WHERE theme_date >= '2026-12-21' GROUP BY 1 ORDER BY 1;
\echo == A1 graduation and produced-nothing pages since 12-30
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 220) AS summary FROM mi_audit_log
 WHERE created_at >= '2026-12-30 20:00+00' AND event_type IN ('shadow_themes_promoted','shadow_promotion_silent_failure','shadow_promotion_failed','health_job_liveness_flagged') ORDER BY id;
\echo == A2 open health flags (baseline for the alert fix; also the removed 9M check)
SELECT check_kind, target_key, first_flagged, last_alerted, updated_at AT TIME ZONE 'America/New_York' AS et FROM mi_health_open_flags WHERE status = 'open' ORDER BY 1, 2;
\echo == S1 EP scan on 12-31
SELECT scan_date, count(*) AS scan_rows, count(DISTINCT ticker) AS names FROM mi_ep_scan_log WHERE scan_date >= '2026-12-29' GROUP BY 1 ORDER BY 1;
SELECT alert_date, ticker, score_tier, source FROM mi_ep_alerts WHERE alert_date >= '2026-12-28' ORDER BY 1, 2;
