# Sectors on Market Breadth, a Market Liquidity page, and a grouped side menu — design + scope (2026-12-16)

Asked by the operator 2026-12-16 with a screenshot of a sector-performance list (31 rows, best first,
a centred bar, Today / 1W / 1M / 3M / YTD). His calls the same day: liquidity moves to its own
"Market Liquidity" page and is expanded; Sectors goes ON the Market Breadth page (not a sub-page);
the side menu gets sections. This is a design note (a finding, not an owner): at build the contract
lands in `docs/architecture/market_breadth_snapshot.md` (the SSoT for the breadth file).

North star it serves: `docs/design/market_strength_map.md` — one "where is strength" view.

## 1. What exists today (measured, `scripts/probes/_sector_1216/`)

| Fact | Value | Source |
|---|---|---|
| Market Breadth "Groups" | 20 theme ecosystems; membership = stocks in LIVE themes only (Semis 9 stocks, AI datacenter 13) — a theme view, not a sector view | `apollo_breadth_snapshot.json` `ecosystems` |
| Breadth universe | 4,905 stocks (CS/ADRC, close >= $1) | `universe.n` |
| Yahoo industry label on file | 2,770 of 4,905 (56%); 2,088 of the 2,307 RS-scored names (90%) | `s5.out`, `s4.out` |
| Industries / sectors on file | 142 industries, 11 sectors | `s3.out` |
| Where the labels live | `mi_ticker_overrides` (sector, industry), filled on demand by `rs_engine.py` ~L513 | code |
| Readers of that table | rs_engine (sector cache), theme_engine (sector-outlier filter, industry read for members), agent.py (description), catalyst_tier_shadow, theme_axis_shadow, coverage_probe | grep |
| Per-stock returns in the file | none — `stocks` = [stage, RS rank, theme idx] | contract |
| Login | Portfolio, COT, Apollo Funnel, Apollo Trades gated; Market Breadth, Apollo Themes, RS Leaders deliberately open ("market data, low sensitivity") | page headers |
| Liquidity block | already carries 388 sessions of history, 10 legs with series, `composite_trend` and `net_liquidity_tn` (neither rendered today) | `liquidity` key |

## 2. The sector list — where each row comes from

The screenshot mixes **industries** (Semiconductors, Banks, Oil & Gas, Steel, Solar…) with **themes**
(Quantum, AI, Bitcoin Miners, Robotics, Genomics, China Internet, Growth Stocks, Social Media,
Cybersecurity). Industries come from Yahoo labels; themes cannot.

**Recommended: Sectors = ~30 industry rows only; themes stay in the Groups list right below it.**
That keeps Sectors stable (fixed membership, every labelled stock counted) and avoids the same name
(Cybersecurity, Quantum) showing twice with two different numbers. Draft rows (Yahoo industries
rolled up; counts = labelled stocks on file today):

