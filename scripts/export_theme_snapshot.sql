-- Read-only export of the Theme-Dashboard snapshot (mi_themes + bounded mi_stock_scores).
--
-- Feeds portfolio-app2's "Apollo Themes" page, which runs on Streamlit Cloud and
-- CANNOT reach the private Postgres directly. Mirrors the apollo_trades_paper.json
-- snapshot-adapter pattern: a point-in-time export the cloud app reads as its SoT.
--
-- Emits ONE JSON object on stdout. Run read-only:
--   docker exec -i apollo-postgres psql -U apollo -d apollo -A -t -X -f - < export_theme_snapshot.sql
-- or pipe the file in (see scripts/ usage / the daily auto-export job, #193).
--
-- Window = 24 weeks (matches the grid view's max "weeks of history" slider). The
-- mi_stock_scores slice is bounded to the UNION of theme tickers across the FULL
-- window (not just the latest week) — the detail view can reference older members.
-- ⚠ score_date is deliberately NOT `max(score_date)` — that published an EMPTY
-- stock_scores over good data roughly once a month (2026-05-30, 07-05, 07-12, and
-- 08-08 when it was finally caught).
--
-- HOW: `score_single_ticker` (rs_engine.py) writes ONE on-demand row stamped with the
-- CALENDAR date, so a single lookup of a held name on a Saturday — FIGS, 2026-08-08 —
-- creates a score_date whose entire population is that one row. A real nightly run
-- writes ~2,400. `max()` then picks the stray, the ticker filter below matches nothing,
-- and the dashboard loses every per-stock score until the next weekday export. Nothing
-- errors; the field just goes quietly empty.
--
-- FIX: take the newest date that actually looks like a RUN. The bar is derived from the
-- data (half the median of the last 10 populated days) rather than a hardcoded row
-- count, so it tracks universe growth and needs no maintenance. A stray 1-row day is ~3
-- orders of magnitude below it; a genuine run is at or above it. A partially-failed run
-- is correctly rejected too, which is the more valuable half of this.
--
-- ⚠ SIBLING POLICY, deliberately NOT the same number — keep these two in view of each
-- other. health_checks.py::run_row_count_drift_sweep answers the same underlying question
-- ("did this run produce too few rows?") over the same 10-run window, but ALERTS at a 25%
-- drop (_ROWCOUNT_DROP_PCT), i.e. a 75% floor. This gate is looser at 50% ON PURPOSE: the
-- sweep's job is to NOTICE a suspicious dip, so it should be twitchy; this gate's job is to
-- pick a usable day, so a false reject here silently publishes nothing at all. If either
-- threshold is ever retuned, read the other first — they were set independently and only
-- this comment connects them.
WITH usable_score_date AS (
    SELECT score_date
      FROM mi_stock_scores
     GROUP BY score_date
    HAVING count(*) >= 0.5 * (
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY n)
          FROM (SELECT count(*) AS n FROM mi_stock_scores
                 GROUP BY score_date ORDER BY score_date DESC LIMIT 10) recent
    )
     ORDER BY score_date DESC
     LIMIT 1
),
-- ===== THEME MAP (theme_map key, 2026-12-03; SSoT docs/architecture/theme_map_snapshot.md) =====
-- Each current theme / ecosystem as one dot: median 1-week and 3-month return of its members, vs SPY.
-- Sessions / as_of follow the breadth + RS-leaders exports (a session = a date with >= 3,000 CS/ADRC bars,
-- from the data, never the clock). Returns count SESSIONS by index (0 = as_of): 1w = 5, 3m = 63.
-- Weekly trail dates = sessions 0 / 5 / 10 / 15 back, each measured with its own 5 and 63 session bases.
tm_latest AS (
    SELECT max(trade_date) AS d FROM mi_daily_closes
     WHERE trade_date <= (now() AT TIME ZONE 'America/New_York')::date
),
tm_cal AS (
    SELECT c.trade_date
      FROM mi_daily_closes c
      JOIN mi_security_types t ON t.ticker = c.ticker
     WHERE c.trade_date >= (SELECT d FROM tm_latest) - 150
       AND c.trade_date <= (SELECT d FROM tm_latest)
       AND t.security_type IN ('CS', 'ADRC')
     GROUP BY c.trade_date
    HAVING count(*) >= 3000
),
tm_win AS (
    SELECT trade_date, idx
      FROM (SELECT trade_date, (row_number() OVER (ORDER BY trade_date DESC) - 1)::int AS idx FROM tm_cal) x
     WHERE idx IN (0, 5, 10, 15, 20, 63, 68, 73, 78)
),
tm_k AS (
    SELECT (SELECT trade_date FROM tm_win WHERE idx = 0)  AS as_of,
           (SELECT min(trade_date) FROM tm_win)           AS win_start
),
tm_weeks AS (
    SELECT idx AS off, trade_date AS wk_date FROM tm_win WHERE idx IN (0, 5, 10, 15)
),
-- Current themes: newest row per name inside 7 days of as_of FIRST, then drop Retired (never filter Retired
-- inside the DISTINCT ON: that resurrects a retired theme from an older row). Ecosystem = mi_theme_ecosystems.e_code,
-- a theme with no mapping files under E-UNASSIGNED (the /themes board's catch-all).
tm_cur AS (
    SELECT l.name, l.stage, COALESCE(e.e_code, 'E-UNASSIGNED') AS code
      FROM (SELECT DISTINCT ON (name) name, stage
              FROM mi_themes
             WHERE theme_date >= (SELECT as_of FROM tm_k) - 7
             ORDER BY name, theme_date DESC, id DESC) l
      LEFT JOIN mi_theme_ecosystems e ON e.theme_name = l.name
     WHERE l.stage <> 'Retired'
),
-- The same theme NAME as it stood in each trail week: newest row dated within 7 days up to that week's date
-- (week 0 has no upper bound, as the breadth export: a weekend row dated after as_of is today's membership).
tm_theme_wk AS (
    SELECT DISTINCT ON (w.off, m.name) w.off, m.name, m.stage, m.tickers
      FROM tm_weeks w
      JOIN mi_themes m ON m.theme_date >= w.wk_date - 7 AND (w.off = 0 OR m.theme_date <= w.wk_date)
     WHERE m.theme_date >= (SELECT as_of FROM tm_k) - 30
       AND m.name IN (SELECT name FROM tm_cur)
     ORDER BY w.off, m.name, m.theme_date DESC, m.id DESC
),
tm_members AS (
    SELECT DISTINCT t.off, t.name, u.ticker
      FROM tm_theme_wk t
     CROSS JOIN LATERAL unnest(t.tickers) AS u(ticker)
     WHERE t.stage <> 'Retired' AND u.ticker IS NOT NULL AND u.ticker <> ''
),
tm_px AS (
    SELECT d.ticker,
           max(d.close) FILTER (WHERE w.idx = 0)  AS c0,
           max(d.close) FILTER (WHERE w.idx = 5)  AS c5,
           max(d.close) FILTER (WHERE w.idx = 10) AS c10,
           max(d.close) FILTER (WHERE w.idx = 15) AS c15,
           max(d.close) FILTER (WHERE w.idx = 20) AS c20,
           max(d.close) FILTER (WHERE w.idx = 63) AS c63,
           max(d.close) FILTER (WHERE w.idx = 68) AS c68,
           max(d.close) FILTER (WHERE w.idx = 73) AS c73,
           max(d.close) FILTER (WHERE w.idx = 78) AS c78
      FROM mi_daily_closes d
      JOIN tm_win w ON w.trade_date = d.trade_date
     WHERE d.close > 0 AND d.close <> 'NaN'
       AND d.ticker IN (SELECT ticker FROM tm_members UNION SELECT 'SPY')
     GROUP BY d.ticker
),
-- One row per (week, ticker) that has BOTH closes' returns; a ticker missing either is absent (never 0).
tm_ret AS (
    SELECT p.ticker, v.off,
           ((v.e / v.b1 - 1) * 100)::float8 AS r1,
           ((v.e / v.b3 - 1) * 100)::float8 AS r3
      FROM tm_px p
     CROSS JOIN LATERAL (VALUES (0,  p.c0,  p.c5,  p.c63),
                                (5,  p.c5,  p.c10, p.c68),
                                (10, p.c10, p.c15, p.c73),
                                (15, p.c15, p.c20, p.c78)) AS v(off, e, b1, b3)
     WHERE v.e / v.b1 IS NOT NULL AND v.e / v.b3 IS NOT NULL
),
tm_theme_agg AS (
    SELECT m.off, m.name,
           count(*) AS n_members,
           count(r.ticker) AS n_priced,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY r.r1) AS ret_1w,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY r.r3) AS ret_3m
      FROM tm_members m
      LEFT JOIN tm_ret r ON r.ticker = m.ticker AND r.off = m.off
     GROUP BY m.off, m.name
),
tm_eco_members AS (
    SELECT DISTINCT m.off, c.code, m.ticker
      FROM tm_members m
      JOIN tm_cur c ON c.name = m.name
),
tm_eco_agg AS (
    SELECT m.off, m.code,
           count(*) AS n_members,
           count(r.ticker) AS n_priced,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY r.r1) AS ret_1w,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY r.r3) AS ret_3m
      FROM tm_eco_members m
      LEFT JOIN tm_ret r ON r.ticker = m.ticker AND r.off = m.off
     GROUP BY m.off, m.code
),
tm_eco_sub AS (
    SELECT t.off, c.code, count(*) AS n_subthemes
      FROM tm_theme_wk t
      JOIN tm_cur c ON c.name = t.name
     WHERE t.stage <> 'Retired'
     GROUP BY t.off, c.code
)
SELECT json_build_object(
    'generated_at', now(),
    'window_weeks', 24,
    'score_date', (SELECT score_date FROM usable_score_date),
    'themes', (
        SELECT COALESCE(json_agg(t), '[]'::json) FROM (
            SELECT m.theme_date, m.name, m.stage, m.rs_avg, m.pct_above_20sma,
                   m.tickers, m.days_active, m.consecutive_accelerating, m.score, m.description,
                   e.e_code   -- #194: theme→ecosystem mapping so the dash can group/rank by ecosystem (ADR 0032)
            FROM mi_themes m
            LEFT JOIN mi_theme_ecosystems e ON e.theme_name = m.name
            WHERE m.theme_date >= current_date - interval '24 weeks'
        ) t
    ),
    'stock_scores', (
        SELECT COALESCE(json_agg(s), '[]'::json) FROM (
            SELECT ticker, rs_composite, rs_rank, sector, close, sma_50
            FROM mi_stock_scores
            WHERE score_date = (SELECT score_date FROM usable_score_date)
              AND ticker = ANY(ARRAY(
                  SELECT DISTINCT unnest(tickers)
                  FROM mi_themes
                  WHERE theme_date >= current_date - interval '24 weeks'
              ))
        ) s
    ),
    'theme_map', (
        SELECT json_build_object(
            'as_of', k.as_of,
            'benchmark', 'SPY',
            'spx', (SELECT json_build_object('ret_1w', round(((p.c0 / p.c5 - 1) * 100)::numeric, 1),
                                             'ret_3m', round(((p.c0 / p.c63 - 1) * 100)::numeric, 1))
                      FROM tm_px p WHERE p.ticker = 'SPY'),
            'themes', (
                SELECT COALESCE(json_agg(json_build_object(
                    'name', c.name,
                    'stage', c.stage,
                    'ecosystem', c.code,
                    'n_members', COALESCE(a.n_members, 0),
                    'n_priced', COALESCE(a.n_priced, 0),
                    'ret_1w', round(a.ret_1w::numeric, 1),
                    'ret_3m', round(a.ret_3m::numeric, 1),
                    'tickers', COALESCE((SELECT json_agg(m.ticker ORDER BY m.ticker) FROM tm_members m
                                          WHERE m.off = 0 AND m.name = c.name), '[]'::json),
                    'trail', (SELECT json_agg(json_build_object('date', w.wk_date,
                                                                'ret_1w', round(x.ret_1w::numeric, 1),
                                                                'ret_3m', round(x.ret_3m::numeric, 1))
                                              ORDER BY w.wk_date)
                                FROM tm_weeks w
                                JOIN tm_theme_wk t ON t.off = w.off AND t.name = c.name AND t.stage <> 'Retired'
                                LEFT JOIN tm_theme_agg x ON x.off = w.off AND x.name = c.name)
                ) ORDER BY c.name), '[]'::json)
                  FROM tm_cur c
                  LEFT JOIN tm_theme_agg a ON a.off = 0 AND a.name = c.name),
            'ecosystems', (
                SELECT COALESCE(json_agg(json_build_object(
                    'ecosystem', z.code,
                    'n_subthemes', COALESCE(s.n_subthemes, 0),
                    'n_members', COALESCE(a.n_members, 0),
                    'n_priced', COALESCE(a.n_priced, 0),
                    'ret_1w', round(a.ret_1w::numeric, 1),
                    'ret_3m', round(a.ret_3m::numeric, 1),
                    'tickers', COALESCE((SELECT json_agg(m.ticker ORDER BY m.ticker) FROM tm_eco_members m
                                          WHERE m.off = 0 AND m.code = z.code), '[]'::json),
                    'trail', (SELECT json_agg(json_build_object('date', w.wk_date,
                                                                'ret_1w', round(x.ret_1w::numeric, 1),
                                                                'ret_3m', round(x.ret_3m::numeric, 1))
                                              ORDER BY w.wk_date)
                                FROM tm_weeks w
                                JOIN tm_eco_sub y ON y.off = w.off AND y.code = z.code
                                LEFT JOIN tm_eco_agg x ON x.off = w.off AND x.code = z.code)
                ) ORDER BY z.code), '[]'::json)
                  FROM (SELECT DISTINCT code FROM tm_cur) z
                  LEFT JOIN tm_eco_agg a ON a.off = 0 AND a.code = z.code
                  LEFT JOIN tm_eco_sub s ON s.off = 0 AND s.code = z.code)
        )
          FROM tm_k k WHERE k.as_of IS NOT NULL
    )
);
