SET default_transaction_read_only = on;
-- (1) the FCX "China ADR cohort" page, (2) tonight's news-provider 429. Read-only. NOT RUN until his OK.
\echo == F1 FCX stored groups and the rationale they came from
SELECT j.id, j.ticker, j.alert_date, j.group_name, j.canonical_key, j.judge_says_untracked, j.evidence FROM mi_judge_named_themes j WHERE j.ticker = 'FCX' ORDER BY j.id;
SELECT id, ticker, alert_date, judge_rationale FROM mi_ep_alerts WHERE ticker = 'FCX' AND alert_date = '2026-12-31';
\echo == F2 the page row and any rename request
SELECT id, group_key, trigger_date, bucket, theme_name, group_name, rename_to, add_tickers, sent_at, rename_done_at FROM mi_judge_named_pages WHERE trigger_date >= '2026-12-28' ORDER BY id;
SELECT * FROM mi_theme_rename_requests ORDER BY id DESC LIMIT 5;
\echo == F3 every stored group whose sentence carries a negation (the labelled set for the fix)
SELECT id, ticker, alert_date, group_name, canonical_key, judge_says_untracked, evidence FROM mi_judge_named_themes
 WHERE canonical_key <> '(none)' AND evidence ~* '(\mnot\M|\mno\M|n''t|unrelated|rather than|neither|without|outside)' ORDER BY id;
SELECT count(*) FILTER (WHERE canonical_key <> '(none)') AS groups, count(*) AS all_rows FROM mi_judge_named_themes;
\echo == P1 provider failures since 12-21
SELECT id, created_at AT TIME ZONE 'America/New_York' AS et, event_type, summary, left(detail, 700) AS detail FROM mi_audit_log
 WHERE created_at >= '2026-12-21' AND event_type = 'api_failure_perplexity' ORDER BY id;
\echo == P2 stage caps and missing-news records since 12-31
SELECT created_at AT TIME ZONE 'America/New_York' AS et, event_type, left(summary, 260) AS summary FROM mi_audit_log
 WHERE created_at >= '2026-12-31 05:00+00' AND event_type IN ('theme_low_quality_description','ep_corpus_missing_news_provider','theme_engine_funnel','theme_news_api_err') ORDER BY id;
\echo == P3 news calls per day and the busiest second, since 12-14
SELECT d, sum(n) AS calls, max(n) AS busiest_second FROM (
  SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d, date_trunc('second', created_at) AS s, count(*) AS n
    FROM api_usage WHERE created_at >= '2026-12-14' AND caller = 'perplexity_news_search' GROUP BY 1, 2) x GROUP BY d ORDER BY d;
\echo == F4 stored groups with no negation word, newest 40 (what the keep side looks like)
SELECT id, ticker, alert_date, group_name, judge_says_untracked, left(evidence, 220) AS evidence FROM mi_judge_named_themes
 WHERE canonical_key <> '(none)' AND evidence !~* '(\mnot\M|\mno\M|n''t|unrelated|rather than|neither|without|outside)' ORDER BY id DESC LIMIT 40;
