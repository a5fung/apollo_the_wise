SET default_transaction_read_only = on;
-- Tue 12-29 theme night. NOT RUN YET: needs his OK. (A) review perplexity_outage_theme_window_679, (B) #806 night 1 of 3.
\echo == A1 news-provider failures since the 12-28 deploy
SELECT id, created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 200) AS summary, left(detail::text, 300) AS detail
  FROM mi_audit_log WHERE created_at >= '2026-12-29 02:23+00' AND event_type LIKE 'api_failure%' ORDER BY id LIMIT 60;
\echo == A2 stage caps for a poor description, with the distance to the nearest failure (fails if under 100 ms)
SELECT c.created_at AT TIME ZONE 'America/New_York' AS et, left(c.summary, 160) AS summary,
       (SELECT round((min(abs(extract(epoch FROM c.created_at - f.created_at))) * 1000)::numeric) FROM mi_audit_log f
         WHERE f.event_type = 'api_failure_perplexity' AND f.created_at >= '2026-12-29 21:00+00') AS ms_to_failure
  FROM mi_audit_log c WHERE c.event_type = 'theme_low_quality_description' AND c.created_at >= '2026-12-29 21:00+00' ORDER BY c.id;
\echo == A3 live themes whose description is unchanged from the night before (the outage path keeps the old one), stage before and after
SELECT t.name, p.stage AS stage_1228, t.stage AS stage_1229, p.score AS score_1228, t.score AS score_1229, length(t.description) AS len
  FROM mi_themes t JOIN mi_themes p ON p.name = t.name AND p.theme_date = '2026-12-28'
 WHERE t.theme_date = '2026-12-29' AND t.stage <> 'Retired' AND p.stage <> 'Retired' AND t.description IS NOT DISTINCT FROM p.description
 ORDER BY t.name;
\echo == A4 EP scans that lost the news provider
SELECT created_at AT TIME ZONE 'America/New_York' AS et, left(summary, 160) AS summary FROM mi_audit_log
 WHERE event_type = 'ep_corpus_missing_news_provider' AND created_at >= '2026-12-29 02:23+00' ORDER BY id LIMIT 20;
\echo == B1 any theme holding the airlines, 12-23 on
SELECT theme_date, name, stage, days_active, tickers, parent_theme FROM mi_themes
 WHERE theme_date >= '2026-12-23' AND (tickers && ARRAY['AAL','ALK','DAL','UAL'] OR name ILIKE '%Passenger Airlines%') ORDER BY theme_date, name;
\echo == B2 renames, load state, churn since 12-28
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 220) AS summary, left(detail::text, 260) AS detail
  FROM mi_audit_log WHERE created_at >= '2026-12-28 05:00+00'
   AND event_type IN ('theme_renamed_for_continuity', 'theme_load_state', 'theme_constituent_churn') ORDER BY id;
\echo == B3 themes per night (expected 130-160 not retired)
SELECT theme_date, count(*) FILTER (WHERE stage <> 'Retired') AS live, count(*) FILTER (WHERE stage = 'Retired') AS retired
  FROM mi_themes WHERE theme_date >= '2026-12-21' GROUP BY 1 ORDER BY 1;