| # | Row | Yahoo industries | n |
|---|---|---|---|
| 1 | Semiconductors | Semiconductors; Semiconductor Equipment & Materials | 89 |
| 2 | Software | Software - Application; Software - Infrastructure | 232 |
| 3 | IT services | Information Technology Services | 45 |
| 4 | Hardware & networking | Computer Hardware; Communication Equipment; Electronic Components; Scientific & Technical Instruments; Electronics & Computer Distribution; Consumer Electronics | 118 |
| 5 | Internet | Internet Content & Information; Internet Retail | 48 |
| 6 | Telecom | Telecom Services | 37 |
| 7 | Media & gaming | Entertainment; Broadcasting; Publishing; Advertising Agencies; Electronic Gaming & Multimedia | 75 |
| 8 | Biotechnology | Biotechnology | 262 |
| 9 | Pharma | Drug Manufacturers - General; - Specialty & Generic | 49 |
| 10 | Medical devices & diagnostics | Medical Devices; Medical Instruments & Supplies; Diagnostics & Research | 132 |
| 11 | Healthcare services | Medical Care Facilities; Healthcare Plans; Health Information Services; Medical Distribution | 72 |
| 12 | Banks | Banks - Regional; Banks - Diversified; Mortgage Finance | 142 |
| 13 | Brokers, exchanges & asset managers | Capital Markets; Asset Management; Financial Data & Stock Exchanges; Financial Conglomerates | 121 |
| 14 | Consumer finance | Credit Services | 21 |
| 15 | Insurance | Insurance - all six | 84 |
| 16 | Oil & gas | Oil & Gas E&P; Integrated; Drilling; Refining & Marketing | 81 |
| 17 | Oilfield services | Oil & Gas Equipment & Services | 34 |
| 18 | Midstream | Oil & Gas Midstream | 40 |
| 19 | Uranium & coal | Uranium; Thermal Coal; Coking Coal | 13 |
| 20 | Utilities | Utilities - all six | 74 |
| 21 | Solar | Solar | 10 |
| 22 | Aerospace & defense | Aerospace & Defense | 68 |
| 23 | Machinery & electrical | Specialty Industrial Machinery; Electrical Equipment & Parts; Farm & Heavy Construction Machinery; Tools & Accessories; Metal Fabrication; Conglomerates | 123 |
| 24 | Construction & building | Engineering & Construction; Building Products & Equipment; Building Materials; Residential Construction | 89 |
| 25 | Transports | Trucking; Railroads; Integrated Freight & Logistics; Marine Shipping; Airlines; Airports & Air Services | 72 |
| 26 | Business services | Specialty Business Services; Consulting; Staffing; Security & Protection; Rental & Leasing; Waste Management; Pollution & Treatment Controls; Industrial Distribution | 109 |
| 27 | Gold & silver miners | Gold; Silver; Other Precious Metals & Mining | 47 |
| 28 | Metals & steel | Copper; Aluminum; Steel; Other Industrial Metals & Mining | 45 |
| 29 | Chemicals | Specialty Chemicals; Chemicals; Agricultural Inputs; Lumber; Paper; Packaging & Containers | 81 |
| 30 | Autos | Auto Manufacturers; Auto Parts; Auto & Truck Dealerships; Recreational Vehicles | 66 |
| 31 | Retail | Specialty Retail; Apparel Retail; Department Stores; Discount Stores; Home Improvement Retail; Grocery Stores | 63 |
| 32 | Restaurants, travel & leisure | Restaurants; Travel Services; Lodging; Resorts & Casinos; Gambling; Leisure; Personal Services | 87 |
| 33 | Apparel & home goods | Apparel Manufacturing; Footwear & Accessories; Luxury Goods; Textile Manufacturing; Furnishings, Fixtures & Appliances | 50 |
| 34 | Consumer staples | Packaged Foods; Beverages (3); Household & Personal Products; Tobacco; Confectioners; Farm Products; Food Distribution | 89 |
| 35 | Education | Education & Training Services | 16 |
| 36 | Real estate | REIT - all ten; Real Estate Services / Development / Diversified | 116 |

Not shown: Shell Companies (15 SPACs). The map is a hand-edited table (one place, like
`theme_ecosystems.yaml`), so a row can be renamed, split or merged without code.

**The operator's fork (one table, his pick):** add fixed-list theme rows (Bitcoin miners, Quantum,
Genomics, Robotics, China internet) to Sectors, or leave themes to the Groups list below. Rec: leave
them to Groups — a hand list goes stale, and the theme engine already tracks those names.

## 3. Rules (proposed; fixed in the SSoT at build)

- **Return** = equal-weight mean of member returns over the period, the SAME per-stock return the
  ecosystem groups use (`ret_1d/5d/21d/63d/ytd` windows, session-indexed), over breadth-universe
  members with an industry label. Also `n_<p>` (members with data) and `up_<p>` (members up).
- **Population**: the breadth universe (4,905). A row shows `n` so a thin row reads as thin.
- **Coverage gap**: 2,135 universe stocks have no label (mostly names outside the RS run). Two choices:
  (a) back-fill them once with the same Yahoo lookup the RS run uses (free, ~2,100 lookups, a prod write
  into `mi_ticker_overrides` — needs his ok; extra rows are only read for names that later join a theme,
  where the same lookup would have fetched them anyway); or (b) build on the 2,770 labelled names and let
  the gap close as the cache fills. **Rec: (a)** — a Sectors row missing 44% of its stocks misleads.
