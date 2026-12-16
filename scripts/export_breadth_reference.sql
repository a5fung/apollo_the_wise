-- #723 — read-only export of the LIVE-BREADTH REFERENCE (export_breadth_reference): what the
-- intraday job (agents/market_intelligence/breadth_live.py) compares today's Alpaca snapshots
-- against. One row per ticker of interest: the last close, the 252-session high and low ENDING at
-- that close, the high/low eligibility, whether the name is in the universe, and its theme
-- indexes; plus the active themes and their ecosystem groups, so the live job is pure arithmetic.
--
-- SSoT: docs/architecture/market_breadth_snapshot.md §"Live breadth (#723)". The session, universe,
-- NaN and usable-bar rules are the nightly snapshot's (export_breadth_snapshot.sql), copied — the
-- two files must keep saying the same thing. tests/test_723_breadth_live.py pins the copies.
--
-- Emits ONE JSON object on stdout. Run read-only by scripts/auto_export_snapshots.sh as a second
-- GUARDED step (a failure here never blocks the other snapshots):
--   docker exec -i apollo-postgres psql -U apollo -d apollo -A -t -X -v ON_ERROR_STOP=1 \
--     -f - < export_breadth_reference.sql > apollo_breadth_reference.json
--
-- READ-ONLY: one SELECT. Display only — no money path, no grade, no alert input.
--
-- ⚠ THE WINDOW DIFFERS FROM THE NIGHTLY'S ON PURPOSE. The nightly tests the as_of bar against the
-- 252 sessions BEFORE it (idx 1..252). The live job tests TODAY's bar (not yet in the table)
-- against the 252 sessions ending at the last close — idx 0..251 here — so as_of is INSIDE this
-- window. hl_eligible here = usable bars on >= 245 of those 252; the live job adds the nightly's
-- other half (a usable bar TODAY) from the snapshot itself.
--
-- ⚠ DATES ARE TAKEN FROM THE DATA, NEVER FROM THE CLOCK (the nightly's rule, same CTEs).
WITH latest AS (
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
-- the 252 sessions ending at as_of: idx 0..251
win AS (
    SELECT trade_date, idx FROM sess WHERE idx <= 251
),
k AS (
    SELECT (SELECT trade_date FROM sess WHERE idx = 0) AS as_of,
           (SELECT min(trade_date) FROM win)           AS win_start
),
universe AS (
    SELECT d.ticker
      FROM mi_daily_closes d
      JOIN mi_security_types t ON t.ticker = d.ticker
     WHERE d.trade_date = (SELECT as_of FROM k)
       AND t.security_type IN ('CS', 'ADRC')
       AND d.close >= 1.00 AND d.close <> 'NaN'
),
theme_latest AS (
    SELECT DISTINCT ON (name) id, name, stage, tickers, theme_date
      FROM mi_themes
     WHERE theme_date >= (SELECT as_of FROM k) - 7
     ORDER BY name, theme_date DESC, id DESC
),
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
-- One pass over the window. A bar = a row with close > 0 on a session; a high/low enters a test
-- only when both are > 0 and not NaN (the nightly's usable-bar rule).
px AS (
    SELECT d.ticker,
           max(d.close) FILTER (WHERE w.idx = 0) AS c0,
           max(d.high_price) FILTER (WHERE w.idx BETWEEN 0 AND 251 AND d.high_price > 0 AND d.high_price <> 'NaN') AS hmax_252,
           min(d.low_price)  FILTER (WHERE w.idx BETWEEN 0 AND 251 AND d.low_price > 0 AND d.low_price <> 'NaN')  AS lmin_252,
           count(*) FILTER (WHERE w.idx BETWEEN 0 AND 251
                              AND d.high_price > 0 AND d.low_price > 0
                              AND d.high_price <> 'NaN' AND d.low_price <> 'NaN')       AS n_hl_252
      FROM mi_daily_closes d
      JOIN win w ON w.trade_date = d.trade_date
     CROSS JOIN k
     WHERE d.trade_date BETWEEN k.win_start AND k.as_of
       AND d.close > 0 AND d.close <> 'NaN'
       AND d.ticker IN (SELECT ticker FROM interest)
     GROUP BY d.ticker
),
member_of AS (
    SELECT ticker, array_agg(idx ORDER BY idx) AS idxs
      FROM members
     GROUP BY ticker
),
-- 2026-12-16 — SECTOR ROWS (members only; the live job computes the 1-day return). Copied from the nightly's block.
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
sector_stock AS (
    SELECT sm.code, u.ticker
      FROM universe u
      JOIN mi_ticker_overrides o ON o.ticker = u.ticker
      JOIN sector_map sm ON sm.industry = o.industry
),
sector_members AS (
    SELECT code, array_agg(ticker ORDER BY ticker) AS member_list
      FROM sector_stock
     GROUP BY code
),
sector_rows AS (
    SELECT DISTINCT code, name, ord FROM sector_map
),
-- Copied VERBATIM from export_breadth_snapshot.sql (itself a copy of theme_ecosystems.yaml, test-guarded).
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
eco_themes AS (
    SELECT COALESCE(ti.e_code, 'E-UNASSIGNED') AS code,
           array_agg(ti.idx ORDER BY ti.idx) AS theme_idx
      FROM themes_idx ti
     GROUP BY COALESCE(ti.e_code, 'E-UNASSIGNED')
)
SELECT json_build_object(
    'version', 1,
    'generated_at', to_char(now() AT TIME ZONE 'America/New_York',
                            'YYYY-MM-DD"T"HH24:MI:SS') || ' ET',
    'as_of', (SELECT as_of FROM k),
    'universe', json_build_object('n', (SELECT count(*) FROM universe)),
    'themes', (
        SELECT COALESCE(json_agg(json_build_object(
                   'idx', ti.idx,
                   'name', ti.name,
                   'e_code', ti.e_code
               ) ORDER BY ti.idx), '[]'::json)
          FROM themes_idx ti),
    'ecosystems', (
        SELECT COALESCE(json_agg(json_build_object(
                   'code', et.code,
                   'name', CASE WHEN et.code = 'E-UNASSIGNED' THEN 'Other' ELSE COALESCE(en.name, et.code) END,
                   'theme_idx', to_json(et.theme_idx)
               ) ORDER BY et.code), '[]'::json)
          FROM eco_themes et
          LEFT JOIN eco_names en ON en.e_code = et.code),
    'sectors', (
        SELECT COALESCE(json_agg(json_build_object(
                   'code', sr.code,
                   'name', sr.name,
                   'members', COALESCE(to_json(sm.member_list), '[]'::json)
               ) ORDER BY sr.ord), '[]'::json)
          FROM sector_rows sr
          LEFT JOIN sector_members sm ON sm.code = sr.code),
    -- [prev_close, hi252, lo252, hl_eligible, in_universe, theme indexes]
    'stocks', (
        SELECT COALESCE(json_object_agg(i.ticker, json_build_array(
                   p.c0, p.hmax_252, p.lmin_252,
                   COALESCE(p.n_hl_252 >= 245, false),
                   (u.ticker IS NOT NULL),
                   COALESCE(to_json(mo.idxs), '[]'::json)
               ) ORDER BY i.ticker), '{}'::json)
          FROM interest i
          LEFT JOIN px p         ON p.ticker = i.ticker
          LEFT JOIN universe u   ON u.ticker = i.ticker
          LEFT JOIN member_of mo ON mo.ticker = i.ticker),
    'definitions', json_build_object(
        'as_of',
            'The newest session (the nightly rule: a date with at least 3,000 common-stock or ADR bars, taken from the data, never the clock). prev_close is the close of that session.',
        'hi252_lo252',
            'The highest high and lowest low over the 252 sessions ENDING at as_of (as_of included) — what today''s intraday high and low are tested against. Only bars with a high and a low above zero count.',
        'hl_eligible',
            'True when the name has a usable bar on at least 245 of those 252 sessions. The live job also requires a usable bar today, as the nightly requires one on as_of.',
        'in_universe',
            'Common stocks and ADRs that closed at 1.00 dollar or more on as_of. Advances, declines and new highs/lows are counted over these; a theme member outside it is listed only for the theme returns.',
        'stocks',
            'One entry per universe stock and per active-theme member: [prev_close, hi252, lo252, hl_eligible, in_universe, indexes into themes].',
        'not_claimed',
            'Display only. Nothing here feeds a trade, a grade, an alert or any sizing.'
    )
)
-- No session => ZERO rows, so psql prints nothing and the guard's size floor rejects it.
  FROM k
 WHERE k.as_of IS NOT NULL;
