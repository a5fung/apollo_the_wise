-- #719 — read-only export of the MARKET BREADTH snapshot (export_breadth_snapshot) for
-- portfolio-app2's daily "Market Breadth" page: new 52-week highs vs lows, advances vs
-- declines, the Weinstein stage 1-4 split, and a theme tracker (Today / 1W / 1M / YTD).
--
-- SSoT: docs/architecture/market_breadth_snapshot.md — every rule below, the JSON contract
-- field by field, and what this file does NOT claim. Change a rule here and there in the
-- same commit; the `definitions` object at the bottom is what the page prints, so it must
-- say exactly what the SQL does.
--
-- Emits ONE JSON object on stdout. Run read-only (the nightly job does this, guarded, in
-- scripts/auto_export_snapshots.sh — a failure here never blocks the other snapshots):
--   docker exec -i apollo-postgres psql -U apollo -d apollo -A -t -X -v ON_ERROR_STOP=1 \
--     -f - < export_breadth_snapshot.sql > apollo_breadth_snapshot.json
--
-- READ-ONLY: one SELECT. Display only — no money path, no grade, no alert input.
--
-- #722 added the top-level `ecosystems` array: the active themes grouped by ecosystem (e_code), each
-- group's UNIQUE members (a stock in three of its themes counts once) returned on the same bases the
-- themes use. Nothing else in the file moved.
--
-- 2026-12-16 added the OPTIONAL top-level `sectors` array (version stays 1; an older file lacks it): the breadth universe
-- grouped by Yahoo industry into the rows of sector_groups.yaml, on the same per-stock returns the ecosystems use.
-- No existing CTE or key moved. `sectors_unmapped` {n, industries} (also optional) counts the universe stocks whose
-- non-blank industry no row claims (Shell Companies excluded) and names the 10 commonest such labels.
--
-- 2026-11-16 added two OPTIONAL top-level keys (version stays 1; an older file simply lacks them): `moves_4pct`
-- (universe stocks that closed up / down 4% or more vs the previous session, two more counts over `uni`) and
-- `regime` (Apollo's market regime label, how long it has held, its net-score line and five readings, plus the
-- newest 60 labels, read from mi_market_regime). No existing CTE or key moved.
--
-- ⚠ DATES ARE TAKEN FROM THE DATA, NEVER FROM THE CLOCK. The cron also runs on Saturday and
-- Sunday, so the calendar date is not a trading day. A "session" is a trade_date carrying at
-- least 3,000 rows that join mi_security_types as CS/ADRC; as_of is the newest one. The
-- 3,000 bar guards a partial ingest (an on-demand fetch writes a handful of rows stamped with
-- the calendar date — the same stray-row failure the theme export's usable_score_date fixes).
-- Every window below is counted in those sessions by index (0 = as_of, 1 = the session
-- before it, ...), never by calendar arithmetic.
--
-- PERFORMANCE: mi_daily_closes is ~13.6M rows. Two reads touch it — the session calendar (the
-- last 500 calendar days; the planner runs it as a parallel scan, since the subquery bound is not
-- index-usable) and the price window (the newest 273 sessions, restricted to the universe plus
-- theme members). Prod timing and file size: the SSoT's Cost line. Every per-ticker number is one FILTERed aggregate over
-- that window: no per-row correlated subquery, no 252-row window frame.
WITH latest AS (
    -- bounded by today's ET date: one stray future-dated row must not move the calendar window
    SELECT max(trade_date) AS d FROM mi_daily_closes
     WHERE trade_date <= (now() AT TIME ZONE 'America/New_York')::date
),
cal AS (
    SELECT c.trade_date
      FROM mi_daily_closes c
      JOIN mi_security_types t ON t.ticker = c.ticker
     WHERE c.trade_date >= (SELECT d FROM latest) - 500
       AND c.trade_date <= (SELECT d FROM latest)
       AND t.security_type IN ('CS', 'ADRC')
     GROUP BY c.trade_date
    HAVING count(*) >= 3000
),
sess AS (
    SELECT trade_date, (row_number() OVER (ORDER BY trade_date DESC) - 1)::int AS idx
      FROM cal
),
-- as_of + 272 prior sessions: covers the 252-session high/low lookback, the 210-session
-- stage need, and the prior calendar year's last session (a year holds at most ~253).
win AS (
    SELECT trade_date, idx FROM sess WHERE idx <= 272
),
k AS (
    SELECT (SELECT trade_date FROM sess WHERE idx = 0) AS as_of,
           (SELECT trade_date FROM sess WHERE idx = 1) AS prev_session,
           (SELECT min(trade_date) FROM win)           AS win_start,
           (SELECT max(trade_date) FROM sess
             WHERE trade_date < make_date(extract(year FROM (SELECT trade_date FROM sess WHERE idx = 0))::int, 1, 1)
           ) AS prior_year_end,
           (SELECT min(idx) FROM sess
             WHERE trade_date < make_date(extract(year FROM (SELECT trade_date FROM sess WHERE idx = 0))::int, 1, 1)
           ) AS pye_idx
),
universe AS (
    SELECT d.ticker
      FROM mi_daily_closes d
      JOIN mi_security_types t ON t.ticker = d.ticker
     WHERE d.trade_date = (SELECT as_of FROM k)
       AND t.security_type IN ('CS', 'ADRC')
       AND d.close >= 1.00 AND d.close <> 'NaN'
),
-- Active themes exactly as db.get_active_themes defines them, anchored on as_of instead of
-- the clock: the LATEST row per name inside the 7-day window FIRST, then drop names whose
-- latest row is Retired. Filtering Retired inside the DISTINCT ON would resurrect a freshly
-- retired theme from an older row (the 2026-06-09 #214 bug that function's docstring records).
-- No upper bound on theme_date: a weekend run may hold a theme row dated after as_of, and the
-- membership is TODAY's by design (see theme_membership in the output).
theme_latest AS (
    SELECT DISTINCT ON (name) id, name, stage, tickers, theme_date
      FROM mi_themes
     WHERE theme_date >= (SELECT as_of FROM k) - 7
     ORDER BY name, theme_date DESC, id DESC
),
-- ONE ordering feeds BOTH the themes array and every stock's theme indexes — two orderings is
-- how the stocks map would silently point at the wrong theme.
themes_idx AS (
    SELECT (row_number() OVER (ORDER BY l.name) - 1)::int AS idx,
           l.name, l.stage, l.theme_date, l.tickers, e.e_code
      FROM theme_latest l
      LEFT JOIN mi_theme_ecosystems e ON e.theme_name = l.name
     WHERE l.stage <> 'Retired'
),
members AS (
    SELECT DISTINCT ti.idx, m.ticker
      FROM themes_idx ti
     CROSS JOIN LATERAL unnest(ti.tickers) AS m(ticker)
     WHERE m.ticker IS NOT NULL AND m.ticker <> ''
),
interest AS (
    SELECT ticker FROM universe
    UNION
    SELECT ticker FROM members
),
-- Every per-ticker number in one pass. A bar = a row with close > 0 on a session; a bar
-- with a missing or zero high/low never enters a high/low test (missing OHLC must never
-- count as a new low).
px AS (
    SELECT d.ticker,
           max(d.close) FILTER (WHERE w.idx = 0)  AS c0,
           max(d.close) FILTER (WHERE w.idx = 1)  AS c1,
           max(d.close) FILTER (WHERE w.idx = 5)  AS c5,
           max(d.close) FILTER (WHERE w.idx = 21) AS c21,
           max(d.close) FILTER (WHERE w.idx = 63) AS c63,
           (array_agg(d.close ORDER BY w.idx) FILTER (WHERE w.idx >= k.pye_idx))[1] AS c_ytd,
           max(d.high_price) FILTER (WHERE w.idx = 0 AND d.high_price > 0 AND d.high_price <> 'NaN') AS h0,
           max(d.low_price)  FILTER (WHERE w.idx = 0 AND d.low_price > 0 AND d.low_price <> 'NaN')  AS l0,
           max(d.high_price) FILTER (WHERE w.idx BETWEEN 1 AND 252 AND d.high_price > 0 AND d.high_price <> 'NaN') AS hmax_252,
           min(d.low_price)  FILTER (WHERE w.idx BETWEEN 1 AND 252 AND d.low_price > 0 AND d.low_price <> 'NaN')  AS lmin_252,
           count(*) FILTER (WHERE w.idx BETWEEN 1 AND 252
                              AND d.high_price > 0 AND d.low_price > 0
                              AND d.high_price <> 'NaN' AND d.low_price <> 'NaN')       AS n_hl_252,
           avg(d.close) FILTER (WHERE w.idx BETWEEN 0 AND 149)  AS sma_now,
           avg(d.close) FILTER (WHERE w.idx BETWEEN 20 AND 169) AS sma_20,
           avg(d.close) FILTER (WHERE w.idx BETWEEN 60 AND 209) AS sma_60,
           count(*) FILTER (WHERE w.idx BETWEEN 0 AND 209)      AS n_210
      FROM mi_daily_closes d
      JOIN win w ON w.trade_date = d.trade_date
     CROSS JOIN k
     WHERE d.trade_date BETWEEN k.win_start AND k.as_of
       AND d.close > 0 AND d.close <> 'NaN'
       AND d.ticker IN (SELECT ticker FROM interest)
     GROUP BY d.ticker
),
-- Weinstein stage on the 30-week (150-session) SMA of close. Needs a bar on at least 203 of the
-- 210 sessions ending as_of (150 + the 60-session look-back; up to 7 missing, the same slack as
-- the 245-of-252 high/low rule), else unstaged. Relaxed 2026-11-04 from 'all 210' after the first
-- prod run: 169 of 5,035 names had 1-7 missing bars; 439 are listed under 210 sessions (stay unstaged).
st AS (
    SELECT p.*,
           (p.h0 IS NOT NULL AND p.l0 IS NOT NULL AND p.n_hl_252 >= 245) AS hl_eligible,
           CASE
             WHEN p.c0 IS NULL OR p.n_210 < 203 OR NULLIF(p.sma_20, 0) IS NULL THEN NULL
             WHEN p.sma_now / p.sma_20 - 1 > 0.01
               THEN CASE WHEN p.c0 >= p.sma_now THEN 2 ELSE 3 END
             WHEN p.sma_now / p.sma_20 - 1 < -0.01
               THEN CASE WHEN p.c0 <= p.sma_now THEN 4 ELSE 1 END
             WHEN p.sma_now > p.sma_60 THEN 3
             ELSE 1
           END AS stage
      FROM px p
),
uni AS (
    SELECT u.ticker, s.c0, s.c1, s.h0, s.l0, s.hmax_252, s.lmin_252,
           COALESCE(s.hl_eligible, false) AS hl_eligible, s.stage
      FROM universe u
      LEFT JOIN st s ON s.ticker = u.ticker
),
-- Equal-weighted member returns (strength_map._basket semantics): a member without the bar at
-- either end of a window drops out of that window, an empty basket is null, and the count of
-- members that had the data travels with every number.
theme_ret AS (
    SELECT m.idx,
           count(*) AS n_members,
           array_agg(m.ticker ORDER BY m.ticker) AS member_list,
           round(avg((p.c0 / p.c1    - 1) * 100)::numeric, 2) AS ret_1d,
           count(p.c0 / p.c1)                                 AS n_1d,
           round(avg((p.c0 / p.c5    - 1) * 100)::numeric, 2) AS ret_5d,
           count(p.c0 / p.c5)                                 AS n_5d,
           round(avg((p.c0 / p.c21   - 1) * 100)::numeric, 2) AS ret_21d,
           count(p.c0 / p.c21)                                AS n_21d,
           round(avg((p.c0 / p.c63   - 1) * 100)::numeric, 2) AS ret_63d,
           count(p.c0 / p.c63)                                AS n_63d,
           round(avg((p.c0 / p.c_ytd - 1) * 100)::numeric, 2) AS ret_ytd,
           count(p.c0 / p.c_ytd)                              AS n_ytd
      FROM members m
      LEFT JOIN px p ON p.ticker = m.ticker
     GROUP BY m.idx
),
member_of AS (
    SELECT ticker, array_agg(idx ORDER BY idx) AS idxs
      FROM members
     GROUP BY ticker
),
-- 2026-12-16 — SECTOR ROWS. The industry -> row map is copied from sector_groups.yaml by scripts/gen_sector_values.py
-- (the marked block; tests/test_sector_groups.py fails the build if it drifts). A universe stock sits in the row its
-- Yahoo industry (mi_ticker_overrides.industry) maps to; a stock with no label, or a label in no row, sits in none.
-- BEGIN GENERATED sector_map (scripts/gen_sector_values.py from sector_groups.yaml — do not hand-edit)
sector_map AS (
    SELECT v.industry, v.code, v.name, v.ord
      FROM (VALUES
        ('Semiconductors', 'S-SEMI', 'Semiconductors', 0),
        ('Semiconductor Equipment & Materials', 'S-SEMI', 'Semiconductors', 0),
        ('Software - Application', 'S-SOFT', 'Software', 1),
        ('Software - Infrastructure', 'S-SOFT', 'Software', 1),
        ('Information Technology Services', 'S-ITSVC', 'IT services', 2),
        ('Computer Hardware', 'S-HW', 'Hardware & networking', 3),
        ('Communication Equipment', 'S-HW', 'Hardware & networking', 3),
        ('Electronic Components', 'S-HW', 'Hardware & networking', 3),
        ('Scientific & Technical Instruments', 'S-HW', 'Hardware & networking', 3),
        ('Electronics & Computer Distribution', 'S-HW', 'Hardware & networking', 3),
        ('Consumer Electronics', 'S-HW', 'Hardware & networking', 3),
        ('Internet Content & Information', 'S-INET', 'Internet', 4),
        ('Internet Retail', 'S-INET', 'Internet', 4),
        ('Telecom Services', 'S-TELE', 'Telecom', 5),
        ('Entertainment', 'S-MEDIA', 'Media & gaming', 6),
        ('Broadcasting', 'S-MEDIA', 'Media & gaming', 6),
        ('Publishing', 'S-MEDIA', 'Media & gaming', 6),
        ('Advertising Agencies', 'S-MEDIA', 'Media & gaming', 6),
        ('Electronic Gaming & Multimedia', 'S-MEDIA', 'Media & gaming', 6),
        ('Biotechnology', 'S-BIOTECH', 'Biotechnology', 7),
        ('Drug Manufacturers - General', 'S-PHARMA', 'Pharma', 8),
        ('Drug Manufacturers - Specialty & Generic', 'S-PHARMA', 'Pharma', 8),
        ('Medical Devices', 'S-MEDDEV', 'Medical devices & diagnostics', 9),
        ('Medical Instruments & Supplies', 'S-MEDDEV', 'Medical devices & diagnostics', 9),
        ('Diagnostics & Research', 'S-MEDDEV', 'Medical devices & diagnostics', 9),
        ('Medical Care Facilities', 'S-HCSVC', 'Healthcare services', 10),
        ('Healthcare Plans', 'S-HCSVC', 'Healthcare services', 10),
        ('Health Information Services', 'S-HCSVC', 'Healthcare services', 10),
        ('Medical Distribution', 'S-HCSVC', 'Healthcare services', 10),
        ('Banks - Regional', 'S-BANKS', 'Banks', 11),
        ('Banks - Diversified', 'S-BANKS', 'Banks', 11),
        ('Mortgage Finance', 'S-BANKS', 'Banks', 11),
        ('Capital Markets', 'S-BROKER', 'Brokers, exchanges & asset managers', 12),
        ('Asset Management', 'S-BROKER', 'Brokers, exchanges & asset managers', 12),
        ('Financial Data & Stock Exchanges', 'S-BROKER', 'Brokers, exchanges & asset managers', 12),
        ('Financial Conglomerates', 'S-BROKER', 'Brokers, exchanges & asset managers', 12),
        ('Credit Services', 'S-CONSFIN', 'Consumer finance', 13),
        ('Insurance - Property & Casualty', 'S-INS', 'Insurance', 14),
        ('Insurance - Life', 'S-INS', 'Insurance', 14),
        ('Insurance Brokers', 'S-INS', 'Insurance', 14),
        ('Insurance - Specialty', 'S-INS', 'Insurance', 14),
        ('Insurance - Reinsurance', 'S-INS', 'Insurance', 14),
        ('Insurance - Diversified', 'S-INS', 'Insurance', 14),
        ('Oil & Gas E&P', 'S-OILGAS', 'Oil & gas', 15),
        ('Oil & Gas Integrated', 'S-OILGAS', 'Oil & gas', 15),
        ('Oil & Gas Drilling', 'S-OILGAS', 'Oil & gas', 15),
        ('Oil & Gas Refining & Marketing', 'S-OILGAS', 'Oil & gas', 15),
        ('Oil & Gas Equipment & Services', 'S-OILSVC', 'Oilfield services', 16),
        ('Oil & Gas Midstream', 'S-MIDSTR', 'Midstream', 17),
        ('Uranium', 'S-URCOAL', 'Uranium & coal', 18),
        ('Thermal Coal', 'S-URCOAL', 'Uranium & coal', 18),
        ('Coking Coal', 'S-URCOAL', 'Uranium & coal', 18),
        ('Utilities - Regulated Electric', 'S-UTIL', 'Utilities', 19),
        ('Utilities - Renewable', 'S-UTIL', 'Utilities', 19),
        ('Utilities - Regulated Gas', 'S-UTIL', 'Utilities', 19),
        ('Utilities - Independent Power Producers', 'S-UTIL', 'Utilities', 19),
        ('Utilities - Regulated Water', 'S-UTIL', 'Utilities', 19),
        ('Utilities - Diversified', 'S-UTIL', 'Utilities', 19),
        ('Solar', 'S-SOLAR', 'Solar', 20),
        ('Aerospace & Defense', 'S-AERO', 'Aerospace & defense', 21),
        ('Specialty Industrial Machinery', 'S-MACH', 'Machinery & electrical', 22),
        ('Electrical Equipment & Parts', 'S-MACH', 'Machinery & electrical', 22),
        ('Farm & Heavy Construction Machinery', 'S-MACH', 'Machinery & electrical', 22),
        ('Tools & Accessories', 'S-MACH', 'Machinery & electrical', 22),
        ('Metal Fabrication', 'S-MACH', 'Machinery & electrical', 22),
        ('Conglomerates', 'S-MACH', 'Machinery & electrical', 22),
        ('Engineering & Construction', 'S-CONSTR', 'Construction & building', 23),
        ('Building Products & Equipment', 'S-CONSTR', 'Construction & building', 23),
        ('Building Materials', 'S-CONSTR', 'Construction & building', 23),
        ('Residential Construction', 'S-CONSTR', 'Construction & building', 23),
        ('Infrastructure Operations', 'S-CONSTR', 'Construction & building', 23),
        ('Trucking', 'S-TRANS', 'Transports', 24),
        ('Railroads', 'S-TRANS', 'Transports', 24),
        ('Integrated Freight & Logistics', 'S-TRANS', 'Transports', 24),
        ('Marine Shipping', 'S-TRANS', 'Transports', 24),
        ('Airlines', 'S-TRANS', 'Transports', 24),
        ('Airports & Air Services', 'S-TRANS', 'Transports', 24),
        ('Specialty Business Services', 'S-BIZSVC', 'Business services', 25),
        ('Consulting Services', 'S-BIZSVC', 'Business services', 25),
        ('Staffing & Employment Services', 'S-BIZSVC', 'Business services', 25),
        ('Security & Protection Services', 'S-BIZSVC', 'Business services', 25),
        ('Rental & Leasing Services', 'S-BIZSVC', 'Business services', 25),
        ('Waste Management', 'S-BIZSVC', 'Business services', 25),
        ('Pollution & Treatment Controls', 'S-BIZSVC', 'Business services', 25),
        ('Industrial Distribution', 'S-BIZSVC', 'Business services', 25),
        ('Business Equipment & Supplies', 'S-BIZSVC', 'Business services', 25),
        ('Gold', 'S-GOLD', 'Gold & silver miners', 26),
        ('Silver', 'S-GOLD', 'Gold & silver miners', 26),
        ('Other Precious Metals & Mining', 'S-GOLD', 'Gold & silver miners', 26),
        ('Copper', 'S-METALS', 'Metals & steel', 27),
        ('Aluminum', 'S-METALS', 'Metals & steel', 27),
        ('Steel', 'S-METALS', 'Metals & steel', 27),
        ('Other Industrial Metals & Mining', 'S-METALS', 'Metals & steel', 27),
        ('Specialty Chemicals', 'S-CHEM', 'Chemicals', 28),
        ('Chemicals', 'S-CHEM', 'Chemicals', 28),
        ('Agricultural Inputs', 'S-CHEM', 'Chemicals', 28),
        ('Lumber & Wood Production', 'S-CHEM', 'Chemicals', 28),
        ('Paper & Paper Products', 'S-CHEM', 'Chemicals', 28),
        ('Packaging & Containers', 'S-CHEM', 'Chemicals', 28),
        ('Auto Manufacturers', 'S-AUTO', 'Autos', 29),
        ('Auto Parts', 'S-AUTO', 'Autos', 29),
        ('Auto & Truck Dealerships', 'S-AUTO', 'Autos', 29),
        ('Recreational Vehicles', 'S-AUTO', 'Autos', 29),
        ('Specialty Retail', 'S-RETAIL', 'Retail', 30),
        ('Apparel Retail', 'S-RETAIL', 'Retail', 30),
        ('Department Stores', 'S-RETAIL', 'Retail', 30),
        ('Discount Stores', 'S-RETAIL', 'Retail', 30),
        ('Home Improvement Retail', 'S-RETAIL', 'Retail', 30),
        ('Grocery Stores', 'S-RETAIL', 'Retail', 30),
        ('Pharmaceutical Retailers', 'S-RETAIL', 'Retail', 30),
        ('Restaurants', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Travel Services', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Lodging', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Resorts & Casinos', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Gambling', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Leisure', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Personal Services', 'S-LEISURE', 'Restaurants, travel & leisure', 31),
        ('Apparel Manufacturing', 'S-APPAREL', 'Apparel & home goods', 32),
        ('Footwear & Accessories', 'S-APPAREL', 'Apparel & home goods', 32),
        ('Luxury Goods', 'S-APPAREL', 'Apparel & home goods', 32),
        ('Textile Manufacturing', 'S-APPAREL', 'Apparel & home goods', 32),
        ('Furnishings, Fixtures & Appliances', 'S-APPAREL', 'Apparel & home goods', 32),
        ('Packaged Foods', 'S-STAPLES', 'Consumer staples', 33),
        ('Beverages - Non-Alcoholic', 'S-STAPLES', 'Consumer staples', 33),
        ('Beverages - Brewers', 'S-STAPLES', 'Consumer staples', 33),
        ('Beverages - Wineries & Distilleries', 'S-STAPLES', 'Consumer staples', 33),
        ('Household & Personal Products', 'S-STAPLES', 'Consumer staples', 33),
        ('Tobacco', 'S-STAPLES', 'Consumer staples', 33),
        ('Confectioners', 'S-STAPLES', 'Consumer staples', 33),
        ('Farm Products', 'S-STAPLES', 'Consumer staples', 33),
        ('Food Distribution', 'S-STAPLES', 'Consumer staples', 33),
        ('Education & Training Services', 'S-EDU', 'Education', 34),
        ('REIT - Retail', 'S-REAL', 'Real estate', 35),
        ('REIT - Industrial', 'S-REAL', 'Real estate', 35),
        ('REIT - Residential', 'S-REAL', 'Real estate', 35),
        ('REIT - Office', 'S-REAL', 'Real estate', 35),
        ('REIT - Healthcare Facilities', 'S-REAL', 'Real estate', 35),
        ('REIT - Hotel & Motel', 'S-REAL', 'Real estate', 35),
        ('REIT - Specialty', 'S-REAL', 'Real estate', 35),
        ('REIT - Mortgage', 'S-REAL', 'Real estate', 35),
        ('REIT - Diversified', 'S-REAL', 'Real estate', 35),
        ('Real Estate Services', 'S-REAL', 'Real estate', 35),
        ('Real Estate - Development', 'S-REAL', 'Real estate', 35),
        ('Real Estate - Diversified', 'S-REAL', 'Real estate', 35)
      ) AS v(industry, code, name, ord)
),
-- END GENERATED sector_map
-- One row per (sector, universe ticker). Universe only (never a theme member outside it): a sector describes the
-- breadth universe, so the rows and the adv/dec counts speak about the same stocks.
sector_stock AS (
    SELECT sm.code, u.ticker
      FROM universe u
      JOIN mi_ticker_overrides o ON o.ticker = u.ticker
      JOIN sector_map sm ON sm.industry = o.industry
),
-- The eco_ret rule over those members: equal-weighted mean of the SAME per-stock returns (same px, same session
-- bases), a member without both closes drops out of that window, n_ counts the ones that had them, up_ the positive.
sector_ret AS (
    SELECT ss.code,
           count(*) AS n_members,
           array_agg(ss.ticker ORDER BY ss.ticker) AS member_list,
           round(avg((p.c0 / p.c1    - 1) * 100)::numeric, 2) AS ret_1d,
           count(p.c0 / p.c1)                                 AS n_1d,
           count(*) FILTER (WHERE p.c0 > p.c1)                AS up_1d,
           round(avg((p.c0 / p.c5    - 1) * 100)::numeric, 2) AS ret_5d,
           count(p.c0 / p.c5)                                 AS n_5d,
           count(*) FILTER (WHERE p.c0 > p.c5)                AS up_5d,
           round(avg((p.c0 / p.c21   - 1) * 100)::numeric, 2) AS ret_21d,
           count(p.c0 / p.c21)                                AS n_21d,
           count(*) FILTER (WHERE p.c0 > p.c21)               AS up_21d,
           round(avg((p.c0 / p.c63   - 1) * 100)::numeric, 2) AS ret_63d,
           count(p.c0 / p.c63)                                AS n_63d,
           count(*) FILTER (WHERE p.c0 > p.c63)               AS up_63d,
           round(avg((p.c0 / p.c_ytd - 1) * 100)::numeric, 2) AS ret_ytd,
           count(p.c0 / p.c_ytd)                              AS n_ytd,
           count(*) FILTER (WHERE p.c0 > p.c_ytd)             AS up_ytd
      FROM sector_stock ss
      LEFT JOIN px p ON p.ticker = ss.ticker
     GROUP BY ss.code
),
-- Coverage of the map itself: universe stocks with a NON-BLANK industry label that no row claims (Shell Companies is left
-- out by decision, and is not a gap). The dashboard shows the count and the top labels, so a new Yahoo industry that
-- needs a row is seen the night it appears.
sector_unmapped AS (
    SELECT o.industry, count(*) AS n
      FROM universe u
      JOIN mi_ticker_overrides o ON o.ticker = u.ticker
      LEFT JOIN sector_map sm ON sm.industry = o.industry
     WHERE sm.industry IS NULL AND btrim(o.industry) <> '' AND o.industry <> 'Shell Companies'
     GROUP BY o.industry
),
-- Every row of the map is listed, in YAML order, even one with no members (then 0 members and null returns).
sector_rows AS (
    SELECT DISTINCT code, name, ord FROM sector_map
),
-- #722 — ECOSYSTEM GROUPS. The curated names, copied VERBATIM from theme_ecosystems.yaml (the SSoT for the E-*
-- axis); tests/test_719_export_breadth_sql.py fails the build if this list and the YAML disagree, so a renamed
-- or added ecosystem cannot reach the page unnoticed. 'Unassigned' prints as 'Other' and an unknown code (an
-- auto-promoted one) prints as its code — both in the output block below, not here, so this list stays the YAML.
eco_names AS (
    SELECT v.e_code, v.name
      FROM (VALUES
        ('E-CYBR', 'Cybersecurity'),
        ('E-AISEMI', 'AI silicon & semiconductors'),
        ('E-AIINFRA', 'AI cloud & datacenter'),
        ('E-SAAS', 'Enterprise software'),
        ('E-BIO', 'Biotech & therapeutics'),
        ('E-MEDTECH', 'Devices & diagnostics'),
        ('E-INS', 'Insurance'),
        ('E-BANKFIN', 'Banks / fintech / brokers'),
        ('E-REIT', 'Real estate / REITs'),
        ('E-ENER', 'Energy'),
        ('E-METAL', 'Metals & mining'),
        ('E-DEF', 'Defense & space'),
        ('E-TRANS', 'Transport & logistics'),
        ('E-CONS', 'Consumer / retail / dining'),
        ('E-INDL', 'Industrials / power'),
        ('E-CRYPTO', 'Crypto infrastructure'),
        ('E-COMM', 'Communications & media'),
        ('E-HLTH', 'Healthcare services'),
        ('E-QUANTUM', 'Quantum computing'),
        ('E-ROBOT', 'Robotics & automation'),
        ('E-UNASSIGNED', 'Unassigned')
      ) AS v(e_code, name)
),
-- One row per (ecosystem, UNIQUE ticker): a stock in several of one ecosystem's themes is ONE row, so it counts
-- once in that group's size, return and up-count. A theme with no mi_theme_ecosystems row (e_code null) files under
-- E-UNASSIGNED, the catch-all the /themes board uses (theme_ecosystems.py); themes[].e_code itself stays null.
eco_members AS (
    SELECT DISTINCT COALESCE(ti.e_code, 'E-UNASSIGNED') AS code, m.ticker
      FROM members m
      JOIN themes_idx ti ON ti.idx = m.idx
),
-- The theme_ret rule over those unique members: equal-weighted mean, a member without both closes drops out of that
-- window, n_ counts the ones that had them, up_ counts those with a positive return. Same px, same session bases.
eco_ret AS (
    SELECT em.code,
           count(*) AS n_members,
           round(avg((p.c0 / p.c1    - 1) * 100)::numeric, 2) AS ret_1d,
           count(p.c0 / p.c1)                                 AS n_1d,
           count(*) FILTER (WHERE p.c0 > p.c1)                AS up_1d,
           round(avg((p.c0 / p.c5    - 1) * 100)::numeric, 2) AS ret_5d,
           count(p.c0 / p.c5)                                 AS n_5d,
           count(*) FILTER (WHERE p.c0 > p.c5)                AS up_5d,
           round(avg((p.c0 / p.c21   - 1) * 100)::numeric, 2) AS ret_21d,
           count(p.c0 / p.c21)                                AS n_21d,
           count(*) FILTER (WHERE p.c0 > p.c21)               AS up_21d,
           round(avg((p.c0 / p.c63   - 1) * 100)::numeric, 2) AS ret_63d,
           count(p.c0 / p.c63)                                AS n_63d,
           count(*) FILTER (WHERE p.c0 > p.c63)               AS up_63d,
           round(avg((p.c0 / p.c_ytd - 1) * 100)::numeric, 2) AS ret_ytd,
           count(p.c0 / p.c_ytd)                              AS n_ytd,
           count(*) FILTER (WHERE p.c0 > p.c_ytd)             AS up_ytd
      FROM eco_members em
      LEFT JOIN px p ON p.ticker = em.ticker
     GROUP BY em.code
),
-- Every ecosystem that holds an exported theme, with those themes' positions in the themes array (a theme with no
-- members still places its group here; the group then has zero members and null returns).
eco_themes AS (
    SELECT COALESCE(ti.e_code, 'E-UNASSIGNED') AS code,
           array_agg(ti.idx ORDER BY ti.idx) AS theme_idx
      FROM themes_idx ti
     GROUP BY COALESCE(ti.e_code, 'E-UNASSIGNED')
),
-- The theme export's rule, verbatim (export_theme_snapshot.sql): the newest score_date that
-- looks like a full RS run, never max(score_date) — a single on-demand lookup writes a
-- one-row day that max() would pick, emptying every rank.
usable_score_date AS (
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
ranks AS (
    SELECT ticker, rs_rank
      FROM mi_stock_scores
     WHERE score_date = (SELECT score_date FROM usable_score_date)
       AND ticker IN (SELECT ticker FROM interest)
),
-- Apollo's market regime, one row per trading day, newest first (rn 1 = the newest row dated at or before today's
-- ET date: one stray future-dated row must not become the label shown). The five readings are rounded to one
-- decimal; a NaN or infinite reading is null, never the string 'NaN'. `summary` is the morning brief's line
-- (briefing.py): the description trimmed, its first line (the verdict) skipped, then the first non-empty line.
regime_rows AS (
    SELECT r.regime_date, r.regime,
           (row_number() OVER (ORDER BY r.regime_date DESC))::int AS rn,
           (SELECT btrim(l.line, ' ' || chr(9) || chr(13))
              FROM regexp_split_to_table(btrim(r.description, ' ' || chr(9) || chr(10) || chr(13)), chr(10))
                   WITH ORDINALITY AS l(line, n)
             WHERE l.n > 1 AND btrim(l.line, ' ' || chr(9) || chr(13)) <> ''
             ORDER BY l.n
             LIMIT 1) AS summary,
           CASE WHEN r.spy_vs_50ma  IN ('NaN', 'Infinity', '-Infinity') THEN NULL ELSE round(r.spy_vs_50ma::numeric, 1)  END AS spy_vs_50ma,
           CASE WHEN r.spy_vs_200ma IN ('NaN', 'Infinity', '-Infinity') THEN NULL ELSE round(r.spy_vs_200ma::numeric, 1) END AS spy_vs_200ma,
           CASE WHEN r.qqq_vs_50ma  IN ('NaN', 'Infinity', '-Infinity') THEN NULL ELSE round(r.qqq_vs_50ma::numeric, 1)  END AS qqq_vs_50ma,
           CASE WHEN r.vix          IN ('NaN', 'Infinity', '-Infinity') THEN NULL ELSE round(r.vix::numeric, 1)          END AS vix,
           CASE WHEN r.t2108        IN ('NaN', 'Infinity', '-Infinity') THEN NULL ELSE round(r.t2108::numeric, 1)        END AS t2108
      FROM mi_market_regime r
     WHERE r.regime_date <= (now() AT TIME ZONE 'America/New_York')::date
)
SELECT json_build_object(
    'version', 1,
    'generated_at', to_char(now() AT TIME ZONE 'America/New_York',
                            'YYYY-MM-DD"T"HH24:MI:SS') || ' ET',
    'as_of', (SELECT as_of FROM k),
    'prev_session', (SELECT prev_session FROM k),
    'prior_year_end', (SELECT prior_year_end FROM k),
    'score_date', (SELECT score_date FROM usable_score_date),
    'theme_membership', 'today',
    'universe', json_build_object('n', (SELECT count(*) FROM uni)),
    'highs_lows', (
        SELECT json_build_object(
            'eligible_n', count(*) FILTER (WHERE hl_eligible),
            'new_highs',  count(*) FILTER (WHERE hl_eligible AND h0 >= hmax_252),
            'new_lows',   count(*) FILTER (WHERE hl_eligible AND l0 <= lmin_252))
          FROM uni),
    'adv_dec', (
        SELECT json_build_object(
            'advances',  count(*) FILTER (WHERE c1 IS NOT NULL AND c0 > c1),
            'declines',  count(*) FILTER (WHERE c1 IS NOT NULL AND c0 < c1),
            'unchanged', count(*) FILTER (WHERE c1 IS NOT NULL AND c0 = c1),
            'no_prior',  count(*) FILTER (WHERE c1 IS NULL))
          FROM uni),
    'moves_4pct', (
        SELECT json_build_object(
            'up',   count(*) FILTER (WHERE c1 IS NOT NULL AND c0 >= c1 * 1.04),
            'down', count(*) FILTER (WHERE c1 IS NOT NULL AND c0 <= c1 * 0.96))
          FROM uni),
    -- No regime row at or before today => this subquery returns no row => JSON null (the page omits the strip).
    -- days_in_label = how many of the newest rows carry the newest label before a different one appears.
    'regime', (
        SELECT json_build_object(
            'date', r.regime_date,
            'label', r.regime,
            'days_in_label', COALESCE((SELECT min(x.rn) - 1 FROM regime_rows x WHERE x.regime <> r.regime),
                                      (SELECT count(*) FROM regime_rows)),
            'summary', r.summary,
            'spy_vs_50ma', r.spy_vs_50ma,
            'spy_vs_200ma', r.spy_vs_200ma,
            'qqq_vs_50ma', r.qqq_vs_50ma,
            'vix', r.vix,
            't2108', r.t2108,
            'history', (SELECT json_agg(json_build_object('date', h.regime_date, 'label', h.regime)
                                        ORDER BY h.regime_date)
                          FROM regime_rows h WHERE h.rn <= 60))
          FROM regime_rows r
         WHERE r.rn = 1),
    'stages', (
        SELECT json_build_object(
            '1', count(*) FILTER (WHERE stage = 1),
            '2', count(*) FILTER (WHERE stage = 2),
            '3', count(*) FILTER (WHERE stage = 3),
            '4', count(*) FILTER (WHERE stage = 4),
            'unstaged', count(*) FILTER (WHERE stage IS NULL))
          FROM uni),
    'themes', (
        SELECT COALESCE(json_agg(json_build_object(
                   'idx', ti.idx,
                   'name', ti.name,
                   'stage', ti.stage,
                   'e_code', ti.e_code,
                   'theme_date', ti.theme_date,
                   'n_members', COALESCE(tr.n_members, 0),
                   'members', COALESCE(to_json(tr.member_list), '[]'::json),
                   'ret_1d', tr.ret_1d,   'n_1d', COALESCE(tr.n_1d, 0),
                   'ret_5d', tr.ret_5d,   'n_5d', COALESCE(tr.n_5d, 0),
                   'ret_21d', tr.ret_21d, 'n_21d', COALESCE(tr.n_21d, 0),
                   'ret_63d', tr.ret_63d, 'n_63d', COALESCE(tr.n_63d, 0),
                   'ret_ytd', tr.ret_ytd, 'n_ytd', COALESCE(tr.n_ytd, 0)
               ) ORDER BY ti.idx), '[]'::json)
          FROM themes_idx ti
          LEFT JOIN theme_ret tr ON tr.idx = ti.idx),
    'ecosystems', (
        SELECT COALESCE(json_agg(json_build_object(
                   'code', et.code,
                   'name', CASE WHEN et.code = 'E-UNASSIGNED' THEN 'Other' ELSE COALESCE(en.name, et.code) END,
                   'theme_idx', to_json(et.theme_idx),
                   'n_members', COALESCE(er.n_members, 0),
                   'ret_1d', er.ret_1d,   'n_1d', COALESCE(er.n_1d, 0),   'up_1d', COALESCE(er.up_1d, 0),
                   'ret_5d', er.ret_5d,   'n_5d', COALESCE(er.n_5d, 0),   'up_5d', COALESCE(er.up_5d, 0),
                   'ret_21d', er.ret_21d, 'n_21d', COALESCE(er.n_21d, 0), 'up_21d', COALESCE(er.up_21d, 0),
                   'ret_63d', er.ret_63d, 'n_63d', COALESCE(er.n_63d, 0), 'up_63d', COALESCE(er.up_63d, 0),
                   'ret_ytd', er.ret_ytd, 'n_ytd', COALESCE(er.n_ytd, 0), 'up_ytd', COALESCE(er.up_ytd, 0)
               ) ORDER BY et.code), '[]'::json)
          FROM eco_themes et
          LEFT JOIN eco_names en ON en.e_code = et.code
          LEFT JOIN eco_ret er   ON er.code = et.code),
    'sectors', (
        SELECT COALESCE(json_agg(json_build_object(
                   'code', sr.code,
                   'name', sr.name,
                   'members', COALESCE(to_json(sx.member_list), '[]'::json),
                   'n_members', COALESCE(sx.n_members, 0),
                   'ret_1d', sx.ret_1d,   'n_1d', COALESCE(sx.n_1d, 0),   'up_1d', COALESCE(sx.up_1d, 0),
                   'ret_5d', sx.ret_5d,   'n_5d', COALESCE(sx.n_5d, 0),   'up_5d', COALESCE(sx.up_5d, 0),
                   'ret_21d', sx.ret_21d, 'n_21d', COALESCE(sx.n_21d, 0), 'up_21d', COALESCE(sx.up_21d, 0),
                   'ret_63d', sx.ret_63d, 'n_63d', COALESCE(sx.n_63d, 0), 'up_63d', COALESCE(sx.up_63d, 0),
                   'ret_ytd', sx.ret_ytd, 'n_ytd', COALESCE(sx.n_ytd, 0), 'up_ytd', COALESCE(sx.up_ytd, 0)
               ) ORDER BY sr.ord), '[]'::json)
          FROM sector_rows sr
          LEFT JOIN sector_ret sx ON sx.code = sr.code),
    'sectors_unmapped', json_build_object(
        'n', (SELECT COALESCE(sum(n), 0)::int FROM sector_unmapped),
        'industries', (SELECT COALESCE(json_agg(t.industry ORDER BY t.n DESC, t.industry), '[]'::json)
                         FROM (SELECT industry, n FROM sector_unmapped ORDER BY n DESC, industry LIMIT 10) t)),
    'stocks', (
        SELECT COALESCE(json_object_agg(i.ticker, json_build_array(
                   s.stage, r.rs_rank, COALESCE(to_json(mo.idxs), '[]'::json)
               ) ORDER BY i.ticker), '{}'::json)
          FROM interest i
          LEFT JOIN st s         ON s.ticker = i.ticker
          LEFT JOIN ranks r      ON r.ticker = i.ticker
          LEFT JOIN member_of mo ON mo.ticker = i.ticker),
    'definitions', json_build_object(
        'session',
            'A trading session is a date on which at least 3,000 common stocks or ADRs (security type CS or ADRC) have a daily bar. Dates come from the data, never the clock, so a weekend run still reads the last real session and a partial ingest is skipped.',
        'as_of',
            'The newest session. Every number in this file is as of its close.',
        'universe',
            'Common stocks and ADRs (CS, ADRC) that closed at 1.00 dollar or more on the as_of session.',
        'new_highs_lows',
            'A new high: the as_of high is at or above the highest high of the 252 sessions before as_of (as_of itself excluded). A new low: the as_of low is at or below the lowest low of those 252 sessions. Only universe stocks with a usable bar (high and low above zero) on at least 245 of those 252 sessions, and on as_of, are eligible (eligible_n). A missing or zero high or low never counts.',
        'advances_declines',
            'A universe stock advances if its as_of close is above its close on the previous session, declines if below, unchanged if equal. A stock with no bar on the previous session is counted in no_prior, not in the three.',
        'moves_4pct',
            'Up 4%: a universe stock whose as_of close is 4% or more above its close on the previous session (at or above 1.04 times it). Down 4%: its as_of close is 4% or more below (at or below 0.96 times it). A stock with no bar on the previous session is in neither.',
        'regime',
            'Apollo''s market regime, from index trend (SPY and QQQ against their 50-day averages, SPY against its 200-day), the VIX and the share of stocks above their 40-day average. It is the same label the morning brief shows. date is the day it was last computed, days_in_label counts the trading days in a row it has held, summary is the brief''s net-score line, and history is the newest 60 days, oldest first. Display only here.',
        'stage',
            'Weinstein stage on the 30-week line: the average close of the 150 sessions ending as_of. Its slope compares it with the same average ending 20 sessions earlier: rising if more than 1% higher, falling if more than 1% lower, flat otherwise. Rising: stage 2 if the as_of close is at or above the line, else stage 3. Falling: stage 4 if the close is at or below the line, else stage 1. Flat: stage 3 if the line is above where it stood 60 sessions earlier (it came from an advance), else stage 1. A stock missing more than 7 of the 210 sessions ending as_of (or listed for fewer) is unstaged. Stages 1-4 plus unstaged add up to the universe.',
        'themes',
            'The active themes: each name''s newest theme row dated no earlier than 7 days before as_of (a row dated after as_of counts), dropped if that newest row is Retired.',
        'ecosystems',
            'The active themes grouped by ecosystem (the curated group each theme is filed under; a theme with no group is filed under Other). A group counts each stock once, however many of its themes hold it. Its return is the equal-weighted average of those unique stocks'' returns, measured exactly as a theme''s is (see theme_returns); n_ counts the stocks that had both closes and up_ counts those with a positive return. A stock held by themes in two groups counts once in each.',
        'sectors',
            'Sector rows: the breadth universe grouped by Yahoo industry into about 36 hand-listed rows (sector_groups.yaml). A stock sits in the row its industry label maps to; a stock with no label sits in no row, so n_members shows how much of a row is covered. Its return is the equal-weighted average of its stocks'' returns, measured exactly as a theme''s is (see theme_returns); n_ counts the stocks that had both closes and up_ counts those with a positive return. Shell companies are left out.',
        'theme_returns',
            'Equal-weighted average of member returns in percent, from the close 1, 5, 21 or 63 sessions before as_of (Today, 1W, 1M, 3M) to the as_of close; YTD is from the last close on or before the prior calendar year''s last session. A member without both closes drops out of that window; n_ counts the members that had them; a window no member could fill is null.',
        'theme_membership',
            'Membership is TODAY''s list, applied to every window. Over 1M, 3M and YTD this flatters a theme: names often joined it because they had already run.',
        'stocks',
            'One entry per universe stock and per active-theme member: [stage 1-4 or null, RS rank or null, indexes into themes]. The RS rank is from the newest full nightly RS run (score_date) and ranks only the roughly 2,400 names that run keeps.',
        'not_claimed',
            'Display only. Nothing here feeds a trade, a grade, an alert or any sizing.'
    )
)
-- No session at all (an empty or broken calendar) => ZERO rows, so psql prints nothing and the
-- nightly guard's 200-byte floor rejects it. Without this the definitions text alone would carry
-- an all-null file past that floor and publish it.
  FROM k
 WHERE k.as_of IS NOT NULL;