- **Bar**: centred on zero, length scaled to the largest absolute return of the period shown, blue up /
  pink down (the house palette's diverging pair, both themes).

## 4. Data contract (Apollo side — market-agent deploy)

- New OPTIONAL key `sectors` on `apollo_breadth_snapshot.json` (like `moves_4pct`, `liquidity`): one
  object per row `{code, name, members:[ticker…], n_members, ret_<p>, n_<p>, up_<p>}` for the 5 periods.
  The `stocks` array is NOT widened (the page reads it by position).
- `export_breadth_snapshot.sql` grows one CTE joining universe members to the map. The map has to be
  readable by SQL: a small table `mi_sector_map(industry, code, name)` seeded from the hand-edited file,
  or a VALUES list generated into the SQL by a test-pinned script. Rec: the generated VALUES list (no new
  table, the SQL stays one read-only statement).
- Live file (`breadth_live.py`, every ~15 min): add `sectors[].ret_1d/n_1d/up_1d`, so Today is live for
  Sectors like it is for Groups (otherwise Today shows live Groups beside a nightly Sectors).
- Size: ~36 rows x (members + 15 numbers) ≈ 40-60 KB added to a ~174 KB file.

## 5. Dashboard (portfolio-app2 — no deploy gate)

**Market Breadth page order:** regime strip → breadth card → **Sectors** → Groups (themes) → theme
tracker. One period selector drives Sectors and Groups. A file without `sectors` shows no section (the
tolerant page ships first). Tap a sector → its members sorted by RS rank with their stage (from
`stocks`; the file carries no per-stock returns — adding them is a separate ~150 KB ask, not proposed).

**Market Liquidity page (new):** today's liquidity panel moved as-is, then expanded from what the block
already carries (no Apollo change): a history chart of the composite score over the 388 sessions with
its turns marked; per-leg sparkline rows from each leg's `series`; the unrendered `composite_trend` and
`net_liquidity_tn`. Open to all like the other market pages.

**Side menu:** Streamlit 1.59 `st.navigation` with sections:
- Portfolio
- Apollo — Funnel, Themes, Trades
- Market — Breadth, Liquidity, RS Leaders
- COT

Risks it carries: the entry file becomes a router that runs on every page, so today's Portfolio body
moves into its own page file; the login stays per page exactly as now (Portfolio, COT, Funnel, Trades
gated; market pages open — the router must not gate them, or Themes re-prompts on every click, the
reason that page is open). Each `st.Page` pins its `url_path` to today's slug (`Market_Breadth`,
`Apollo_Themes`, …) so `breadth_href` / `theme_href` links and bookmarks keep working.

## 6. Build plan and cost

| Piece | Who | Repo / deploy | Size |
|---|---|---|---|
| A. Sector map file + generated SQL VALUES + `sectors` CTE + live 1-day + SSoT + tests | Sonnet card | Apollo, market-agent deploy | medium |
| B. Industry back-fill (one run, his ok) | me | prod write | small |
| C. Menu router + Liquidity page (move) + Sectors section | Sonnet card | portfolio-app2 | medium |
| D. Liquidity expansion (history chart, leg sparklines) | Sonnet card after C | portfolio-app2 | small-medium |

Slot: Sat 12-19 (weekend build slot, deploy unrestricted). Two to three Sonnet cards. No money path:
display only; the back-fill adds cache rows the theme engine would fetch on demand.

## 7. Expectations to state before it ships (draft)

- EXPECT: the first nightly file after deploy carries ~36 `sectors` rows; summed `n_members` covers
  >= 90% of the universe after the back-fill; each row's 1-day return equals the equal-weight mean of
  its members recomputed from `mi_daily_closes`; during the session Today's Sectors moves with the live file.
- WOULD-FAIL-IF: a row's return differs from the recompute, a universe stock with a label sits in no row,
  or Today's Sectors is stale while Groups is live.
- Menu: every old page URL still opens its page; the four gated pages still ask for the password;
  the three market pages do not.

## 8. Decisions for the operator

1. Sector rows: the 36 above (rename / merge freely), industries only — or add fixed theme baskets. Rec: industries only.
2. Back-fill the ~2,100 unlabelled stocks (a one-off prod write). Rec: yes.
