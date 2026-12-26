# MAGNA53 EP — Episodic Pivot

> 📜 **THE PRINCIPLES (P1-P10) + THE GOAL live in `docs/roadmap/ep_profitability_program.md` § THE PRINCIPLES.** Read them before any analysis, card or proposal here — they are the operator's own rules, in precedence order, and they govern this document. Cite by name (P1, P2…). ⚖ THE LINE sits above all of them.


**Phase**: Live (paper). Production-active.
**Origin**: Pradeep Bonde Episodic Pivot methodology + Marios Stamatoudis adaptation.
**Code**: `agents/market_intelligence/ep_detector.py`, scheduler 7:00–9:55 ET cron every 5 min (`scheduler._ep_scan_trigger`; **09:00 is the morning brief's own scan, not a cron tick** — see the 2026-10-17 change-log entry).

## Definition

A liquid stock gaps significantly on a real catalyst (earnings, FDA, M&A, major news), with confirming volume and structural fitness (not extended, not in cooldown). The gap signals new information has changed the stock's fair value; entry on opening-range breakout (ORB) the same morning.

**Stop and sizing (operator-signed 2026-08-16 — see change log):** the protective stop sits at
**`entry − 2R`, where `R = entry − ORB low`** (equivalently `2·ORB_low − ORB_high`). The ORB low
still **defines R**; it is no longer the exit. Position size **halves by the sizing formula itself**
(`shares = risk_dollars / stop_distance` — the distance doubled), so **dollar risk per trade is
unchanged**. 🔴 The +2R partial target does **not** move: 1/3 still comes off at the ORIGINAL
`entry + 2·(entry − ORB_low)` price (`order_manager.profit_target_r_per_share` pins the frame).
Pre-2026-08-16 the stop was the ORB low itself.
✅ **LIVE.** Confirmed in production 2026-08-23 (the line above said "not yet deployed" for a
week after it already was — a stale caveat is a hidden rule, P15). Live behaviour observed from
2026-08-18: AMLX's placed stop equals `2·ORB_low − ORB_high` in prod trade data.

**🛑 THE GAP IS NOT OPTIONAL — operator ruling 2026-09-05, recorded here because it was asked and
will be asked again.** His words: *"if there's just vol, but no gap that is no EP. It's just churning
volume where ever it is. It's not an EP."*

**So a name showing extreme volume with no gap is NOT an EP candidate and must not be seeded into the
EP funnel from any side door.** This closes a question raised while scoping #297: the delayed-entry
lane seeds only from names that became EP alerts, so a high-volume/no-gap name is structurally
invisible to it — and that is CORRECT, not a coverage gap.

⚠ Note where this places every piece of volume work: the gap floor cuts at `ep_detector.py:3189` and
volume is scored at `:3399`, **after** it. Volume ranks and filters names that already gapped; it
never admits one that did not. That ordering is the ruling above, expressed in code.

This is the canonical Apollo entry strategy — the highest-volume, highest-conviction setup type.

## Universe / eligibility

- **Price**: prev_close ≥ $5
- **Liquidity**: pre-market dollar volume sufficient (relative + absolute floor — see PM volume gate)
- **Universe**: ~9,700 stocks via Polygon grouped daily
- **Cooldown**: 60-day cooldown after any prior EP alert, with carve-out for fresh earnings (see below)
- **Extension**: skip if prev_close is ≥ 50% above the MIN(close) of the last ~5 trading days (already extended pre-gap → chase risk). `MAX_EXTENSION_PCT=50.0` (ep_detector.py:234 — raised to 75.0 on 2026-08-22, **REVERTED to 50.0 on 2026-08-29** when the evidence for the raise was found to rest on a corrupt table, #595); MIN, not a single 5-days-ago point. [Corrected 2026-07-18 — was mis-transcribed at doc creation as "≤ 1.50× SMA-10", a rule that has never existed in code (see #481 + change log); the live criterion is unchanged.]

## Detection criteria (current)

EP detection runs every 5 min from 7:00 AM to 9:55 AM ET (the 10:00 `ep_scan_stop` closes the window; the 09:31 `ep_scan_open` tick is separate), and the **09:00 scan is the morning brief's own** — the `ep_scan` cron has no 09:00 tick, so one scan starts at 09:00, not two. Each scan tick evaluates candidates against:

### Filters (any failure → skip)

**Pre-grade** (candidate scan, before catalyst classification runs):
1. **Gap floor**: `gap_pct ≥ MIN_GAP_PCT` (9.0% hard floor, env `EP_MIN_GAP_PCT`; was 10.0% — see 2026-08-19 change log entry) — applied building the candidate list itself (ep_detector.py ~1567). No regime-dependent variant exists in code — ADR 0003's Phase-1 recommendation of "10% (or 12% in elevated regimes)" only ever shipped as a flat number; that regime branch was never built.
2. **Pre-market volume**: relative gate — `pm_rvol ≥ MIN_PM_RVOL` (1.0× session-anchored RVOL@T)
3. **EP cooldown**: skip if alerted within last 60 days, UNLESS `gap_pct ≥ 15% AND is_earnings_day` (fresh earnings catalyst bypasses cooldown)
4. **Extension cap**: `(prev_close − min5) / min5 ≥ 50%` → skip, where `min5 = MIN(close)` over the last ~5 trading days (`MAX_EXTENSION_PCT=50.0`, ep_detector.py:234; raised to 75.0 on 2026-08-22 and **REVERTED to 50.0 on 2026-08-29** — the raise rested on corrupt evidence, #595). [Corrected 2026-07-18 — was "> 1.50× SMA-10", never in code; see #481.]
5. **Already scored today**: dedup within scan day
6. **Session RVOL@T** (post-9:30): same primitive as pre-market, but session-anchored. Threshold `MIN_SESSION_RVOL = 1.0`

**Post-grade** (`_post_grade_filters`, ep_detector.py ~1260 — run AFTER catalyst
classification so they can condition on the catalyst grade; moved here #405,
2026-07-03, "so we can use catalyst_quality in the carve-out condition").
⚖ **Since 2026-08-22 these filters read the ACTING grade** — the lattice-corrected tier,
the same one the score reads (one grade everywhere; `catalyst_tier_lattice` toggle OFF =
raw LLM grade everywhere, byte-identical pre-flip). Plain words: **a filter and the score
never disagree about what the same news is worth.**
7. **M&A filter** (`ma_filter.is_likely_ma`) — **#692, DEPLOYED 2026-10-03 (server eba92ff4)**: pre-market the news blocks a stock named as the TARGET of a deal (signed or proposed) or a signed shell; at 09:35 the open-window price can only RELEASE a news-blocked stock that moves (> 1.0%), which is then scored on `quality_if_no_deal`; a real signed buyout keeps the `mna` grade. (Grade-invariant under the lattice: `mna` is passthrough-only, so acting == raw here by construction.)
   History — #692 was built on branch `692-mna-target-question` (2026-10-02; the price layer
   2026-10-03) and replaced the old rule (catalyst='mna' OR keyword scan OR Polygon headlines → skip) with ONE question and ONE reading: the news answer
   NOMINATES (*is THIS ticker the TARGET of a deal, signed OR proposed, on terms that could fix
   its price?* — the grader's deal fields, or, when the grader found no deal or did not answer,
   a headline's answer — from Polygon news AND, since 2026-10-10, Benzinga via Alpaca news, the
   same headline asked once) and the PRICE DECIDES — with his timing: **pre-market the news
   alone blocks a nominated name** (a signed OR proposed target, a signed shell), no hold, no
   alert delay, the 09:31 ORB entry untouched for every name; **at 09:35 the open window (the
   first five regular-session minutes, 09:30–09:34 ET) can only RELEASE a blocked name whose
   range is > 1.0% of the open** (audited `pin_free`; it enters via the post-open path) — a
   pinned one stays blocked; the flag / anticipation scans read the scan date's own daily bar
   (≤ 2.0% of close) at their own scan. The anticipation scan's block also takes the stock OFF
   the 🪙 coil board (#394, 2026-10-03; ADR 0013 change log) — and there, by spec, an UNREADABLE
   own-day bar keeps a nominated name on the board + an `anticipation_mna_price_unread` row
   instead of the news-alone block every other caller applies; a name already screened off STAYS
   off while its own-day range stays ≤ 2.0% (or unreadable), even after its deal headline leaves
   the 21-day news lookback, and returns when the range opens past 2.0%. A signed reverse-merger `shell` skips on the news alone
   (SUNE, CLRO). A grade of `mna` with blank deal fields skips as today (ruling 5). The
   keyword-in-text path does not block. **The price-only arm (his ruling 3):** on the EP scan a
   gap of ≥ 20% whose open window trades within 0.5%, with no deal in the news, skips (source
   `open_window_price_pin`) — only for names first evaluated after 09:35 (no pre-market hold;
   accepted limit). **The grade (his ruling 2):** `mna` is graded only for a signed shell; a
   target carries its merit grade, so a released target can reach HIGH (the paid regrade ran:
   every signed target moved off `mna`). His seven 10-02 rulings, his 10-03 sign-off, his four
   later rulings ("Go with rec") and his timing ruling are recorded in the change log. Until it
   ships, the line above is what runs.
8. **Routine + low gap** — plain words: *a routine-news name gapping under 12% is skipped, where "routine" is the CORRECTED grade.* Code: acting `catalyst_quality == "routine" AND gap_pct < 12%` → skip. A real EP the LLM mis-grades routine (4 of the 7 graded labelled real EPs — ARM class) is no longer binned before the correction can act; the lattice never demotes a non-routine grade to routine, so this filter can only admit MORE than the raw read, never less.
9. **Pre-market shares absolute floor** (with carve-out) — plain words: *under 25,000 pre-market shares is skipped, unless volume is exploding (5× pm RVOL) or the gap is 10%+ with a strong-or-better catalyst.* Code: `today_volume ≥ MIN_PREMARKET_SHARES` (25,000) UNLESS `pm_rvol ≥ 5×` OR (R6 carve-out) `gap_pct ≥ 10% AND` acting grade in {`strong`, `game_changer`}. The `game_changer` arm exists on the acting side only (2026-08-22): a lattice PROMOTION must never strip a name of the bypass its old grade earned; with the toggle OFF the historical strong-only carve-out applies exactly.

### Grading shortlist — who gets graded at all (pre-score ranked since 2026-08-22)

Each tick, only the top `SHORTLIST_SIZE` (20) by the shortlist pre-score are graded (the
LLM/FMP call budget); every candidate past the cap is logged
(`outside top-20 shortlist (prescore rank N, gap X%)`) but never graded. **Sort key since
2026-08-22 (operator-directed): the three-term pre-score `ep_rubric.SHORTLIST_WEIGHTS`, NOT
gap size** — gap size runs backwards on real EPs (AUC 0.34) and was deleted from the score the
same day; the operator caught it still deciding who gets looked at ("how are we still using it
after all this work").

- **Pre-score** (0–65, free inputs only, computed for EVERY candidate at the sort):
  `liquidity` (max 15, **weight 3** — 20-day ADV$ tiers 15/12/10/7 at $500M/$250M/$100M/$50M;
  45 of 65 by construction, AUC 0.72) + `gap` (max 10, weight 1 — **FLAT**: any qualifying gap
  earns full points; presence, not magnitude) + `theme_bonus` (max 10, weight 1 — in an
  Accelerating/Mainstream theme). Missing-input rescaling per
  `catalyst_rubric.composite_with_scaling`'s shape: unknown ADV (`adv_source='pending'`) ⇒ the
  liquidity axis is missing and the composite rescales from gap + theme — a data gap never
  silently sinks a candidate (P1). Deliberately NOT scored: `extension` / `prior_3m` /
  `adv_trend` / `cooldown_proximity` (unmeasured or measured-noise — see change log) and
  everything that costs money per name (float, mcap, pm_rvol, catalyst).
- **Tie-break** (required — Stage 0 measured a 9-way tie at the rank-20 cut on the 04-08 flood
  board): composite desc → **continuous ADV$ desc** (the same measured axis at full
  resolution, tick-stable, never gap) → **pre-market dollar volume desc, among names with NO
  volume record only** (#694, 2026-10-10 — 15-minute-delayed, see the change log) → ticker asc
  (total-order determinism). `ep_rubric.shortlist_sort_key`. **The volume in the pre-score is
  LAST NIGHT'S completed 20-day average on every tick** (`db.latest_complete_score_date`,
  `adv_source='rs_prev_complete'` on the ranking entry) — grading's own `adv_map` is untouched.
- **Revert flag**: `ep_shortlist_prescore` runtime toggle / `EP_SHORTLIST_PRESCORE_ENABLED`
  env, default ON — OFF restores gap-descending ordering **exactly** (~60s, no redeploy;
  pinned by `tests/test_ep_shortlist_prescore.py`).
- **Counterfactual record**: `mi_ep_shortlist_shadow` — every candidate, every tick: raw
  inputs only (never computed points — the #583 stale-derived-value class), both ranks, both
  would-be-shortlisted flags, and `acting_key` stamping which ordering acted.
- The next ranks up to `ADV_BACKFILL_LIMIT` (50) get ADV backfilled for telemetry only
  (unchanged behaviour, constant named the same day).

### Catalyst grading (Claude + Perplexity + SEC EDGAR)

LLM classifier returns one of: `game_changer`, `strong`, `routine`, `mna`, or None.
(#692, deployed 2026-10-03: the same call also answers the M&A question —
`deal_role` / `deal_status` / `deal_consideration` / `deal_counterparty`. `mna` is the grade for a
SIGNED deal that fixes the price: a signed TARGET paid in cash, cash+stock or on unstated terms,
or a signed reverse-merger SHELL (#692b, 2026-10-03 night — the same-day shell-only ruling was
reverted). A signed all-stock target, a buyer, and a proposed or rumoured deal are graded on merit.
The EP grade judge's rule 6 grades a company being acquired `mna` as well.
Since 2026-12-03 the code enforces the target half: `ep_detector._restore_mna_for_pinned_target`
returns `mna` for a signed price-fixed target whatever grade the model wrote, and writes an
`mna_grade_restored_signed_target` row.)

**Market-moving named event (grader prompt v5, 2026-12-03, operator "ship").** The one exception
to prompt rule 4 (sector momentum = `routine`): when a specific NAMED external event — a
government or regulator policy action or advisory, or a major industry-wide announcement — is what
the market is re-pricing a whole industry on, it grades `strong` for a company whose CORE business
is in that industry (`game_changer` only on its own merit). A loosely adjacent company, sector
momentum with no named event, a commodity rebound and sympathy with a peer's earnings stay
`routine`. The exact wording is in `_classify_catalyst_claude`; see the 2026-12-03 change-log entry.

**⚖ Catalyst-tier LATTICE — LIVE since 2026-08-22 (operator-signed; see change log).** The raw
LLM grade is no longer the acting tier: after every raw-grade mutation (earnings boost, #72
prose downgrade) and before `_score_ep`, the deterministic surprise-anchored lattice
(`catalyst_tier_shadow.shadow_retier`, $0 — no LLM call) moves the grade at most ONE step on
mechanical evidence (#568 expectedness axes, rule-4 demotion markers + concrete-event regex,
sector follow-through):
- `game_changer` KEPT only with content-surprise evidence — scheduled: beat AND
  forward-changing content (the PEG signature); unscheduled: a concrete forward event;
  unknown calendar: kept (fail-open). Else demoted one step to `strong` (floors intact — a
  10-point haircut, not a skip).
- `strong` → `game_changer` only on unscheduled + forward + sector-confirm (the MRNA class:
  own concrete unscheduled forward event AND the group repriced with it). Never demoted.
- `routine` → `strong` when the live analysis carries rule-4 sector/sympathy markers AND a
  concrete company event (the prompt's auto-demotion reversed). Never straight to the top.
- `mna` passthrough — the M&A hard filter is untouched.
Recomputed every scan tick (the MRNA 07:05 grade-pinning fix). **⚖ ONE GRADE EVERYWHERE
(2026-08-22 consistency fix, same day, operator-directed — REVERSES the flip-day scope
line):** `_post_grade_filters` (M&A / routine-gap<12 / R6 pm-shares carve-out), the earnings
boost, the revenue gate, the #72 prose downgrade, the score, the tier — EVERY consumer reads
the acting (lattice-resolved) grade, resolved at grade-settle and re-resolved after each
raw-grade mutation (`ep_detector._resolve_acting_catalyst_quality`). The raw LLM grade
survives only as the lattice's input, the cache contents, and the record's `live_quality`
column (pinned by `tests/test_lattice_admission_consistency.py`). **ONE revert flag:**
`catalyst_tier_lattice` runtime toggle /
`CATALYST_TIER_LATTICE_ENABLED` env, default ON — OFF restores the raw-grade behaviour with no
other edit (exact revert SQL in the change log). Both sides + a `live_side` acting-marker are
recorded per (scan_date, ticker) in `mi_catalyst_tier_shadow`; the nightly flip monitor
(`health_checks.run_catalyst_lattice_monitor`) owns the three revert triggers.

**WHAT THE GRADER SAW AND WHY, PERSISTED (#593, 2026-08-24 — capture + display only; NO
grading rule, prompt, threshold or score changed).** The grader returns `analysis` — its own
"2-3 sentences on the specific catalyst and classification rationale" — and reasons over a news
corpus; `ep_detector._tier_shadow_base` already handed BOTH to the tier recorder, which bound
neither: it stored `grounded_len`, a LENGTH. So for every graded name that did NOT alert, the
reasoning was computed and thrown away. An ALERTING name kept it in `mi_ep_alerts.claude_analysis`;
a name that died under the score bar or on a post-grade filter has no `mi_ep_alerts` row at all,
which is why "what did the system see and why did it decide that" was unanswerable for exactly
the cohort the operator asks about (NSSC 2026-08-24: graded `strong` on a scheduled earnings
release with an 11% revenue increase, no record of whether "beat + guidance raise" or just "beat"
was being applied). Three nullable columns now persist it at the SAME single write site:
`claude_analysis`, `news_summary`, and `grounded_head` — a BOUNDED prefix of the corpus at the
LEAN grader's own window (`_classify_catalyst_claude`'s default `max_chars=6000`), defensible
because `build_grounded_text` is ordered primary-first (SEC filing → Benzinga wires → web
summary), so the prefix keeps the direct sources and drops the web/context tail. ⚠ It is NOT
always the whole graded text: the #344 ENRICHED-corpus path grades with
`_GRADE_ENRICH_MAX_CHARS` (12000), so an enriched grade can have read past the stored prefix.
`grounded_len` still records the FULL length, so that truncation is always detectable rather
than silent. Rows stay one per
(scan_date, ticker), so this is ~20-40 names/day, not per tick. Surfaced by **`/why TICKER
[DATE]`** (and therefore `/setup TICKER DATE`) as a CATALYST GRADE section — grade, which
grader acted, the rationale verbatim, the news sources read, the expectedness read, plus an
explicit agree/disagree line against the deterministic methodology rubric. `/why` with no date
now also resolves to the last day the name was GRADED, since a graded-not-alerted name appears
in no alert/trade/audit row. Read by NO grading / entry / sizing / safeguard path; pinned by
`tests/test_catalyst_tier_shadow.py::test_catalyst_grade_record_reader_is_display_only`.

**`/why` IS SHORT BY DEFAULT; `/why TICKER [DATE] full` IS THE LONG VIEW (#716, 2026-10-31 — display
only; no score, bar, weight, grade or rule changed).** Operator 2026-10-30, on `/why REGN`: *"Can we
make it more readable, now it's a wall of text."* The default is now a one-line verdict header (tier,
score, bought / not bought and why), WHY (the catalyst in one line + the sources read; every score part
as `points/maximum`, the raw total of the raw total possible, the HIGH bar in raw points and the gap to
it, and what each part below its maximum could still add), GRADE NOTE (one line), ENTRY (plan buy / stop
/ risk, and what happened) and KEY TIMES (the 3-5 decisive events — shadow, trace and bookkeeping rows
are not in the allowlist `agent._WHY_KEY_EVENTS`). The "out of" maxima are READ from
`ep_rubric.SCORE_WEIGHTS` (`ep_score_math.part_maxima`; the legacy table for a `score_side='legacy'`
row), never typed. `full` is a flag (any position, any case; "FULL" is skipped as a ticker candidate) and
returns every line of the previous layout; a short render that raises falls back to it. `/setup TICKER
DATE` delegates to the same handler, so it is short too. ⚠ DEFECT FIXED IN BOTH VIEWS: the Fill
diagnosis described a resting order that never existed when no order was ever placed (REGN 2026-10-30,
trade 434 — the chase cap stopped the entry before any order, and the section told a "price moved past
limit too fast" story). "An order was placed" is `mi_live_trades.entry_order_id IS NOT NULL` — the
predicate `cancel_unfilled_entries` selects resting orders by — and without it the section now says no
order was placed. Pinned by `tests/test_716_why_short.py` (golden files captured from the unmodified
handler). DEPLOY: `agent.py` is on `scripts/exec_loaded_modules.txt` — market-agent + execution.

**Grounded grade (2026-06-04, #187/#190 — catalyst-axis Track A+B; deployed live).** The grade now reasons on a GROUNDED, UNTRUNCATED summary — the authoritative **SEC 8-K body** (`collector.get_sec_recent_filings`, near-real-time `data.sec.gov/submissions` endpoint, error-wrapped) + the Perplexity web synthesis — NOT raw 200-char yfinance headlines. Model upgraded **Haiku → `claude-sonnet-4-6`**. New prompt rule: broad sector-momentum / short-squeeze / non-company-specific technical moves grade `routine` (a gap-up alone is not a catalyst).
- **WHY**: RUM 2026-06-04 traded −1.07R as a false `strong` — the real catalyst (a $270M NVIDIA-Blackwell GPU-cloud **8-K filed 5:04am ET**) reached neither LLM (no EDGAR ingestion existed), so Haiku confabulated `strong` from headlines while the grade truncated the synthesis to 200 chars.
- **EVIDENCE**: 30-case bake-off — grounded summary flips the false-`strong` junk (RUM/PGY/CRSR/DY, short-squeeze/sector-rotation/ticker-mismatch) → `routine`, and Haiku≈Sonnet≈Opus on identical input (so the **input** is the lever, not the model); RUM grounded+8-K → `strong` with the correct $270M rationale; B0 confirmed EDGAR is near-real-time and the 8-K was retrievable ~4.5h pre-scan.
- **SHIP not shadow** (move-fast): fails CONSERVATIVE — the SEC fetch + grade are error-wrapped (→ `routine`), so the worst failure mode is a missed alert, not a bad trade. Watched on the next 7–10am ET scan.
- **REVERSION**: drop the `grounded_text` path + the `claude-sonnet-4-6` model in `_classify_catalyst_claude`, and the `get_sec_recent_filings` gather entry → restores the headline-Haiku grade. Plan: `~/.claude/plans/i-want-to-plan-groovy-horizon.md`.

**Materiality (#189, 2026-06-04 — built + offline-validated; deploys AFTER the grounded-grade scan confirms).** The grade prompt now includes the company **market cap** + a rule: a contract/deal/order is `strong`/`game_changer` ONLY if its value is SIGNIFICANT vs the company's size (a meaningful fraction of market cap / revenue) — "news existence ≠ EP-grade." EVIDENCE: the same RUM $270M 8-K grades `strong` at RUM's ~$2.5B cap but `routine` at a synthetic $600B mega-cap (validated on Sonnet). REVERSION: drop the `Market cap:` prompt line + rule 5 + the `mktcap_str` computation. Change-isolation: deployed one scan-cycle after the grounded-grade re-arch so the two grade changes are verified separately.

**Earnings-day pre-score boost**: when `is_earnings_day(ticker, today)` returns True (within {yesterday, today}) AND `is_revenue_stage(ticker)` returns True (yfinance Revenue Average > 0), upgrade catalyst from `routine` or None → `strong` BEFORE score computation. Audit event: `catalyst_earnings_boost`. This handles cases where the news scrape is hedged/hollow but yfinance confirms earnings (DDOG/AAON 5/07 class). **Pre-revenue companies** (clinical-stage biotech, SPAC, blank-check — Revenue Average == 0): boost is SKIPPED with `catalyst_earnings_boost_skipped` audit event. Their "earnings" event is pipeline / trial commentary, not a Q-rev catalyst — applying the boost causes the rubric to engage and produce misleading "Q-rev YoY un-extractable" downgrades. The Q-rev rubric gate ALSO skips for pre-revenue companies (belt-and-suspenders) so Claude's organic catalyst grade stands. Trigger: IMVT 2026-05-20.

**Hedge-phrase downgrade**: if Perplexity answer contains hedge phrases ("no specific information", "couldn't find", etc.) AND catalyst is `game_changer`/`strong`, downgrade one notch. Audit event: `catalyst_pplx_hedge_downgrade`.

### Score computation (`_score_ep`)

`catalyst_quality` entering `_score_ep` (component AND conviction floors) is the LATTICE
tier since 2026-08-22 (see Catalyst grading above), not the raw LLM grade.

Multi-factor, table-driven (`ep_rubric.SCORE_WEIGHTS`; the `ep_score_separation` runtime flag
picks the acting table — see the 2026-08-22 SEPARATION change-log entry). Components:
- **Gap: FLAT +10 for every qualifying gap ≥8%** (#533 separation change, 2026-08-22,
  operator-signed). Gap SIZE is no longer paid — the old 25/20/15/10-by-size ladder ran
  BACKWARDS on real EPs (AUC 0.34; real EPs' median gap 9.9% vs ordinary gappers' 12%+). The
  8% qualifying cut is unchanged: WHAT qualifies did not move, what a bigger gap PAYS did.
- Catalyst — ADDITIVE component (not a multiplier): `game_changer` +25 / `strong` +15 /
  `routine` (or anything else) +0.
- Liquidity (20-day ADV$ tiers 15/12/10/7), float bonus (**0 since 2026-11-22**, was +5 under 50M — see change log; the revert side keeps +5), vol_conviction (5/3),
  theme_bonus (+10) — unchanged by the separation change, shared by both flag sides.
  **Since 2026-09-13 the +10 pays when the stock BELONGS to a live theme at alert time**
  (operator-directed BUG FIX, see change log 2026-09-13, both entries): belonging = LISTED in a
  theme staged in `ep_theme_belonging.THEME_BONUS_STAGES` (Accelerating/Mainstream — the pre-fix
  rule, kept) **OR** a TWO-STAGE test: (1) the stock's SPY-adjusted daily returns over the 60
  sessions strictly before the scan date correlate at or above the **shortlist bar 0.35**
  (`BELONGING_SHORTLIST_CORR_BAR` — a FILTER, never a verdict: the best of ~17 paying baskets
  clears 0.35 by coincidence) with the equal-weight basket of such a theme's members (≥3 members
  with history, ≥30 overlapping sessions, leave-one-out), which SHORTLISTS the top 3 such themes;
  (2) `theme_engine.judge_theme_fit` — the nightly assignment pass's own prompt, tool and rules —
  CONFIRMS the stock clearly fits one of them (since 2026-09-29 on claude-sonnet-5-5 with thinking on and no
  pre-verdict reasoning field; a rejection records its `no_fit` reason — change log 2026-09-29). **Correlation alone never pays.** One Sonnet call
  per shortlisted name per day, ≤3 per tick / ≤40 per day, 15 s timeout, premarket only
  (post-open ticks use the day's cached verdicts); every non-verdict = list membership decides.
  **Since 2026-12-03 (F2(b), change log) every theme the scan reads — the listed set and the
  baskets alike — is read WITHOUT its members whose last close is under `MIN_PREV_CLOSE` ($5):
  a sub-$5 theme member has zero EP effect** (`ep_detector._load_ep_theme_board`).
  The operator-signed **co-movement bar 0.35** for the assignment gate's sector-test replacement
  (#655) is a separate constant (`BELONGING_CORR_BAR`) the EP path does not read as a verdict.
  Toggle `ep_theme_belonging` (default ON) is REVERSION ONLY — OFF = the ticker-list read alone,
  and no call is spent.
  ⚠ Seam: the grading SHORTLIST pre-score (`compute_shortlist_ranking`) still reads list
  membership — it ranks the whole board before the cut, so a name that belongs but is not
  listed ranks without the theme term. Column `in_active_theme` on alerts / the scan log /
  the judge payload keeps its LIST-MEMBERSHIP meaning; what PAID is `score_breakdown.theme_bonus`
  and why is `mi_ep_theme_belonging_shadow`.
- (`prior_momentum` and `neglect` were DELETED 2026-08-22 — see that change-log entry. Doc-sync
  note: this paragraph previously still described the prior-momentum penalty.)

**Conviction floor — SINGLE branch since 2026-08-22**: gap ≥10% + `game_changer` → floor 60
(the 2026-04-14 dead-zone fix FOR a real EP (BE); it is what fires MRNA HIGH at its 10% read —
kept BY DESIGN, pinned by `tests/test_533_separation_flip.py`). Branches 1-3 (15%+gc→80,
20%+strong→80, 15%+strong→70) DELETED — the back door that kept paying gap size after the
ladder flattened. Flag OFF restores all four (`SCORE_WEIGHTS_LEGACY`).

`_score_ep`'s full `breakdown` component list (current, 2026-07-18): `gap` (magnitude), `liquidity` (20-day ADV$ tiers — REPLACED `rel_volume` 2026-08-22, operator-signed; see change log), `catalyst` (quality tier), `float` (low-float bonus), `vol_conviction` (pre-market volume percentile), `theme_bonus` (R4 in-theme, 2026-05-17), `conviction_floor` (gap+quality floor overrides). **`analyst` (analyst-upgrades bonus) REMOVED 2026-07-18** — see change log below; it is no longer a scored factor.

**Score scale — 0 to 100 since the 2026-11-28 switch (OPERATOR-SIGNED 2026-11-22; presentation
only, alerting set proven identical):** `presented = 1.25 × internal` — the "+15" of the
2026-08-22 scale is dropped. Scores run **0 to 97.5** (top 81.2 outside Bull), **the HIGH bar
reads 50** (`ep_rubric.SEPARATION_BAR` = the SAME internal 40 through the same map), and every
score is exactly 15 lower than it was. No cap (#42); a CI range guard fails the build if a
future rubric change pushes the Bull top past 100 (headroom today: 2.5 points). Proof:
`tests/test_ep_score_0_100_invariant.py` (the same three cohorts as #533, the 0.1-step sweep,
an independent rebuild from the raw parts). Bull's ×1.2 stays INSIDE the score and is named in
words on the alert line ("(Bull x1.2)"). The near-miss band is internal 28 up to the bar =
**35-50**. **Stored scores are never rewritten:** every table that stores a score carries
`ep_score_scale` (1 = old rubric before 08-22 · 10 = the bar-40 rows written 08-22 before the
rescale · 2 = 08-22 to 11-27 · 3 = today) and every reader converts through
`ep_rubric.score_on_current_scale` (a scale-2 score is minus 15; a scale-1 score is a different
rubric and is shown as written, marked "old scale"). Two model prompts — the theme-grouping
(Lane-2) prompt and the shadow management judge — KEEP printing the 08-22-scale number
(`ep_rubric.model_prompt_score`), so no model input changed. Dated switch:
`rule_eras.SCORE_SCALE_SWITCHES` (its own table: neither an admission nor an exit era). The
paragraph below describes the 2026-08-22 scale it replaced, kept as the record of that change.

**Score scale BEFORE 2026-11-28 (#533 RESCALE, 2026-08-22 — presentation only, alerting set proven identical):**
while the `ep_score_separation` flag is ON, `_score_ep` presents its final score through ONE
strictly-increasing transform — `presented = 1.25 × raw + 15` (`ep_rubric.apply_output_scale`,
`SCORE_WEIGHTS["output_scale"]`), applied LAST, after the conviction floor and the regime
multiplier. The bar is expressed through the same function (65 = raw 40), so `score ≥ bar` is
decided identically on either scale — no name, day, or tier can flip (proof:
`tests/test_533_rescale_invariant.py`, three cohorts + an exhaustive boundary sweep). On the
measured #533 corpus the presented scale reads: real EPs at their known grades ≈ 67-105 (the
four alerting members: 67.5 / 67.5 / 90 / 105; MRNA 105 Bull / 90 non-Bull), routine-graded
ordinary gappers ≈ 30-52 (median 40.5), scale floor (a qualifying gap and nothing else) 27.5.
Score `breakdown` stays RAW components (the component diagnosis; it already excluded the
regime multiplier). Flag OFF → no transform: the legacy side presents the old raw scale
byte-identically.

Score thresholds (the HIGH decision outranks any cutline — a bar-clearing score never dies on
one; with the legacy bars 65-80 that is byte-identical to the old order):
- **Flag ON (separation, default): `≥ 50` presented → HIGH** (immediate Telegram + ORB
  submission window), **below 50 → skip.** The bar is `ep_rubric.SEPARATION_BAR` (50 = raw
  `SEPARATION_BAR_RAW` 40 through the transform; it read 65 from 2026-08-22 to 2026-11-27 on
  the +15 scale — raw-40 remains the volume-neutral operator-signed policy; the raw 45/50
  fewer-alert rows present as 56.25/62.5 today, 71.25/77.5 then). ⚠ Every "65" and
  "[50, 65)" in the rest of this bullet is the 08-22 scale: today read **50** and
  **[35, 50)** (`ep_rubric.NEAR_MISS_LO` / `in_near_miss_band`).
  `ep_rubric.resolve_moderate_cutline` still returns **None** on this side — **there is no
  MODERATE *tier*.** A score in `[50, 65)` never gets `score_tier="MODERATE"`, never reaches
  the earnings-day MODERATE→HIGH override, never reaches the cross-strategy allocator enqueue,
  and never reaches the entry pipeline — that decision is untouched by the change below.
  **#533 follow-on (2026-08-22, operator-directed — visibility only, not a criteria change):**
  a `[50, 65)` **near-miss band is now RECORDED in the morning briefing** ("EP ALERTS" section,
  `👀 Near-miss (50-65, recorded only — not tradeable)`), operator's own words: *"we don't need
  separate alerts but we have a section for close but misses, or moderates, can we put them
  there? I want them recorded in case we miss real EPs there."* This is a pure READ of the
  `mi_ep_scan_log` skip rows the scorer already writes (`score_tier` stays NULL on them) — no
  new storage, no new Telegram surface, no scoring/tiering change. See
  `agents/market_intelligence/briefing.py::_format_ep_section` (`near_miss_band`),
  `tests/test_ep_near_miss_band.py` (the promotion-proof: a near-miss score with a
  gap≥10%/earnings-day shape structurally cannot reach `tier == "MODERATE"`, so the
  earnings-override guard is unreachable for it). Re-arming the actual MODERATE **tier**
  (i.e. making these names entry/allocator-eligible, which WOULD also re-arm the earnings
  override) remains a criteria change and stays operator-only — nothing here does that.
  Measured volume: attempted, inconclusive rather than a correction — see the change-log
  entry below for the full readout, including a harness-faithfulness check that failed
  (median −6 pts vs stored historical scores) and why that keeps the ~2.3/day figure standing
  as "order 1–3/day, not shown wrong" rather than replaced by a lower number.
- **Flag OFF (revert): unchanged** — `< 50` → skip; `50 ≤ score < ep_threshold` → MODERATE
  (briefing only); `≥ ep_threshold` → HIGH at the per-regime bar from the stored regime row
  (`regime.py`: Bull=65, Choppy=70, Correcting=75, Crisis=80), all on the old raw scale.
- Display seam CLOSED 2026-10-06 (operator saw "Choppy, EP bar 75" while a score-65 EP traded):
  the briefing / delta-brief / `/regime` / HUD / `/ep` / `/why` / regime-change surfaces now show
  the ACTING bar via `ep_rubric.acting_ep_bar` (50 while the flag is ON — 65 before the
  2026-11-28 scale switch; the per-regime bar only while OFF), and the regime-change alert
  states the size multiplier (+ Bull's x1.2 score boost) instead of a moving threshold. The
  allocator's advisory `legacy_eligible` label reads the acting bar too since 2026-11-28 (it
  was the last reader of the stored regime row's `ep_threshold`). `regime.py` and stored rows
  untouched.

**Holistic Grade Judge overwrite**: when `holistic_judge_enabled` is ON (toggle,
ADR 0011/W2c — SHIPPED DORMANT, see 2026-06-08 change-log entry below), the
judge OVERWRITES the authoritative `score_tier` computed above — the field the
caller/ORB job actually reads. `baseline_floor_tier` is preserved as the
counterfactual and `grade_engine_authority` stamps which engine (`judge` vs
`fallback`) decided. Toggle OFF (current default) → floor score_tier stands,
byte-identical to the thresholds above.

### Earnings-day MODERATE → HIGH override (legacy override, kept)

If `tier == MODERATE` AND `gap_pct ≥ 10%` AND `is_earnings_day` → promote to HIGH. Audit event: `earnings_override_applied`. This complements the pre-score boost — boost handles `routine` not reaching 50; override handles `strong` reaching 50-65 in non-Bull regimes.

**Override-respects-downgrade rule (2026-05-27, #132).** If the same-ET-day `catalyst_earnings_revenue_weak_downgrade` event was logged for this ticker — the revenue-growth gate actively classified the earnings as low-quality (e.g. `q_rev_yoy_missing_no_prior_year_comparable`) — the override does NOT fire. Tier stays MODERATE. Audit event: `earnings_override_skipped_post_downgrade`. Origin: BBWI 2026-05-27 fired HIGH at 9:51 ET despite an explicit data-quality downgrade at 7:20 ET. The override is designed for the "news ingest lag" case where catalyst stayed `routine` because no headlines yet; an explicit data-quality downgrade is the opposite signal and must be respected. Fail-open on DB error (preserves news-ingest-lag tolerance).

### Submission window

HIGH alerts trigger ORB submission only when `now_et.hour == 9 AND now_et.minute < 45` — combined with the market-open gate (`now_et.hour > 9 OR (now_et.hour == 9 AND now_et.minute >= 31)`), the effective window is **9:31–9:44** ET (`scheduler.py` ~891-897), not the full 9:00 hour. HIGHs at 9:45–9:59 → `WINDOW_OUT_OF_ORB`. 10:00 ET cleanup cancels any unfilled `order_placed`.

**A flip-up admit must have OPENED at or above the gap floor (#715, operator-signed 2026-10-31 "Take all
recs" — ⚠ IN SHADOW TODAY: nothing is skipped until he flips the toggle).** A HIGH admitted by the
real-time flip-up (an `ep_rt_floor_flip_up` audit row for the ticker on the alert's ET date — the opening
gap read under the floor, the live price over it minutes later) whose **09:30 bar OPENED below the floor
price, prev close × (1 + `MIN_GAP_PCT`/100)** (9% → ×1.09; `db.get_prev_close`, the detector's own
denominator; the same 09:30 bar every later stage reads) is refused `setup:open_below_gap_floor` at stage
**4a** of `submit_trade_entry` — after the bar fetch, BEFORE the 4b live-price re-check, exactly as the study
replayed it — while `mi_safeguard_state('magna53_open_below_floor', 'global')` is **`on`**. **`shadow`**
(the deploy default = no row, an unreadable row, any other value): the entry proceeds exactly as today
and `magna53_open_below_floor_would_skip` records what the rule would have done; every evaluated flip-up
also leaves a `magna53_open_floor_checked` row (verdict clear / would_skip / skip). **`off`**: nothing is
read. Strictly below; an open AT the floor enters. Every other alert (admitted by the delayed read), the
small-cap paper lane, 9M and breakout v1 never read it (`flip_up_open_floor_pct`, MAGNA53's kwarg alone).
Fails OPEN on every non-answer. His own definition (the gap must exist at the open, REGN 2026-10-30) and the
evidence (4 of today's 16 flip-up entries removed, 3 of them losers, no big winner) — change log 2026-10-31.

### Within-day slot ranking — which HIGH alerts get the five slots (2026-08-30, operator-signed)

On a multi-alert morning `live_tracker.process_new_alerts_live` processes the board in a
DELIBERATE order that is the slot priority under the 5-position cap: **prior-day
`rs_composite` DESC, `ep_score` DESC tiebreak, ticker ASC** (`ep_slot_rank_shadow.
slot_rank_key`). Pre-#533 the order was ALPHABETICAL by accident — `DISTINCT ON (ticker)`
forces the SQL sort to start with ticker, so `ep_score DESC` only broke ties within one
ticker. Mechanics + policy:

- **RS source**: `mi_stock_scores` at the latest **COMPLETE** score date strictly before
  the alert day (`db.latest_complete_score_date`, the #554 guard — a stray one-row
  Saturday run can never rank the board). No complete date at all → the legacy order
  acts, loudly.
- **Missing RS row** (universe drift; 0 of 141 in the evidence window): the name is
  ranked AFTER every RS-scored name — no evidence of strength buys no priority — but is
  **never dropped**; it competes for whatever slots remain, ordered by ep_score among its
  peers. Logged as a warning naming the tickers.
- **Revert**: runtime toggle `ep_slot_rank_rs` / env `EP_SLOT_RANK_RS_ENABLED`, default
  ON. OFF → the legacy query's own order acts, byte-identical (the SELECT never changed —
  the re-sort is Python and simply never runs; pinned by `tests/test_533_slot_ranking.py`).
  Revert SQL on `ep_slot_rank_shadow.py`'s docstring. **Fail direction on any ranking
  error: the legacy order acts, loudly (`slot_rank_fallback` audit row) — never a dead
  selection.**
- **Priority, not a serial guarantee**: alerts process under a 5-way semaphore, so the
  ranking sets who STARTS first (and therefore who reaches the insert-time cap recount
  first in the typical case); a top pick stalled on its bar fetch does not block lower
  picks — deliberate, one stall must not eat the 09:45 window.
- **The watch (the ruling's other half)**: every invocation records what EACH of seven
  rankings (RS / ep_score / briefing composite / ADV$ / alphabetical-the-control /
  volume percentile — the sixth, added 2026-09-04, #624 / shelf distance — the seventh,
  added 2026-11-21, #594; both records only, no change to admission/scoring/slots)
  would have picked — raw inputs + ranks + `acting_key` into `mi_ep_slot_rank_shadow`,
  on BOTH toggle sides, SILENT. All columns are created by db.py's `initialize_schema`.
- **The seventh recorded ranking — shelf distance (`rank_shelf`, 2026-11-21, #594,
  operator: "Aligned, but we should keep testing this idea"). RECORDS ONLY — it changes
  no slot allocation, order, entry or size; making it act is a separate signed change.**
  - *What it measures*: how far the last two pullback lows sit from the top of the base
    the stock broke out of before its run, in ADR units (`shelf_dmin`; higher ranks
    first, no reading last, ticker ASC tiebreak; an all-NULL board is left unranked).
    ONE definition, `agents/market_intelligence/shelf_distance.py`, shared with the
    analysis scripts (rule text: `scripts/probes/_ep_rank_v2_1103/build_f3/F3_DEFINITION.md`).
  - *Why*: on his labelled charts the good ones sit nearer their shelf than the bad ones
    about 3 times in 4 (`docs/analysis/ep_rank_v2_prereg_2026-11-03.md` RESULT 6-9;
    0.750 on the 11 fresh labels of 11-21). A lead to keep testing, not a rule.
  - *Data*: `mi_daily_closes` bars strictly BEFORE the alert date (the feature reads no
    bar on or after the gap day), 800 calendar days — the rule reaches 355 sessions at
    most. Fewer than 250 prior sessions, fewer than two pullback lows, a bad bar, or a
    last bar that is not the trading session before the alert date (from the exchange
    calendar, `trading_calendar.previous_trading_day` — never read off the table) → no
    number, with the reason in `shelf_null`. When NO board name has a usable last bar a
    `slot_rank_shelf_all_stale` audit row is written — a blank board is never silent.
  - *When it runs*: NOT at 09:31 in front of orders. `process_new_alerts_live` starts it
    as a detached task as its last statement, after every entry task of that invocation
    has finished, and that task **does not touch the database before 09:46:20 ET** on the
    alert date — started earlier it sleeps until then, so it can never share the five
    pooled DB connections with an entry, its own invocation's or a later one's. That
    second is after the 09:45 submission cutoff, off :00 / :30 (when the stop-acknowledgement
    and stuck-fill watchdogs use the same pool) and after the 09:46:10 breakout v1 entry
    job. Prior-day bars, so waiting changes no number. Each invocation's task fills its own
    rows (not merged), **one pass at a time** — the passes queue on one lock, so the step
    never holds more than one connection. A deploy or restart before 09:46:20 drops the sleeping tasks: those rows keep
    NULL shelf columns with no audit row (accepted; recomputable from `mi_daily_closes`).
    Once it runs it is cut off after 5 seconds and fills its own columns (`shelf_dmin`, `shelf_price`,
    `shelf_date`, `shelf_structure`, `shelf_adr20_pct`, `shelf_asof`, `shelf_null`,
    `rank_shelf`) with one UPDATE on the rows the watch just wrote. The watch row's own
    INSERT is unchanged. **Fail direction: the shelf columns stay NULL, loudly
    (`slot_rank_shelf_failed` audit row) — nothing else is affected.**
  - *Pins*: `tests/test_594_shelf_rank_shadow.py` (the 11 labelled values reproduced from
    prior-day bars; the gap day's bar is never read; board order, submit order and results
    identical with the step working, failing or hanging, both toggle sides).
  - *Not yet*: the `ep_slot_ranking_watch_533` review's predicate does not read
    `rank_shelf`; the read query is written when the first settled mornings carry it.
  Outcomes join at read time from `mi_daily_closes`. Review `ep_slot_ranking_watch_533`
  (data_gated_reviews.yaml) fires at 10 settled multi-alert mornings with explicit
  revert/switch bands.

## Low-cap lane — SHADOW ONLY (#624, operator-approved 2026-09-04)

A **LANE of MAGNA53, not a setup** (operator ruling, all four fixed: shadow now with exit work
in parallel · its own slot allocation · a lane, not a new setup — no new `docs/setups/` file,
no SSoT-router row · sizing 1.0). Buy point, stop, target and harvest are MAGNA53's, unchanged:
stop-limit buy at the first 1-minute bar's high 09:31–09:44 ET, stop at `entry − 2R`, +2R partial
pinned to the ORB R, breakeven, SMA trail. Only the universe differs.

**The recording rule, one sentence (P15):** *A $5+ stock under $500M market cap that gaps 15% or
more and whose volume by the 09:31 tick already ranks in the top 10% of its own trailing history
is a lane candidate; every other MAGNA53 gate it failed is stamped on its row.*

- **Terms, and where each reads:** cap `< MIN_MARKET_CAP` ($500M, `backtester/filters.py` — the
  floor the live filter enforces, imported never restated) · gap `≥ 15%` (`c["gap_pct"]`, the
  acting gap at the tick) · volume percentile `≥ 90` = `_volume_percentile(today_volume,
  history)` where history is the rolling-20-trading-day-mean series from `mi_daily_closes`
  (`db.get_volume_history_daily_closes`, the same map the scan already fetches for every
  candidate) · price `≥ MIN_PREV_CLOSE` ($5, the universe floor). **"Record volume" (the
  operator's phrase) is NOT the trigger** — it is an end-of-day fact (CHPT itself had traded
  969k at 09:31 against a 3.9M prior 400-day max); the rolling percentile is what is computable
  when the decision is made. The three lane thresholds are STAMPED on every row (`lane_*`).
- **Evaluated at POST-OPEN ticks only, over the FULL candidate list before the shortlist cut**
  (`ep_detector.run_ep_scan`, the `#624` block): the graded loop sees only the top-20, the
  liquidity-led pre-score sorts small caps LAST, and the $500M floor kills the rest — so every
  one of the 46 evidence rows had reached the top-20, and the lane's real population has never
  been seen by any study. The FIRST qualifying tick is the record; its wall-clock is what the
  walker submits from (never a fixed 09:31 — #622: the sign flips at 09:36).
- **Acting volume reading = the DELAYED snapshot** (`acting_volume_source='delayed'`) — what
  nearly all 46 evidence rows used; the real-time Alpaca cumulative is stored ALONGSIDE
  (`today_volume_rt`). Switching which one acts is a later, separate fork.
- **What the row carries:** `market_cap` (yfinance profile via a lane-local cache — never
  `filters._mcap_cache`, see below), `extension_pct`, `quality_adv_dollar`, `atr_pct`,
  `blocking_filters` (extended / cooldown / adv / atr / shortlist_cap / mna / pm_shares_floor —
  each with its compared value and threshold; the RVOL@T gate and the score bar need the
  graded path and are NOT reconstructed), **`quoted_spread_bps`, `bid_size`, `ask_size`** at the
  tick (the operator's fillability requirement — the one thing four studies never measured),
  `ma_flag` (`ma_filter.is_likely_ma`, keyword + Polygon headlines, no LLM — the score-free
  lane's only catalyst check), `days_since_prior_lane_signal`, `admission_era`, `regime`.
- **Nightly walker** `lowcap_lane_replay.py` (18:15 ET): fetches + persists day-0 minutes for
  never-alerted names, reconstructs the entry from the row's own tick (`submit_time_and_window`
  — a tick at/after 09:45 is `window_out_of_orb`, never simulated), walks the SAME live ladder
  under `rule_eras.exit_rules_as_of(today)`, and records `stop_pct_of_entry` (the two-cent-stop
  class), **`next_open_gap_pct` + `offering_flag`** (SEC 8-K Item 3.02 / 424B inside the hold —
  the UNCY −9.97R overnight-collapse class n=46 cannot see), `meets_3r` (tail events).
- **The evidence, honestly** (`_623_master.jsonl`, clean settled, cap<$500M): the rule cell is
  n=46 at +0.527R — but **two trades** (WETO +12.08R, FBRX +10.71R) are +22.8R of +24.2R (94%);
  ex-both n=44 **+0.03R**; both thresholds sit just under those two trades' own coordinates
  (gap ≥15 is the highest cut keeping WETO at 18.2%, vol ≥90 the highest keeping FBRX at 91.8);
  across a 7×5 grid the ex-top-2 mean never exceeds +0.10R. That is the shape of a tail strategy
  (4/46 ≥3R = 8.7% vs 13% in the healthy reference year), and n=46 cannot pin the tail rate to
  better than 5×. **Resolving it is the shadow's only job.** Only nine of the 46 rows are on the
  current selection stack; 29 unique tickers in 46 rows (WETO/JLHL/DFNS/ADVB serial at
  100–1,000% extension — the shape of a pump); CHPT ($134M) sits in the $100–200M band that
  averages −0.23R and its own replayed outcome is +0.33R — **the lane rescues CHPT's admission,
  not CHPT's P&L.**
- **Registry + gate:** `mi_strategies.magna53_lowcap` (`phase='shadow'`, `min_median_r: null` on
  both rungs — `_eval_unpaired_r` gates on the median, and with 37% of outcomes at +0.33 and 35%
  at −1.00 a 0.0 bar would pass a losing lane while 0.5 would block a winning tail lane). The
  real gate is `lowcap_lane_graduation_624` (`data_gated_reviews.yaml`): tail events, ex-top-2
  mean, ticker concentration, fillability, and the **#545 ENTRY/EXIT TACTICS PROGRAM** exit
  precondition (37% of the lane's outcomes ARE the +2R-partial scratch — an exit change
  re-prices the lane; every row is re-walked under the new era, $0, before it counts).
- ⛔ **Do NOT waive the extension guard, or propose it.** 19 of the 46 were blocked by it;
  waiving it reverses the 2026-08-29 signed revert and the group ex-WETO is −0.014R. Only 7 of 46
  were rejected by the cap floor ALONE — the paper flip needs a waiver set that is the
  operator's pick, one CHANGE_PROCESS entry per waiver with N≥10.
- 🛑 **THE LINE:** the lane RECORDS. It never submits, scores, alerts or touches slot
  allocation; the tick hook snapshots the board and detaches a task (never on the ORB critical
  path), sets no key on any candidate, adds no `continue`; MAGNA53's alert set, scan-log rows
  and tiers are byte-identical with the hook on / off / raising (`tests/test_624_lowcap_lane.py`
  runs `run_ep_scan` end to end — the first test in the repo to do so). The lane reads the cap
  through its OWN cache because `filters._check_market_cap` pins `None`=pass on any yfinance
  error, and a lane read for an out-of-shortlist name must never let it clear the $500M gate
  without a retry if it later enters the top-20. `should_run('magna53_lowcap')` is the switch.
  **No `rule_eras.ADMISSION_SWITCHES` row at shadow** — the lane changes nothing about who
  MAGNA53 admits (a row would split the #482 era segmentation for nothing); the row lands with
  the paper flip. Supersedes nothing yet: the `ep_tinycap_observed` briefing surface (2026-06-11)
  keeps its population until the operator chooses the lane's narrower one.

## Small-cap paper lane — PAPER ORDERS (#624, operator "Ok to recs" 2026-10-10)

A second lane of MAGNA53, separate from the P15 shadow recorder above (which keeps recording —
its forward rows are the check on the history replay). **His rulings, verbatim in PLAN.md #624:**
names turned away ONLY by the $500M market-cap floor are graded by the **same live EP score,
unchanged**, after live grading has finished; a lane HIGH goes to the lane's **own alerts table**
and a **paper-only order step**; a **new strategy row** routed to PAPER at size 1.0 carrying
MAGNA53's exits; live MAGNA53's "already traded today" check made account-aware. Design + price:
`docs/analysis/624_paper_lane_price_design_2026-10-10.md` (its "Review corrections" supersede it).

- **Population.** Inside the live graded loop, the `FILTER_MCAP_TOO_SMALL` branch of the quality
  filter appends a COPY of the candidate (`check_filters` reads the cap LAST, so volume pace,
  cooldown, already-scored, extension, $1M ADV$ and ATR have all passed). Names cut at the top-20
  shortlist are NOT in it (turned away by the shortlist, not only by the cap).
- **Same score by construction.** The loop's graded tail (volume conviction → catalyst grade →
  post-grade filters → score → earnings override → alert) is ONE nested coroutine,
  `ep_detector._grade_admitted`, that the live loop awaits inline and the lane calls with its own
  sinks; the post-scan judge is the same `_judge_shadow`. Nothing is restated. The lane differs
  only in WHERE things go: its own grade cache, its own table (`mi_lowcap_paper_lane_alerts`),
  no allocator enqueue, no catalyst Telegrams, the 'shared' M&A headline-question pool (the EP
  reserve stays the live scan's), the judge billed as `lowcap_paper_lane_judge`, and its OWN
  model-call slots — 1 grader, 1 judge (`ep_detector._LANE_GRADER_SEMAPHORE` /
  `_LANE_JUDGE_SEMAPHORE`), never the live scan's 5 / 3, so a lane call still in flight at the
  next live tick can never hold a slot a live call waits for (10-10 review). **One stated
  difference:** the theme-fit judgement (stage 2 of theme belonging, pre-market, per-day budget)
  is not spent on lane names — a lane name pending a fit keeps list membership.
- **The lane's own gates (added, the live ones are untouched):** a 60-day cooldown on the lane's
  OWN tiered alerts (live's `EP_COOLDOWN_DAYS`, both ends inclusive like live's
  `alert_date >= today − 60`; live's fresh-earnings bypass) and "already scored today" on its own
  table.
- **When.** Dispatched LAST in `run_ep_scan` (after the judge and tape annotation) as a detached
  task; one lane tick at a time; a tick cut at 240 s. From 09:31 to 10:00 ET, with any lane HIGH
  today, it hands off to the paper order step via `execution_client.trigger_lowcap_paper_entry`
  (its own cross-function — never `trigger_orb_entry`). ⚠ A slow lane tick can still be grading
  when the NEXT tick's live grading starts (a 09:31 lane tick may run past 09:35); they share
  the process-wide model-call semaphores (`_ANTHROPIC_SEMAPHORE` 5, `_JUDGE_SEMAPHORE` 3) —
  bounded by the 240 s cut and ~2 lane names a day, not eliminated.
- **Order step** (`broker/lowcap_paper_entry.py`): today's HIGH rows from the lane table only →
  `submit_trade_entry(signal_type='magna53_smallcap')` with MAGNA53's builder (`prepare_orb_order`:
  ORB-high stop-buy, `entry − 2R` stop), MAGNA53's submission-time gap re-check, the 09:31–09:45
  window (after 09:45 a durable `window:out_of_orb` paper skip row), the 10:00 cancel, and the
  order-time ADV$/ATR re-check without the cap (`check_filters(skip_mcap=True)`).
- **Why it cannot reach real money — four walls, each tested (`tests/test_624_paper_lane.py`):**
  (1) it reads only its own table, and the live step reads only `mi_ep_alerts`; (2) it refuses the
  whole run unless the strategy row is phase 'paper' and resolves to 'paper' (pages otherwise);
  (3) the funnel itself refuses (`require_account_mode='paper'`, step 1c) a row resolving
  anywhere else — before the trade row or any order (1c runs after the funnel's steps 1 / 1b / 1a,
  which can write a skipped row into the book the phase resolves to, never an order); (4) every order id is
  `make_client_order_id('paper', 'magna53_smallcap', ticker)`.
- **Pre-flight.** Before the first lane order of an ET day the paper account must answer
  (`get_account('paper')`, not blocked); otherwise nothing is submitted, an audit row + a
  📄 PAPER page go out, and the next call retries.
- **Strategy row** `magna53_smallcap`: phase 'paper', `live_real_enabled` false, size 1.0,
  `profit_trigger_r` 8.0, `breakeven_arm_r` 3.0 (MAGNA53's row; NULL would fall back to the global
  +2R / no arm), `min_median_r` null (a tail lane). Seeded once, `ON CONFLICT DO NOTHING`.
  Expected after the deploy: the nightly graduation sweep Telegrams `magna53_smallcap: (new) →
  paper` once (a new row, not a graduation), and the deploy preflight now walks this paper row
  through `_check_safeguards`, so a stale PAPER credential fails the deploy early.
- **Depth exit (2026-10-10, his "Ok"; BUILT, inert until the 'paper' toggle row exists).** A NEW lane
  row is stamped `exit_rule='depth'` — the stop rests one ADR20 under the trailing line and a close
  below the line sells at the next open (order 19:01 ET; mechanism `exit_discipline.md`
  2026-10-01) — while `mi_safeguard_state('magna53_depth_exit', 'paper')` is on. The toggle is per
  account mode: the lane follows the PAPER row, live MAGNA53 the LIVE row; a live row alone does not
  stamp the lane. Default OFF, fails closed, stamped once at row creation and kept for life. **The sale
  vehicle is per account (RULED (c), his "got it, c" 2026-10-10; BUILT 2026-10-11): the lane's paper
  sale is a regular DAY market order, because paper's simulator never fills an opening-auction order
  (PEP, 10-09, expired unfilled); LIVE MAGNA53 keeps the opening-auction order** — change log 2026-10-11.
- ⚖ **PENDING HIS CONFIRMATION (built parametrized):** the lane's own position cap
  `max_concurrent_positions = 5` (one-row `UPDATE mi_strategies` to change; NULL = share the paper
  account's 5) and the stop switch, runtime toggle **`lowcap_paper_lane`** (`mi_safeguard_state`,
  account_mode 'global', default ON; `mi_strategies.enabled` also stops it; `/pause` covers the
  live path only).
- **Telegram (decided for the lane, paper only):** an alert, a grade, a skip or a placed order
  sends NOTHING — audit rows `lowcap_paper_lane_alert` / `_tick` / `_order`. A failure pages,
  📄 PAPER-prefixed: the pre-flight, a refused phase, a crashed order task, a failed tick (once
  per kind per day), a BROKEN heartbeat (below), and the funnel's own infra/auto-enter-failed pages.
- **Daily heartbeat** (10-10 silent-lane check; `lowcap_paper_lane.write_paper_lane_heartbeat`,
  run by the 18:15 ET replay job): ONE `lowcap_paper_lane_heartbeat` audit row per scan day —
  names the live scan screened, names it turned away ONLY on the $500M floor, how many the lane
  graded, HIGH, paper orders — and a verdict: `quiet` (no cap-only name), `ran` (every cap-only
  name reached the lane), `broken` (a cap-only name never reached it — PAGES), `off` (toggle or
  strategy disabled), `scan_silent` (the live scan logged nothing). Before it, a quiet market and a
  broken lane both left no rows. The live CAP+1
  manual-trade prompt is switched off for the lane (`page_cap_plus_one=False`). The broker's
  fill/exit Telegrams (trade_stream) still fire for paper fills (~1 a month expected).
- **Tail rate is read from replays, not fills** (review correction 4): the nightly walker
  (`lowcap_lane_replay.run_paper_lane_replay`, inside the 18:15 job) scores EVERY graded lane
  name into `mi_lowcap_paper_lane_replays`, from the tick it reached its tier, else its first
  graded tick, under MAGNA53's current bracket.
- **Live-path edits (approved):** `live_tracker.process_new_alerts_live`'s "already traded today"
  EXISTS now carries `account_mode = <MAGNA53's mode>`; if that resolve fails it runs the old
  unfiltered check (never `= NULL`).
- **Studies of the live population:** the graded path's audit rows are written exactly as live
  writes them (decisions read some back); exclude lane names by joining (ticker, alert_date) to
  `mi_lowcap_paper_lane_alerts`.

**`"magna53"` literal rulings for the lane (review correction 2):**

| Site | In / out | Why |
|---|---|---|
| `order_manager._ORB_R_FRAME_SIGNAL_TYPES` | IN | MAGNA53's bracket → R = entry − ORB low; out, the +8R partial lands at +16 ORB-R |
| `rule_eras.PARTIAL_8R_SIGNAL_TYPES` | IN | the row carries 8.0 / 3.0 from day one → era_d labels |
| `strategies/adapters._ADAPTERS` | IN (new key) | the registry reads its paper fills; tail rate comes from replays |
| `agent.py` filtered-trades labels, `sell_discipline._SIGNAL_DISPLAY` | IN | display name, no raw underscore in Markdown |
| `lowcap_lane_replay` exit rules `"magna53"` | IN (by construction) | the walk prices MAGNA53's current bracket |
| `order_manager._DEPTH_EXIT_STRATEGIES` (the set; `_DEPTH_EXIT_STRATEGY` stays the string `"magna53"`, the 19:01 sale's client-order-id default) | **IN since 2026-10-10 (his "Ok")** — was OUT while depth was OFF and "turning depth on for the lane is his call"; that was the call | the lane's exits mirror MAGNA53's, so a NEW lane row is stamped `exit_rule='depth'` while `mi_safeguard_state('magna53_depth_exit', 'paper')` is on — the toggle is read for the ROW'S own account mode, so MAGNA53's live row never stamps the lane; change log 2026-10-10 |
| `cross_strategy_allocator` (×4), `ep_detector` allocator enqueue | OUT | live-slot shadow; the lane has its own cap |
| `ep_detector` downgrade-Telegram mode resolve | OUT | the lane sends no catalyst Telegram |
| `live_tracker` (`resolve`/skip rows/`signal_type="magna53"`), `scheduler` out-of-window skip | OUT | the live order step is MAGNA53's |
| `db._COUNTERFACTUAL_FILLS_SQL`, `live_fill_counterfactuals`, `sell_discipline` cf era | OUT | MAGNA53 fill counterfactuals — never pooled with paper small caps |
| `sustain_reject_replay`, `gap_near_miss_replay` | OUT | other recorders |
| `shadow_orb_tracker` | OUT | reads `mi_ep_alerts` only |
| `giveback_shadow`, `pivot_stop_shadow` defaults | OUT | unregistered (#631) |
| `db` seed of `magna53`, NULL `signal_type` backfill | OUT | MAGNA53's own row / one-shot historic backfill |
| `channels/telegram.py` `/eps` button | OUT | MAGNA53's command |

**Paper-account toggles (read from prod 2026-10-10, `scripts/probes/_wk1010_depth_paper/q1_toggles.out`):**
the per-mode exit and entry mechanics MAGNA53 runs live — `profit_take_oco`,
`profit_take_resting_limit`, `breakeven_at_broker`, `entry_ask_aware` — now each have a 'paper'
row = `on` (all four written together, 2026-10-10 19:15 UTC; this paragraph said "live rows only"
before that), so lane trades run MAGNA53's per-mode mechanics. **`magna53_depth_exit` has NO row in
either mode** — it is the one still to set (both rows together, Mon 2026-10-12 noon ET; the two
statements are in the change log entry 2026-10-10 "the DEPTH exit also covers the small-cap PAPER lane").

## Misses caused by our own defects — the accounting ledger (operator 2026-10-29)

*"we should document this miss if GKOS turn into a big winner, it'll affect our accounting."* A HIGH alert the live rules would
have bought, lost to OUR defect rather than a rule, is listed here, so MAGNA53's record can be stated two ways: as traded, and with
these trades added at their would-be numbers. The automatic copy is `mi_ep_missed_outcomes` (`source='high_unentered'`,
`skip_category='infra_skip'`, refreshed nightly; returns from the gap-day OPEN, not from our entry) — this table adds the entry and
stop the live rules would have used and the outcome under the live exit. A row's outcome is filled by replaying stored bars under
the exit rule live that day (the `depth` rule since 10-12), at 20 sessions.

| alert | ticker | what broke (fix) | would-be entry / stop (live rules that day) | 20-session move from the open (`mi_ep_missed_outcomes`) | outcome under the live exit |
|---|---|---|---|---|---|
| 2026-08-13 | CGEM | opening bar re-fetched over REST, stream bar ignored (stream cache, 08-13) | ORB high / entry − 2R | −0.6% (best +11.9%) | not replayed — no big winner |
| 2026-08-13 | CRMD | same | same | −6.7% (best +7.0%) | not replayed — no big winner |
| 2026-08-13 | HLIT | same | same | −17.1% (best +4.0%) | not replayed — no big winner |
| 2026-08-20 | RARE | the 20-second wait ran out (the 10-29 fix, #712) | same | blank in the table (best +0.4%) | not replayed — no big winner |
| 2026-10-29 | GKOS | its own opening bar reached the stream ~1 s after the 20-second wait ran out; the skip row then blocked the stream's retry (#712, deploys 10-29 21:15 ET) | stop-limit buy at the ORB high **$214.92** (limit $215.99; the #500 chase applied if the price was already above), stop **$199.90** (= 2 × $207.41 − $214.92; R = $7.51), exit rule `depth` | filled by the nightly refresh | **closed 2026-11-19: +$19.88 a share, +9.2%, +2.65 R (+1.32 of the risk to the stop) — see the 2026-11-28 entry below** |

Source rows: `scripts/probes/_gkos_1029/q5_missed_ledger.out` (the four earlier misses), `q4_bar.out` (GKOS's 09:30 bar).

### 2026-11-28 — #712 defect-miss ledger: GKOS 10-29

- **The trade the defect cost:** buy at the 1-minute opening-range high $214.92, stop $199.90 (R = $7.51 per share; the risk to the stop is $15.02, twice R), depth exit. The missed-outcomes table's +25.1% over 20 sessions counts from the gap-day open ($211), not from our entry.
- **Outcome (replayed on stored daily bars, 20 sessions to 2026-11-27, through the live walker and the live depth-stop function):** the trade closed — it did not run the full 20. GKOS closed at $233.08 on 11-18, below the trailing line ($237.94), so the depth rule sold at the next open, 2026-11-19 at $234.80: **+$19.88 a share = +9.2% = +2.65 R (+1.32 of the risk to the stop).**
- **What it missed afterwards:** GKOS then went on to $264.06 by 11-27 (+22.9% from our entry) — the exit rule, not the miss, left that on the table. The +8R partial ($275.00) was never reached (best high $265.18), so no partial applies.
- **Assumption (daily bars only):** the 10-29 minute path is not stored, so day 0 is assumed to run from the fill up to its $243.71 high without trading back to the entry; that arms the breakeven (+3R = $237.45). Replayed without it (hard stop only), the result is identical — no session after day 0 traded near the stop (lowest low after entry $218.76, 11-05).
- **For the record, MAGNA53 as traded vs with the miss:** add this one winner (+2.65 R) to the "with defect misses added" side; the other four ledger rows were not replayed (no big winner).
- **Fix:** the 10-30 change (the opening bar is waited for ~50 s and the stream's copy is re-read each second, not 20 s) is live — deployed 2026-10-30 12:08 ET and proven on a real morning on 11-03 (AEHR's bar served at +21.8 s after 3 misses, entry placed).
- Script and output: `scripts/probes/_gkos_1029/replay_20d.py`, `replay_20d.out`.

## Known limitations / open questions

1. ~~`is_earnings_day` fail-soft direction inconsistent~~ — **resolved 2026-05-08 (session 2)**. All four call sites (parabolic, EP boost, EP cooldown bypass, EP MODERATE→HIGH override) now treat yfinance error as `True` (earnings day). Defensive at each site: rather over-boost / over-bypass / over-promote on data outage than miss a real earnings EP.

2. **Earnings-boosted `strong` lacks agreement multiplier**: a fresh classifier-found `strong` gets 1.2× confidence multiplier from Claude+Perplexity agreement. An earnings-boosted `strong` (upgraded from `routine`) has multiplier=1.0 because the agreement step ran with the original `routine`. Boosted strong is structurally weaker than classifier-strong. Probably fine but worth knowing.

3. **FMP earnings-window pre-check** (Track B Layer 3, task #18): when an earnings-day match is known ahead of time, bias the Perplexity prompt toward earnings as the catalyst. Currently the prompt is generic and may surface analyst-rating blurbs instead of the actual earnings beat. Filed pending FMP earnings-calendar coverage research (S&P-500 limit on current tier).

4. **Stop-limit gap-through on fast movers** (FLEX 5/06 class): 0.5% buffer can't span 4%-in-60-seconds moves. Telemetry filed (task #22) before considering wider buffer or stop-market.

5. **`vol_conviction` is a hardcoded neutral post-open (0 points) for every candidate, and one adjacent comment in `ep_detector.py` was wrong** (found 2026-09-04, CHPT 2026-09-03 — traded 42,975,618 shares vs a prior 400-day max of 3,913,348, an 11x all-time-high day, and scored the SAME 0 points as a dead stock). `vol_percentile` genuinely can't compare a partial-day cumulative to a full-day ADV distribution fairly pre-9:45, so the code returns 50.0 (default tier bucket = 0 pts) rather than publish a wrong number — that half of the design is fine. The comment claiming "post-open conviction is captured via `projected_vol_multiple` (rel_volume slot)" is **false**: `projected_vol_multiple` only feeds the LIQUIDITY component's fallback tier, which fires ONLY when `adv_dollar is None` (new/thin-history listings). Any candidate with a known ADV — the normal case, and true of CHPT (adv_dollar known, `projected_vol_multiple`=392.1x, liquidity scored 0 from the ADV$ tiers, never touched by proj_vol) — never reads `projected_vol_multiple` anywhere else. Two more gaps found building the fix: (a) the live percentile mechanism (`get_volume_history`/`mi_stock_scores.adv_20`) only covers the top ~2,400 RS-ranked names — CHPT had zero rows there — so even a naive "stop hardcoding 50" fix would still return 50 for most off-universe EP candidates; (b) `mi_intraday_bars` (the obvious source for a true same-time-of-day-vs-prior-sessions comparison) is populated ONLY for ticker-days that alerted or traded, not broadly, so a first-time candidate has no per-ticker intraday history to rank against there either — building the same-time-T design on it would silently return "no history → neutral" for almost everyone, the identical defect in a new shape.
   **What shipped (2026-09-04, SHADOW ONLY, telemetry — no live scoring value, weight, threshold or admission rule changed; CHANGE_PROCESS "when not to log" applies, no formal change-log entry below):** `db.get_volume_history_daily_closes()` builds the same rolling-20-trading-day-mean history `_volume_percentile` expects, sourced from `mi_daily_closes` (always populated, not gated by RS-universe rank) instead of `mi_stock_scores.adv_20`. `ep_detector.py` computes `c["vol_percentile_shadow"]` from TODAY's actual cumulative volume (no lookahead — the same number the pre-open branch already trusts) against that history, at every post-open tick, and logs one `vol_conviction_shadow` audit event per ticker/day recording the live score, the shadow score, and whether the shadow WOULD have crossed the alert bar. `vol_pct` / `_score_ep`'s live input is untouched.
   **Measured impact (offline, no DB access in the analysis sandbox — see limitation below): the fix is real but small and mostly moot.** The tier table only pays points at the 70th/90th percentile (`ep_rubric.SCORE_WEIGHTS["vol_conviction"]`, max +5 raw), so it can only ever ADD points relative to today's hardcoded 50 (which already sits in the zero-point default bucket) — never subtract. CHPT's honest point-in-time percentile at the 09:31 tick was 100 (true no-lookahead reading, `today_volume`=969,501 shares, 2.45x its 20-day mean); the fix alone moves its score 52.5 → 58.8 — real, but 6.2 points short of the 65 bar, so it categorically cannot admit CHPT on its own (the axis's own ceiling is +6.25 presented at regime×1.0, +7.5 at Bull). Across the 109 settled mcap-excluded ticker-days from the #622 study (the population most likely to show extreme volume, since these are all large qualifying gaps) only 1 of 109 would cross the score bar solely from this fix (FF, 2026-08-11 — a realized loser, -1.0R); the other 6 names whose true percentile was ≥90 were not already close enough to the bar to flip. That cohort never reaches live scoring anyway (a different, untouched gate excludes it), so this counts as evidence about the AXIS's size, not a live admission change. **The genuinely live-scored "control" population (ep_score IS NOT NULL, 90d, 418 ticker-days) could not be measured with the same fidelity in this pass**: the only offline capture available is SESSION-ONLY minute bars (09:30 start, no premarket), and calibrating that reconstruction against the 154-name cohort (where both readings exist) showed session-only volume understates the true point-in-time figure by a median ~42% and by far more for some names (ratio as low as 0.01), with high variance — not reliable enough to report a whole-book admission count. A ready pull for the control population's true point-in-time `today_volume`/`adv`/`rel_volume` (mirroring `scripts/probes/_622sweep_driver.py`'s tick-selection method) is the next step and needs DB access this analysis pass did not have.
   **No path to any open or closed trade**: `vol_percentile`/`vol_conviction` feeds only `_score_ep` → `ep_score`/tier (the alert/admission decision). Stops, targets and the exit ladder (`stop_limit_buy_price`, `profit_target_r_per_share`, `seed_exit_state`, `apply_daily_exit_step`) are ORB-high/low and ATR/R-multiple driven and take no score or volume-percentile input — verified by reading their signatures, not assumed.

6. **Judge calibration cannot yet be read, and a meta-LLM reviewer over the judge was evaluated and NOT built** (2026-09-12, #485 — `docs/analysis/485_judge_meta_review_feasibility_2026-09-12.md`). Every judge-HIGH already gets an independent second-model read the same morning (#301, 97 of 97 distinct alert-days since 07-27; the current opus-5/sonnet-5 pair disagrees 8 of 77, always stricter); the "were the disagreed HIGHs weaker?" question is the `judge_divergence_marginal_high_signal` gated review, at 8 of 15 settled. Under rubric v4 (08-28 on) the judge has 10 decisions, 4 settled — no calibration claim is possible under current rules. The one uncovered class: **demotions get no same-day second read** (17 since 07-27, 0 rows) because the #301 trigger is HIGH-only; widening it is a zero-authority trigger edit and the operator's call. Nothing here touches a grade.

7. **The tape axis (#299) cannot help the judge as designed, and the paid re-grade is not worth funding** (2026-09-19 — `docs/analysis/299_tape_axis_funding_page_2026-09-19.md`, the priced yes/no page; the June rig and its "79% available" finding are `docs/analysis/tape_judge_eval_299_2026-06-17.md` + `scripts/eval_tape_judge.py`). ESTABLISHED from the free features alone, no LLM spend: (a) the opening range exists at grade time for only 24 of 85 HIGH alert-days since Aug 1 (28%) — the scan now grades most HIGHs pre-market, so June's 79% describes a detection timing that no longer exists; (b) the block's own cue (">0.30 = violent open") fires on 306 of 319 HIGH alert-days (96%) — the 5-minute opening range of a gapping stock is about one full ATR (median 1.05), so the threshold was written for ordinary days and separates nothing; (c) the operator-labelled EPs sit at the violent end — HTFL 94th, MRNA 88th, CHPT 99th percentile — so the cue would mark down exactly the class he calls real; (d) opening violence shows no 1-month tail separation across tertiles (n≈62 each, pre-08-22 outcomes only), and the "orderly" third has the worst median; (e) premarket pace is already on the judge's SETUP line as `Pre-mkt RVOL`, so for the 72% graded pre-market the tape adds nothing new; (f) the same idea already acts at entry as `setup:stop_too_wide` (1-min ORB range > 1.5×ATR), whose one known action on the ground truth was to refuse HTFL. Priced whole-path from `pricing_for`: full $86, scoped $34 (not June's $170: 322 unique alert-days, $0.038 measured per call). Recommendation on the page: do not fund; the decision (fund / scoped / close) is the operator's and sits in PLAN.md's standing table. Nothing flipped.

8. **M&A filter recall on the headline path is unmeasured; the candidate keyword list was NOT widened by #692 itself (2026-10-02) — WIDENED 2026-10-10 on his 'Ok to recs' by seven deal-wire phrases (candidate selection only; see the 2026-10-10 entry).** Under #692 `_MNA_KEYWORDS` only picks which articles (Polygon news, plus Benzinga via Alpaca since 2026-10-10) get the deal question; a target described only with "acquire" / "acquisition" (removed 05-13 for direction-blindness — now answered by the model, not the word) was invisible to the headline path until the 10-10 phrases (`to acquire`, `agreement to acquire`, …); a bare "acquisition"/"acquires" headline still is. On EP the grader's deal fields read the full corpus and cover it; on flag / sugar-baby / the low-cap lane only the price-signature path (`deal_pin_*`) catches it. The list HAS been widened (2026-10-10, seven phrases); the paid-check list is now awaiting his role labels, with the forward `mna_filter_released` stream and the monthly review as the evidence. Any further widening (a bare "acquisition"/"acquires") is a separate, one-variable-at-a-time question. The population every review reads is the filter's BLOCKS — a real target it never blocked leaves no row (the 10-01 labels doc says the same).

9. **Seven of the 10-02 replay's released rows are real buyouts by price that the replayed grader called "none" — a corpus artifact the pin backtest surfaced; CLOSED the same evening by his ruling 3 (the price-only arm, built — see the 2026-10-03 entry); kept here as the record of the finding** (2026-10-03, `scripts/probes/_692/pin_backtest.py`). TMHC 06-01, APGE 06-22, SAFT 07-24, FBRX 07-27, VREX 08-10, ARX 08-13, WEAV 08-18 gapped +22% to +48% and sat in a 0.1–0.9% band all day; every one was an old `claude_classifier` / `mna` block whose replayed text was the 200-char audit excerpt (`corpus_source=audit_excerpt_200_chars_only`, a vague summary — "Berkshire stake", "pre-earnings positioning"), so the replay's grader answered `none` and the 10-02 rule released them; they were not in MUST-SHOW and his 10-03 approval of the list did not see them. Live, the grader reads the full corpus (the OLD grader graded all seven `mna` from it), so live recall is probably intact — but it is UNMEASURED, and the price layer cannot act on a name the news never nominates. The price alone separates them (gap ≥ 20% with an open window ≤ 0.5%: 7 of 7, and 0 of the 47 proven-free gappers) — a price-only EP pin arm is a separate decision for him, not built here (one variable at a time; the 10-03 rule changes the KEEP pile he asked about).

10. **The +8R profit-take sells 1 share of a 2-share position, but a 1-share reach is still a silent no-op and the new branch has no historical event** (2026-10-10, his "go with rec" — change log 2026-10-10 below). VICR, the trigger, held ONE share and is not covered; 0 of 4 two-share live fills ever reached +8R; `too_small_to_split` is never written to `mi_audit_log`; `/partialnow` still refuses 2-share positions. Filed here per CHANGE_PROCESS r7 — the entry carries the numbers and the verify list.

## Change log (newest first)

### 2026-12-27 — the EP scan stands down on a day the NYSE is closed (BUG FIX — no threshold, grade, entry, sizing or stop changed; every session day, half days included, runs as before; BUILT and merged, deploy on his "deploy it when it's ready")

**Trigger**: Fri 2026-12-25 (NYSE closed). `_ep_scan_job` had no holiday check (its crons are Mon-Fri), scanned the previous session's stale snapshot and wrote a live `mi_ep_alerts` row for RPD (tier none). The 60-day cooldown reads every live row, any tier, so that row blocks a real RPD alert for 60 days (unless the fresh-earnings bypass applies). Next exposed days: 2027-01-01, 2027-01-18.

**What changed**: `scheduler._ep_scan_job` (the `ep_scan` and `ep_scan_open` crons and the 09:00 brief's inline scan) returns before any DB read, snapshot fetch, model call, bar-stream subscribe or Telegram when `trading_calendar.get_market_status(et_today())` says closed, with one log line `EP scan: skipping - <reason>`. The manual `POST /ep/scan` route answers `{"ep_count": 0, "results": [], "skipped": "<reason>"}` on a holiday or weekend and does not scan. The morning brief is still sent. The calendar fails OPEN (a calendar error reads as a trading day, so a session is never skipped by it). `run_ep_scan` itself is unchanged.

**Evidence**: the RPD row above — `single-case` trigger, but the defect is structural (any weekday holiday). No backtest: nothing about which names pass on a session day moved. Tests: `tests/test_ep_scan_holiday.py`.

**Anticipated effect**: zero `mi_ep_alerts` / `mi_ep_scan_log` rows dated a weekday holiday. No change on any session day.

**The RPD row**: marked not live on the operator's "yes, mark the RPD row" (2026-12-27 KST): `mi_ep_alerts` id 12586, `source` 'live' -> 'market_holiday', so RPD is out of cooldown (`scripts/probes/_rpd_1227/mark.out`, undo line in `mark.sql`). No live row is dated Thanksgiving 2026-11-26 (`before.out`).

**Reversion-flag**: NEW. Revert: git revert; nothing persisted.

**Status**: built 2026-12-27, not deployed. Verify live on 2027-01-01: the log shows `EP scan: skipping -` and no row in `mi_ep_alerts` or `mi_ep_scan_log` carries that date; on the next session (01-04) the scan log has rows as usual. WOULD-FAIL-IF: any row dated 01-01, or no scan rows on 01-04.

### 2026-12-03 — theme members under $5 have ZERO EP effect: the EP scan's theme board drops them before the listed set and the co-movement baskets are built (OPERATOR-SIGNED 2026-12-03 "Aligned, go" — weekly seeds fork F2(b); no EP threshold, weight, floor or bar changed; MERGED, NOT DEPLOYED)

**Trigger**: the theme engine's weekly-leader seeds (`docs/architecture/theme_engine.md` 2026-12-03, toggle `theme_weekly_seeds`, ships OFF) allow theme members under $5. A sub-$5 name can never be an EP candidate itself (`MIN_PREV_CLOSE` = 5.0, checked before every candidate list), but as a theme MEMBER its daily returns would enter a paying theme's equal-weight co-movement basket and move which tradeable names are shortlisted for the +10 fit call (`scripts/probes/_pqc_1203/replay_p1.md` §4, reader 3). His ruling: sub-$5 theme members must have zero EP effect.

**What changed**: ONE helper, `ep_theme_belonging.themes_without_sub_floor_members(themes, scan_date, floor)`, applied ONCE by `ep_detector._load_ep_theme_board` to the board `run_ep_scan` loads. Every theme the EP scan reads (Accelerating / Mainstream / Nascent) loses each member whose LAST close strictly before the scan date is under `MIN_PREV_CLOSE` (the floor is passed in — no second $5 literal). Both readers then read the same filtered board: the LISTED set (`_in_active_theme_set`, and everything that reads it — the shortlist pre-score, `in_active_theme` on alerts / the scan log / the judge payload / the small-cap paper lane) and `prepare_basket_context` (the baskets, `ctx.listed_paying`, the fit prompt's member lists). Rules: strict `<` (a $5.00 member stays — the EP floor admits $5.00); a member with no close in the last 10 calendar days is KEPT (unknown price = the pre-change read); a Fading theme is untouched (no EP reader). The closes read is one query, cached per (scan date, member set) — no extra query per tick. A failed read keeps the UNFILTERED board for that tick, audited as `ep_theme_sub_floor_filter_error` — the theme bonus is never disabled by it.

**Evidence**: prod read 2026-12-03 — zero live theme members under $5, so day-one EP inputs are unchanged; with nothing under the floor the helper returns the loaded list itself (identity), pinned against an identity filter. N/A for a backtest: no threshold moved and nothing on today's board is affected. Not a single-case tune: a structural guard ahead of the weekly-seed switch-on.

**Anticipated effect**: none while no theme member is under $5 (today, and every night while `theme_weekly_seeds` is OFF). Once seeds are ON and a sub-$5 name sits in a theme, it is absent from the listed set and from every basket; the EP scan log shows `EP scan: N theme member(s) under $5.00 left out of the theme board`.

**Reversion-flag**: NEW. Revert: make `_load_ep_theme_board` skip the helper call (git revert); nothing persisted.

**Status**: merged 2026-12-03, NOT deployed. Deploy: market-agent, then execution (`ep_detector.py`, `ep_theme_belonging.py` and `audit_events.py` are exec-loaded). Verify live (after deploy): EXPECT the 07:00 ET scan's "tickers in active themes" count equals the count before the deploy on the same board, and no `ep_theme_sub_floor_filter_error` row; once a sub-$5 member exists (seeds ON), the "left out of the theme board" log line names it and `mi_ep_alerts.in_active_theme` is never TRUE for it. WOULD-FAIL-IF: a sub-$5 theme member appears in a basket (the `mi_ep_theme_belonging_shadow` shortlist rationale) or the listed count drops on a board with no member under $5. Tests: `tests/test_weekly_seed_f2_ep_floor.py` (7).
**2026-12-20 status (supersedes "merged, NOT deployed" above)**: ✅ DEPLOYED with #793 (market-agent + execution, 12-04, `a5da5744`, which contains the F2 commit `911826e0`); #793 closed 12-11 (`docs/task_closes.md` #793). The prod checkout `da919e84` contains both. The deployment is recorded; a separate record of the per-name verify lines above was not found.

### 2026-12-03 — the news grader counts a market-moving NAMED EVENT as a real catalyst (prompt v4 → v5), and a signed price-fixed merger TARGET keeps `mna` in code (OPERATOR-SIGNED "ship"; a GRADING change; MERGED, NOT DEPLOYED — the deploy waits on the paid judge-eval rerun, see Status)

**Trigger**: 2026-12-03. The NSA's 12-02 advisory on post-quantum encryption (backed by Microsoft, Google, Amazon, Apple, OpenAI, Anthropic) moved cybersecurity and quantum names together. The grader marked every gapper `routine` under rule 4 ("sector move, no company event"). His words: *"IMO this is huge catalyst that is industry moving not just for cyber, but also for quantum, and crashed crypto. It's market moving news for sure"* (`docs/methodology/operator_shared_notes.md` 2026-12-03).

**What changed**:
1. Prompt: a MARKET-MOVING NAMED EVENT block right after rule 4 of `ep_detector._classify_catalyst_claude` — the V3 wording, byte-for-byte the text replayed (`scripts/probes/_mktnews_1203/replay/replay_v3.py` `V1_BLOCK`). `CATALYST_GRADE_PROMPT_VERSION` = `v5-2026-12-03-market-moving-named-event`. Nothing else in the prompt, the tool schema, the model or the token ceiling moved.
2. Guard (signed with the rule): `ep_detector._restore_mna_for_pinned_target` — the grader's own deal fields say role `target`, status `signed`, consideration `cash` / `mixed` / `unknown` (`ma_filter.deal_pins_price`) → the returned grade is `mna` whatever the model wrote. One `mna_grade_restored_signed_target` audit row each time it acts. It enforces prompt rule 3 as already signed (2026-10-03 #692b); it does not touch an all-stock target (his CSR ruling), a buyer, a proposed or rumoured deal, a shell, an unanswered deal question, or `quality_if_no_deal` (the 09:35 price release works as before).

**Evidence**: replay of the REAL grader call on 204 stored rows (54 verified event rows + 150 controls), 3 runs per row, old prompt vs new (`scripts/probes/_mktnews_1203/replay/analysis_v3.txt`, `out_v3.jsonl`; old-prompt runs in `out.jsonl`; rejected wordings V1 / V2 in `analysis.txt` / `analysis_v2.txt`). Total paid $14.26 across the three wordings.
- Lifted `routine` → `strong`: CRWD, FTNT, IONQ, NET on 12-03 (3 of 3 runs each), plus MGNI 09-17, SECZ 09-18, PBR 10-05, SBAC 10-23, FSLR 11-04, USAR 12-02 (3 of 3) and TRAX 09-02 (2 of 3).
- NOT lifted: 0 of 42 sector-momentum rows, 0 of 10 commodity-rebound rows. 0 demotions in 204 rows.
- Side effects, as replayed: MFIC 10-27 (a signed cash+stock merger target) `mna` → `strong` in 2 of 3 runs — the guard above exists for this row; with the guard all 3 runs return `mna`. MOD 11-13 (takeover talk, no agreement) `routine` → `strong` 2 of 3. PANW 11-19 and MTSI 11-06 `strong` → `game_changer`. OKTA 12-03 and NGNE 10-08 `routine` → `strong`.
- Guard blast radius, $0, from the same files: on the OLD prompt the guard would have acted on 0 of 612 calls (every signed cash / mixed / unknown target was already `mna`); on the new prompt, 2 calls (MFIC).
- Byte-for-byte: the shipped prompt, rebuilt through the real builder for all 204 rows, hashes to the replay's recorded `prompt_sha` on 204 of 204.
- SINGLE-CASE FLAG (`single-case-tune`): his label is ONE day (12-03). The other event rows were found by a verified search of past dates, not labelled by him one by one.
- Sign-off: he read the V1 / V2 / V3 replay results and said *"ship"* for V3 with the guard (`docs/methodology/operator_shared_notes.md` 2026-12-03, commit `3da2b9f4`).

**Files**: `agents/market_intelligence/ep_detector.py` (prompt block, version, guard), `agents/market_intelligence/audit_events.py` (new event name), `tests/test_named_event_rule_1203.py` (new), `tests/test_mna_target_question_692.py` + `tests/test_mna_merit_grade_692b.py` (version), `tests/_module_state.py`, `scripts/probes/_692/merit_grade_check.py` + `replay_target_question.py` (their prompt copies kept equal to the live one).

**Not replayed (open)**: the replay covered the raw news grader only. The tier lattice (`strong` → `game_changer` on unscheduled + forward + sector-confirm) and the EP grade judge were NOT run on the lifted rows; a named-event lift comes with sector confirmation almost by construction, so some lifted names may reach `game_changer` live. Watch the first live lifted names.

**Anticipated effect**: on a day with a named policy / industry event, core names of that industry grade `strong` instead of `routine` (the `strong` catalyst points instead of 0) and can alert if the rest of the score clears the bar. In the replay, 11 of the 54 event rows (late August to early December) were lifted; ordinary sector-momentum days unchanged. A signed cash or cash+stock target never shows a grade other than `mna`.

**Reversion-flag**: REFINEMENT of the 2026-06-04 rule 4 (an exception to it, not a reversal — plain sector momentum stays `routine`). The guard is NEW. Revert: delete the MARKET-MOVING NAMED EVENT block from the prompt and set the version back to `v4-2026-10-03-deal-fields-merit-if-no-deal` (the pass record then matches again); the guard can stay — it is inert on the v4 prompt (0 of 612 replayed calls).

**Status**: merged 2026-12-03 on his "ship", NOT deployed. Deploy gate [5m/7] (ADR 0030) fails until `scripts/evals/run_judge_robustness_eval.py` is re-run on prod (paid, 36 judge calls, about $1.50–$3.49) and the pass record regenerated with `scripts/evals/write_judge_pass_record.py`. Then market-agent, then execution (`ep_detector.py` is exec-loaded). Tests: `tests/test_named_event_rule_1203.py`.
**2026-12-20 status (supersedes "NOT deployed" above)**: ✅ DEPLOYED 2026-12-03 evening: the judge eval passed 36 of 36 on prod and the pass record was regenerated (`51b2d2b6`), so gate [5m/7] cleared; v5 was live on the 12-04 scan and #792 closed 12-10 (`3b3d73dd`; `docs/task_closes.md` #792). `339bf937` is in the prod checkout `da919e84`.

### 2026-12-03 — the earnings scorecard reads a blank Yahoo Finance quarter as missing, not as "low growth" (BUG FIX — no axis band, weight, floor or label changed; found by the NTSK backtest, `scripts/probes/_ntsk_1203/bt/`; MERGED, not deployed)
- What: `catalyst_rubric_runtime._augment_with_yfinance_historical` read a blank (NaN) quarter as a number. NaN is truthy, so growth and acceleration came out NaN and `score_axis_1_revenue` fell to its last branch: revenue 1 of 5 at +25% to +257% (FLEX 10-28, CVCO 10-30, SITM / MKSI / MTSI 11-06, CECO 11-11).
- Fix: `_finite()` turns a blank cell into None, so the signed "acceleration unknown" path scores it (+257% → 4 of 5). The same applies to the EPS cells.
- Evidence: the offline replay shows no alert would have changed on the six (FLEX 46.2 and SITM 43.8 would still be under 50). Single-cause bug class, not a single-case tune. Test: `tests/test_rubric_blank_quarter_nan.py` (fails on the old code).
- Not changed: the NTSK question. Revenue +27% and slowing still scores 2 of 5. The softer-revenue variants backtested on 2026-12-03 gained no operator-named EP and no +50% name, so no change was proposed.

### 2026-12-01 — the open-window price check releases a thin name whose first minutes ALREADY moved over 1%, even with fewer than 4 bars (BUG FIX on the M&A filter's release half — the 1.0% ceiling, the 5-minute window and every block rule unchanged; OPERATOR label "ONT is legit gap on earnings"; MERGED 2026-12-01 as #789 on his "deploy"; deploys Wed 12-02 12:00 ET window)

**Trigger**: the 12-01 monthly M&A accuracy review listed ONT 2026-11-05 (+32.9% from the open) as a suppressed name that ran. He labelled it a real EP: *"ONT is legit gap on earnings and have continued to do well."* Its news was the Q3 report (8-K items 2.02/7.01/9.01 — no deal item); the deal question answered target/proposed with NO buyer named, and the 09:40 open-window read saw 3 of the 5 minute bars (`mna_pin_unreadable`, `bars:3`), so the news block stood all day. 16.13 → 19.42 that day, 24.26 on 12-01.

**Evidence / classification**: the release rule (his 2026-10-03 ruling) frees a nominated name whose open window moves > 1.0%. The 4-bar floor exists so a missing 09:34 bar cannot make a mover look PINNED; a range only widens as bars are added, so a partial range already over 1.0% cannot be pinned — the full window would read the same or wider. Enforcing the signed rule, so no N≥10 backtest (CHANGE_PROCESS: bug fix vs criteria change). Population since the rule went live (10-03): 2 unreadable windows — SGRY 10-26 (`bars:0`, unchanged: no bars still blocks) and ONT. ⚠ ONT's own 3 bars are not stored, so whether they spanned > 1.0% is NOT verified; a 12.6% open gap on a day ranging 18.00–19.61 makes it likely, not proven.

**What changed**: `ma_filter.open_window_pin_from_bars` — with 1–3 bars in the window it computes the range; over the 1.0% ceiling → readable and free (`pin_free`, the 09:35 release); at or under it → unchanged `bars:<n>`, the block stands. 0 bars unchanged. The price-only arm (≤ 0.5% blocks a ≥ 20% gap) can only see "not pinned" from this change. A misread no-buyer "proposed target" is left to this price backstop rather than a news rule: "no buyer named → no block" would also have released SGRY 11-02/03/04 (a real proposed take-private, pinned at 0.4–0.6%).

**Anticipated effect**: a thin, real mover blocked on a misread headline is released at the first tick after 09:35 instead of held all day. A pinned target is unaffected (its partial range stays ≤ 1.0%).

**Reversion-flag**: NEW. Tests: `tests/test_mna_pin_check_692.py::test_too_few_bars_still_releases_a_name_already_moving_over_the_ceiling`; ONT added to `docs/methodology/operator_labelled_eps.md` and the must-not-miss fixture.

**Known limit**: a single stray wide print in a 1–3-bar window now reads FREE and releases a genuinely pinned deal stock. This is the same exposure the 4+-bar path already had (one bad print in five bars also widens the range); a released name still has to pass the EP scan and grade. ONT's own three 11-05 bars are not stored and could not be re-pulled ($0 path: no local data keys; container exec not permitted), so whether ONT itself would have been released is unproven — #789's WOULD-FAIL-IF covers it live.

**Status**: merged 2026-12-01 as #789 on his "deploy" (tonight's window had closed); deploys Wed 12-02 12:00 ET (market-agent then execution — `ma_filter.py` is exec-loaded). EXPECT / WOULD-FAIL-IF on the PLAN line.

### 2026-11-27 — #736: a snapshot row with no Polygon prev close is filled from the previous trading day instead of being dropped (BUG FIX — no EP rule, threshold, score or admission criterion changed; operator "go, we need this fixed"; BUILT on branch `ep-prevclose-736`, NOT DEPLOYED)

**Trigger**: the morning after Thanksgiving (2026-11-27) the `ep_candidate_parse_error` audit rows showed the candidate build dropping up to 3,482 of 13,253 snapshot rows because Polygon's `prevDay.c` was 0/missing — ordinary names (TTC, BG, UFPI), not thin ones — so none of them could be an EP candidate that morning.

**Evidence**: the 11-27 `ep_candidate_parse_error` rows (`n_no_prev_close` up to 3,482 of `n_snapshots` 13,253). Not a criteria change: the fill supplies the same input every rule already reads (yesterday's close and volume), from the same day, so N≥10 backtest does not apply (CHANGE_PROCESS: bug fix vs criteria change).

**What changed**: before the build loop, rows whose `prevDay.c` is 0/missing get the close of the KNOWN previous trading date — (1) the date-keyed Alpaca bar (`_alpaca_ref_bar`, the same selection as the §2.1 `_alpaca_ref_close`), else (2) our stored `mi_daily_closes` row for exactly that date (one batched read), else (3) today's drop + `note_no_prev_close`. Never a close from another date. When `prevDay.v` is also missing the volume comes from the same bar/row; a row whose volume is still unknown stays a counted drop. The date is the exchange calendar's previous session (`trading_calendar.previous_trading_day`), NOT the scan's `_prev_trade_date` — `last_trading_day` skips weekends only and named the 11-26 holiday. A filled candidate carries `prev_close_source` (`alpaca_ref` / `stored_daily_close`) and is always `prev_close_verified = False`, so any RT-only flip-up on it still needs Q3 bar corroboration (§2.1). Fills are cached per (scan date, fill date): one fetch a morning; a failed stage is retried on at most `EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS` (2) ticks a morning, then unfilled rows stay dropped for the day (an outage cannot cost every ORB tick the timeout); a timed-out Alpaca stage discards its completed chunks, so those rows fall to the stored stage; Alpaca stage bounded by `EP_PREV_CLOSE_FILL_TIMEOUT_S` (12 s), DB by `EP_PREV_CLOSE_FILL_DB_TIMEOUT_S` (3 s); any error falls back to today's drop. Counts ride the existing INFO line (`prev_close filled N (a alpaca, s stored, date D)`) and the `ep_candidate_parse_error` detail (`n_prev_close_filled_alpaca` / `_stored`, `prev_close_fill_date`).

**Anticipated effect**: on a post-holiday morning the dropped rows become ordinary candidates and face every existing filter unchanged; `n_no_prev_close` falls to the genuinely new/thin background. Rows WITH a Polygon prev close are untouched (pinned byte-identical). First tick of each morning pays one extra Alpaca fetch for the missing rows; later ticks pay nothing.

**Known gap (not changed — operator's call)**: the §2.1 cross-check still keys on `last_trading_day`, so on a post-holiday morning Polygon rows stay unverified (the documented O1 fail-safe). **CLOSED 2026-11-29 (his "go with rec", BUG FIX):** the cross-check date is now `_cross_check_prev_date` = the exchange calendar's previous session (`last_trading_day(previous_trading_day(today))`, the same date the fill uses), so on a post-holiday morning the Alpaca bar that exists is the reference and RT-only rows can verify as on any other morning. Ordinary mornings unchanged: 2024–2027, 965 mornings give the same date and the 40 that differ are all post-holiday (pinned in `tests/test_736_prev_close_fallback.py`). Calendar-library failure keeps the old weekend roll-back. ⚠ The installed exchange calendar ends 2027-11-29; past it every date reads as a trading day (fail-open).

**Split-day rows are not filled**: a filled close is a raw pre-split prior-day close and the delayed path has no Q3/split check, so a ticker in the §2.2 split set (`_corp_action_holds_today`) keeps today's drop; when the split reference is unreadable the fill is skipped for that tick. A filled row's volume is the matched bar/row's own (Polygon's prevDay.v only when the source has none), so close and volume come from the same day. Latency: a cold first fill on a failed source can hold a tick up to the stage timeouts (split read 12 s + Alpaca 12 s + DB 3 s); a failing split read and a failing fill stage share ONE budget of 2 failed ticks a morning, then the fill is off for the day (today's drop) — bounded and fail-open. Consequence: one split-read failure plus one stage failure uses the whole budget, so every still-unanswered ticker stays on today's drop for the morning; and once the split read itself crosses the cap the fill stays off even if a later split read would succeed. **2026-11-29 (review S1):** the same holds when a fill stage is what spends the budget — a ticker whose prev close first goes missing AFTER the cap is marked answered without any fetch (before this it was still fetched, so a hanging source could cost later ticks the stage timeouts); closes already filled keep being applied.

**2026-11-28 cleanup (behaviour-preserving)**: one state dict (`_prev_close_fill_state`), ONE failed-tick cap shared by the split read and the fill stages (the cap-crossing warning logs once), volume resolved once at match time, the build loop's head filters shared with the fill's target pick (`_candidate_skip`), the fill date resolved once per scan. Verification keyed on `last_trading_day` until 11-29 (see Known gap — now closed). Telemetry: one non-paging `ep_prev_close_fill_summary` audit row per morning (counts alpaca_ref / stored_daily_close / not_found) and `mi_ep_scan_log.prev_close_source` on filled rows. **2026-11-29 (review S2):** the row is also written on a morning with nothing to fill (`n_targets` 0, with `n_snapshots` = rows the scan saw and `n_split_held` = targets left unfilled as split-day names; never on an empty snapshot), so a MISSING row means the fill did not run rather than "nothing to fill"; it is marked written only after the audit write succeeded (a failed write is retried on a later tick, at most 3 dispatches a morning). Still one row per process per morning — a market-agent restart writes a second.

**Reversion-flag**: NEW. Tests: `tests/test_736_prev_close_fallback.py`.

**Status**: built, not deployed (needs market-agent then execution — `ep_detector.py` and `collector.py` are exec-loaded). Verify-live: the INFO line `prev_close filled N (...)` on the next post-holiday morning (drops then sit under the audit threshold, so no `ep_candidate_parse_error` row is the expected outcome, not evidence).
**2026-12-20 status (supersedes "built, not deployed" above)**: ✅ DEPLOYED 11-27 (market-agent 21:16 ET, execution 21:35 ET, `28223c84`) and the 11-29 review fixes 00:05 ET (`b15dfa69`); both are in the prod checkout `da919e84`. The post-holiday-morning verify-live line above is still event-gated (next post-holiday morning 12-28, per the PLAN record `119b5103`).

### 2026-11-22 — EP scores on a 0-100 scale: shown = 1.25 × internal (the "+15" dropped), bar reads 50 — OPERATOR-SIGNED 2026-11-22 ("Go for both": mapping D, every fork on its recommendation). PRESENTATION ONLY — what alerts and what trades does not change. Built on branch `ep-score-0-100`; deploy planned Sat 2026-11-28 (a market-shut day)

**Trigger**: operator 2026-11-22: *"I want to revisit the scoring scale so numbers 0-100 vs random scale now."* Design + adversarial review + his ruling: `docs/design/ep_score_0_100_scale_2026-11-22.md` (§8 forks, §9 critic C1-C7, §10 ruling).

**Evidence** (a presentation change — no threshold, weight, tier cut or filter moves, so no N≥10 outcome backtest applies; the evidence is the identical-decision proof, `tests/test_ep_score_0_100_invariant.py`):
- Same decision raw-at-40 / old-scale-at-65 / new-scale-at-50 on the three #533 cohorts: the 69-case boundary fixture, every labelled real EP at every grade × multiplier × liquidity case, and the 2,700-shape grid. 0 flips.
- The 0.1-step sweep 0.0 to 130.0 (n = 1,301): `(internal ≥ 40) == (shown ≥ 50)` everywhere, strictly increasing, and new = old − 15 at every point (so every additive sort key keeps its order). Knife edge: 39.9 → 49.9, 40.0 → 50.0.
- An independent rebuild that never touches the scale (sum the stored raw parts, apply the multiplier, decide at internal 40) selects exactly the rows whose shown score is ≥ 50.
- Briefing order, the ACTING slot order (`rank_board_by_rs`) and all recorded rankings: identical on a board scored old vs new.
- Range: derived from the weight table × the multipliers the scan can assign, the top is 97.5 (81.2 outside Bull), the bottom 0.
- **The three precondition queries were RUN 2026-11-22 after this entry was written (read-only; design §12, outputs `scripts/probes/_ep_score_0_100/precond*.out`):** (1) no `legacy` row and no bar-40 row since 08-22 — every stamped scan row reads `separation` / bar 65; 326 SCORED rows dated 08-24..08-28 carry no stamp at all (the columns arrived 08-31) and resolve BY DATE to version 2 (pinned per day: `test_14_a_side_less_scored_scan_row_from_08_24_to_08_28_is_the_separation_era_by_date`); 08-22 / 08-23 hold no rows (a weekend), so no day split mid-session and the carve-out's latest-row limit below has no day to bite on. (2) largest stored alert score 105 → 90 converted. (3) smallest 65 → 50, as expected. The bullet below is the record of what the build assumed before they ran.
- ⚠ NOT RUN (no production access from the build): the three precondition queries of design §4.3 — (1) any `score_side='legacy'` or bar-40 rows in `mi_ep_scan_log` since 2026-08-22, (2) the largest stored score since 08-22, (3) the smallest stored alert score since 08-22 (expected ≥ 65). The build does not depend on their answers (the tag back-fill carves 08-22 and any switch-OFF day from the scan log's own stamps; converted history is not clamped), but they are to be run and recorded before the deploy is called done. ⚠ Two limits tied to query (1): the carve-out tags a ticker-day from its LATEST scan-log row, so a day whose rows changed side or bar mid-session (2026-08-22 itself is the candidate) can tag an earlier-written alert with the later scale — if query (1) shows such a day, check its alert rows by hand. None of the new SQL has been EXECUTED by Postgres in this build (the unit suite mocks the database and runs the conversion in SQLite). The adversarial review (2026-11-22) PARSED every new or changed statement with Postgres's own parser (libpg_query, 0 errors — syntax only, not columns or types), and the deploy gate `scripts/preflight_db_updates.py` PREPARES against the production schema the 39 back-fill statements plus every module-level statement that names `ep_score_scale` (the 09:31 HIGH-alert read among them; the population is derived in a test). Still first run in production: the inline statements (the two `mi_live_trades` INSERTs, the alert INSERT, the delayed-entry seed read, the missed-outcomes refresh).

**What changed**
- `ep_rubric`: `output_scale` offset 15 → 0; `SEPARATION_BAR` 65 → 50 (`SEPARATION_BAR_RAW` stays 40); the old scale kept as `OUTPUT_SCALE_V2` / `SEPARATION_BAR_V2`; `CURRENT_SCALE_VERSION = 3`.
- Stored history is TAGGED, never rewritten (his fork 5): `ep_score_scale SMALLINT`, no default, on `mi_ep_alerts`, `mi_live_trades`, `mi_paper_trades`, `mi_lowcap_paper_lane_alerts`, `mi_live_fill_counterfactuals`, `mi_catalyst_tier_shadow`, `mi_ep_slot_rank_shadow`, `mi_theme_axis_shadow`, `mi_delayed_entry_watch`, `mi_delayed_entry_trigger`, `mi_ep_theme_belonging_shadow`, `mi_ep_missed_outcomes`, `mi_cap_plus_one_shadow`. Fresh scores are stamped from the one constant (a separation-OFF tick stamps 1); a score COPIED from an earlier row carries that row's tag. `db.backfill_ep_score_scale()` tags pre-switch rows at boot (idempotent, the tag only).
- One convert-on-read helper (`score_on_current_scale`) behind every stored-score render: `/why` (verdict line, grade block, the score arithmetic — rebuilt on the row's OWN scale so it reconciles), `/scanned`, `/setup` scan history, `/trades` closed and skipped lines, the status view, the postmortem (score AND its bar on one scale), the Friday watchlist sort, the weekly review's losers, the ticker timeline, the dashboard trades export, the offline backtester's `min_score` and score bands.
- Group-2 numbers fixed: the near-miss band is anchored on the internal score (28 up to the bar → reads 35-50; it would otherwise have become the empty [50, 50)) and is separation-side only; the theme-grouping `>= 50.0` literal is a named constant; the conviction-floor telemetry flags are written on the legacy side only; the allocator's `legacy_eligible` label compares to the acting bar (his fork 6).
- The skip reason keeps one decimal when the score has one ("score 49.5 < bar 50" — `:.0f` would print "score 50 < bar 50"); the legacy-side reason text is unchanged.
- MODEL INPUTS UNCHANGED (critic C1, his ruling): the Lane-2 theme-grouping prompt (v1 and v2) and the shadow management-judge prompt keep printing the 08-22-scale number; pinned byte-identical. The load-bearing grade judge's prompt never printed the score. Showing a model the new numbers is a grading-input change: his sign-off + the ADR 0030 judge-eval gate.
- `rule_eras.SCORE_SCALE_SWITCHES` — its own table (not `ADMISSION_SWITCHES`, not `EXIT_SWITCHES`): the admission and exit era labels do not move.
- A one-line notice goes out once on the first alert and once on the first briefing after the switch.
- **EP letter grade (his "Ok" 2026-11-22, design §11 — DISPLAY + REVIEW FIELD ONLY, added to the branch after its review):** one letter from the shown 0-100 score — **A ≥ 75 · B 60-74.9 · C 50-59.9 (50 = the alert bar) · D < 50 (scanned, not alerted)** — by ONE helper, `shared/ep_scale.ep_grade`; a stored score is converted by its own scale tag first (`ep_rubric.row_grade`), and an old-rubric / unresolvable / not-EP-scored row has no grade. Shown as " · EP grade A" beside the score on the alert, the briefing line, `/why`, `/setup`, `/scanned`, `/trades`, the status view and the dashboard trades export (`ep_grade`). **Nothing that alerts, enters, ranks a slot, applies a safeguard or allocates reads it** — `tests/test_ep_grade.py` derives the decision modules and fails the build if one names it. Derived on read (no column): it cannot drift from the score. Its purpose is the monthly review (#720): results per grade, and a re-weight only through CHANGE_PROCESS + his sign-off, judged on the big-winner rate, no move before ~20 trades per grade.

**Anticipated effect**: every EP score reads exactly 15 lower and the bar reads 50; the same names alert on the same days at the same tier, the same names get the same slots. The first trading day after the switch: every `mi_ep_scan_log` row carries bar 50; the near-miss block lists sub-bar names scoring 35-50; `/why` on an old alert and on a new one both reconcile. A converted pre-11-22 score can read above 100 (the old float points, and the 08-22..08-27 agreement boost: up to 126) — correct history, not clamped. The cross-strategy allocator shadow's EP composite steps down 6 points (0.40 × 15) from the switch date — read that series with a break; only one strategy enqueues today, so no cross-strategy order moves (if #312 Step B ever activates with a second strategy, that step is a real slot shift and belongs in its gate).

**Reversion-flag**: REFINEMENT of the 2026-08-22 #533 rescale (same transform family, same multiplier, same internal bar; only the additive offset goes). Rollback is three constants (`output_scale.offset` 15, `SEPARATION_BAR` 65, `CURRENT_SCALE_VERSION` 2) plus `shared/ep_scale.EP_ALERT_BAR` — NOT a revert of the commit: the tag column, the helper and the stamping stay, so rows written on either side of a rollback stay correctly marked. The emergency lever is unchanged: `ep_score_separation` OFF restores the legacy rubric byte-identically (untouched by this change — his fork 4).

**Status**: built 2026-11-22, rebased on main 2026-11-29 (re-reviewed clean), DEPLOYED Sun 2026-11-29 on his "deploy all when ready" — scale start date kept at 2026-11-28 (no EP score row is dated 11-28 or 11-29, checked read-only on prod before deploy; first new-scale rows Mon 11-30). Deploy order, IN THIS ORDER: `market-agent` FIRST (only its boot runs `initialize_schema`, which adds `ep_score_scale`; the entry pipeline's `INSERT INTO mi_live_trades` on apollo-execution names that column, so execution must not go first), then `orchestrator` (the help text in `channels/telegram.py`), then `execution` (`broker/` + `db.py`) — i.e. `deploy.sh both && deploy.sh execution`. If the deploy day moves, change `rule_eras.SCORE_SCALE_0_100_FROM` first.

### 2026-11-22 — the low-float bonus pays 0 (was +5 under 50M shares) — OPERATOR-SIGNED ("go with rec"; a score change — THE LINE)

**Trigger**: the registered #714 float re-read (`data_gated_reviews.yaml` `float_points_stored_era_reread_714`, prereg `docs/analysis/ep_float_neglect_prereg_2026-10-31.md`) came due 11-21 and ran 11-22.

**Evidence**: fresh block 2026-10-12..10-30, n = 102 readable scored rows, 16 runners (15-session high ≥ 5 ADR). Low float (< 50M) ran 4 of 31 (12.9%) vs the rest 12 of 71 (16.9%); within ADV$ rungs −6.3pp, one-sided p 0.86 — the stored-era lean (+11.0pp, p 0.059, n 144) did NOT replicate and the sign reversed; the registered bar (RD > 0 AND p ≤ 0.10) fails. Counterfactual on the same rows: removing the float points flips 0 of 103 across the alert bar (`scripts/probes/_reviews_1122/float_points_stored_era_reread_714/analyze.out`). Small sample, stated: at n ≈ 100 it can contradict, not establish.

**Anticipated effect**: a name under 50M float scores 5 raw points less; on the 103 fresh rows no alert would have changed tier. The "/why" parts line drops the float part (raw maximum 70 → 65) and its float line reads "low float no longer scores". The legacy revert table (`SCORE_WEIGHTS_LEGACY`, separation flag OFF) keeps +5 so it still reproduces the true pre-change scores. The `float` key stays in the breakdown (always 0).

**Reversion-flag**: NEW (first change to the float bonus since the original POC commit cb289116).

**Status**: built 2026-11-22; deploy on his go (market-agent).

### 2026-11-21 — #594: the shelf distance is RECORDED as a seventh ranking on the slot-rank watch (RECORDS ONLY — no slot, order, entry, size or safeguard change; BUILT on a local branch, NOT deployed)

**Trigger**: operator ruling 2026-11-21 on the shelf-distance lead: *"Aligned, but we should keep testing this idea"*.

**Evidence**: `docs/analysis/ep_rank_v2_prereg_2026-11-03.md` RESULT 6-9 — on his labelled charts the good ones sit nearer their shelf than the bad ones (0.750 on the 11 fresh labels of 11-21, 28 good-vs-bad pairs; 0.738 pooled over samples 6-10, 55 charts). Directional; small samples — which is why it is recorded and not used. Parity: `tests/test_594_shelf_rank_shadow.py` reproduces those 11 values from prior-day bars through the production code.

**Anticipated effect**: none on entries, orders, slots or sizes (board order, submit order and results are pinned identical with the step working, failing or hanging). The step never touches the database before 09:46:20 ET and runs one pass at a time, so it cannot contend with any entry inside the ORB window. `mi_ep_slot_rank_shadow` rows written after the deploy carry `shelf_dmin` / `rank_shelf` (or a `shelf_null` reason) from 09:46:20 ET (rows written later in the day: within seconds). One extra `mi_daily_closes` read per invocation, not before 09:46:20 ET, cut off at 5 seconds.

**Reversion-flag**: NEW (a recorded column beside the six existing ones; the acting RS order of 2026-08-30 is untouched).

**Status**: built + tested locally 2026-11-21; DEPLOYED and live — re-checked on prod 2026-12-06: `mi_ep_slot_rank_shadow` holds 13 rows since 11-21 (first 11-23, last 12-04), 11 of them with `shelf_dmin` (`scripts/probes/_sweep_1206/q6.out`). Detail: §"Within-day slot ranking" above and `ep_slot_rank_shadow.py` "THE SHELF STEP". The one definition moved from the analysis folder to `agents/market_intelligence/shelf_distance.py`; the analysis scripts import it.

### 2026-11-01 — #482 weekend follow-ups: (1) the replays model the 2026-10-28 trail-arming fix from the session it went live · (2) a LATE fill's open hour row and its catch-up are ONE transaction · (3) the deferred tidy-ups in the two hour-bar recorders, rows byte-identical (RECORD / REPLAY CODE ONLY — no live entry, exit, stop, size or safeguard change; BUILT on branch `482-followups`; DEPLOYED 2026-11-01 on his "deploy" — server `1330bc75`, market-agent then execution, DEPLOY OK x2; VERIFY-LIVE the first 18:04 ET run, Mon 11-02, against `scripts/probes/_482_deploy_1101/pre_deploy_lfc_dump.csv`)

- **(1) The trail-arming era switch (exit_discipline.md 2026-10-28 "Known divergence", closed).** Since the Thu 2026-10-29 12:00-12:06 ET deploy
  the live tracker's three ladder calls pass `trail_arm_on_close_above=True` (the line governs only once the trade was bought at or above
  it, or a held day — the entry day included — closed at or above it); the #482 recorder's arms, the book arms and `scripts/ep_replay`
  did not, so from that deploy they differed from live on a trade bought below its line. **Now:** `exit_logic.TRAIL_ARM_LIVE_FROM =
  2026-10-29` (one constant — the review's 2026-11-01 pass removed an uncalled helper beside it: each walk site compares its OWN
  `trail_arm_from` parameter, None on ep_replay's era_a/b/c sets); `live_fill_counterfactuals.walk_arm(trail_arm_from=…, entry_day_close=…)` adds
  `trail_arm_on_close_above=True, entry_day_close` to the ladder call on every SESSION on/after that date and NOTHING before it — the call
  on an earlier session is byte-identical, not a `False` that happens to match. **Boundary:** per SESSION, not per fill — live applied the
  fix to every open trade from the pass it shipped in (CLS, bought 10-27, got it on 10-29); the 10-28 close was decided by the old code
  (CLS was marked that evening; the hand clear is a prod write the walk cannot know — the one honest `live_actual` ≠ `live_replay` row).
  **Which arms:** every sma-line arm — the follows-live arms AND the four fixed harvest arms (each is "the live ladder minus ONE element";
  `trail_prior_closes`, the other sma-line mechanic, already reaches them the same way); the two trail_* lines never had the rule and the
  ladder refuses the flag on them, so walk_arm never adds it there. **Inputs:** the recorder's pre-alert daily read now reaches the alert
  day and `split_entry_day` lifts that row's close as the arming input (the way `live_tracker._load_exit_state` splits it) — the `pre` rows
  (ADR, prior closes, depth ADR) are the same rows as before; `book_geometry_arms` mirrors both; `ep_replay.RuleSet.trail_arm_from`
  (None on the named era_a/b/c sets = byte-identical; `ruleset_as_of` and `current`/`era_d` carry the date) and `_walk_leg` gates per bar
  with the leg day's daily close. **Not an era:** the date is deliberately NOT a `*_DATE` in `rule_eras` — the 10-28 entry classifies the
  change as a BUG FIX, and every rule_eras `*_DATE` is read as an exit-ERA switch that re-anchors the #482 gated read and two exit-tune
  reviews (`tests/test_exit_counterfactual_consolidation_631.py`); the `ep_replay.PARTIAL_MIN_ONE_SHARE_FROM` precedent. So the row stamp
  (`exit_rules`, `exit_era`) is unchanged and the walk alone carries the switch; which rows walked under it is decidable from `fill_day` +
  `exit_session` (any session ≥ 2026-10-29). **Known gap, stated:** rows settled on the 10-29 and 10-30 nights that crossed the switch on
  a below-line buy were walked without the flag — write-once, never rewritten; the live_actual-vs-live_replay pair is the detector. The
  three replay LANES (`stack_walk_inputs`: gap_near_miss / sustain_reject / lowcap) still walk without it — a named follow-up on the #482
  PLAN line, not touched here (the frozen #705 cb runner calls that function; the lanes hold no entry-day close yet).
- **The #705 freeze (both `docs/analysis/cb_preregistration_2026-10-18.md` §Pins and `cb_2017_21_rerun_v2_prereg_2026-10-25.md` §8 pin
  `live_fill_counterfactuals.py`, `rule_eras.py`, `constants.py`, `exit_logic.py`): design (b), a DISCLOSED re-pin, because the arms are
  walked inside the pinned file and no sibling-module route can change how an EXISTING arm walks without forking the session loop (which the
  module's own docstring forbids).** `exit_logic.py` had already left its pin on 10-28 (the live CLS fix, `da6417a1`/`a541a356`/`a6a0bb23`),
  undisclosed in either doc until now; this commit moves `live_fill_counterfactuals.py`; `rule_eras.py` and `constants.py` keep their pins.
  Disclosed BELOW each doc's freeze marker (the docs' own rule: nothing above the marker after the freeze; the RESULT goes below the pins —
  `freeze_check` takes the FIRST footer line per label, so the record is documentary and the re-check keeps refusing on HEAD exactly as it
  has since 10-28). **Proof the frozen reads' numbers are unchanged:** (a) the cb runner's only `walk_arm` call passes `**kw` from
  `stack_walk_inputs`, which sets no `trail_arm_from` on any stack, so every ladder call in those reads takes the default-None branch
  whatever the session's date — pinned by `test_the_frozen_cb_runner_path_never_carries_the_switch` (the review's 2026-11-01 correction:
  the first disclosure argued from the dates, which holds for the v2 rerun's 2016-2022 but NOT for the 10-18 holdout's 2025-01-01..
  2026-10-15; the kwargs path is the proof for both); (b) old-vs-new over the
  five `_lfc_equality_scenarios` recorder runs (59 rows) plus 44 `walk_arm` fixtures (every harvest × stop, the +8R/3R variant, a
  below-line buy; 2026- and 2017-dated): byte-identical JSON on the base tree (`62a7ddf4`, lfc = the pinned `6bdb44b9…`) and the changed
  tree (`scripts/probes/_482_followups_1101/lfc_old_vs_new.{before,after}.sha256`); (c) the five-scenario golden
  (`tests/fixtures/lfc_pre_book_arms_golden.json`) still byte-equal. Reproduce a frozen read at its freeze commit (`9a61d43d`; every pin
  verified to hold there), never on HEAD.
- Tests: `tests/test_482_trail_arming_era_switch.py` (11: the date and that it is not a rule_eras era; the boundary on one below-line fill —
  10-28 sells under the old rule, 10-29 holds unarmed; armed-by-the-entry-day's-close still sells; the ladder call carries no kwarg before
  the switch (2017- and 2026-08-dated walks) and the flag + entry-day close after it; the trail_* lines never get it; `split_entry_day`; the
  recorder and the book arms hand every walk the date and the alert day's close with the `pre` rows and the era stamp unchanged; ep_replay's
  rule sets carry the date only where live does and its forward walk agrees with the recorder's across the boundary). The 246 tests of the
  recorder / book-arm / depth-era / ep_replay / trail-arming / #631 / hour-lane suites pass unchanged.
- **Deploy scope (shipped 2026-11-01, server `1330bc75`):** `exit_logic.py` is `broker/` + execution-loaded and `live_fill_counterfactuals.py` /
  `book_geometry_arms.py` run in apollo-market (the 18:04 ET job) → `deploy.sh market-agent` then `deploy.sh execution`. `scripts/ep_replay.py`
  is offline. EXPECT (against the night before the deploy): the 18:04 ET run writes 0 `live_fill_counterfactual_error` /
  `book_geometry_arm_error` rows and the same arm counts it would have; a `live_replay` row written after the deploy on a fill still open
  across 2026-10-29 and bought under its line shows no `sma_trail_stop` on a session ≥ 10-29 while unarmed; every other row byte-equal to
  the pre-deploy dump. WOULD-FAIL-IF: an error row naming `trail_arm_on_close_above` (the ladder refusing it on a trail_* arm — the gate
  failed), or a pre-existing row that differs from the dump. DONE-WHEN: the first post-deploy 18:04 run passes both and the dump is
  byte-equal. VERIFY-LIVE: the first 18:04 ET run after the deploy.
- **Reversion-flag:** NEW (closes the 10-28 entry's divergence). Revert = pass `trail_arm_from=None` at the two recorder call sites and
  `trail_arm_from=None` on `era_d`/`ruleset_as_of` — no data to migrate.
- **(2) The late-fill transaction bug (the 10-27 simplify note: *"a LATE-fill hour row's insert and its catch-up update are two statements,
  not one transaction — a failure between them leaves an `open` row the exit step quarantines"*).** `_process_hour_candidate` inserted the
  `open` 60-minute row (`insert_shadow_trade`) and then wrote the catch-up (`update_shadow_trade`) — a second statement on a second
  connection; a failure between them left a row with `hold_days` NULL on an alert several sessions old, which `detect_stale_for_step`
  quarantines on its first step instead of retrying (F1's exact shape, one statement later). **Now:** `db.insert_shadow_trade(row,
  catch_up=…)` runs the INSERT … RETURNING id and the catch-up UPDATE inside ONE `conn.transaction()` on one connection; the UNIQUE
  conflict inserts nothing and applies nothing; without a catch-up the call is the plain INSERT it was. The UPDATE's shape is the exit
  step's own: the closed-in-the-missed-sessions set IS `SHADOW_TRADE_EXIT_STEP_UPDATE_SQL` (prepared at deploy) and the still-open set is
  that statement minus `status` / `closed_at` — the same subset the nightly non-closing step already writes — so nothing new to register. The tracker issues no separate UPDATE on this path (`_insert_hour_row(..., catch_up=)`); a crash
  inside the combined write is the per-candidate error path — counted, nothing written, the candidate retried the next night. Tests:
  `tests/test_482_late_fill_transaction.py` (6: both statements inside one transaction on one connection; the UPDATE's exception leaves the
  transaction so asyncpg rolls the INSERT back — the fake proves the exception reaches the context exit, the rollback itself is asyncpg's,
  said in the docstring; the conflict path; the plain path; the prepared shape; the tracker's crash path) and the hour-lane suite's
  write-together test re-pinned (the catch-up rides the insert; no catch-up → no catch-up argument). The 5-minute golden
  (`tests/fixtures/482_shadow_5m_golden.json`) is byte-equal (that lane never passes a catch-up). Deploy scope when it ships: `db.py`
  (exec-loaded) + `broker/shadow_orb_tracker.py` → `deploy.sh market-agent` then `deploy.sh execution`; VERIFY-LIVE = the next 16:50 ET
  hour pass writing a late `open` row (the 14-day backfill or a resolved gap) with `hold_days` set in the same row the audit line counts.
- **(3) The deferred cleanups (commit `7e44b589`'s list), each proven BEHAVIOUR-NEUTRAL by an old-vs-new capture, not by green tests
  alone:** `scripts/probes/_482_followups_1101/tracker_old_vs_new_probe.py` drives 26 hour-lane scenarios, the 5-minute lane, 5 exit-pass
  scenarios, 2 one-time replays and 10 book-arm scenarios (the suites' own fixtures) on the tree before (`bc641105`) and after — every
  INSERT / UPDATE payload, count and audit event byte-identical (`tracker_old_vs_new.{before,after}.sha256`), the 5-minute golden
  byte-equal. Done, all in `broker/shadow_orb_tracker.py` / `broker/hour_bar_walk.py` / `book_geometry_arms.py` (no freeze-pinned file):
  **(a)** one `_shadow_row` builder for the two inserts (key order = the INSERT's parameter order, test-pinned); **(b)** one `_session_bars`
  (Polygon bars → `[(session, bar)]`, the catch-up's window as optional bounds so the replay's unbounded read is unchanged) and
  **(c)** one `_walked_fields` + `_closed_fields` for the late-fill catch-up and the one-time replay (the nightly step keeps its own
  step-sourced fields; the replay composes its snapshot fields in the same order as before, so even the UPDATE's SET order is unchanged);
  **(d)** one `hour_bar_walk.decide_with_daily_high` for the second half of the day-0 gap rule in both recorders — each keeps its own
  fetch (Polygon vs the stored row) and names its own missing-bar suffix (`:no_day0_daily_bar` / `:no_stored_day0_daily_bar`), so no reason
  string moved; **(e)** one `hour_bar_walk.two_r_stop(high, low)` for the first-hour bar in both recorders, pinned equal to
  `ep_replay.RuleSet.stop_price` — **`order_manager.prepare_orb_order`'s own line is NOT touched** (the live entry path — THE LINE), so
  "one place" means one place for the recorders plus a test that it equals the replay's; **(f)** one `_run_candidates` scaffold for the
  two entry passes (semaphore, per-candidate crash isolation, each pass's own crash label); **(g)** the exit pass fetches today's bar ONCE
  per ticker (the 5-minute and 60-minute siblings share it) and not at all for a row the ladder would skip before reading a bar (nothing
  left, or the alert day itself — `apply_daily_exit_step`'s own first check); only a NON-EMPTY answer is cached. `collector.
  get_index_history` never raises — a Polygon failure logs and returns [] — so an empty answer may be a passing failure, and the next row
  of the same ticker makes its own attempt exactly as every row did before (the 2026-11-01 review caught the first cut caching the []:
  the 60-minute sibling then skipped that night's close for good, since `no_data` leaves a row untouched and the next night appends only
  its own close). The ONE intended change is the fetch count: `day0_skip` 1 → 0, a six-row mixed pass 5 → 2, an empty-then-good answer
  2 → 2; rows and counts identical. Tests: `tests/test_482_recorder_cleanups_1101.py` (7). Deploy scope when it ships: `broker/*` + the book
  module → `deploy.sh market-agent` then `deploy.sh execution`.

### 2026-11-05 — the ORB high is the OFFICIAL round-lot bar high; odd lots stay out (OPERATOR RULING: "keep it for now" — no code change)

- **Question (his, APPN 2026-11-05):** his chart's first 1-minute bar high was $56.28; Apollo bought off $56.00. Cause: the only $56.28 prints in 09:30:00-09:31:00 were three odd-lot trades (5 / 9 / 10 shares, condition `I`), which the consolidated tape excludes from a bar's high/low — Apollo's SIP bars and Yahoo both read $56.00 (`docs/methodology/operator_shared_notes.md` 2026-11-05).
- **Ruling:** keep the official bars (round lots only) as the ORB high and low, as today. Recorded so a future chart mismatch is read as this, not a bug. Revisit only on his word. **Reversion-flag:** none (no change made).

### 2026-11-03 — #718: the open-below-the-gap-floor rule FLIPPED shadow → ON (OPERATOR-SIGNED: his "Ok." to "Switch it on? I recommend yes", then "i auth it" for the write; a LIVE-MONEY ENTRY RULE — THE LINE)

- **Trigger:** the first flip-up morning read as the 2026-10-31 EXPECT (`scripts/probes/_verify_1103/q_ep.out`, `q_orb.out`): FN (flip-up 07:40, rt 9.63%) got `magna53_open_floor_checked` + `magna53_open_below_floor_would_skip` at 09:31:01 — open $329.99 = the bar's `O=`, floor $343.023 / 1.09 = $314.70 = `mi_ep_scan_log.prev_close`; the entry proceeded as today and the existing `setup:gap_below_floor` skipped it (rt 5.6% at 09:31); no shadow-caused skip; AEHR / AEIS were not flip-up admitted at ORB time.
- **The change:** `mi_safeguard_state('magna53_open_below_floor', 'global')` = **`on`** at 2026-11-03 15:05:28 UTC (10:05 ET, after the ORB window), the SQL above (`scripts/probes/_verify_1103/flip_718_on.sql`, `.out`); both containers' live `get_open_floor_mode()` print `on`. No deploy.
- **Evidence size, stated:** validated against **1 live session** (one flip-up would-skip). The study behind it: 27 of 51 flip-up HIGHs since 08-02 opened below the floor. His rule, his words (10-31): the gap must exist at the open (his REGN point).
- **Reversion-flag:** REFINEMENT of the 10-31 entry (shadow → on; no threshold or logic change). Revert = the same SQL with `shadow` (records only) or `off` (reads nothing), ~60 s, no deploy.
- **Admission-era row (added 2026-11-08, #720 re-challenge finding 3 — the maintenance rule in `rule_eras.py`):** `ADMISSION_SWITCHES` carries `adm_2026-11-04_open_below_floor`, first acting session **Wed 2026-11-04** (the flip landed at 10:05 ET on 11-03, after that day's ORB window, so the 11-03 fills were admitted by the old stack). ⚠ The #482 recorder rows written from 11-04 until this row is deployed were stamped BEFORE the row existed and carry the 08-31 label. **Only the #720 monthly-review runner re-derives the label** (for fills alerted on/after 11-04, #720 plan I16, printing the stamp beside it); the 593 / 617 / 624 / 482 recorder tables keep the 08-31 label on their 11-04-onward rows (the 482 recorder writes each row once and never updates it), and their YAML reviews split by `admission_era`, so a reader of those tables must split by `alert_date` >= 2026-11-04 itself.
- **EXPECT (written before the first 'on' morning). BASELINE:** 0 `setup:open_below_gap_floor` skip rows ever. **Positives:** on the first flip-up HIGH whose 09:30 open is under prev close × 1.09, a `magna53_open_floor_checked` row with verdict `skip`, a skip row `setup:open_below_gap_floor` in MAGNA53's book, an `orb_open_below_gap_floor` audit row and ONE line in the ORB skip page ("Opened below the gap floor"); no order for it. Every flip-up whose open clears the floor still reads `clear` and proceeds. **Unintended, watched together:** a skip on a name whose open was AT or above the floor (the tie / rounding case); a skip on a non-flip-up alert; a `magna53_open_floor_unreadable` row (fails open — the entry proceeds); two skip lines for one ticker.
- **DONE-WHEN:** the first 'on' skip row read against its bar (open < floor, floor / 1.09 = `mi_ep_scan_log.prev_close`) with no order placed. **WOULD-FAIL-IF:** a flip-up HIGH that opened below the floor gets an order, or a name that opened at/above the floor is skipped with this reason. **VERIFY-LIVE:** the same audit query as the 10-31 entry, on each flip-up morning.

- **✅ VERIFIED LIVE 2026-11-05 (the first 'on' morning):** CHYM, admitted by the real-time flip-up at 08:25 ET (rt 9.1% vs delayed 7.2%), HIGH at 08:35; its 09:30 ORB bar opened **$32.05 < floor $32.56** (prev close $29.87 × 1.09 — the same $29.87 as `mi_ep_scan_log.prev_close`; gap at the open +7.3%) → `magna53_open_floor_checked` verdict `skip` (mode on) and trade 463 `skipped` with `setup:open_below_gap_floor`; **no order** (no `mi_live_orders` row). The morning's two other HIGHs had no flip-up row and no checked row: APPN entered as usual (filled $56.28 × 17), U placed its order. Evidence `scripts/probes/_718_on_verify_1105/`.

### 2026-10-31 — #715: a name admitted on the real-time flip-up is NOT entered when it OPENED below the gap floor — built behind the three-mode toggle `magna53_open_below_floor`, SHIPPED IN SHADOW (OPERATOR-SIGNED "Take all recs" 2026-10-31; a LIVE-MONEY ENTRY RULE — THE LINE; BUILT on branch `open-below-floor-715`, NOT DEPLOYED; nothing is skipped until he flips the toggle)

- **The rule (option (b) of the #715 study, exactly as replayed — nothing wider):** a MAGNA53 alert **admitted by the real-time flip-up** — the study's population test, verbatim: an `ep_rt_floor_flip_up` row in `mi_audit_log` on the alert's ET date whose summary leads with the ticker (`scripts/probes/_regn_1030/q3_flipups.sql`, re-run as the study's `c1_population.sql` POPCOUNT) — is **not entered when its 09:30 bar's OPEN is below the gap floor price = prev close × (1 + `MIN_GAP_PCT`/100)** (9% today → ×1.09; prev close = `db.get_prev_close`, the latest `mi_daily_closes` close strictly before the day — the detector's own denominator and the 4b re-check's, so scan, 4a and 4b cannot disagree on one name on one day). Strictly below; an open AT or ABOVE the floor enters. The open is read from the SAME 09:30 bar stage 3 already fetched (`orb_bar["open"]`, the `O=` of `orb_bar_fetched`) — no new data source. **Unchanged:** the ORB anchor (buy the 09:30 high), the stop `2·ORB_low − ORB_high`, the #500 chase cap and its 1.5× bound, the 4b live-price re-check, sizing, every safeguard, the window. **Untouched:** every alert NOT admitted by the flip-up (the delayed read crossed the floor), the small-cap paper lane (`magna53_smallcap`), 9M (no caller exists) and breakout v1 — the floor is a per-strategy kwarg `flip_up_open_floor_pct` (default `None` = the rule is never read), passed by MAGNA53's call site alone (`live_tracker.py`, `_MAGNA53_MIN_GAP_PCT` = `ep_detector.MIN_GAP_PCT`, the day's floor); deliberately NOT keyed on `rt_gap_floor_pct`, which the paper lane also passes.
- **His definition, his sign-off (verbatim).** REGN 2026-10-30, his catch: *"that means our buy point is below the 10% gap range which then defeats the 10% range."* The study's rec to him (RESULTS.md §3): *"Adopt 'skip if it opened below the line' — It's your own definition (the gap must exist at the open, your REGN point), and the data agrees: it dropped 4 trades, 3 of them losers, and gave up no big winner."* His reply, 2026-10-31: **"Take all recs."**
- **Trigger:** REGN 2026-10-30 (live HIGH) opened +6.2% (prior close $818.77), crossed 9% after the open, was graded HIGH at 09:36:28; the plan bought the 1-minute high $869.88 with stop $817.50 (planned risk $52.38) — a buy point BELOW the floor price $892.46 that had admitted it — so the #500 chase cap allowed buys only to ~$896 and REGN at ~$926 was refused `setup:chase_cap_exceeded` (`scripts/probes/_regn_1030/`). The question became the #715 study, pre-registered before any outcome was read (`scripts/probes/_715_study_1031/PLAN.md`).
- **Evidence (CHANGE_PROCESS r1, N ≥ 10; r3, the filter list he reviewed):** `scripts/probes/_715_study_1031/RESULTS.md` (+ `s2_replay.txt`, per-row `s2_rows.tsv`; capture `capture/c1_population.out`) — a $0 replay of the **51** flip-ups that became HIGH since 2026-08-02, from stored minute + daily bars, under TODAY's entry mechanics and the CURRENT depth exit (the #482 recorder's own walker), 20-session decision horizon, all four calibration checks passed before any outcome was read (today's rule reproduced the stored fate on 42 of 43 rows; every fill within 0.5% but CRWD, which reproduces with the stored live price). **Today's rule enters 16 of the 51; (b) enters 12 — N = 12 kept (≥ 10), all settled.** Its WHOLE effect is the 4 it removes, BY NAME: **HOOD 2026-09-03 −1.44R** (open $113.80 vs floor $116.62, −2.42%), **PENG 2026-10-07 −1.26R** ($67.30 vs $69.99, −3.84%), **CEG 2026-10-06 −1.08R** ($291.11 vs $291.71, −0.20%), **CLS 2026-10-27 +0.80R** ($264.00 vs $268.85, −1.80%) — sum −2.98R, three losers and one small winner, no big winner (≥ +3R) settled or marked. Sum of settled budget-R: today **−6.09** (n=16) → (b) **−3.12** (n=12); worst loss −1.44 (HOOD) → −1.10 (INSM); win share 25% → 25%; tail R 0.00 → 0.00 (no option reached +3R). All four removed names are post-08-27 (real-time authority on). Under the pre-registered §6 rule (b) was the ONLY option to clear all five tests ((a) lost in the post-authority cohort, (c)/(c′) failed the sum test on REGN alone, one open trade). Composition: 27 of the 51 opened below the floor; 29 had the ORB high at/above it.
- **FRAGILITY, stated plainly:** the verdict **turns on CEG's open sitting 0.20% below the floor** ($291.11 vs $291.7058; the official daily open is also $291.11). One tick higher and CEG is admitted: (b) then enters 13 with sum −4.19R against the bar −4.09R (today −6.09 + 2.0) → fails → the study's pre-registered rule would have said **keep today's rule**. The next-closest of today's entries sit +0.99% (CRWD) and +1.06% (MRVL) ABOVE the line. With CLS's actual live stop-out (−0.29R, 10-30) instead of the model's +0.86R trail sale, the dropped sum is about −4.1R — more negative, direction unchanged. This is why the rule ships in SHADOW first (r5) and the flip is his.
- **Anticipated effect:** in SHADOW — **zero change to any entry, order, size or stop**; new audit rows only. If he flips `on`: roughly **1 fewer MAGNA53 entry every ~3 weeks** (4 of 16 flip-up entries over 13 weeks; flip-ups are ~8 of the ~16 live entries in that span), all of them names whose gap did not exist at the open; on the replayed 51 the sum of settled R improves by +2.97R and no big winner is given up. Alerts, grading, the HIGH set and `/why` are untouched. A refusal reads in the ORB skip digest as *"Opened below the gap floor (09:30 open $X < floor $Y (+Z% vs 9% floor, prev close $P; admitted by the real-time flip-up at HH:MM ET))"*.
- **Implementation (`broker/entry_pipeline.py`):** stage **4a** `check_flip_up_open_floor(ticker, alert_context, orb_bar, flip_up_open_floor_pct)` — between the fade guard (4) and the 4b live-price re-check, **BEFORE 4b exactly as `s2_replay.option_entry(..., "b")` tests `open_ge_floor` before today's mechanics**; a name that both opened below AND retreated is refused with THIS reason (test-pinned). Reads: `get_open_floor_mode()` → `mi_safeguard_state('magna53_open_below_floor', 'global')` (exactly `on` → on, exactly `off` → off, no row / any other value / error / timeout → `shadow`); `find_flip_up_admission()` → the first flip-up row (its JSON detail's `tick_et`, `rt_gap`, `delayed_gap`, `authoritative` ride on the audit rows); `db.get_prev_close`. Each read is bounded (5 s, `OPEN_FLOOR_READ_TIMEOUT_S`, the #621 posture — the stage sits on the 09:31 money path) by asyncpg's own `timeout=` on the pool acquire and the query, never an external `asyncio.wait_for` around a pooled call (simplify review 2026-10-31: the first build wrapped them in `wait_for`; `get_safeguard_state` / `get_prev_close` now take `timeout=`). The acquire and the query each carry the 5 s, so one read gives up after at most 10 s and the stage after at most 30 s (the `wait_for` build: 5 s and 15 s) — only when Postgres stalls, still inside 09:31-09:45, and every timeout fails open. Arithmetic: `floor_price = round(prev_close × (1 + pct/100), 6)` — the study's, with float noise removed (100 × 1.09 is 109.00000000000001 in binary; prices are cents, the floor has ≤ 4 decimals, so a true tie reads "at the floor" and none of the 51 sat within 0.19% of the line). **Audit rows:** `magna53_open_floor_checked` on EVERY evaluated flip-up (verdict `clear` / `would_skip` / `skip`, detail: ticker, alert_date, mode, open, floor_price, prev_close, floor_pct, gap_at_open_pct, flip-up tick/rt/delayed/authoritative) — the shadow's positive observable every flip-up morning; `magna53_open_below_floor_would_skip` in shadow when below; `magna53_open_floor_unreadable` when the denominator or the bar cannot be read (entry proceeds); in `on`, the refusal goes through the funnel's one `_skip` path (skip row `setup:open_below_gap_floor` in MAGNA53's book, audit `orb_open_below_gap_floor`, the grouped ORB skip digest — ONE page, like every other setup skip). New constant `skip_reasons.SETUP_OPEN_BELOW_GAP_FLOOR`, humanized *"Opened below the gap floor"*. **FAIL OPEN, deliberately** (the `check_rt_gap_floor` posture): the rule may only ever REMOVE entries, so every non-answer lands on today's behaviour, never on a block. `scripts/live_rules.py` prints the toggle's three-state truth (code default `shadow` when no row) on the "at submission" lines.
- **Toggle SQL (his flip; ~60 s, no deploy — the stage reads the row on every entry):**
  ```sql
  -- make the shadow explicit (optional; absent row = shadow by code default)
  INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
  VALUES ('magna53_open_below_floor', 'global', 'shadow', NOW(), NOW())
  ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, last_transition_at = NOW(), updated_at = NOW();
  -- ON (skips) / OFF (reads nothing): same statement with 'on' / 'off'
  ```
- **Reversion-flag:** **NEW** (no prior change to this logic; it is a NEW admission condition on the entry, not a threshold move — `MIN_GAP_PCT` stays 9.0%). Reversion = the toggle to `off` (nothing read) or back to `shadow` (records only) — ~60 s, no deploy. Hard revert = delete stage 4a + the kwarg + the constant; nothing else depends on them.
- **Status: shipped in SHADOW, awaiting field validation** (r5 — its own shadow sample, its own N; never another setup's). Live promotion = his flip to `on` after the shadow reads as EXPECT below, recorded here as "shipped + validated against [N] live sessions". **BUILT 2026-10-31 on branch `open-below-floor-715`, NOT DEPLOYED.**
- **EXPECT (written BEFORE the deploy). BASELINE:** zero rows of any `magna53_open_*` event (new names); the study's composition — 27 of the 51 flip-up HIGHs since 08-02 opened below the floor, 4 of today's 16 flip-up ENTRIES did (HOOD, PENG, CEG, CLS); ~3.1 flip-up admits a day cross in the window (559 re-cut), ~1 flip-up HIGH every 1-2 sessions. **Positives:** on every flip-up HIGH whose entry reaches `orb_bar_fetched` that morning, exactly one `magna53_open_floor_checked` row whose `open` equals the `orb_bar_fetched` `O=` and whose `floor_price` equals that ticker's `mi_daily_closes` prev close × 1.09 (hand-checkable); a `magna53_open_below_floor_would_skip` row on exactly those whose open is under that line (expected on roughly half the flip-ups that reach the stage — 27 of 51 — and on ~1 in 4 of the ones that go on to fill), and on no other; the entry chain after it is exactly today's (an order or a skip on its own merits); no `setup:open_below_gap_floor` skip row and no `orb_open_below_gap_floor` audit row anywhere while the toggle is `shadow`/absent. **Unintended, watched together:** a `magna53_open_floor_unreadable` row (a flip-up with no prev close or a bar with no open — expected ≈ 0; one is a data question, not a rule question); the 09:31 pipeline gaining ≤ 3 bounded DB reads per MAGNA53 alert (toggle, flip-up row, prev close) — well inside the window; a `_checked` row on a ticker-day whose flip-up row is marked `authoritative: false` (cannot happen while `ep_rt_gap_authoritative` is on — would mean the switch was turned off).
- **WOULD-FAIL-IF:** a `_checked` or `_would_skip` row on a ticker-day with NO `ep_rt_floor_flip_up` row (the join is wrong — it would be reading non-flip-up alerts); a flip-up HIGH that reached `orb_bar_fetched` with NO `_checked` row (the stage did not run — the broken system's SILENT shape, which is why the checked row exists); ANY `setup:open_below_gap_floor` skip row or `orb_open_below_gap_floor` audit row while the toggle is `shadow`/absent (the mode read is wrong — the one outcome that touches money); a `_checked` row whose `floor_price` ≠ prev close × 1.09 or whose `open` ≠ the `orb_bar_fetched` `O=`; a `_would_skip` row whose `open` is at/above its own `floor_price`.
- **DONE-WHEN (the shadow):** ≥ 3 flip-up admits have reached stage 4a with `_checked` rows that match the hand computation, among them ≥ 1 `_would_skip` whose open is verified under the floor against `mi_daily_closes`, and zero WOULD-FAIL-IF — then ONE table to him (the names it would have refused, their fates under today's rule) for the flip; **the flip to `on` is his call, never mine.** If no `_would_skip` by **Fri 2026-12-12** (~6 weeks; the study saw 27 opens-below in 51 flip-ups over 13 weeks), record the zero, present the `_checked` rows and ask.
- **VERIFY-LIVE:** after the deploy, `docker exec apollo-execution python -c "from agents.market_intelligence.broker import entry_pipeline as e; print(e.OPEN_FLOOR_TOGGLE, e.OPEN_FLOOR_DEFAULT_MODE)"` prints `magna53_open_below_floor shadow` (and the same in apollo-market); `SELECT * FROM mi_safeguard_state WHERE safeguard = 'magna53_open_below_floor';` returns no row (shadow by code default) or the explicit shadow row; then each flip-up morning: `SELECT created_at, event_type, summary FROM mi_audit_log WHERE event_type IN ('ep_rt_floor_flip_up','orb_bar_fetched','magna53_open_floor_checked','magna53_open_below_floor_would_skip','magna53_open_floor_unreadable','orb_open_below_gap_floor') AND created_at::date = CURRENT_DATE ORDER BY created_at;` read against the EXPECT above. Tests: `tests/test_715_open_below_floor.py` (56: the three modes, the floor tie, each read handed the 5 s bound as asyncpg's own `timeout=` and failing open when it fires (simplify review 2026-10-31), a non-flip-up never reads it, each caller DRIVEN with the funnel stubbed — MAGNA53's ORB pass hands in the detector's floor, the paper lane's order step and breakout v1's tick hand in none — plus the derived caller population (no fourth caller; 9M has none), the floor as a parameter at 9% vs 10%, fail-open on every read, the toggle reader, the study's SQL verbatim, the real funnel over the #461 FakeDB in all three modes, 4a before 4b, `humanize`). Neighbouring suites green: `test_490_entry_gap_recheck`, `test_461_cap_toctou_race`, `test_624_paper_lane`, `test_breakout_v1_entry`, `test_regn_chase_cap_no_false_alarm`, `test_early_skip_record`, `test_live_rules` (300). ⚠ **The floor's denominator (review low, 2026-10-31):** stage 4a reads the prev close from `mi_daily_closes` (`get_prev_close`, the nightly 17:00 ET copy), while the flip-up admission's gap used the scan-time snapshot `prevDay.c` (`ep_detector`); the two were equal on all 983 scan-log ticks of the 51 studied ticker-days, so the rule matches the study today. A late or failed nightly pull would make 4a compare against the close one day older — so on each verify read, also compare `floor_price / (1 + floor)` against `mi_ep_scan_log.prev_close` for that ticker-day (the number the admission actually used), never against `mi_daily_closes` alone. **The admission SQL ran on prod 2026-10-31, read-only (`scripts/probes/_718_verify_1031/q1_flipup_sql.out`):** REGN 10-30 -> 1 row, REGN 10-29 -> 0, CEG 10-06 -> 1, and it marks exactly the study's 51 HIGHs since 08-02.
- **Deploy scope:** `broker/entry_pipeline.py`, `broker/live_tracker.py`, `broker/skip_reasons.py` (all three on `scripts/exec_loaded_modules.txt`) + `scripts/live_rules.py`, this file, `docs/architecture/entry_pipeline.md`, the study files — `bash scripts/deploy.sh market-agent` (builds the shared image) THEN `bash scripts/deploy.sh execution` (the entry decision RUNS on apollo-execution; without the second step the stage is silent-dark). Weekend: windows unrestricted; one service at a time, polling the box.

### 2026-10-29 — #712: the wait for the opening bar is ~50 s instead of ~20 s, and the stream's copy of the bar is checked every second while waiting (BUG FIX on the entry path — no detection, sizing, stop, target or safeguard change; OPERATOR "go" 2026-10-29; BUILT, NOT DEPLOYED — deploys in the 21:15 ET window)

- **Trigger:** GKOS (live HIGH, 2026-10-29) skipped `infra:no_bar: 3 retries exhausted` and then ran about 7% above its 1-minute opening-range high. Audit trail (`scripts/probes/_gkos_1029/q1.out`): a `[bar_stream]` trigger at 09:31:00.1 started GKOS's entry before GKOS's own 09:30 bar had reached the stream; misses at 09:31:00.7 and 09:31:10.7; the skip row at 09:31:20.8; a second `[bar_stream]` trigger at 09:31:21.9 found that row and stopped (the same-day dedupe). Two stream triggers can only be two different tickers' opening bars (`_processed_today`), so the second was most likely GKOS's own — about one second after the budget ran out. GKOS's 09:30 bar IS stored (`mi_intraday_bars`: O 212.83 H 214.92 L 207.41 C 208.575 V 152,002 — sane, so not a cache rejection; REST never returned it, so the stream's write-through wrote it), and its range $7.51 is under the 1.5× ATR stop-width cap ($9.79): with the bar in hand the entry would have gone on (`scripts/probes/_gkos_1029/q4_bar.out`). Unconfirmed: the exact arrival second (the container log naming the triggering tickers was not read).
- **The change (`broker/entry_pipeline.py`):** `BAR_RETRY_MAX` 3 → 6 REST attempts at the unchanged 10 s cadence (REST rate limits), and each wait between attempts re-reads the in-memory stream cache every `BAR_CACHE_POLL_SEC` (1 s, `_sleep_until_stream_bar`) instead of once per attempt. `orb_bar_stream_used` now carries `waited=<seconds since the first attempt>`. The skip text becomes `infra:no_bar: 6 retries exhausted`. NOT changed: the ORB definition (only a sanity-checked true 09:30 ET bar is served), the same-day dedupe, the insert-time `ON CONFLICT` (two pipelines waiting on one ticker still place one order — pinned), the #500 price-aware submit and its chase cap. Not built (his call if he wants it): letting a bar that arrives after the whole wait re-run an `infra:no_bar` skip — that edits the never-double-order dedupe for a benefit the data cannot size: every late bar that WAS served since the 10 s cadence began 05-05 came within ~23 s, but the five that were dropped (08-13 ×3, RARE 08-20, GKOS) have no arrival time — GKOS's inferred ~22 s is the only evidence.
- **What a late entry does:** a submit after the price has passed the ORB high goes through the #500 branch (limit buy at latest × 1.002, skipped as `setup:chase_cap_exceeded` beyond 1.5× the planned risk) — the existing rule for any late trigger.
- **EXPECT (written before the deploy). BASELINE** (`scripts/probes/_gkos_1029/q2_baseline.out`, `q3_wait.out`): live `infra:no_bar` skips since the 2026-08-13 stream-cache fix = 2 (RARE 08-20, GKOS 10-29), both at the ~20 s budget end; of 90 bars that missed the first try and were later served since May, most came at the second try (+10 s) and 6 at +19-23 s (06-24, 07-30 ×5); none later once the delay became 10 s (05-05); `orb_bar_stream_used` = 22 rows since 08-14, 3 after the first attempt, none carrying `waited=`. **Positives:** on a morning whose opening bar reaches the stream late, `orb_bar_stream_used` carries `waited=` values spread across the wait (e.g. 13.4 s, 21.9 s), NOT clustered just past 10 s / 20 s — clustering at attempt boundaries is what the old once-per-attempt read produces; a bar landing after 20 s is followed by the normal chain (`orb_bar_fetched`, then an order or a skip on its own merits). **Unintended, watched together:** when a bar never comes, the `infra:no_bar` page lands ~50 s after the first try instead of ~20 s; two pipelines for one ticker add a silent `orb_duplicate` audit row (never paged, #475); when the bar never comes and a second trigger started a second pipeline inside the wait, BOTH page `infra:no_bar` (one skip row — the skip insert is `ON CONFLICT DO NOTHING`; infra pages bypass the #706 digest) — the same overlap existed at ~20 s, the wait widens it; a late fill can sit above the ORB high within the chase cap; a sixth alert can queue ≤ 50 s longer behind five bar-less ones in the 5-slot semaphore (no morning has had six HIGHs missing bars).
- **DONE-WHEN:** the first live or paper morning where the fixed wait serves a bar the old one would have dropped, followed by an entry decision — on the STREAM path an `orb_bar_stream_used` row showing `waited=` > 20 s; on the REST path (no `waited=` there) an `orb_bar_fetched` for a ticker preceded that morning by 3 or more `orb_bar_miss` rows (a bar served on attempt 4+, past the old 3-attempt budget); if none by Fri 2026-12-11 (≈ 30 sessions; the old budget failed twice in 11 weeks), record the zero and hand it to a tripwire on `waited=` > 20 s.
- **WOULD-FAIL-IF:** an `infra:no_bar` skip on a day the stream wrote a sane 09:30 row for that ticker into `mi_intraday_bars` before the skip (delivered and still dropped); or `waited=` values clustering at ~10.x / 20.x s (the poll is not running). ⚠ The `waited=` reading covers the stream path only; a REST-served late bar is seen through the miss count above.
- **VERIFY-LIVE:** after the deploy, `docker exec apollo-execution python -c "from agents.market_intelligence.broker import entry_pipeline as e; print(e.BAR_RETRY_MAX, e.BAR_CACHE_POLL_SEC)"` prints `6 1` (and the same in apollo-market); then each morning `SELECT created_at, summary FROM mi_audit_log WHERE event_type IN ('orb_bar_stream_used','orb_bar_miss','orb_skipped') AND created_at::date = CURRENT_DATE ORDER BY created_at;` until DONE-WHEN. Tests: `tests/test_orb_bar_wait_1029.py` (mutation-proven: `BAR_RETRY_MAX` back to 3 and the poll removed each fail a test).
- **Deploy scope:** `broker/entry_pipeline.py` (+ a comment in `broker/live_tracker.py`) → `bash scripts/deploy.sh execution` then `bash scripts/deploy.sh market-agent`, one at a time, polling the box.
- **Reversion-flag:** NEW (extends the 2026-08-13 stream-cache fix). Revert = the retry count back to three and the plain `asyncio.sleep(BAR_RETRY_DELAY_SEC)` between attempts.

### 2026-10-27 — #482 add-on: the FIRST-HOUR entry is recorded on EVERY ORB alert — a second bar size (60) in the 5-minute shadow lane's own table (RECORD ONLY — no order, no broker call, no change to the 5-minute rows, no live trade state; BUILT on branch `482-orb-hour-lane`, NOT DEPLOYED; review F1-F7 applied the same day)

- **Trigger:** his 2026-10-26 *"Ok move to Tuesday"* on the open question the 2026-10-26 entry below left him (SELECTION EFFECT): the book-arm recorder walks only the ~15 fills we TOOK, so it cannot say whether an alert that never took the 1-minute high would have taken the hour high. The 5-minute shadow lane sees every ORB alert (`mi_orb_shadow_trades`, one row per alert at 10:00 ET) — this records the hour-bar entry beside each of those rows.
- **What changed — `broker/shadow_orb_tracker.py`, one table, one new status vocabulary reused:** `run_shadow_hour_pass(today)` writes one `bar_size_minutes = 60` row per 5-minute row of the last 14 calendar days that lacks one (the population is DERIVED from the 5-minute rows by a LEFT JOIN, so the two lanes cover the same alerts by construction — including the 5-minute lane's `gate_blocked` and `no_entry` rows). The entry is `entry_first_hour_bar`'s exactly, on the SAME code: the first 60-minute bar (09:30-10:29 ET, ≥ 50 of 60 minutes stored or the bar is not trusted), a stop-limit buy at its HIGH submitted 10:30 with the broker's limit buffer, day order to the session close (13:00 on a half day — `session_close_et`, exchange_calendars), walked on the day's 1-minute bars from the same Alpaca data source the 5-minute lane reads (`get_minute_bars_window`, 390 minutes / 210 on a half day). **The walk lives in `broker/hour_bar_walk.py`** (review F4, moved out of `book_geometry_arms.py` the same day): `stop_limit_buy_price`, `entry_walk`, `first_hour_frame`, `session_close_et`, `classify_hour_entry` — pure math like `broker/exit_logic.py`, imported at TOP level by the tracker and re-exported by the book module under its old names, so the two recorders cannot drift and the execution deploy scope covers the copy the tracker runs (the tracker is imported lazily by its jobs, so nothing it imports is seen by the scope derivation — only the definitional `broker/*` rule routes it; `scripts/exec_loaded_modules.txt` regenerated, +1 line). Stop = 2 × bar low − bar high (`prepare_orb_order`'s own formula, restated on the hour bar); `orb_high` / `orb_low` on a 60 row are the HOUR bar's. **Sized ONE unit** (`entry_shares` 1, `risk_dollars` = entry − stop): `prepare_orb_order` is not called — it reads the account (`get_account`, a broker reach this lane may not make) and its `stop_too_wide` ATR gate would refuse most hour bars (the book-arm rule); so every reader's `total_pnl / risk_dollars` on a 60 row IS the realised R, and capped dollars are not modelled here (`atr_14` is copied from the 5-minute row so a reader can cut stop width offline). No fade guard (meaningless at 16:50). Exits: `update_shadow_positions` now reads open rows of EVERY bar size (one unfiltered `get_open_shadow_trades`, quarantined rows still excluded) and walks the 60 rows on the identical daily ladder — day 0 is `skip_pre_alert` for both sizes, so a stop hit on the entry day itself is invisible on a 60 row exactly as on a 5-minute row (the lane's existing blind spot, stated, not fixed).
- **Statuses on a 60 row:** `open` (filled; `trigger_minute_et` ≥ 10:30 always, `entry_price` ≥ `orb_high`, `hard_stop` = 2 × `orb_low` − `orb_high` set once and never moved — `stop_price` is the EFFECTIVE stop and trails with every step) · `no_entry` (`skip_reason` NULL when the fully-covered walk never crossed — the 5-minute shape; `no_entry:triggered_above_limit_never_filled`, or `no_entry:never_crossed_hour_high:proven_by_daily_high` for the day-0 gap rule) · `gate_blocked` (`first_hour_2r_stop_nonpositive: …` when 2 × low − high ≤ 0 — the 5-minute lane's same reject; or `infra:no_bar: <what is missing> (unresolved after 5 sessions)`). **Every read precedes the first write (review F1):** the day's minutes, the day-0 daily high when the walk saw holes, and — for a LATE fill — the exit history of the sessions it missed are all in hand before anything is inserted; a candidate whose reads are incomplete is deferred as a whole. **The day-0 gap rule, as the book arms state it:** holes after 10:30 and no stored cross → the day's daily high (Polygon, the exit step's own source) decides: strictly BELOW the hour high proves the no-entry (review F6 — an equal high proves nothing: a stop triggers AT its price and the walk fills on `high ≥ level`, so the re-touch may sit in the missing minute; the 10-26 build read equality as proven); equal or above, or no daily bar, or a thin first hour, or no minutes at all → NOTHING is written and the row is retried the next night, recorded `gate_blocked` with the gap named once the alert is 5 weekday sessions old (`HOUR_GAP_RETRY_SESSIONS`; the file's holiday-free weekday count — the 14-day lookback is twice that, so a missed night cannot drop a gap row out of reach unrecorded). A deferred row is counted `deferred` in the run's audit line (`shadow_orb_hour_pass`), so a silent night still says what it skipped. **A LATE fill is walked BEFORE it is written** (review F1 — the 10-26 draft inserted `open` first and caught up after, so one empty Polygon reply on the backfill night left a row the exit step's stale guard would quarantine and the population query would never retry): a fill for an alert with ≥ 1 weekday session between it and today has the sessions (alert, yesterday] walked on the same ladder (`iter_exit_ladder`, the driver `replay_stale_open_row` uses; tonight's session is left to the exit step that runs next), and the result is judged by the exit step's OWN guard (`detect_stale_for_step`) — history that is missing or too short to satisfy it defers the candidate (`infra:no_bar: exit_history:<from>..<to>:<n>_session_bar(s) — <the guard's reason>` once stale, with the hour bar and trigger minute kept and no entry price); history the guard accepts (a holiday gap, one missed day) is inserted `open` together with its catch-up UPDATE in the same candidate. A fill closed inside the missed sessions is written `closed` at once.
- **Timing — no new job id (the #314 shadow-step precedent):** the hour pass runs INSIDE `scheduler._shadow_orb_exit_job` at 16:50 ET, before the exit step, with its own try/except (`notify_job_failure("shadow_orb_hour_entry")`; the exit step still runs). It cannot share the 10:00 slot (the walk needs the day's minutes through the close) and touches nothing near 09:31-09:45. Kill switch: the same `should_run("shadow_orb_5m")` — no new `mi_strategies` row (a second bar size of one shadow strategy, like the 5-minute lane is of live).
- **Readers:** `system_audit._today_shadow_orb_entries` and `_today_shadow_orb_no_entry_rate` (and their drill SQL) now say `bar_size_minutes = 5` — they counted every row of the day and the 60 rows would have doubled the L2 entries metric and moved the no-entry rate; every other reader (the weekly review ×3, `get_shadow_outcomes_window`, the strategy adapter, the two paired-R metrics) already filtered 5. **No reader of the 60 rows ships with this** — the first read is SQL: `SELECT alert_date, ticker, status, skip_reason, trigger_minute_et, orb_high, entry_price, hard_stop, stop_price, total_pnl / NULLIF(risk_dollars,0) AS r FROM mi_orb_shadow_trades WHERE bar_size_minutes = 60 AND NOT quarantined ORDER BY alert_date DESC;` paired against the 5-minute row on `(ticker, alert_date)`. **When stating an entry rate, list the gap-resolved `gate_blocked` rows separately as "unknown"** (review F5): a `gate_blocked` row is an alert whose entry could not be decided, never a no-entry, and prod runs the consolidated SIP feed (`ALPACA_DATA_FEED=sip`, confirmed on both containers 2026-07-20 — confirm again at deploy: `docker exec apollo-execution printenv ALPACA_DATA_FEED`), so minute holes mean thin trading, not a thin feed. Whether Polygon's daily high includes extended-hours prints (which would push gap-and-fade names whose pre-market high exceeds the hour high into `gate_blocked`) is NOT asserted either way here; the first read measures it by counting that bucket.
- **Deploy preflight:** `insert_shadow_trade`'s INSERT is hoisted to `db.SHADOW_TRADE_INSERT_SQL` and `update_shadow_trade`'s dynamic UPDATE to the pure `db.shadow_trade_update_sql(fields)` (same allow-list, same `::jsonb` casts; parameters now numbered contiguously — the old enumerate left a hole after a dropped key); the INSERT, the widest exit-step UPDATE (`SHADOW_TRADE_EXIT_STEP_UPDATE_SQL`) and the hour lane's population SELECT (`SHADOW_HOUR_LANE_CANDIDATES_SQL`, the one statement outside its per-candidate isolation) are prepared by `scripts/preflight_db_updates.py` at deploy — the shadow table had NO registered statement since 2026-05.
- **Evidence:** none required — an observer, not a threshold (CHANGE_PROCESS "When NOT to log"; logged because the lane's definition lives here). Tests `tests/test_482_shadow_hour_lane.py` (25, synthetic, no DB/Alpaca): enters only above the hour high and only from 10:30 (a 10:15 print is the bar, not an entry; a touch at exactly 10:30 fills), the 2026-11-27 half day (13:05 cross dies, 12:55 fills, fetch is 210 minutes), both branches of the day-0 gap rule plus the equal-high case (deferred), the thin first hour, no minutes, the non-positive 2R stop, the UNIQUE duplicate, a per-candidate crash isolated, the kill switch, the exit step walking a 60 row on the same ladder and skipping day 0, the late-fill catch-up (walked through yesterday, never today; a stop hit in a missed session closes at write time; today's, yesterday's and a Friday-to-Monday fill untouched; an empty history is deferred then recorded, never inserted open; partial history judged by `detect_stale_for_step`; the read→read→insert→update order pinned), the one shared pure walk under broker/ (bound at module level by the tracker, re-exported by the book module, nothing from the package in its namespace), the preflight registry, the population query — and **the golden**: every INSERT and UPDATE the 5-minute lane makes on a fixed fixture, captured from the tracker at `af4d2696` BEFORE this change (`tests/fixtures/482_shadow_5m_golden.json`), byte-equal after it. `tests/test_book_geometry_arms_482.py` updated for the strict gap rule and the shared module.
- **EXPECT (written BEFORE the deploy). BASELINE = two pre-deploy prod reads, saved to a file:** (a) `SELECT bar_size_minutes, COUNT(*) FROM mi_orb_shadow_trades WHERE alert_date >= CURRENT_DATE - 14 GROUP BY 1;` — expected to show ONLY `5` (no writer of any other size has ever existed); (b) the SNAPSHOT of every 5-minute row of the window: `SELECT id, ticker, alert_date, status, skip_reason, entry_price, hard_stop, entry_shares, orb_high, orb_low, trigger_minute_et, total_pnl, CASE WHEN jsonb_typeof(running_closes) = 'array' THEN jsonb_array_length(running_closes) ELSE -1 END AS n_closes FROM mi_orb_shadow_trades WHERE bar_size_minutes = 5 AND alert_date >= CURRENT_DATE - 14 ORDER BY id;`. **Positives:** the first 16:50 ET run after the EXECUTION deploy writes one `bar_size_minutes = 60` row for every 5-minute row of the window except those whose gap is still deferred — the audit row `shadow_orb_hour_pass` names `N candidate(s)` with open / no-entry / gate-blocked / deferred summing to N minus errors; every 60 row has `trigger_minute_et ≥ 10:30:00` or NULL; every `open` 60 row has `entry_price ≥ orb_high`, `entry_shares = 1`, `hard_stop = 2 × orb_low − orb_high` and `risk_dollars = entry_price − hard_stop` (NOT `stop_price`, which trails — review F2); every `open` 60 row whose alert has a session between it and the run day carries `hold_days` set and one `running_closes` element per such session (the catch-up), so the next night's exit step writes `shadow_orb_stale_quarantine` for NONE of them. **The 5-minute rows are unchanged in the only sense a correct system can promise (review F3):** against snapshot (b), every row's entry-time columns (`entry_price, hard_stop, entry_shares, orb_high, orb_low, trigger_minute_et, skip_reason`) are byte-equal; every row that was terminal at baseline (`closed` / `no_entry` / `gate_blocked`) is wholly byte-equal; every row `open` at baseline has gained exactly one `running_closes` element per session since (and may have closed) — its `status` / `total_pnl` MAY move, that is the nightly step working. **Unintended consequences to watch together:** a `shadow_orb_hour_entry` failure page (the pass crashed — the exit step still ran, check `shadow_orb_exit` in `mi_job_runs`); a 60 row with `trigger_minute_et < 10:30` (the walk started early — a defect); a `shadow_orb_stale_quarantine` audit row naming a 60 row (the catch-up or its guard missed a session — a defect); `deferred` dominating night after night on the SAME rows (a thin-name or extended-hours-high effect — read the hour lane on names whose row is `open` / `no_entry` and list the `gate_blocked` bucket as unknown, never as a rate over all alerts); the 16:50 job's runtime growing by ~1 Alpaca minute-bar fetch (+1 Polygon daily fetch on a late fill) per candidate (≤ ~20 a night; the 14-day backfill on night one is the largest run). **A cluster of `exit_history` gate_blocked rows on night one = Polygon was down at 16:50, not a data finding** (a backfill candidate already 5 sessions old gets ONE shot, and `get_index_history` swallows errors into `[]`; the same night's 5-minute exit step will show `no_data` across the board) — delete those 60 rows and let the next night's population re-run them; the audit line's gate-blocked count is the tell.
- **DONE-WHEN:** the first run's audit line and the 60 rows it wrote read as the EXPECT above (positives AND the unintended checks), the 5-minute snapshot comparison holds, plus one later night shows a 60 row stepped by the exit pass (`hold_days` advanced or `status = 'closed'` on a 60 row). Event-gated on there being ≥ 1 ORB alert in the window; the backfill makes night one informative even on a quiet Tuesday.
- **WOULD-FAIL-IF:** zero `bar_size_minutes = 60` rows beside non-zero 5-minute rows for the same alert dates after the first 16:50 run (the deploy did not reach apollo-execution, the job crashed, or the population query is wrong — the audit line says which); a 60 row with `trigger_minute_et` before 10:30; an `open` 60 row with `entry_price < orb_high`, `entry_shares ≠ 1`, or `risk_dollars ≠ entry_price − hard_stop`; an `open` 60 row older than yesterday with `hold_days` NULL; a 5-minute row whose entry-time columns differ from the snapshot, a terminal 5-minute row that changed at all, or an open one that gained more than one close per session; the L2 `shadow_orb_entries_per_day` SQL run WITH and WITHOUT its `bar_size_minutes = 5` filter giving the same count on a day that has `open` 60 rows (the filter is not in the deployed code). The broken system's silent shape is the FIRST of these — a quiet night with no audit line — which is why the audit row is written even on zero candidates.
- **VERIFY-LIVE:** the Tue 21:15 ET execution deploy lands AFTER Tue's 16:50 run, so the first run is **Wed 2026-10-28 16:50 ET**; read Thu morning (the PLAN's "first night read" Thu 10-29): (1) `SELECT event_type, summary, created_at FROM mi_audit_log WHERE event_type = 'shadow_orb_hour_pass' ORDER BY created_at DESC LIMIT 3;` — one row from Wed 16:50 ET naming the candidate count and the four buckets; (2) the 60-row SQL above against the 5-minute rows of the same dates, with the per-row checks of the EXPECT; (3) snapshot (b) re-run and diffed against the baseline file under the three rules above; (4) `SELECT COUNT(*) FROM mi_audit_log WHERE event_type = 'shadow_orb_stale_quarantine' AND created_at > '<deploy time>'` is 0 while (2) shows backfilled `open` rows with `hold_days` set (a job-status `ok` would read the same with the hour pass crashed — it is caught — so the audit row in (1) is the liveness check, not `mi_job_runs`); (5) the L2 metric's SQL with the day named explicitly, after Wed 16:50, both ways: `SELECT COUNT(*) FROM mi_orb_shadow_trades WHERE alert_date = '2026-10-28' AND status IN ('open','closed') AND bar_size_minutes = 5;` versus the same without the filter — the unfiltered count exceeds the filtered one by Wed's `open` 60 rows (the metric itself is keyed to CURRENT_DATE and read on demand, so it cannot be checked the next morning — review F3); (6) Thu 16:50's run shows at least one Wed 60 row stepped. **Deploy scope:** `broker/shadow_orb_tracker.py`, `broker/hour_bar_walk.py` (new), `book_geometry_arms.py`, `db.py`, `scheduler.py`, `system_audit.py`, `scripts/preflight_db_updates.py`, `scripts/exec_loaded_modules.txt` — `bash scripts/deploy.sh market-agent` (or `both`) THEN `bash scripts/deploy.sh execution` (the three shadow jobs are `EXECUTION_OWNED_JOB_IDS`; without the execution step the lane is silent-dark). Diff the running image against origin/main before the execution deploy.
- **Reversion-flag:** NEW (extends the 2026-10-26 entry below, answering its open question). Revert = remove the hour-pass call from `_shadow_orb_exit_job` (the 60 rows already written stay, read by `bar_size_minutes`); the 5-minute lane is untouched by construction. The strict gap rule (F6) also governs the book arms from this deploy on.
- **Status:** BUILT, NOT DEPLOYED.

### 2026-10-26 — #482: the book's entry (first 1-hour bar), stop (low of the day) and both together join the counterfactual recorder as three more arms, scored in capped dollars too, plus one fill-facts row per fill (RECORD ONLY — no criteria, stop, target, size or admission change; BUILT, NOT DEPLOYED; review FIX F1-F10 applied the same day)

- **Trigger:** his 2026-10-06 book comparison (`docs/methodology/operator_shared_notes.md` TEST MAP — *"No changes but worth comparing and see where we can test and tweak as we refine our system"*): Qullamaggie buys above the first 5-minute bar (the first 1-hour bar when volume is unconfirmed) with the stop at the low of the day; we buy the first 1-minute bar's high with the stop at entry − 2R. Plus PENG 2026-10-07 (#414): the stop-buy triggered at the ORB high $69.20, FILLED $72.21 (+4.3%), the stop stayed $62.20, so the real risk was $100.10 against a $76.32 budget (+31%) — an entry-geometry cost nothing counted.
- **Evidence:** none required — this ships an observer, not a threshold (CHANGE_PROCESS "When NOT to log" applies; logged because he asked for the SSoT). The PENG figures are a SINGLE-CASE trigger for the fill-facts columns only; no rule is tuned on them.
- **What changed (one table — `mi_live_fill_counterfactuals`, same write-once rows, 40-session horizon, own-unit R, era stamp, `outcome` vocabulary):**
  - `stop_low_of_day` — the live entry; the stop at the lowest 1-minute low of the regular session strictly before the fill bar (the fill bar's own low straddles the trigger and would make `walk_arm` abstain on every row; pre-market lows are out of reach of stored bars). On a 09:31 fill it EQUALS `stop_orb_low`, so on most fills this arm duplicates an existing one; it differs only after the day undercut the opening bar before a later fill.
  - `entry_first_hour_bar` — the ENTRY moves to a stop-limit buy at the first 60-minute bar's high (09:30-10:29 ET), submitted 10:30, day order to the session close (13:00 on a half day), with the broker's own limit buffer (the `entry_walk` validated against real fills, mirrored); the LIVE bracket rule restated on that bar and nothing else (stop = 2 × bar low − bar high, target and breakeven pinned to the bar's R). Hour high never retaken → `unscoreable` with `final_reason` `no_entry:never_crossed_hour_high` — no trade, not a loss, not missing data. No live admission gate is applied (the `stop_too_wide` ATR gate would refuse most hour bars); `stop_width_adr` lets a reader cut offline.
  - `book_first_hour_low_of_day` — THE BOOK AS A UNIT (review F3): the first-hour entry above WITH the low-of-day stop before its own fill bar. Target and breakeven pinned to the hour bar's R exactly as `entry_first_hour_bar`, so against that arm only the stop moves and against `stop_low_of_day` only the entry moves. This is the arm that actually tests the book's stop.
  - `fill_facts` — NOT a walked arm (review F1): one write-once row per fill, written on the fill's FIRST night, carrying the LIVE fill's `fill_vs_trigger_pct`, `fill_slippage_dollars`, `real_risk_dollars`, `risk_budget_dollars`, `real_risk_vs_budget` (PENG: 1.31) and `real_risk_vs_trigger_risk` (PENG: 1.43). Entry-time facts must not wait up to 40 sessions for an exit walk. outcome `unscoreable`, final_reason `fill_facts_only`. `risk_dollars` can be overwritten by composite sizing (db.py #571 note), so the budget ratio is informational; the price slippage is the hard fact.
  - Capped dollars (the 10-06 H10 lesson, `docs/analysis/327_h10_h11_2026-10-06.md`) on the three walked arms, SIZED OFF THE TRIGGER, RESULT OFF THE FILL (review F5) — exactly what `prepare_orb_order` does: `risk_frac_capped = min(mult × (fill − stop)/(trigger − stop), 20% × (fill − stop)/(trigger × risk%))`, `realized_r_capped = realized_r × risk_frac_capped`; the trigger is the row's own `orb_high` (the live ORB high on `stop_low_of_day`, the hour bar's high on the two hour arms); risk% is the FILL DAY's (1% before the 2026-10-03 go to 2%, safeguards.md). `sizing_risk_pct`, `sizing_regime_mult`, `cap_binding` stored. `book_geometry_arms.capped_dollar_r(row)` scores any stored arm row the same way. Not modelled: share rounding, the zero-share reject, the per-strategy / drawdown multipliers, breakers, position caps, the daily loss limit.
  - The day-0 gap rule (review F4): an hour arm whose stored minutes after 10:30 have holes and never crossed the hour high is decided by the stored day-0 DAILY high first — strictly BELOW the hour high proves the no-entry (`no_entry:never_crossed_hour_high:proven_by_daily_high`; **strict since 2026-10-27 review F6** — this entry's build read equality as proven, but a stop triggers AT its price so an equal daily high may be the re-touch inside an unstored minute). Otherwise it, and a thin first hour (< 50 of 60 minutes), go through the original recorder's gap rule: pending, retried nightly, `abstain` with the reason only once the gap is 5 sessions old.
- **SELECTION EFFECT — state it with every read of these arms (review F3):** this recorder holds only the fills we TOOK — names whose 1-MINUTE ORB high filled (~15 MAGNA53 fills since 2026-08-16 at the 10-11 count). The hour arms answer "given we entered at the 1-minute high, would the hour bar have paid"; an alert that never took the 1-minute high but did take the hour high is invisible here, and at the probe's ~42% hour-arm entry rate only a handful of entered rows per arm will exist. The TEST MAP named the 5-minute ORB shadow lane (`mi_orb_shadow_trades`, every alert, 55+ closed trades) for the entry test — **his open question:** also record the hour-bar arm there for the full alert population.
- **Why a sibling module (`book_geometry_arms.py`), not more `ARMS`:** `live_fill_counterfactuals.py` (with `rule_eras.py`, `constants.py`, `exit_logic.py`) is hash-pinned by the #705 v2 freeze (`docs/analysis/cb_2017_21_rerun_v2_prereg_2026-10-25.md` §8); editing it would make the frozen #705 v2 read (run 2026-10-26, ed395838) irreproducible — its freeze re-check refuses on a changed pin. The sibling imports its pure walk, writes the same table, rides the same 18:04 ET job in its own guard, and `db._COUNTERFACTUAL_FILLS_SQL` now excludes `db.BOOK_MODULE_ARMS` (the three walked arms + `fill_facts`) from the original recorder's `n_arms` count (otherwise a fill carrying 10 of its 12 arms plus these would read 12 and strand the still-pending ones). That exclusion is the ONE change that reaches the frozen recorder in prod, and only as SQL: both fill queries are now PREPARED by `scripts/preflight_db_updates.py` at deploy (review F2). Thirteen additive nullable columns; the twelve original arms' rows are byte-identical (`tests/test_book_geometry_arms_482.py`, old-vs-new golden over five fixture scenarios).
- **Anticipated effect:** the first 18:04 ET run after deploy writes ONE `fill_facts` row for every MAGNA53 fill since 2026-08-16 (PENG #414 reads `fill_vs_trigger_pct` ≈ +4.35 that night) and, per walked arm, either a row (settled / horizon / abstain / no-entry / unscoreable) or a count in the run's audit line as pending (split open walk / data gap). Nothing live moves — no order, bracket, stop, size, entry, safeguard or admission path is read or written; the original twelve arms' rows, the nightly digest (its `_CF_ARM_LABELS` lists only the twelve) and the ONE read's control-pair predicate are unchanged. The dead-column sweep gains one event-gated column, `realized_r_capped` (all-NULL until a walked book arm settles).
- **Reversion-flag:** NEW (no prior change to these arms); extends the 2026-09-03 recorder entry below (REFINEMENT of it for the recorder's scope). Not a reversal of any decision.
- **Status:** BUILT, NOT DEPLOYED — shipped-awaiting-field-validation once deployed. Deploy `market-agent` then `execution` (`db.py` and `scheduler.py` are exec-loaded; the job runs in `apollo-market`).

### 2026-10-17 — the 09:00 ET EP scan runs ONCE per weekday: the `ep_scan` cron drops its 09:00 tick, the morning brief keeps its own scan (OPERATOR "Ok" 2026-10-17; DUPLICATE-RUN BUG FIX, not a detection-criterion change; BUILT on worktree branch, NOT DEPLOYED)

- **Trigger:** `_morning_briefing_job` (CronTrigger 09:00 ET) calls `_ep_scan_job()` FIRST so the brief reads a fresh scan, and the `ep_scan` job's `CronTrigger(hour="7-9", minute="*/5")` also fired at 09:00:00 — two full scans at the same instant on every weekday (code-read fact; **not measured in prod from this build, no prod access**). Both read `already_alerted` before either has written, and both do the catalyst/LLM work.
- **Evidence:** the two call sites (`scheduler.py::_morning_briefing_job` and the old `ep_scan` registration). This is not a threshold or gate change, so CHANGE_PROCESS r1/r3 (backtest N>=10, filter-list sign-off) do not apply: no candidate is filtered or admitted differently — the same scan simply runs once instead of twice at 09:00. His "Ok" to the recommendation is the sign-off.
- **What changed:** `scheduler._ep_scan_trigger()` — an `OrTrigger` of `CronTrigger(hour="7-8", minute="*/5")` and `CronTrigger(hour=9, minute="5-55/5")`, both mon-fri ET. Job id `ep_scan`, `misfire_grace_time=300`, the 07:00-08:55 and 09:05-09:55 ticks, `ep_scan_open` (09:31), `ep_scan_stop` (10:00), the ORB window (`hour == 9 and minute < 45`) and the 10:05 watchdog are untouched. One CronTrigger cannot express it (hour x minute is a cross product).
- **Consumers derived and checked (all unaffected):** `job_recovery.fires_at_most_daily` (an OrTrigger has no `.fields` -> False -> `ep_scan` stays out of the re-run population, as with the single cron) · `_on_job_missed` (an unscheduled slot cannot misfire) · `_ep_scan_watchdog` (counts `ep_scan` success rows today: 35 remain) · `health_checks` job-liveness (run-DATES) · `scripts/check_job_date_sources.registrations` (non-daily either way). ⚠ **The brief's inline scan is NOT an `ep_scan` ledger row** (it runs inside the `morning_briefing` audit_wrap); its product is the `mi_ep_scan_log` rows stamped ~09:00:00. It never was a ledger row — only the cron tick was — so the 09:00 `ep_scan` row disappears by design.
- **Brief grace (review fix, same change):** the 09:00 scan now starts only with the brief, whose registration carried APScheduler's default 1 s `misfire_grace_time` while the dropped cron tick had 300 s. A brief dispatched a moment late would have been skipped and then re-run by `missed_job_recovery` (before 09:25) with its Telegrams HELD, so a HIGH first seen at 09:00 reached him only as a name in the recovery summary (the 09:05 tick sees it as already alerted; the ORB subscribe still happens in the re-run, so the order path was not affected). The `morning_briefing` registration now carries `misfire_grace_time=300`, the same tolerance the dropped tick had. Residual: a brief more than 300 s late is skipped, as the tick would have been.
- **Anticipated effect:** `mi_job_runs` `ep_scan` = 35 rows per weekday (was 36), none in [09:00, 09:05) ET; exactly one distinct `scan_time_et` in [09:00, 09:05) ET of `mi_ep_scan_log` (was two; a scan stamps one time for all its rows, taken after its setup, so the window is the whole slot, not the 09:00 minute); no other EP-scan behaviour changes.
- **Reversion-flag:** NEW (no prior change to the `ep_scan` schedule). Reversion = restore `CronTrigger(hour="7-9", minute="*/5", ...)` in `_ep_scan_trigger` (this re-creates the 09:00 duplicate). Leave the brief's own `_ep_scan_job()` call in place: it is what makes the brief read a fresh scan, and removing it would make the brief race a concurrent cron scan instead.
- **Status:** shipped, awaiting field validation — tests `tests/test_ep_scan_0900_duplicate.py` (13). Deploy `market-agent` (`scheduler.py` is exec-loaded; the execution copy gains a definition only — the job is not registered there).

### 2026-10-11 — #687 / #482 flip-day duty: the replay walkers and the era stamp know the DEPTH exit — a depth-stamped MAGNA53 trade is era E from its ROW, a counterfactual from the toggle's first acting session, never from a date typed today (ANALYSIS / REPLAY CODE ONLY; BUILT on branch `wk1011/depth-era-replays`, NOT DEPLOYED)

- **Trigger:** the 2026-10-01 entry's flip-day duty (*"the `rule_eras` exit-era boundary"*), due before his Monday 2026-10-12 noon-ET switch. Until now none of the four walkers — the #482 recorder (`live_fill_counterfactuals.py`), `lowcap_lane_replay.py`, `gap_near_miss_replay.py`, `sustain_reject_replay.py` — modelled the depth rule, none read `mi_live_trades.exit_rule`, and `rule_eras` had no depth era: from the first stamped trade every comparison against actual would have priced a depth trade under the old exit.
- **The rule for MAGNA53's replays, one sentence each (P15):** a trade whose row says `exit_rule='depth'` is **era E** and its live arms replay the depth exit — the stop one ADR20 under the 10/20-day line (`exit_logic.depth_stop_price`, the live job's own function), a close below the line sold at the NEXT session's open; a trade whose row says NULL stays on today's rule (era D) whatever the date; a counterfactual with no row is era E from the **first acting session** after the `magna53_depth_exit` row for MAGNA53's account went on (a Monday-noon flip → Tue 2026-10-13), else era D. The mechanism, the deliberate deviation, the byte-identity proof (144 prod rows × 54 fields, 0 differences), EXPECT / DONE-WHEN / WOULD-FAIL-IF / VERIFY-LIVE and the Monday step are in `exit_discipline.md` 2026-10-11 (this file owns the rule for MAGNA53; that file owns the mechanism).
- **#482's count, corrected to the record at this flip (`scripts/probes/_wk1011_depth_era/q1_state.out`, 2026-10-11):** the recorder holds **15 live MAGNA53 fills since 2026-08-16 → 144 rows: 83 era_c, 61 era_d, 0 era_e**; the lanes hold era_c / era_d rows only (sustain 151, gap-near-miss 454, low-cap 19); **0 trades carry a stamp; no toggle row exists in either mode.** The #482 PLAN line's count refers to the 5-minute shadow lane (55 closed at the 08-28 read) and is not this number; the line itself is corrected in the Tuesday constant commit (one sentence pointing here — PLAN.md is not edited in this change).
- **The one date to set TUESDAY 2026-10-13, after his switch (never before, and not Monday — the #631 test asserts the pinned era equals today's era, so a Monday commit is red by construction):** `rule_eras.DEPTH_EXIT_LIVE_DATE = date(2026, 10, 13)` — the dated record for date-only readers (the weekly review's era counts, the #482 gated review's SQL literal). `scripts/live_rules.py` reports `depth-era-unpinned` DRIFT from the flip until it matches the live row's first acting session; `test_exit_counterfactual_consolidation_631` then names the YAML literals to move. **Ship it with `bash scripts/deploy.sh market-agent` in the Tue 12:00–13:00 ET window (fallback 21:15–22:15 ET)** — the nightly drift check (18:02 ET), the weekly review and `sell_discipline` read the constant only inside `apollo-market`, so a commit alone leaves the page firing; the full step list (the four #631 sites, the #482 PLAN sentence) is in `exit_discipline.md` 2026-10-11, "The TUESDAY step". **Expected page:** the 18:02 ET drift check Telegrams `DOCS-VS-REALITY DRIFT — 1 NEW` on Monday night, and Tuesday night only if the deploy missed the noon window — the agent's task, no action from him.
- **⚠ Run each `'on'` switch statement ONCE** — a re-run moves era E's start for the lanes; the full warning sits under the SQL in the **2026-10-10** entry "#687 / #624: the DEPTH exit also covers the small-cap PAPER lane" (the bullet "MONDAY NOON ET — THE TWO STATEMENTS HE RUNS").
- **Reversion-flag:** REFINEMENT of the 2026-10-01 #687 entry (its flip-day duty) and of the 2026-09-22 era-stamp fix (the lanes now stamp a THIRD source — the toggle — beside the date and the strategy). Not a reversal; no live behaviour.
- **Status:** shipped, awaiting field validation — deployed Sun 2026-10-11 (market-agent, then execution). Deploy `market-agent` then `execution` (`db.py` gained a SELECT column and is exec-loaded). Tests: `tests/test_depth_era_replays.py` (23; 22 RED on origin/main, the unstamped control green by design). Review fixes (2026-10-11): `load_lane_exit_rule` now falls back to today's rule on a malformed row too; two tests no longer depend on the dated constant; the Tuesday-not-Monday step, the expected drift page and the run-once rule above.

### 2026-10-11 — #687 option (c): the 19:01 depth sale is a regular DAY market order on the PAPER account; the opening-auction (opg) order stays LIVE's, byte-identical (OPERATOR-SIGNED "got it, c" 2026-10-10; DEPLOYED 2026-10-11; resolves the ⚖ block of the 2026-10-10 entry below)

- **Trigger:** the ⚖ block below — Alpaca's paper simulator never fills an opening-auction order. The only paper opg ever sent (PEP, 3 sh, queued Thu 2026-10-08 19:01 ET by the production job, order `5f38a844`) EXPIRED Fri 09:30:57 ET with 0 filled, while KO's DAY market sale queued at 16:45 ET that evening FILLED at 09:32:04 ET ($87.74 vs a $87.60 first-minute open) (`scripts/probes/_1008/dayB_opg_order.out`; prod holds one `depth_open_sale_placed` ever, `scripts/probes/_wk1010_depth_paper/q2_opg_history.out`). His ruling on the three options (a) accept the expiry / (b) paper row off / (c) a paper-only vehicle: **"got it, c"**.
- **What changed (one decision, one place):** `order_manager.depth_sale_vehicle(account_mode)` returns `'day_market'` iff the TRADE ROW'S `account_mode` is exactly `'paper'`, else `'opg'` (unset / unknown keeps the live vehicle). `execute_depth_open_sale` then sends `alpaca.place_market_on_open_sell` (opg — live, unchanged) or `alpaca.place_market_sell` (TIF DAY, paper). EVERYTHING around the order is the shared code and identical: the per-trade lock, the broker-truth sizing (the OCO third keeps its shares), cancel-the-stop-first, the wait for the shares to be released (#646), the same mode-bound client order id `make_client_order_id(account_mode, signal_type or "magna53", ticker)`, the same qty, `_record_full_exit_order`, clear-the-mark, and the restore on a rejection (`_restore_stop_after_failed_exit`).
- ⚠ **Deviation from "reuse the helper the 16:45 sale uses" (stated, not silent):** the 16:45 non-depth sale (`execute_full_exit`) calls `alpaca.close_position(qty=…)` — Alpaca's DELETE `/v2/positions/{symbol}`, which takes NO client order id (KO's id on the broker was a bare UUID). Invariant 1 needs a mode-bound id at every submission site and the build brief asked for the same id, so the paper depth sale uses `alpaca.place_market_sell` — the same order (MARKET, TIF DAY, `extended_hours` false, simple class), sent through the orders endpoint instead of the position-close endpoint. **KO is the evidence for the close-position endpoint, not for the orders endpoint — the orders endpoint has its OWN prod evidence (review fix, read-only, `scripts/probes/_wk1011_depth_paper_day/q3_afterhours_market_sells.sql` / `.out`, read once 2026-10-11):** `execute_partial_exit`'s market mode sends `alpaca.place_market_sell` (the very helper the paper depth sale now uses: MARKET, TIF DAY, no `extended_hours`; the call has been there since 2026-03-28), and prod holds SIX such PAPER sales submitted after the close — SMCI, FTRE, BW, PURR at 16:45 ET and TEAM, GOOGL at 22:33 ET — all `filled` at 09:31-09:37 ET the next session (FTRE across a weekend), plus three 16:45 market sells later `canceled` (a cancel presupposes the broker accepted and queued them; the cause was not read). So the orders endpoint accepting an after-hours DAY market sell on paper and filling it at the next open is observed, N=6 — in May, never at the 19:01 minute itself (the latest submission was 22:33 ET). The first real paper depth sale is still the end-to-end proof.
- **Audit + wording (the vehicle is never misdescribed):** `depth_open_sale_placed` and `full_exit_rejected` carry `vehicle` — `'opg'` live, `'day_market'` paper (before, the placed row carried none and the rejected row hard-coded `"opg"`). Pages and audit summaries that said "opening auction" now say "at the open" for a PAPER row — the 19:01 placed page ("Closing order placed (at the open)"), the rejected page, the stale-mark page, the runner's failure page and `depth_open_sale_error`, the 16:45 "closed below its trailing line" page and its `depth_close_below_line` audit; LIVE wording is byte-identical (pinned to the literal in `tests/test_687c_paper_depth_day_market.py`). `scripts/live_rules.py` states the per-account vehicle and fingerprints the selector.
- **DERIVED population (every `place_market_on_open_sell` call site in `agents/ core/ channels/ shared/`):** (1) `order_manager.execute_depth_open_sale` — CHANGED (paper only); (2) `execution_client.py:434` — the `/timestop` 9M Day-2 time-stop, not a depth sale, UNCHANGED (9M is gone and the ruling is the depth sale only); (3) `alpaca_client.place_market_on_open_sell` — the helper itself, unchanged. The Monday 08:25 ET #687 paper test (`scripts/probes/_687/expiry_path_test.py`) places its OWN opg order through `env.alpaca.place_market_on_open_sell` and `order_manager._record_full_exit_order`, never through `execute_depth_open_sale` — **unaffected** (read + grepped 2026-10-11), and it still imports (`python -c "import scripts.probes._687.expiry_path_test"`; the import is pinned by `test_the_monday_paper_test_still_imports`). The historic Day-A rehearsal (`scripts/probes/_687/paper_rehearsal.py` step A8, 10-08) asserts an opg sale for a PAPER row and PREDATES this ruling — it is not re-run, and would now see a DAY market order.
- **Stream side — no code change, confirmed by test:** `trade_stream` routes an order event by its `mi_live_orders` row (`purpose='full_exit'`), never by TIF. A DAY sale that FILLS → the same fill handler → `finalize_full_exit`; REJECTED at the broker → the inline restore in `execute_depth_open_sale` (§ above); EXPIRED (a DAY order unfilled at 16:00 ET — the paper analogue of an opg expiry) or CANCELLED → `_handle_cancel_or_reject` §3 restores the depth stop on the PAPER client and pages (`test_an_expired_or_cancelled_paper_day_sale_restores_the_depth_stop_on_paper`, pin of unchanged code). Cross-account rejection still keys on the order's DB row, so a paper event on the paper stream is accepted and a live one is not.
- **Evidence:** not a threshold or gate change (the N≥10 backtest rule does not apply to an order vehicle on the paper account). The basis is two paper broker facts (PEP expired unfilled, KO filled) and the 10-09 Day B rehearsal that read them — **N=1 each, flagged**. The dry run proves the ROUTING; only a real paper fill proves the fill.
- **Anticipated effect:** nothing until the 'paper' toggle row is set (Mon 2026-10-12 noon ET, after the deploy) AND a stamped lane row closes below its line (the lane fills ~1 a month, so this may be weeks away). After that: the 16:45 page says the order goes in at 7:01 PM ET and fills at the open; at 19:01 ET one DAY market sale is queued on the PAPER account; ~09:30–09:35 ET it fills (KO: 09:32:04) and `finalize_full_exit` closes the row; a paper loss enters the paper 2% / circuit-breaker counters (ruled-accepted for MAGNA53). The lane's paper exit then MIRRORS live MAGNA53's, which is what the lane exists to test. ⚠ **One assumption the dry run cannot close, now narrowed by prod evidence (Deviation bullet above):** that Alpaca paper accepts a DAY market sell at 19:01 ET through the orders endpoint and queues it overnight — six orders-endpoint after-hours paper sells (16:45 and 22:33 ET, May) all filled next open; none was sent at 19:01 itself.
- **Reversion-flag:** REFINEMENT of the 2026-10-10 depth-lane entry below (resolves its ⚖ block; takes option (c)). No runtime flag — the vehicle follows the row's `account_mode`. Revert = one `if` in `execute_depth_open_sale` plus `depth_sale_vehicle` (restores the opg-on-paper behaviour whose only observed outcome is an expiry), or the 'paper' toggle row `off` (new lane rows stop being stamped; rows already stamped keep depth for life).
- **Review fixes (branch `wk1011/depth-paper-day-market-fix`, 2026-10-11) — docs and comments only, no behaviour change:** (a) the unproven-endpoint assumption is narrowed with the read-only prod evidence above (no paper order was placed — that is a prod mutation outside the review's SELECT-only scope, and the evidence made it unnecessary); (b) `exit_discipline.md` gets its own dated 2026-10-11 pointer entry and the 2026-10-10 entry's text is restored as the record; (c) the stale 'opening-auction only' wording in the `_depth_open_auction_sale_job` docstring and its registration comment, the job-census comment, the `mi_live_trades.exit_rule` / `depth_sell_pending_on` column comments, and the `run_depth_open_sales` / restore docstrings now names the per-account vehicle; (d) `PLAN.md` is NOT edited here (parent's rule) — at deploy the #687 line moves to `deployed`, ETA = the verify date, carrying this entry's EXPECT / DONE-WHEN / WOULD-FAIL-IF pointer.
- **Status:** shipped, awaiting field validation — deployed Sun 2026-10-11 (both, then execution; dry run PASS in apollo-execution). Tests: `tests/test_687c_paper_depth_day_market.py` (+ the paper-lane suite's two 19:01 tests rewritten onto the DAY vehicle; `_sale_wire` records both vehicles). 17 tests are RED on origin/main (16 in the new file + the rewritten paper-lane 19:01 routing test; `scripts/probes/_wk1011_depth_paper_day/red_on_origin_main.out`); the rest pin unchanged behaviour (live → opg, the stream's expiry restore, the Monday test). Dry run: `scripts/probes/_wk1011_depth_paper_day/dryrun_vehicle.py` — `DRYRUN PASS` on this branch (`dryrun_on_branch.out`), `DRYRUN FAIL` on origin/main (`dryrun_on_origin_main.out`).
- **EXPECT (written BEFORE the deploy; BASELINE = prod read 2026-10-10 PT, `q2_opg_history.out`: ONE `depth_open_sale_placed` row ever, paper, opg, EXPIRED unfilled; zero stamped rows of any status; no `magna53_depth_exit` row in either mode):** AFTER the deploy and before any stamped row closes below its line: **no change in prod at all** — still one `depth_open_sale_placed` row, still zero stamped rows. AFTER the first PAPER depth sale: `depth_open_sale_placed` with `account_mode='paper'` and `vehicle='day_market'`; the order's TIF `day` (NOT `opg`) — read FROM THE BROKER (`get_order(<order id>)`), because `_order_to_dict`, hence `mi_live_orders.raw_response`, does not carry `time_in_force`; the order `filled` within minutes of 09:30 ET next session (KO precedent 09:32:04), `filled_qty` = the sale qty; the trade row `closed`; **no** "Close order EXPIRED" page and **no** third page in the 16:45 / 19:01 / 09:31 loop of the 2026-10-10 entry's pre-registered expiry. AFTER the first LIVE depth sale (Mon 10-12 onward): `vehicle='opg'`, TIF `opg`, unchanged from the 2026-10-01 EXPECT. **UNINTENDED, watched with it:** a LIVE row whose sale carries TIF `day` (vehicle leak); a PAPER sale that is rejected at 19:01 for any reason the opg path did not hit (the orders endpoint refusing an after-hours DAY market sell — a SURPRISE against the six May fills in the Deviation bullet; it would be audited as `full_exit_rejected`, the stop restored inline and a page sent, never silent); a paper DAY sale that EXPIRES unfilled at 16:00 ET (now a genuine anomaly, not the expected outcome the 2026-10-10 EXPECT pre-registered for opg); pages still saying "opening auction" for a paper row.
- **DONE-WHEN:** the first PAPER depth sale reaches a terminal state and is read against the EXPECT above (event-gated — the lane fills ~1 a month; a quiet fortnight is not evidence), AND the first LIVE depth sale shows `vehicle='opg'`. The same-weekend dry run is the pre-market check, not the close.
- **WOULD-FAIL-IF (positive checks — the broken system is SILENT or looks alike, so silence proves nothing):** the OLD behaviour's signature is a PAPER `depth_open_sale_placed` row with `vehicle` absent or `'opg'`, a paper sale order whose broker-read TIF is `opg` (`get_order`; the DB row does not carry TIF), or a paper sale that EXPIRES at ~09:30:57 ET with `filled_qty 0` (the PEP shape) — any of these means the deploy did not take or the selector is wrong. The leak the other way: a LIVE `depth_open_sale_placed` with `vehicle='day_market'` or a live sale order whose broker-read TIF is `day`. And on the dry run: `DRYRUN FAIL`, or `DRYRUN PASS` missing.
- **VERIFY-LIVE:** (1) **same weekend, after the execution deploy, no market and no row needed:** `docker exec -i apollo-execution python - < scripts/probes/_wk1011_depth_paper_day/dryrun_vehicle.py` must print `DRYRUN PASS` (5 cases on fabricated rows through the REAL `execute_depth_open_sale`, every broker function replaced by a recorder and any other `alpaca` call a tripwire; the old image prints `DRYRUN FAIL`), plus `docker exec apollo-execution python -c "from agents.market_intelligence.broker.order_manager import depth_sale_vehicle as v; print(v('paper'), v('live'))"` → `day_market opg` (old image: ImportError). (2) **event-gated, after the first paper depth sale:** `SELECT created_at, summary, detail::jsonb->>'vehicle' AS vehicle, detail::jsonb->>'account_mode' AS mode FROM mi_audit_log WHERE event_type='depth_open_sale_placed' ORDER BY id DESC LIMIT 5` → the paper row `day_market`; the order id from `mi_live_orders` (`purpose='full_exit'`, the trade's newest row) → its TIF (`day`) read FROM THE BROKER with `get_order` (the DB row does not store TIF), its terminal status `filled` and the fill time. (3) **after the first live depth sale:** the same query → `vehicle='opg'`.
- **Deploy scope:** `agents/market_intelligence/broker/order_manager.py`, `broker/live_tracker.py` (behaviour) plus `scheduler.py` and `db.py` (comment-only refresh of the stale 'opening-auction only' wording, review fix) — all four are in `scripts/exec_loaded_modules.txt` → `bash scripts/deploy.sh both` THEN `bash scripts/deploy.sh execution` (the 19:01 job and the sale run in apollo-execution; the 16:45 page is composed by `live_tracker`). `scripts/live_rules.py` is not execution-loaded (rides the build); `trade_stream.py` and `alpaca_client.py` are untouched. Diff the running image against origin/main first — a deploy ships the BRANCH, and this change sits on top of the 2026-10-10 stamp change (commits `88fc8814` / `eaf0a0aa` are in the server checkout `d33a2d41` per `live_rules.py`; whether the running IMAGE carries them is not read here). Deploy FIRST, the two Monday toggle statements second; weekend windows are unrestricted (avoid the Sun 02:00 / 08:00 / 08:45 / 19:00 / 19:30 ET jobs).

### 2026-10-10 — #687 / #624: the DEPTH exit also covers the small-cap PAPER lane — a NEW `magna53_smallcap` paper row is stamped `depth` while the PAPER toggle row is on (OPERATOR-SIGNED "Ok"; BUILT on branch `wk1010/depth-paper-lane`, NOT DEPLOYED; INERT until the 'paper' row exists; ⚖ RULED (c) 2026-10-10 "got it, c" — the paper sale is a DAY market order, see the 2026-10-11 entry above)

- **Trigger:** his ruling 2026-10-10, **"Ok"**: the small-cap paper lane's exits mirror live MAGNA53 (his earlier #624 rulings: the lane carries *"MAGNA53's exits"*; his 10-06 spec *"Everything should be same as current EP setup except market cap, so we can piggy back on it"*). The #624 literal table above had `_DEPTH_EXIT_STRATEGY` **OUT** — depth was OFF and *"turning depth on for the lane is his call"*; this is that call. The #687 depth exit goes live **Mon 2026-10-12 at noon ET** (`mi_safeguard_state('magna53_depth_exit', 'live')` = on). Before this change the stamp fired for `signal_type == 'magna53'` only, so a lane trade could never have received it.
- **What changed — the stamp, nothing else:** `order_manager._DEPTH_EXIT_STRATEGIES = frozenset({"magna53", "magna53_smallcap"})`; `resolve_exit_rule_stamp(signal_type, account_mode)` returns `'depth'` for a signal_type in the set while the toggle is on **for that row's account mode**. Unchanged and pinned: the toggle stays **per account mode**, **default OFF**, **fails closed**; the rule is stamped **once at row creation inside the insert's transaction and kept for life** (trades already open keep theirs; nothing re-stamps); **9M, `magna53_lowcap` and every other strategy never get it** (membership is tested BEFORE the toggle read, so they cost no DB read); `_DEPTH_EXIT_STRATEGY` stays the STRING `"magna53"` (the 19:01 sale's client-order-id default for a row with no signal_type — a set there would build `apollo_live_frozenset(...)`). The lane's own gates, entry, sizing, stop (`entry − 2R`) and +8R / +3R exits are untouched.
- **Evidence:** none required for the stamp — paper only, no live criterion moved, live MAGNA53 stamped byte-identically (pinned). The depth RULE's evidence is MAGNA53's (2026-10-01 entry: 1,505 rebuilt EPs +29R vs today's stop, p 0.33; 79 real EPs −1.8R, noise) and says nothing about small caps: **0 `magna53_smallcap` trades exist** (`scripts/probes/_wk1010_depth_paper/q1_toggles.out`), so the lane's depth fills are the FIRST small-cap evidence, which is what the lane exists to collect. Not a tuned threshold; the N≥10 backtest rule does not apply to a stamp scope.
- **Anticipated effect:** nothing until the 'paper' row is set (Mon). After it: the first NEW lane row that is not a skip carries `exit_rule='depth'`; its evening stop rests one ADR20 under the line (a thin-history name with < 10 prior sessions rests at the hard / breakeven floor — the documented design default); a close below the line is marked at 16:45 and the opening-auction sale is queued at 19:01 ET, all on the PAPER account — **that is what the rule asks for, not what paper has been seen to do: the only opg sale the paper account has ever been sent EXPIRED unfilled (the ⚖ block below), so expect the sale to expire and the stop to be restored, not a fill.** The lane produces ~1 fill a month, so the first stamped row may be weeks away.
- **Reversion-flag:** REFINEMENT of the 2026-10-10 #624 ruling above (its table row said OUT) and of the 2026-10-01 #687 entry (MAGNA53 only). **Revert = the 'paper' row set `off`** (new lane rows stop being stamped; ~instant, no redeploy; the live row is untouched). Rows already stamped keep depth for life — re-stamping is a deliberate one-off SQL, his call.
- **Status:** shipped, awaiting field validation — deployed Sun 2026-10-11 (both, then execution; inert until the paper toggle row). Tests: `tests/test_depth_exit_paper_lane.py` (22; 6 are RED on origin/main — the set, the string default, smallcap+paper-on → `depth`, the funnel stamp, the per-mode read, and the runner's failure page carrying the row's book — the other 16 PIN unchanged behaviour: live MAGNA53, 9M, no-paper-row, only-live-row, and the whole downstream population below on a PAPER row).
- **DOWNSTREAM POPULATION — DERIVED, not hand-listed** (every `exit_rule` / `DEPTH_EXIT_RULE` / `depth_sell_pending_on` / `'depth'` reference in `agents/ core/ shared/ channels/ backtester/ scripts/*.py`, then each read for a strategy test or an account-mode default; SQL filtering `signal_type` near `exit_rule` = none exists). Every acting path reads `exit_rule` and `account_mode` from the **ROW**, never `signal_type == 'magna53'`:

  | site | what it does for a depth row | smallcap on PAPER | changed? |
  |---|---|---|---|
  | `entry_pipeline.py:750` / `:844` | reads the stamp before the cap lock; writes `exit_rule` in the insert's transaction | `account_mode` = the strategy's resolved mode (`'paper'` for the lane) → reads the PAPER row | no (comment only) |
  | `order_manager.py:5838` `resolve_exit_rule_stamp` | THE decision | — | **YES — the one code change** |
  | `live_tracker.py:1034` / `:1037` / `:1084` / `:1090` (16:45 job, `update_open_positions_live`) | `is_depth` from the row; mark on a close below the line; `depth_stop_price(...)` → `update_stop(stop_source='depth_trail')` | loop is over ALL filled rows, any strategy, any mode; the depth stop takes `line / hard_stop / entry / breakeven / ADR20` — **no R frame**; `hard_stop` = `entry − 2R` from MAGNA53's builder | no |
  | `order_manager.py:6007` `run_depth_open_sales` (19:01 job; `scheduler.py:2515` / `:7781`, same `LIVE_TRADING_ENABLED` gate as the 16:45 job `scheduler.py:1864`) | selects `exit_rule = 'depth' AND depth_sell_pending_on IS NOT NULL` — no strategy, no mode | picked up | no |
  | `order_manager.py:5858` `execute_depth_open_sale` (`:5882` mode from the row; `:5934` cancel, `:5938` release wait, `:5943` opg sell, `:5958` restore — all carry the row's `account_mode`; `:5941` client order id `make_client_order_id(account_mode, signal_type or "magna53", ticker)`) | the opening-auction sale | `apollo_paper_magna53_smallcap_<T>_<ms>` on the PAPER client (invariant 1) | no |
  | `order_manager.py:5236` `_retry_restore_while_shares_held`, `:5324` `_restore_stop_after_failed_exit` | restore the stop after a refused / failed sale | `account_mode` + `signal_type` threaded from the caller; the retry's id is mode-bound | no |
  | `trade_stream.py:2480`–`2640` (§3 full-exit cancel / expiry), `:1451` `_restore_stop_after_dead_sale_in_background`, `:413` `_planned_sale_cancelled_this_stop`, `:700`–`:705` / `:809`–`:814` (fill → `finalize_full_exit`) | restore the stop after an expired opg; commit the auction fill; mute the planned-cancel page | the event's own stream `account_mode`; `signal_type` read from the trade row for the id only | no |
  | `exit_logic.py:169` `depth_stop_price`, `adr20_pct_from_bars` | pure arithmetic | strategy-free | no |
  | `order_manager.py:9524` `_ORB_R_FRAME_SIGNAL_TYPES`, `:9563` `_PLUS8R_PARTIAL_SIGNAL_TYPES` | the +8R / +3R arms (not depth) | already contain `magna53_smallcap` | no |
  | `lowcap_lane_replay.py:244`, `gap_near_miss_replay.py:247`, `sustain_reject_replay.py:314`, `live_fill_counterfactuals.py:931` (all via `rule_eras.exit_rules_as_of`) | replay / counterfactual walkers | **none reads `exit_rule`; `rule_eras` has no depth era — they price the NON-depth bracket for EVERY strategy** | no — see the known gap |

- **KNOWN GAP (not fixed here — it is #687's own flip-day duty, `exit_discipline.md` 2026-10-01 "Flip-day duties", and fixing it moves live MAGNA53 replays):** no walker models a `depth` row. From the first stamped lane row, that row's fill and the nightly lane replay (`lowcap_lane_replay`, MAGNA53's current non-depth bracket) are no longer like-for-like — the same break lands on live MAGNA53 Mon. Read lane fills and lane replays as two different exits until `rule_eras` gets its depth era (with `tests/test_exit_counterfactual_consolidation_631`'s era literal).
- **Review fix (same day), presentation only:** `run_depth_open_sales`' outer failure page ("Opening-auction sale for X raised before it finished") and its `depth_open_sale_error` audit row now carry the ROW'S `account_mode` (the SELECT reads it; the page is prefixed with `mode_prefix(row account_mode)`). Before, a lane (paper) failure paged with no book and read like a live one; a live page now gains the `💰 LIVE-$ ` prefix. No sale, stop, size or timing changed.
- ⚖ **RULED (c) 2026-10-10 — his "got it, c"; BUILT 2026-10-11 (the entry above). The text below is the question as it was put to him, kept as the record:** *the paper broker has not yet filled an opening-auction sale; does the PAPER row go in Monday, and with which sale?* His "Ok" ruled the lane's exits mirror live MAGNA53; the EXPECT as first written told him paper had passed an opg test ("only KO is"), which the files do not support. Facts, all read from files and prod (nothing assumed):
  - **The only opg sale ever sent on the paper account EXPIRED.** PEP, 3 sh, queued Thu 2026-10-08 19:01 ET by the production 19:01 job (order `5f38a844`, `time_in_force opg`), EXPIRED Fri 2026-10-09 09:30:57 ET with `filled_qty 0` (`scripts/probes/_1008/dayB_opg_order.out`, `dayB_pep_expiry_logs.out`; Day B step D2 FAILED). Prod holds exactly ONE `depth_open_sale_placed` audit row ever (that one, paper) and no other opg order (`scripts/probes/_wk1010_depth_paper/q2_opg_history.out`, read once 2026-10-10).
  - **KO's sale that FILLED that morning was NOT an opg order.** It was a DAY market order queued at 16:45 ET Thu (2 sh, filled $87.74 at 09:32:04 ET Fri, first-minute open $87.60) — today's non-depth vehicle. So this entry's earlier line "only KO is [opg-tested on paper]" was WRONG and is corrected in the EXPECT below. `docs/analysis/687_depth_trail_mechanics_2026-09-29.md` already said paper fills "do not model the opening auction".
  - **What an expired lane sale does (the loop):** 16:45 marks the row and pages; 19:01 cancels the depth stop, queues the opg sale and pages; ~09:31 the sale expires, the stream's §3 branch restores the stop and pages "Close order EXPIRED … Stop re-placed"; the mark was cleared at 19:01, so the position is simply re-decided at the next 16:45 close and the cycle repeats each day the close stays below the line. **On paper the lane then exits only on the ADR20 stop or a close back above the line — it never sells at the next open after a close below the line, which is what live MAGNA53 does.** That defeats "the lane's exits mirror live" for exactly the exit the depth rule exists for. The stamp is not at fault; the sale vehicle is.
  - **His options:** (a) set the paper row as ruled and accept the lane's depth sale will probably not fill on paper (3 pages a day while below the line; the lane's exit diverges from live); (b) leave the paper row OFF — the lane stays on today's rule (the live row alone is then the intended state, not a half-flip); (c) build a paper-only vehicle for the 19:01 sale — a DAY market sale queued at 19:01 (the 16:45 DAY sale did fill on paper, 09:32:04) — one build on `execute_depth_open_sale`, paper account only, no live path touched. **Rec: (c)** (the only option that keeps "mirrors live" true on paper). **He answered (c):** the PAPER row now goes in Monday noon ET together with the live one, AFTER the (c) deploy (2026-10-11 entry above).
- **MONDAY NOON ET — THE TWO STATEMENTS HE RUNS (OPERATOR-ONLY, THE LINE; both rows together — his answer to the ⚖ block above is (c), so the PAPER statement goes in with the live one, but only AFTER the 2026-10-11 (c) deploy (deploy FIRST, rows second); the rows act on the NEXT entry, never an open trade; no cache, no restart):**
  ```sql
  INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
  VALUES ('magna53_depth_exit', 'live', 'on', NOW(), NOW())
  ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state,
    last_transition_at = NOW(), updated_at = NOW();

  INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
  VALUES ('magna53_depth_exit', 'paper', 'on', NOW(), NOW())
  ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state,
    last_transition_at = NOW(), updated_at = NOW();
  ```
  Either row alone is a half-flip UNLESS he chose option (b) above (live row only): the live row alone stamps MAGNA53 and leaves the lane on today's rule; the paper row alone stamps the lane (and any `magna53` row that lands on the paper account) and leaves live MAGNA53 on today's rule. Both statements bump `last_transition_at` like the canonical `db.set_safeguard_state` (its default always-bump upsert), so reverting with the same statement and `'off'` leaves a true transition time. **⚠ RUN EACH `'on'` STATEMENT ONCE — do not re-run it while its row is already `on`.** The bump is unconditional (`last_transition_at = NOW()` even when the state does not change), and the replay lanes date era E from that timestamp (`first_acting_session_after(last_transition_at)`): a later re-run would push the lanes' era E start forward a day (those runs revert to era D) and bring the `depth-era-unpinned` drift row back. To check the state, SELECT it; do not re-run the statement. (The conditional form — `... DO UPDATE ... WHERE mi_safeguard_state.state IS DISTINCT FROM EXCLUDED.state`, as in `db.claim_safeguard_state_transition` — would be safe to re-run; the statements above are left exactly as handed to him.)
- **EXPECT (written BEFORE the deploy; BASELINE = prod read 2026-10-10 PT, `q1_toggles.out`):** `mi_safeguard_state` rows for `magna53_depth_exit`: **0 in both modes**; `mi_live_trades` stamped rows: **0 of 352 rows of any status** (`magna53` live 133, `magna53` paper 149, `9m_day2` paper 70); `magna53_smallcap` trades: **0 ever** (strategy row: phase `paper`, enabled, cap 5). **AFTER the deploy, BEFORE any row: the toggle-row count stays 0 and the stamped-row count stays 0** (new trade rows may appear; none is stamped) — no stamp, no new audit event, no change to any live or paper trade's exit rule. **AFTER Monday's two rows:** 2 rows `state='on'`; every NEW `magna53` live row (non-skip) stamped `depth`; every NEW `magna53_smallcap` paper row (non-skip) stamped `depth`; 9M and `magna53_lowcap` rows never. **UNINTENDED, watched with it:** a `magna53` row landing on the PAPER account while MAGNA53 is not phase `paper` (none expected; it would be stamped by the paper row, as before this change for any paper row); a lane opening-auction sale that EXPIRES on the paper broker — **[SUPERSEDED 2026-10-11 by ruling (c): the paper sale is now a DAY market order; a paper expiry is an anomaly, not the expected outcome — the live EXPECT is in the 2026-10-11 entry]** was **EXPECTED, not merely watched** (corrected in the 2026-10-10 review: this line first said "REJECTED … only KO is [opg-tested on paper]", which misread the evidence): the only opg sale ever sent on the paper account, PEP 3 sh queued Thu 10-08 19:01 ET, EXPIRED Fri 10-09 09:30:57 ET with `filled_qty 0`, and KO's sale that filled (09:32:04, $87.74) was a DAY market order queued at 16:45, not opg (`scripts/probes/_1008/dayB_opg_order.out`; one `depth_open_sale_placed` ever in prod, `q2_opg_history.out`). The failure to expect is EXPIRED (`trade_stream` §3 restore), not REJECTED (the inline restore in `execute_depth_open_sale`). **Pre-registered meaning of an expired lane sale:** the depth stop is restored (pointer reason `cancel_or_reject_restored`), the position is HELD, the mark is already cleared, the row is re-decided at the next 16:45 close; 3 pages per cycle (16:45 'closed below its trailing line', 19:01 'Closing order placed (opening auction)', ~09:31 'Close order EXPIRED … Stop re-placed'), repeating each day the close stays below the line; the lane's paper exit then DIVERGES from live MAGNA53 (paper exits only on the ADR20 stop or a close back above the line). A REJECTED sale restores the stop inline and pages once. The paper row no longer waits (ruled (c)); a first lane close-below sale that DOES fill puts a paper loss into the paper 2% / circuit-breaker counters (ruled-accepted for MAGNA53).
- **DONE-WHEN:** the first NEW `magna53_smallcap` paper row created after the paper row's `updated_at` (skips excluded) shows `exit_rule='depth'` — read from `mi_live_trades` by the query below; that proves the stamp. **No calendar close** — the lane fills ~1 a month, so a quiet fortnight is not evidence (the same rule as the 2-share +8R entry). The lane's first close-below event, when it comes, is read against `exit_discipline.md` 2026-10-01's EXPECT with the paper prefix — except that a paper EXPIRY of the auction sale is the pre-registered outcome above (a fact about paper's opening auction, not a stamp failure and not evidence on the rule).
- **WOULD-FAIL-IF:** (positive check — the broken system is SILENT, so silence proves nothing) a `magna53_smallcap` / `paper` row with `skip_reason IS NULL` and `created_at` after the paper toggle row's `updated_at` has `exit_rule IS NULL` — exactly what the old code writes; or ANY stamped row exists before the paper/live rows do (`count(*) FILTER (WHERE exit_rule IS NOT NULL)` ≠ 0 between deploy and Monday); or a `9m_day2` / `magna53_lowcap` row is stamped; or a live `magna53` row is stamped after only the paper row was set; or, after a lane auction sale EXPIRES, the row has NO live stop at the broker by 09:35 ET (the 10-09 PEP gap — fixed 10-10 — is back: the restore, not the vehicle, failed).
- **VERIFY-LIVE:** (1) **same weekend, after the execution deploy, no market and no row needed:** `docker exec -i apollo-execution python - < scripts/probes/_wk1010_depth_paper/dryrun_stamp.py` must print `DRYRUN PASS` (12 cases over a fabricated in-memory toggle table: real `resolve_exit_rule_stamp` + real toggle read, only `db.get_safeguard_state` faked; on the old image it prints `DRYRUN FAIL`), plus `docker exec apollo-execution python -c "from agents.market_intelligence.broker.order_manager import _DEPTH_EXIT_STRATEGIES as s; print(sorted(s))"` → `['magna53', 'magna53_smallcap']` (old image: ImportError). (2) **after the deploy, before Monday:** `SELECT * FROM mi_safeguard_state WHERE safeguard='magna53_depth_exit'` → 0 rows; `SELECT signal_type, account_mode, count(*), count(*) FILTER (WHERE exit_rule IS NOT NULL) FROM mi_live_trades GROUP BY 1,2` → the stamped column all 0. (3) **event-gated, after Monday's rows:** `SELECT id, ticker, signal_type, account_mode, status, skip_reason, exit_rule, created_at FROM mi_live_trades WHERE signal_type='magna53_smallcap' AND skip_reason IS NULL AND created_at > (SELECT updated_at FROM mi_safeguard_state WHERE safeguard='magna53_depth_exit' AND account_mode='paper') ORDER BY id` → the first row shows `exit_rule='depth'`.
- **Deploy scope:** `order_manager.py`, `entry_pipeline.py` and `db.py` (a comment) are `broker/` / execution-loaded (`scripts/exec_loaded_modules.txt`) → `bash scripts/deploy.sh both` THEN `bash scripts/deploy.sh execution`; `scripts/live_rules.py` is not execution-loaded (rides the build). Diff the running image against origin/main first — a deploy ships the BRANCH. Weekend = unrestricted windows (avoid the Sun 02:00 / 08:00 / 08:45 / 19:00 / 19:30 ET jobs); the change is inert, so it may also go in Monday's 12:00–13:00 ET window **before** the two statements — the order that matters is deploy FIRST, rows second (rows set against the OLD image would stamp live MAGNA53 and silently leave the lane unstamped).

### 2026-10-10 — the +8R profit-take on a 2-SHARE position sells 1 share (OPERATOR-SIGNED "go with rec"; SINGLE-CASE-TRIGGERED — no backtest possible at N≥10; DEPLOYED 2026-10-10)

- **Trigger:** VICR (trade 400, filled 09-17, ONE share) traded through its +8R price and the profit-take could not sell: a third of 1 share is `int(1 // 3)` = 0, so the poll recorded `too_small_to_split` and moved on (`docs/analysis/559_era_recut_2026-10-10.md`, branch `wk1010/559-recut`: the +8R rung is physically unreachable on most of this book — planned risk of $12–25 buys 1–3 shares). SEI (trade 396, 2 shares) is the same arithmetic. The skip is only a returned dict + an INFO log line; it was never written to `mi_audit_log`, so the miss left no row.
- **His sign-off (2026-10-10):** the recommendation put to him was *"when a third rounds to zero but 2 or more shares are held → sell 1 share; when 1 share is held → sell nothing; the trailing stop / breakeven handles it (unchanged); everything else (3+ shares → `int(remaining // 3)`) is unchanged"*. His answer: **"go with rec"**. This entry implements exactly that and nothing more.
- **What changed (sizing ONLY — level, breakeven arm, trail, stops and every order shape untouched):**

  | shares held | before | after |
  |---|---|---|
  | 0 / 1 | sells nothing | sells nothing (unchanged — the 1-share carve-out is his) |
  | 2 | sells nothing | **sells 1** |
  | 3 / 4 / 5 | 1 | 1 |
  | 6 | 2 | 2 |
  | 7+ | `int(remaining // 3)` | unchanged |

  Code: `order_manager.plus8r_partial_shares(remaining)` (the rule, pure) and `order_manager.profit_take_shares(remaining, signal_type)` (applies it to `_PLUS8R_PARTIAL_SIGNAL_TYPES` = `magna53`, `magna53_smallcap`; every other strategy keeps `int(remaining // 3)` — the poll serves ALL strategies at the global +2R and the signed rule names MAGNA53's profit-take; today no other strategy holds a position). `scan_profit_triggers` calls it once; nothing else sizes this third.
- **Population (DERIVED by grepping every `// 3`, `/ 3`, `1/3`, `third` in `agents/ core/ shared/ channels/ scripts/`, then reading each hit — not hand-listed):**

  | site | role | changes? |
  |---|---|---|
  | `order_manager.py:9749` `scan_profit_triggers` | the ONE live sizer of the +8R third | **YES** — `profit_take_shares(...)` |
  | `order_manager.py:3196` `execute_partial_exit` (market, resting-limit `place_limit_sell` :4031, OCO `place_oco_sell` :4025) | takes `shares` from its caller; never sizes. Resting mode, the OCO carve-out and the breakeven replace all inherit the poll's count | no (one sizer covers all three order shapes) |
  | `trade_stream.py` OCO/stop restores, `alpaca_client.py` | carry the resting qty forward; never recompute a third | no |
  | `exit_logic.py:416` day-3/5 ladder partial | stands down while `PROFIT_TRIGGER_R` is set (`live_tracker` `skip_partial_decision`); not the +8R third | no (ruling: everything else unchanged) |
  | `agent.py:3423` `/partialnow` | operator-attended manual 1/3; still refuses a 2-share position | no — his call, see Known limitations |
  | `scripts/ep_replay.py:872` `take_partial` | the replay walker; integer-share walks of real positions (`validate`, `current`) | **YES** — `plus8r_partial_shares` via new `RuleSet.partial_min_one_share` (default False; ON in `era_d`/`current` and in `ruleset_as_of` from `ep_replay.PARTIAL_MIN_ONE_SHARE_FROM` = Mon 2026-10-12, the first acting session) so every earlier era replays byte-identically (OKTA 08-27: 2 shares past its +2R rung, live sold nothing) |
  | `live_fill_counterfactuals.py:498`, `backtester/engine.py:275` | one FRACTIONAL unit (R and pct are size-free by declared deviation 3) / the retired 9M ladder | no — nothing to round; frozen era |
  | `scripts/_partial_exit_paper_validation.py`, `integration_test_partial_exit.py` | fixed fixture quantities (2 of 6) | no |
  | `scripts/live_rules.py:1101` | the OPEN-ritual acting-rules text | text only — now states the 2-share rule, behind code fingerprints (call site, rule, strategy set) so a silent revert reads ABSENT at the OPEN ritual; names the small-cap lane |

- **Evidence — THIN, stated plainly (prod read-only, `scripts/probes/_wk1010_plus8r/q2_strategies_fills.sql` → `.out`):**
  - 62 filled MAGNA53-family trades ever (37 live, 25 paper; none yet on `magna53_smallcap`). **Held exactly 2 shares: 4, all live** (WDFC 07-10, THC 07-24, OKTA 08-27, SEI 09-08); **held 1: 3, all live** (FTNT 07-30, VICR 09-17, HUM 10-09, still open); **no paper position ever held 1 or 2** (smallest is 22). So the population the new branch acts on is 4 of 37 live fills.
  - **Reached the +8R price (ORB-R frame): 0 of those 4 two-share positions** (best: OKTA at +5.1R, high 212.50 vs target 237.31). The ONE 1-or-2-share position that reached it is **VICR — a 1-share position, the branch this change leaves UNCHANGED.** So: **N = 0 historical opportunities for the new branch to act; N = 1 (VICR) for the branch that stays a no-op.** This change does NOT fix VICR — it would still have sold nothing — and the entry must not be read as if it did.
  - Era D (fills since 09-08): 8 fills, 3 held 1 or 2 shares (SEI 2, VICR 1, HUM 1); 2 reached +8R (KOD 5 shares → sold 1; VICR). `profit_trigger_fired` since 09-06: 1 (KOD). `too_small_to_split` rows in `mi_audit_log`: **0 — by instrumentation, not by occurrence** (the action is never written; the only trace is the scheduler's INFO line, and the container logs reach back just 4 hours — to this morning's deploy — so they say nothing about VICR's 09-17 skip; that one occurrence is known only from the recut analysis).
  - What IS proven live: a 1-share sale through the real order path. KOD (trade 404, 09-28) sold 1 share via `execute_partial_exit` (`partial_exit_committed … sold 1 @$85.12, remaining 4`), so a 1-share order and its reduced stop place at the broker; the only new thing here is the sizer choosing 1 instead of 0 on a 2-share position.
  - **Single-case-tune (CHANGE_PROCESS r2): the trigger is one stock (VICR), a 1-share case this rule does not touch. No backtest is possible at N≥10** — the arithmetic is deterministic and there are no historical events to count. He signed on that basis.
- **Anticipated effect:** a MAGNA53 / small-cap-lane position holding exactly 2 shares that first trades +8R banks 1 share at the target (resting limit at the target + breakeven protection, as every +8R partial) instead of nothing; the other share rides the trail. A 2-share position then banks HALF at +8R — a larger fraction than any 3+ position's third (33% at 3, 20% at 5) — the signed trade-off. Frequency from the history: 4 two-share fills in ~3 months live, 0 reaching +8R → expect 0–1 events a quarter; the ordinary first weeks show NO event. 3+ share positions: byte-identical at the poll (the one way a 3-share position can also reach the new 2-share branch — its first sale's OCO exits at its own stop and the 2 left are re-sized — is Known limitation 7).
- **Reversion-flag:** REFINEMENT of 2026-08-01 (#508, the profit-take's `int(remaining // 3)` sizing) and 2026-09-06 (the +8R rung). Same direction (harvest the rung), not a reversal. No toggle exists or was added (sizing arithmetic, like the original); revert = revert this commit + deploy `both` then `execution`.
- **Status:** shipped, awaiting field validation — deployed Sat 2026-10-10 (`both`, then `execution`; the sizer runs in apollo-execution). Field validation is event-gated (below); because the paper lane shares the code there is no paper-first stage (CHANGE_PROCESS r5) — signed outright. **Owning task: #698** (PLAN.md) — no second task is filed for this change; at the deploy #698 flips to `deployed` and carries the EXPECT / WOULD-FAIL-IF / VERIFY-LIVE below. ⚠ **Date pin (a hard condition of the deploy):** the replay switch `scripts/ep_replay.py::PARTIAL_MIN_ONE_SHARE_FROM` = Mon 2026-10-12, the first acting session of a weekend deploy, pinned by `tests/test_ep_replay.py::test_the_two_share_switch_date_is_the_first_acting_session`. If the deploy lands after the Mon 10-12 open, move the constant and the test pin together in the deploy commit — a slip fails loudly, it does not drift.
- **Known limitations:**
  1. **VICR is not helped** (1 share → nothing, by his carve-out). A 1-share +8R reach remains an unrecorded no-op: `too_small_to_split` is still not written to `mi_audit_log` (HUM, open at 1 share, would be invisible apart from the scheduler's INFO line). Scope: not changed here.
  2. **N = 0 events** for the new branch; the rule has never run on a real position.
  3. **Scope is the strategy, not the rung:** `magna53`/`magna53_smallcap` size by the rule at WHATEVER level their `profit_trigger_r` row carries; NULLing the row (back to the global +2R) would apply the 2-share rule at +2R. Other strategies keep the plain third.
  4. `/partialnow` (`agent.py:3423`) still refuses a 2-share position — operator-attended, not the +8R poll; left as-is, his call.
  5. After the partial the remaining share sits behind the breakeven stop while the sold share rests as its own 1-share OCO — two 1-share orders; the trail governs the runner as for any partial.
  6. The replay walkers: `ep_replay` follows (date-gated); the #482 counterfactual lanes walk one fractional unit, so they neither show nor need the rule; `rule_eras.exit_rules_as_of` deliberately does not carry it (no stored row changes meaning).
  7. **A 3-share position can sell a SECOND share after its OCO third exits at its own stop** (found in review 2026-10-10; inside the ruling's literal words — 2+ held, a third rounds to 0 — so it is built, not blocked). `finalize_stop_fill` (`order_manager.py` ~6254–6268) decrements `remaining_shares` when the OCO's stop leg fills but never sets `partial_taken`; the OCO parent going terminal clears `execute_partial_exit`'s pending-exit dedup (`trade_stream.py` ~2340 marks the parent's `mi_live_orders` row `cancelled`/`canceled` — both in `PENDING_EXIT_TERMINAL_STATUSES` — then `_handle_oco_parent_cancel` world A returns with no restore and no `partial_taken` write); `scan_profit_triggers` selects on `partial_taken = FALSE` and tests `MAX(high)` since `filled_at`, which stays past the target. So 3 shares → sell 1 (OCO) → the OCO's own stop fills → 2 left → the next 5-minute poll sizes `profit_take_shares(2)` = 1 (prior code: 0) → a second 1-share OCO. The same re-fire already existed from 4 shares up (`4 // 3` = 1). Narrow trigger: the third's own stop must fill while the stop on the other shares does not — both sit at breakeven unless the +3R breakeven arm or the Step-2b breakeven replace was not applied. Changing it (e.g. setting `partial_taken` when the third exits at its own stop) is a separate sell-discipline call for him — NOT made here.
- **EXPECT (written before the deploy; BASELINE = today):** `mi_audit_log` `too_small_to_split` rows 0 (never written); `profit_trigger_fired` 1 since 09-06 (KOD, shares 1 of 5); 2-share +8R events 0 ever. AFTER: a 2-share +8R event shows `profit_trigger_fired` with `"shares": 1` + `partial_exit_started` `"sell 1 of 2 (new_remaining=1)"` (detail `full_remaining` 2) + `partial_exit_committed` `"sold 1 … remaining 1"`, `mi_live_trades.partial_taken = true, remaining_shares = 1`, a 1-share GTC OCO in `mi_live_orders` (`purpose='partial_exit'`, qty 1), Telegram *"Limit sell 1 of 2 sh @ $…"*; a 1-share reach: no row, as today; a 3+ share reach: unchanged (PENG, 10 shares, would sell 3). **ORDER-SHAPE BASELINE (read from prod 2026-10-10, `scripts/probes/_wk1010_plus8r/q7_toggles.out`):** `profit_take_resting_limit` and `profit_take_oco` are both `on` for live (since 2026-08-10 and 2026-08-17) and for paper, which is why the shape above is a resting limit plus a 1-share OCO. Re-read both rows before judging an event: if either is off the CORRECT shape is *"Market sell 1 of 2 sh"* with no OCO row, and only the order-shape-independent rows (`profit_trigger_fired` shares 1; `partial_exit_started` full_remaining 2 / new_remaining 1; committed remaining 1) discriminate. UNINTENDED, watched with it: any 2-share event selling 2 or placing a zero-quantity order; the remainder left without a stop; a 3+ share event whose count moved; a SECOND 1-share sale from a position that started at 3 shares (Known limitation 7).
- **DONE-WHEN:** (#698's own DoD) the first real 2-share position that reaches +8R is verified live — 1 share sold, 1 held, the action recorded — by reading its rows against the list above. **No calendar close:** the history gives 0–1 such events a quarter, so a quiet quarter is not evidence and closes nothing. Whether to bound the watch is his ruling on #698, not this entry's.
- **WOULD-FAIL-IF:** a 2-share MAGNA53 / small-cap position whose in-hold high is at or above `entry + 8 × (entry − orb_low)` leaves NO `profit_trigger_fired` / `partial_exit_started` row at the next 5-minute poll, `partial_taken` stays false and `remaining_shares` stays 2 (the broken system's whole signature is silence — it returns `too_small_to_split` and writes nothing, so the check must be the POSITIVE rows, never their absence); or the sold count is not 1.
- **VERIFY-LIVE:** (1) **same-weekend, after the execution deploy, no market needed and no order possible:** `docker exec -i apollo-execution python - < scripts/probes/_wk1010_plus8r/dryrun_two_share.py` drives the REAL `scan_profit_triggers` over fabricated in-memory positions of 1–6 shares for `magna53`, `magna53_smallcap` and `9m_day2` (the money action replaced by a recorder, every broker order function made to raise, no DB opened) and must print `DRYRUN PASS` (2 → 1 sold, 1 → 0, 3+ unchanged, other strategy unchanged); on the old code it prints `DRYRUN FAIL`, or errors if the container was never refreshed. Plus the one-liner `docker exec apollo-execution python -c "from agents.market_intelligence.broker.order_manager import plus8r_partial_shares as f; print([f(n) for n in range(7)])"` → `[0, 0, 1, 1, 1, 1, 2]`. (2) **event-gated:** the rows listed under EXPECT, read for the first 2-share +8R event. HUM (1 share, open) reaching +8R is a no-op under the rule and NOT a verify event; PENG (10 shares) reaching it would confirm the unchanged 3+ arm (3 sold).
- **Deploy scope:** `order_manager.py` is `broker/` → routed to market-agent AND execution (`scripts/exec_loaded_modules.txt`; the `track_position_extremes` job that runs the poll is EXECUTION_OWNED, so the running sizer is `apollo-execution`): `bash scripts/deploy.sh both` THEN `bash scripts/deploy.sh execution`. `rule_eras.py`, `scripts/ep_replay.py`, `scripts/live_rules.py` are not execution-loaded (ride the `both` build). Weekend = unrestricted windows; avoid the Sun 02:00 / 08:00 / 08:45 / 19:00 / 19:30 ET jobs. Tests: `tests/test_545_per_strategy_exit_levels.py` (poll sells 1 of 2; 1 share still `too_small_to_split`; 3+ unchanged; paper lane; other strategy unchanged; announcement text), `tests/test_ep_replay.py` (integer walk, date gate), `tests/test_partial_exit_message_merge_567.py` (a 1-of-2 request places a 1-share OCO and says "1 of 2") — 10 of the new tests fail on the prior code.

### 2026-10-10 — #692: the headline deal scan ALSO reads Benzinga via Alpaca news — a second SOURCE, the decision rule untouched (DEPLOYED 2026-10-10; pulled forward from the Sun 10-11 slot; the candidate-keyword fork RULED 10-10 'Ok to recs' — seven deal-wire phrases added, paid check run, list put to him)

- **Authority:** his *"Yes, yet to find new source for benzinga without addition spend"* (2026-10-06). The Alpaca feed is the one the EP grader already reads (`collector.get_alpaca_news`, part of the existing data plan, $0 extra). **Built Sat 10-10 (pulled forward from the Sun 10-11 build slot); awaiting its deploy** (`deploy.sh both` + execution is the next step).
- **Why:** Polygon's news stopped carrying Benzinga between 06-17 and 06-23 (88 Benzinga articles on 05-14, 72 on 06-17, 0 on 06-23 / 07-15 / 09-10 / 10-02; `scripts/probes/_1006/polygon_benzinga_check.py`). `ma_filter.headline_deal_scan` read ONLY Polygon, so the flag, coil and low-cap boards (their only deal source) and the EP path's second source saw no Benzinga deal headline for ~4 months.
- **What changed (code: `agents/market_intelligence/ma_filter.py`):**
  - `headline_deal_scan` fetches Polygon AND Alpaca news concurrently, reshapes the Alpaca items onto the Polygon item shape (`_alpaca_to_scan_items`: summary → description, `created_at` → `…Z`, no insights, `news_source = "alpaca"`) and merges (`_merge_headline_sources`). Everything after the merge — candidate pick, memo, daily budget, ORB-window skip, `ask_deal_question`, `_headline_acts`, `deal_pins_price`, the price layer — is the SAME code.
  - **Dedupe:** identical headlines only (casefolded, whitespace-collapsed title); the Polygon copy is kept (it carries `insights`) and `news_sources` records both feeds. No fuzzy matching.
  - **Alpaca candidate rule (the #88 bleed guard, rebuilt from the feed's own data):** a title keyword → candidate, as for Polygon; a summary keyword → candidate ONLY when `collector.is_primary_subject_news` says the article is about THIS ticker (single-symbol-tagged, or the title names the ticker / company, and not a roundup) — `match_path = description+symbols`. Alpaca items never write a `polygon_news_insights_missing` row. The keyword list `_MNA_KEYWORDS` is UNCHANGED.
  - **Cap per feed:** the 3 newest Polygon candidates (exactly today's set) plus up to 3 Alpaca-only candidates, so the second feed can only ADD questions. (The first design shared one cap of 3; the replay found one of 22 acting ticker-days — PYPL 07-28 — would have lost its acting Polygon headline to newer Alpaca candidates; fixed before shipping.)
  - **Source tag (what the log shows):** every hit / release / unanswered row now carries `news_source` (`polygon` | `alpaca`) and `news_sources`; an Alpaca-sourced HIT reads `source = alpaca_headline_model` (fired summary `TICKER via alpaca_headline_model (detector)`) beside Polygon's `polygon_headline_model`; a headline in both feeds is tagged Polygon.
  - **Toggle `mna_headline_alpaca_source`** (env `MNA_HEADLINE_ALPACA_SOURCE`, default ON = his yes; flip with a `mi_safeguard_state` row, no redeploy). Every Alpaca failure (toggle off, no credentials, API error, 10 s timeout) returns `[]` = exactly today's Polygon-only scan.
- **Decision rule: UNCHANGED** (is THIS ticker the TARGET of a SIGNED price-fixing deal — the 10-02 ruling, the 10-03 price layer, ruling 7 and ruling 4 all as built). Tests: `tests/test_alpaca_headline_source_692.py` (19; 11 failed on the prior code, `scripts/probes/_692_alpaca/tests_before_fix.txt`; the 3 cap tests were written failing first) + the harness `scripts/probes/_284_mna_acquirer_backtest.py` gained `Case.alpaca_articles`.
- **$0 replay (EXPECT, run before shipping; capture `scripts/probes/_692_alpaca/`):** one pull (`pull_news.py`, in `apollo-market`, read-only) of Polygon + Alpaca raw news for the 151 replayed M&A ticker-days (58 on/before 06-17, 93 after) plus 80 weekly windows for ARX, BWIN, CBZ, DV, ITGR; candidate selection re-run offline with the REAL functions (`analyze.py`, `keyword_gap.py`). **Could NOT be replayed at $0: the model's answer on any Alpaca candidate** (so no BLOCK/PASS count for the added candidates and no "new false block" number) — only reused where the same headline already had a stored answer; the replay used the scan's 14-day lookback (not the scheduler's 21) and 7-day windows for the weekly pulls; the 151 ticker-days are days the OLD filter already fired on, so every addition count below is a LOWER bound (a day the old filter never fired on is not in the population); and a summary-only match depends on the live company-name lookup, which the offline replay ran without (`company_name=None`) — those matches can differ live.
  - *Coverage, Benzinga era (on/before 06-17):* 15 candidate articles came from Polygon's Benzinga on 11 of 58 ticker-days; the SAME headline is a candidate from Alpaca for 5 of the 15. The 10 misses: 6 are market wraps / roundups / "Deal Dispatch" lists / non-deal stories (FRMI, MGM, OLN, PZZA, QURE, SUNE "Clean Energy Stocks Are Trending"), 1 is the NextEra–Dominion talks story (D 05-18; Alpaca has no such item), 3 are real deal press releases that Alpaca carries under a DIFFERENT wire headline the keyword list does not match — **SUNE 06-08** (Polygon: "…Enter Definitive Merger Agreement"; Alpaca: "SUNation To Merge With Suniva…"), MYRG 05-27 (buyer; "Inks Agreement To Acquire"), CGCT 05-29 (SPAC; "Green-Light Business Combination"). **So, with the keyword list unchanged, the Benzinga-era nominations are NOT all recovered — SUNE (his labelled true positive) would not be nominated by the Alpaca feed.**
  - *Additions, 06-18 → 10-02 (Polygon carries no Benzinga):* 93 ticker-days; Polygon alone gives 40 candidates; Alpaca ADDS 45 (headline not in Polygon) on 30 ticker-days — real deal titles for ATKR, BOW, HZO (to be acquired), UTZ, WEAV, RNW, ARX, FBRX, SYNA, INMD, EPC, LION, PYPL and also his labelled-wrong names (LCID ×4, RGTI, SWKS ×2 — the model must still answer buyer / none for these; not replayed). Of 22 ticker-days with a stored acting Polygon headline, **2 lose it** once the seven phrases are in (PYPL 07-15 and PYPL 07-28: the older acting Polygon headline is displaced from the Polygon cap of three by newer PayPal articles that only a new phrase matches — Alpaca candidates alone displace none, the per-feed cap holds). **The 9 Polygon-side candidates the phrases add (57 → 66 unique ticker-headlines over the 151 ticker-days, incl. ROKU, CMCSA, PYPL ×2, NUVL ×2, ATAI, EL, IMAX — all summary-only matches) were NOT in the paid check;** they are listed unasked at the end of `paid_check_list_2026-10-10.md` (`polygon_phrase_adds.py`).
  - *The five names the 10-05 board rejected as pinned buyouts (06-19 → 10-09):* Polygon-only candidates = none (only Halper Sadeh law-firm notices, which are skipped); with Alpaca: ARX 2 title candidates (08-13, Thoma Bravo), BWIN 1 (09-14, "To Be Taken Private"), ITGR 1 (08-03, "To Be Acquired By KKR") = **Alpaca carries a candidate deal headline for 3 of the 5** (model answer not replayed); DV only by an indirect headline (08-06 "suspending earnings calls", keyword `merger`) — the real "Nielsen … Deal To Acquire DoubleVerify" headline is not a candidate; CBZ 0 ("Grant Thornton To Acquire CBIZ … Per Share In Cash" is not a candidate).
  - *The fork found (put to him; RULED 10-10 — see the next bullet):* Benzinga's wire headline for most real deals is "X **To Acquire** Y For $N Per Share In Cash" / "…To Merge With…" / "…Business Combination" — none in `_MNA_KEYWORDS` (bare "acquire" was removed 2026-05-13 for direction-blindness; the model now answers direction). Measured at $0 on the Alpaca titles of the 151 cells (826 distinct): 46 are candidates today; adding the phrases `to merge` / `merge with` / `business combination` / `agreement to acquire` / `to acquire` / `agrees to buy` / `inks agreement` adds 35, including real targets ACVA, APGE, ATAI, CRNX, DV, FBRX, IRDM, NUVL, SAFT, TECH, VREX, SUNE and buyers CHYM, FWDI, HLMN, MAIR (labelled wrongly blocked earlier — the model's role answer must clear them). **Rec: widen, then ask the model on those 35 (~35 calls, well under $1) and bring him the released / blocked list before deploy.** Without it the measured recovery is 5 of 15 same-headline Benzinga candidates and 3 of the 5 board-rejected names.
- **RULED 2026-10-10 (his *"Ok to recs"*) and BUILT — the seven deal-wire phrases widen CANDIDATE SELECTION only:** `to merge`, `merge with`, `business combination`, `agreement to acquire`, `to acquire`, `agrees to buy`, `inks agreement` (`ma_filter._MNA_DEAL_WIRE_PHRASES`, appended after the original entries so an old match keeps its old keyword). ⚠ **Design deviation, on purpose:** they live in their OWN tuple (`_MNA_CANDIDATE_KEYWORDS = _MNA_KEYWORDS + phrases` feeds `matches_mna_keywords` / candidate selection) and the `mna_filter_released` comparator (`matches_mna_in_any`, "the pre-#692 rule would have blocked") keeps reading the ORIGINAL list — added to `_MNA_KEYWORDS` itself, a buyer's text 'proposal to acquire' (FWDI) was logged as an old-rule block it never was (`test_a_grader_answered_deal_with_no_old_rule_signal_is_released_for_review` caught it). **Count reconciliation:** the 35 above was measured with EIGHT phrases (the probe also had `merges with`, which matched only a 'Deal Dispatch' roundup) and deduped by headline across tickers; the seven ruled phrases add **34 distinct headlines** = 35 ticker-headline title rows + 6 summary matches = **41 unique (ticker, headline) asks** (`scripts/probes/_692_alpaca/phrase_set.py`). The phrases also widen the POLYGON candidate pick (same list), not only Alpaca.
- **Review fixes, same commit (10-10):** (1) the candidates are newest-first BY PUBLISH TIME ACROSS BOTH FEEDS before the per-feed cap — `_candidate_articles` already sorted the merged list that way (the first-draft claim that the merge left them feed-ordered was wrong); `test_the_newest_acting_headline_wins_across_both_feeds` is a guard on that order, not a fix, and the extra sort first added in `headline_deal_scan` was redundant and is removed; (2) the comparator tags the feed: a Polygon headline keeps `headline_keyword` (counts in `old_rule_would_block`), an Alpaca headline writes `headline_keyword_alpaca` and does NOT count as an old-rule block — the pre-#692 rule never read Alpaca (`test_an_alpaca_only_release_is_tagged_alpaca_and_is_not_an_old_rule_block`); (3) the wording corrections in the replay bullet above; (4) 10-10 second review: a POLYGON headline matched ONLY by a new deal-wire phrase no longer reads "old rule would have blocked" — it writes `headline_keyword_dealwire` in `old_reasons`, outside `old_rule` / `old_rule_would_block`, like `headline_keyword_alpaca` (`test_a_polygon_deal_wire_only_release_is_not_an_old_rule_block`); `headline_keyword` now needs the answered headline's `matched_keyword` to be in the ORIGINAL list; (5) a deal-wire phrase must start at a word boundary, so "emerge with" no longer matches "merge with" (`test_merge_with_is_a_word_not_a_substring_of_emerge_with`).
- **The ONE paid check (10-10, `scripts/probes/_692_alpaca/paid_check.py`; list `paid_check_list_2026-10-10.md`, raw answers `paid_check_2026-10-10.jsonl`):** 88 unique (ticker, headline) = the 47 the ORIGINAL keywords nominate from Alpaca + the 41 the phrases add; the model `claude-sonnet-5-5` (`GROUNDED_GRADE_MODEL`), the production prompt and tool through `ask_deal_question`, no table written (the spend-log write stubbed). Estimate $0.34, actual $0.3369 (118,873 in / 9,919 out tokens). Result: **49 BLOCK (= 45 targets + 4 signed shells: CGCT, NXTC ×2, SUNE), 28 RELEASE, 11 NO DEAL, 0 unanswered**; of his labelled buyers (FWDI, CHYM, SWKS; JBS has no headline in the set) **0 of 7 headlines blocked**; of the names he called real buyouts, ACVA, SUNE, HZO, RNW, UTZ, DV, SYNA blocked and CLRO's headline was answered buyer (released). BLOCK is the pre-market verdict only — at 09:35 the open-window price can still release a name that moves. The list awaits his role labels before deploy.
- **EXPECT (pre-registered, for the deploy):** BASELINE = today (Polygon-only, no Benzinga since mid-June; no `alpaca_headline_model` row can exist yet because the source did not exist). After deploy, on a market day: fired / released / unanswered rows carry `news_source`; `mna_filter_fired … via alpaca_headline_model` appears for an Alpaca-only nominated TARGET (a signed/proposed target headline — e.g. an "X To Be Acquired" wire), beside any `polygon_headline_model` rows; a headline in both feeds produces ONE row (Polygon-tagged). UNINTENDED, watched together: `mna_headline_cap_hit` rows (budget 400/day; Alpaca adds questions — expect ≤ the old count + the Alpaca-only candidates, a few a day), `mna_headline_unanswered` with `why=error` > 2 a week, `mna_filter_fired … via alpaca_headline_model` on a name he would label a buyer / no deal (= a model error on a wire headline) — and the same for a block nominated by a deal-wire PHRASE (`matched_keyword` in `_MNA_DEAL_WIRE_PHRASES`) on a name he labels buyer / no deal, from EITHER feed (the paid check asked no Polygon-side phrase headline); the extra model questions per day the phrases + Alpaca add (paid check: 88 Alpaca headlines over 151 ticker-days ≈ 0.6 per ticker-day, plus 9 Polygon-side; read `mna_headline_cap_hit` and the daily spend against the 400/day budget), Alpaca 429s in the log (`Alpaca headline read failed`; fail-open to Polygon-only). **DONE-WHEN:** one live week with Alpaca-sourced nominations logged beside Polygon's, every Alpaca-sourced block reviewed against his role labels. **WOULD-FAIL-IF:** a week of trading days with ZERO rows tagged `news_source = alpaca` in any `mna_filter_fired` / `mna_filter_released` / `mna_headline_unanswered` row (the source is dead or the toggle is off) while Benzinga deal wires exist for names on the boards, or an Alpaca-sourced block on a name he labels a buyer.
- **Not done:** his read of the paid-check list (role labels on the 49 BLOCK / 28 RELEASE rows) and the live deploy; caching the Alpaca read (no memo — one call per ticker per scan, like Polygon; a 429 fails open to Polygon-only); the 9 unasked Polygon-side phrase candidates.

### 2026-10-10 — #624: the small-cap PAPER lane — names turned away only by the $500M floor are graded by the same score and traded on the PAPER account (OPERATOR-SIGNED "Ok to recs"; DEPLOYED 2026-10-10)

- **What changed:** see "Small-cap paper lane" above. MAGNA53's own criteria, score, tiers,
  alerts, stop, target, size and slots are unchanged — the live scan is byte-identical with the
  lane on / off / raising (`tests/test_624_lowcap_lane.py` + `tests/test_624_paper_lane.py`, the
  real `run_ep_scan` end to end with a lane name admitted).
- **Live-path edits, all approved or behaviour-preserving:** (a) the graded tail extracted into
  `_grade_admitted` (pure refactor; tripwire registry 17 continues → 14 + 3 returns); (b)
  `live_tracker` "already traded today" filtered by account (approved 10-10, RED test);
  (c) `submit_trade_entry` gains `require_account_mode` / `page_cap_plus_one` (defaults = today).
- **Amended later 2026-10-10 (his "Ok"):** the lane's exits now include the #687 DEPTH exit — a NEW lane row
  is stamped `depth` while the PAPER `magna53_depth_exit` toggle row is on. Change log entry at the top of this log.
- **Operator quote:** *"Ok to recs"* (2026-10-10) on the price/design page; his 10-06 spec
  *"Everything should be same as current EP setup except market cap, so we can piggy back on it"*.
- **Evidence:** none required for the lane itself (paper only, no live criterion moved); its
  tail rate is what it exists to measure. **Pending his confirmation:** lane cap 5, toggle
  `lowcap_paper_lane` default ON. **Decided for the lane:** no Telegram on alerts.
- **Reversion flag:** `lowcap_paper_lane` off (or `mi_strategies.enabled = false` on
  `magna53_smallcap`) stops grading and orders; the account filter in (b) has no flag (a bug fix).
- **Deploy scope:** `both` + `execution` — `ep_detector`, `db`, `live_tracker`, `entry_pipeline`,
  `order_manager`, `execution_client` are execution-loaded; the new `broker/lowcap_paper_entry.py`
  loads lazily on execution (re-run `preflight_exec_deploy_scope --emit` after deploy).

### 2026-10-10 — #694: the shortlist RANKING reads last night's volume on every tick, and pre-market dollar volume orders the names with no volume record (REFINEMENT of 2026-08-22 + BUG FIX; his option 2; DEPLOYED 2026-10-10)

**Trigger**: found 2026-10-05 (#694). `run_ep_scan()` is called with no date (`scheduler.py` ~1200,
`agent.py` ~783), so `prev_date` falls back to TODAY and `get_adv_map(prev_date)` reads
`mi_stock_scores` rows the RS run writes only at ~17:00. The lookup is empty ALL DAY, not only
pre-open. The 08-22 signed pre-score puts 45 of its 65 points on 20-day average dollar volume, so
with it empty every candidate scored 65 (in a theme) or 32.5 (not) and `shortlist_sort_key` broke
every tie A→Z. It bites only past 20 names: on 10-05 SDEV, STNE and TIMB were cut at 09:20 for
GRML, INTR and PAGS (no alert lost; `scripts/probes/_1005/adv_verify_counterfactual.out`). His
2026-10-05 *"I want to test a few ideas for tie breaker before just selecting one"* → the $0 test
below; his 2026-10-08 *"seems like option 2 is the choice?"* → option 2.

**The change** (shortlist RANKING only; GRADING untouched):
1. `run_ep_scan` (through `ep_detector._last_night_adv_map`) resolves `db.latest_complete_score_date(conn, on_or_before=today-1, on_or_after=today-7)`
   and reads that date's `adv_20` map ONCE per tick, passed to the ranking as `last_night_adv`.
   `adv_map` (candidate build, liquidity gates, grading score) is NOT changed — a separate change
   he has not ruled. None / empty map / any error → today's ranking, one log line (fail-open).
2. `ep_shortlist_shadow.compute_shortlist_ranking(..., last_night_adv=)`: a candidate whose own
   `adv_source` is not real, and which the map has, gets `adv` = last night's `adv_20` (shares) and
   `adv_source='rs_prev_complete'` on its ranking ENTRY (the candidate dict is not touched), so the
   shadow row stores what acted. `rs_prev_complete` joins `_REAL_ADV_SOURCES`.
3. `ep_rubric.shortlist_sort_key(ticker, composite, adv_dollar, pm_dollar=None)` →
   `(-composite, -(adv_dollar or 0), -(pm_dollar or 0) if adv_dollar is None else 0, ticker)`:
   pre-market dollar volume (`today_volume × current_price`) orders ONLY the no-record names; a
   name WITH a record ignores it, so known-ADV order is exactly as before.

**Evidence**: `docs/analysis/694_tiebreaker_2026-10-08.md` (+ `scripts/probes/_694/`, Opus build, two
adversarial verifiers, one re-verify): 14 crowded pre-open mornings on record; on every one the
fixed score already puts all 5 in-pool real EPs above the tied group, so every tie-breaker keeps 5
of 5 (today's live order would cut UMC and SNOW). Alone, 20-day dollar volume ranks his real EPs
highest (87% of 257 same-morning pairs, n=10 real EPs; pre-market dollar volume 82%). Regression
replays (pinned in `tests/test_694_shortlist_last_night_volume.py` from `_694/dataset.csv`): 10-05 →
cuts SBS, PAGS, INTR, GRML, VIV (that tie sits among names WITH a record); 07-30 → cuts STGW, CMCO,
SMHI and keeps PN, SMTI, BOOM (the signed key alone, option 1, cuts the alphabetically last
three instead: SMHI, SMTI, STGW; today's empty-volume order cuts the alphabetical tail of the
whole board, PN included). The no-record group is growing
(score universe shrank ~3,900 → ~2,400 on 06-16; 10 of 25 on 10-05).

**Anticipated effect**: first weekday scan — shadow rows carry `adv_source='rs_prev_complete'` on
most rows and `rank_by_prescore` no longer follows A→Z within a score; graded set stays 20. On a
crowded morning a DIFFERENT 20 are graded (expected — record which). Alert volume should not move
(the score bar is unchanged). Unintended to watch: a scan error or the fail-open log line every tick
(`shortlist: no complete prior mi_stock_scores date…` on a day with a complete prior date = broken).

**Reversion-flag**: **REFINEMENT of the 2026-08-22 shortlist pre-score + a BUG FIX** (the lookup was
meant to be populated; it never was) — NOT a reversal. ⚠ No switch restores the pre-fix state:
`ep_shortlist_prescore` OFF returns to GAP ordering (the pre-08-22 order), NOT to today's A→Z.

**Status**: shipped, awaiting field validation — deployed Sat 2026-10-10. Sign-off: his option 2 on 2026-10-08. Deployed
as `market-agent` then `execution` (the scan runs on the market agent; `ep_detector`,
`ep_rubric`, `db` are execution-loaded). Verify-live = the first weekday with more than 20 gap names
shows ranks ordered by volume, not A→Z.

**Known limitation — delayed pre-market volume**: the sort runs BEFORE the real-time volume swap
(`_apply_rt_volume`, in the grading loop), so `pm_dollar` uses the 15-minute-delayed snapshot volume
× the current price (set by the real-time overlay before the sort). The 694 test read the logged
`today_volume`, which is that delayed value only for names that were CUT (graded names log the
real-time value written after the sort), so no replay reproduces the no-record tie-break exactly. His option-2 text left "read real-time volume before the sort, or order on delayed" open;
this build picks DELAYED (no new data call). Also unchanged and named in the test doc: a real EP
trading under $50M a day scores 10/65 and ranks below a name with no record (32.5); none of the
three on record was on a crowded morning. The shadow row stores neither `today_volume` nor
`current_price`, so a replay from it alone reproduces everything except the no-record tie-break.

### 2026-10-03 (night) — #692b: ruling 2 REVERTED — `mna` is again the grade for a price-fixing buyout (S19 of the judge-eval corpus passes as authored); the grader adds `quality_if_no_deal`, and a name the 09:35 open window RELEASES is scored with that merit grade instead of `mna` (DEPLOYED — live since the 10-04 deploy; status corrected 2026-10-12)

**Trigger:** #692 deployed to main (`63484fbb`, the branch merged) and `deploy.sh both` exited 17
at gate `[5m/7]` (ADR 0030): the grade surface changed — ruling 2 had re-tied RULE 3 and the
judge's rule 6 so a buyout target was graded on merit, and corpus case **S19** (`mna_as_catalyst`,
HARD — a definitive all-cash buyout of the TARGET at $14.50, "stock pinned to the deal price")
requires the judge to grade it `mna`. Ruling 2 breaks S19 by design.

**His clarification (2026-10-03), verbatim:** *"the label doesn't kill it only if the M&a is
false"* — and *"Ok"* to this shape:
- REVERT ruling 2 in the grader RULE 3 and judge rule 6: `mna` is again the grade for a SIGNED
  target with cash / mixed / unknown consideration (a price-fixing buyout) and for a signed
  shell — S19 must pass as authored. The eval corpus is NOT edited.
- ADD a grader verdict field `quality_if_no_deal` (same enum as `quality`, placed with the
  verdict fields before any reason text): the catalyst's grade on its own merit as if the deal
  were not real.
- When the 09:35 open-window read RELEASES a news-blocked name (`pin_free` — the price says the
  deal is false), the name is scored with `quality_if_no_deal` instead of `mna`, for both the
  grader's grade and the judge's `mna` verdict on that name, so a PD-class stock can reach HIGH
  through the existing post-open path. A pinned (confirmed) name keeps `mna` and stays blocked.
  Pre-market nothing changes from the shipped timing rule (news blocks; no hold; ORB entry
  untouched).

**What changed (plain words).**
- *The grade means a price-fixing buyout again.* `ep_detector` RULE 3 and the `classify_catalyst`
  `quality` description carry the 10-02 wording (signed target paid cash / mixed / unknown, or a
  signed shell → `mna`); the judge's rule 6 is byte-identical to its 2026-08-27 text, so
  `RUBRIC_HASH` is back to `d65ac7f3` = the passing record. S19's payload carries no release
  flag, so the judge prompt it sees is unchanged.
- *A second verdict field.* `quality_if_no_deal` (enum `game_changer / strong / routine / mna`,
  required, after the deal fields and before `analysis`): "the grade this catalyst earns on its
  own merit under rules 1, 2, 4 and 5 AS IF the deal were not real; with no deal, repeat
  quality". Parsed into the grade sink and the grade cache (`CachedGrade.quality_if_no_deal`).
  `CATALYST_GRADE_PROMPT_VERSION` → `v4-2026-10-03-deal-fields-merit-if-no-deal` (the 10-02
  deal fields never bumped it; a grader-prompt change is a gate key by the 2026-06-11 directive).
- *The release re-scores.* `ma_filter.is_likely_ma` now returns `(False, {released_on_price:
  True, pin, answer, source})` on a `pin_free` release (every other pass stays `(False, None)`);
  `_post_grade_filters` hands it to the caller through `release_sink`; both call sites (the
  cached-grade re-filter at 09:35 and a fresh grade after 09:35) run
  `_apply_release_merit_grade`: `merit_grade_after_release('mna', quality_if_no_deal)` →
  the merit grade becomes the RAW grade, the lattice re-resolves the acting grade (one grade
  everywhere), the cache stores the merit grade + `mna_released_on_price` so every later tick
  and the judge see the same fact, and an `mna_release_merit_grade` row records from → to with
  the reading. Filters 2-3 (routine catalyst at a gap < 12%; the pm-shares floor with its R6
  carve-out) then run on THAT acting grade (`_grade_floor_filters`) — never on `mna`, which the
  score no longer reads (2026-10-03 review fix: before it, a merit-`routine` name at a 10-12% gap
  skipped the routine filter and a merit-`strong` name with thin pre-market shares was killed by
  the floor `mna` has no carve-out for, before its re-score). A re-poll re-grade replaces the
  cached `quality_if_no_deal` along with the deal answer. **FAIL SAFE (stated, his wording "stays 'mna' / blocked"):** a missing /
  out-of-vocabulary / `mna` `quality_if_no_deal` on a `mna`-graded release keeps the name
  BLOCKED — `_post_grade_filters` returns its skip reason and writes
  `mna_release_without_merit_grade` (once per name per day — the name stays uncleared, so
  later ticks land there again). (Keeping `mna` alone would not keep it out: a 0-catalyst
  name still scores 45 raw with a theme match against the 40 bar.)
- *The judge on a released name.* The payload carries `mna_price_released` (rendered as its own
  block OUTSIDE `_RUBRIC` — the hash is untouched — telling the judge the first five minutes
  traded freely and the deal is not what the market is trading); if the judge still answers
  `mna`, `_judge_grade_after_release` re-labels its grade with `quality_if_no_deal` (fail safe:
  no merit grade → the judge's `mna` stands). The judge's TIER is its own call and is not
  touched. A confirmed pin never reaches either path: the filter blocks it.
- *Unchanged:* the shipped timing rule (news blocks pre-market, no hold, 09:31 ORB entry
  untouched; the 09:35 read releases or confirms); the price-only arm; the flag / anticipation
  day window; rulings 4 and 5; the `/why` line.

**Evidence:** S19's shape through the production functions (`tests/test_mna_merit_grade_692b.py`)
— the grader prompt grades a signed all-cash target `mna` and asks the merit grade; the judge on
S19's own payload keeps `mna` (predicate `grade_is mna` passes) and renders no release block; a
released name's merit grade clears the raw HIGH bar where `mna` could not (`_score_ep`); a
confirmed pin keeps `mna`; the fail-safe keeps `mna` and writes its row. The 18 nominated replay
rows' `quality` / `quality_if_no_deal` under the new grader are HIS paid check
(`scripts/probes/_692/merit_grade_check.py`, read-only, abort above $1.50, ≈ $0.40 — not run here).

**Deploy sequence (the 2026-08-27 runbook, `docs/ops/runbook_2026-08-27_deploy_and_verify.md`):**
`deploy.sh market-agent` stops at `[5m/7]` exit 17 with the container already on the new image
(the grader prompt version is a gate key) → run the judge eval in the container, captured to a
file → regenerate the pass record FROM its RESULTS_JSON with
`scripts/evals/write_judge_pass_record.py <captured>` (new: copies every key, refuses a failing
run, carries `envelope` forward) → commit → `deploy.sh market-agent` + `deploy.sh execution`.

**PRE-REGISTERED (before any live data):**
- **EXPECT:** every grade row carries `quality_if_no_deal` (the grade sink; `mna_release_without_merit_grade`
  ≈ 0 a week — > 2 a week = the grader is not answering the field); every `pin_free` release of a
  `mna`-graded name has an `mna_release_merit_grade` row (from `mna`, to a merit grade) the same
  minute; the first such name whose merit grade and score clear alerts HIGH at 09:35–09:36 and
  enters post-open — the positive observable this change exists for (baseline: a released
  `mna` name never alerted); `ep_grade_decision` rows on released names show `judge_grade` ≠
  `mna` (the payload block or the re-label); S19-class names (signed cash targets, pinned)
  still grade `mna` and stay blocked (`mna_pin_confirmed`). Unintended, watched: a released
  name whose judge TIER is `none` (the judge disagrees with the merit grade) — counted; the
  `mna` share of grades unchanged from baseline on non-released names.
- **DONE-WHEN:** 20 trading days with every released name carrying a merit grade (or its
  fail-safe row), no S19-class name alerting, and his monthly review labelling each released
  name's merit grade reasonable.
- **WOULD-FAIL-IF:** a `pin_free` release of a `mna` name with neither `mna_release_merit_grade`
  nor `mna_release_without_merit_grade`; a released name alerting with acting grade `mna`; a
  pinned (confirmed) name whose grade is not `mna`; a grade row missing `quality_if_no_deal`.

**Reversion-flag:** REVERSAL of this day's ruling 2 (the shell-only grade), by his word — it
broke S19, the operator-signed corpus: a grade that cannot name a definitive all-cash buyout
`mna` fails the one hard misdirection class the judge exists to catch. The purpose ruling 2
served (a released target must not carry a 0-point grade) is kept by `quality_if_no_deal`.

**Tests:** `tests/test_mna_merit_grade_692b.py`; the RULE 3 drift test restored
(`test_rule_3_grades_a_price_fixing_buyout_mna_and_asks_the_merit_grade_too`); the tool-order
test includes the new field; the regrade script's NEW arm hash-pinned to what ran (it is a
record now); `tests/test_write_judge_pass_record.py`. Mutations: in the commit.

### 2026-10-03 — #692: the news NOMINATES, the PRICE DECIDES — pre-market the news blocks a nominated target, at 09:35 the open window can only RELEASE it; his four rulings ("Go with rec": RULE 3 re-tied, the price-only arm, NUVL / IRDM) and his timing ruling (no hold, the 09:31 ORB entry untouched) the same day (DEPLOYED — live since the 10-04 deploy; status corrected 2026-10-12)

**Status:** DEPLOYED 2026-10-03 (server eba92ff4; built on `692-mna-target-question`) — before
that ship prod had no `pin` key on any `mna_filter_fired` row, no
`why = news_blocked_price_unread`, no `pin_free` release and no `open_window_price_pin` source. THE LINE: it changes which EP / flag candidates are suppressed and what
grade a buyout target carries — it does NOT change when any alert fires or how the 09:31 ORB
entry works (his timing ruling below). The paid RULE 3 regrade has run ($0.89, on main); it
ships when he signs the deploy.

**HIS TIMING RULING (2026-10-03, later the same evening) — his words, verbatim:** *"we buy 1 min
orb break for EP, we shouldn't change how we enter stops for extraneous reasons"*, then *"Ok"* to
this shape:
- **BEFORE THE OPEN:** the news alone decides, as today — a signed OR proposed target (or a
  signed shell) is BLOCKED pre-market. **NO hold of any EP alert; the 09:31 ORB entry is
  untouched for every name.** (A proposed target is new to the pre-market block: the 10-02 rule
  passed it; HZO / RNW would have been bought on the first bar.)
- **AT 09:35:** the open-window price can only RELEASE a news-blocked name whose price moves
  freely (> 1.0%: PD, DSGN class) — never hold or delay one; a released name enters through the
  existing post-open path. A pinned one stays blocked.
- **PRICE-ONLY ARM** (gap ≥ 20% + window ≤ 0.5%, no deal in the news): applies only to names
  first evaluated AFTER 09:35 — no pre-market hold, so it will not catch the seven that alerted
  pre-market (TMHC, APGE, SAFT, FBRX 07-27, VREX, ARX, WEAV). **Accepted limit, his word:** a
  pinned stock rarely breaks its 1-min high; the 10:00 unfilled-cancel clears the rest.
- **Flag / anticipation / low-cap evening paths:** unchanged (day window ≤ 2.0%).
- **Rulings 2 (targets graded on merit; `mna` only for a signed shell) and 4 (NUVL / IRDM)
  stand.** The paid regrade ran today ($0.89, `scripts/probes/_692/regrade_rule3.*` on main):
  every signed target moved off `mna`; no target was graded `mna` under the new prompt; 2 of the
  30 ordinary grades flipped (ACN, SNPS — ACN flipped the other way on the 10-02 run: noise).

**What the timing ruling changed in the build (replaces the "hold" design of the earlier
entry):** `ma_filter.pin_verdict` — a nominated name with no reading / an unreadable window is a
plain BLOCK on the news (`why = news_blocked_price_unread`, the reading's state under `pin`);
readable → `pinned` (stays blocked) or `pin_free` (released, `mna_filter_released` row). The
`pending` state, the `mna_pin_pending` event, the EP caller's hold branch and the monthly
review's HELD section are gone; the fired row is written pre-market as today and a same-day
`pin_free` release is marked on it in the review ("RELEASED later that day"). The price-only
arm (`price_only_pin_verdict`) passes an unreadable window (`price_unread_no_hold`) and blocks
only a readable pinned one. The replay's live-rule copy (`live_verdict`) nominates a proposed
target. A 09:35 read can never block a name the news passed (`not_nominated` on every reading —
tested across the whole answer vocabulary and mutation-checked).

**DECISION TIMING for his 30 calls (the 25 earlier labels = 23 cases, + the five 10-03 calls),
every one re-checked under the new timing (`tests/test_mna_pin_check_692.py::TIMING`):**
- *Decided pre-market, PASS (the news passes; never re-read):* FWDI, CHYM, JBS, GPRK, CSR, SWKS,
  IOVA, VKTX, RGTI, MMED, FRMI, ONDS, UMAC, LCID, SOUN, LII, SCZM, WEN — 18.
- *Blocked pre-market on the news, RELEASED at 09:35 (price free):* PD (5.36%), DSGN (6.60%),
  IMAX (2.65%), WAY (5.70%) — 4; these enter through the post-open path.
- *Blocked pre-market on the news, 09:35 read confirms pinned:* ACVA (0.29%), HZO (0.15%), RNW
  (0.74%) — 3.
- *Signed shell, pre-market, news alone:* SUNE, CLRO — 2.
- *THR:* the 17:25 flag scan, day window 2.39% → PASS — 1.
- Ruling 4: NUVL blocked pre-market, confirmed pinned (0.11%); IRDM blocked pre-market on the
  headline, released at 09:35 (3.28%). Ruling 3's seven: PASS pre-market (no deal in the news),
  alerted, never re-read — the arm would block each only if first evaluated after 09:35.

**Offline replay under the timing ruling (`replay_pin.py --baseline replay_pin_2026-10-03_r2.jsonl
--tag r3` → `replay_pin_2026-10-03_r3.jsonl` + `_r3_summary.txt`, $0; two decision points per EP
row):** vs the r2 run **7 rows change — the seven revert BLOCK → PASS** (they passed pre-market
on the news, alerted and were never re-read: the accepted limit; the arm would catch all seven
if first evaluated post-open). Nothing else moves: his 5 calls 5/5, the 25 labels 25/25; 114
PASS / 37 BLOCK — the same totals as the first 10-03 run. Decided at: pre-market 89, pre-market
with the 09:35 read confirming 11, released at 09:35 8, the evening scan 32 (11 price-signature
rows carry no timing).

**HIS RULINGS (2026-10-03, later the same day) — relayed verbatim: *"Go with rec" — all four*:**
1. *"KEEP as built: a news-nominated EP name is held out of the alert until the 09:35 open-window
   read, then released or blocked."* → RESHAPED later the same evening by HIS TIMING RULING
   (above): no hold of any alert — the news BLOCKS a nominated name pre-market, the 09:35 read can
   only RELEASE it.
2. *"RE-TIE RULE 3 (his ruling — supersedes the letter of ruling 6): a buyout TARGET is graded on
   its own merits; the 'mna' grade is reserved for a signed reverse-merger SHELL only; the
   filter (news nominates, price decides) alone blocks targets."* → BUILT: `ep_detector` RULE 3
   + the `classify_catalyst` tool's `quality` description; the EP grade judge's rule 6
   (`ep_grade_judge.py` — it can demote a HIGH, so it had to carry the same rule); the lattice's
   `mna` passthrough and the allocator's `mna: 0.0` weight re-documented as a SHELL's (both
   values unchanged — a shell is blocked by the filter on news alone); the briefing label; the
   replay copy's RULE 3 (`replay_target_question.py`, test-pinned to the code); the drift test
   `test_rule_3_reserves_mna_for_a_signed_shell_and_grades_targets_on_merit`; `is_likely_ma`'s
   `mna_grade_without_pin` row now means "graded `mna` on fields that are not a signed shell"
   (a target graded `mna` = the prompt rule not holding). The paid grade-stability / regrade
   check is WRITTEN, not run (prod is his): `scripts/probes/_692/regrade_rule3.py` — see below.
3. *"ADD the price-only EP arm: on an EP gap day, a gap of 20% or more whose 09:30–09:34 open
   window trades within 0.5% blocks REGARDLESS of the news (catches TMHC, APGE, SAFT, FBRX 07-27,
   VREX, ARX, WEAV with 0 of the 47 proven-free gappers). Same decision-time hold as (1) (read at
   09:35). Its own audit source name. Named regression cases for the 7."* → BUILT:
   `ma_filter.price_only_pin_verdict` + `PRICE_ONLY_GAP_MIN_PCT = 20.0` /
   `PRICE_ONLY_PIN_MAX_PCT = 0.5`, source `open_window_price_pin`, EP scan only (it alone passes
   `gap_pct`); runs after the news arm when it did not block, reads the same open window once;
   an unreadable window PASSES — no hold (reshaped by his timing ruling, above: the arm acts
   only on names first evaluated after 09:35). The seven are operator-labelled harness cases
   (the arm blocks each when it reads a window); ATAI 07-16 (+32%, 0.99% — the closest free
   ≥ 20% gapper) and VKTX 09-22 (+23%, 3.38%) are the pass-side cases.
   ⚠ *Consequence surfaced to him the same evening and RULED (see HIS TIMING RULING above): a
   pre-market hold would have delayed every ≥ 20% EP alert (7 of his 33 labelled real EPs: MRNA,
   TDIC, CHPT, TEAM, BFLY, HTFL, INTC). He ruled NO hold — the arm acts only on names first
   evaluated after 09:35 and will not catch the seven; accepted limit.*
4. *"ACCEPTED: NUVL 06-09 now blocked, IRDM 06-29 now released — make both named regression
   cases with his ruling."* → BUILT: both are ground-truth harness cases
   (`test_NUVL_2026_06_09_ruling4_…`, `test_IRDM_2026_06_29_ruling4_…`); MGM 06-01 stays
   agent-read (released by 0.24 pp).

**Offline replay under all four rulings (`replay_pin.py --baseline replay_pin_2026-10-03.jsonl
--tag r2` → `replay_pin_2026-10-03_r2.jsonl` + `_r2_summary.txt`, $0):** 151 rows; vs the first
10-03 run **7 rows change, all PASS → BLOCK by the price-only arm**: TMHC 06-01 (+22%, 0.25%),
APGE 06-22 (+47%, 0.41%), SAFT 07-24 (+41%, 0.37%), FBRX 07-27 (+39%, 0.08%), VREX 08-10 (+48%,
0.11%), ARX 08-13 (+44%, 0.46%), WEAV 08-18 (+32%, 0.48%). Nothing else moves: his 5 calls 5/5,
the 25 labels 25/25, NUVL blocked / IRDM released as ruled; totals now 107 PASS / 44 BLOCK (the
10-02 rule: 113 / 38).

**The paid RULE 3 regrade (`scripts/probes/_692/regrade_rule3.py` — WRITTEN, NOT RUN; he pipes it
into apollo-market):** self-contained (embeds the 10-02 prompt as OLD, hash-pinned
`a21ffeb6…`, and the re-tied prompt as NEW, test-pinned to the code), read-only (one READ ONLY
transaction, no spend / audit / sample rows), re-grades the SAME text under both prompts for the
30 non-deal stability rows of the 10-02 replay + the 18 nominated EP rows, and lists every flip.
Expected: ~0 flips on the 30; the signed targets (PD, DSGN, ACVA, UTZ, DV, SYNA, CRNX, ATKR,
RAMP) move `mna` → a merit grade; nothing becomes `mna` without a signed-shell answer (the
script flags any such row). Priced before the first call from `pricing_for(GROUNDED_GRADE_MODEL)`:
*cost per call = ((prompt_chars / 3.5 + 700 tool tokens) × $in + 600 est. output tokens × $out)
/ 1e6*; 96 calls planned (2 × 48 rows); aborts above **$3.00** (≈ $1 expected — the 10-02 run
measured $0.021 per old+new pair). Commands:
```
docker exec -i apollo-market python - --dry-run < scripts/probes/_692/regrade_rule3.py > regrade_rule3_dry.jsonl 2> regrade_rule3_dry.log
docker exec -i apollo-market python - < scripts/probes/_692/regrade_rule3.py > regrade_rule3.jsonl 2> regrade_rule3.log
```
(The script arrives on stdin, so no checkout is needed on the box; stdout = one JSON line per
row, stderr = the estimate, progress and the flip tables.)

**Deploy sequence (when he signs):** weekend; TWO-STEP (market-agent + execution — `ma_filter`,
`ep_detector` and `ep_grade_judge` all load in apollo-execution).

**Trigger (his words, 2026-10-03, on the 10-02 replay's sign-off page):** *"#692 sign-off:
approve except — DSGN 2026-05-18 is not a buyout, release; THR 2026-05-22 is not a buyout,
release; PD 2026-05-29 is not a buyout, release; HZO 2026-08-10 is a real buyout, keep blocked;
RNW 2026-08-11 is a real buyout, keep blocked"*, then *"I'm more concerned about the keep pile,
in those cases can't we reuse our pinned price check? It's clearly pinned to a buyout price"*,
and *"of the blocked ones, PD is most concerning, it looked like a EP and has continued uptrend
for 3 months"*. The 10-02 rule decided on the WORDING of the deal (signed vs proposed): it
blocked PD and DSGN on a "signed" read with no buyer named and released HZO and RNW as
"proposals" — while their prices said the opposite (PD ranged 13% that day, DSGN 65%; HZO
0.50%, RNW 1.5%).

**The change (plain words).**
- *The news nominates.* `ma_filter.deal_nominates`: the answer says this ticker is the TARGET
  of a deal, signed OR proposed, on terms that could fix its price (cash / cash+stock /
  unstated). A buyer, speculation, a denial, a closed deal, an all-stock merger (CSR) and
  "none" are not nominations and pass as before.
- *The price decides.* `ma_filter.pin_verdict`: a nominated name is blocked only when its range
  over the detector's decision window is at or under the window's pin ceiling; a free price
  passes with an `mna_filter_released` row that names both readings (`pin_free`). Two windows,
  one principle (the range a pinned stock cannot exceed), each at the moment that detector
  decides:
  - **EP scan — the OPEN WINDOW**: the first five regular-session minutes (09:30–09:34 ET),
    (max high − min low) / the 09:30 open, **≤ 1.0%** = pinned. Readable from 09:35 with ≥ 4 of
    the 5 bars (the 09:34 bar may not be published at the tick; on the labelled rows a 4-bar
    reading never crosses the ceiling where the 5-bar one does not). Read from the same Alpaca
    bars + feed the ORB entry reads (`collector.get_alpaca_minute_bars_window`; prod =
    `ALPACA_DATA_FEED=sip`, the exported bars are consolidated too). One successful read serves
    the day (a fixed window reads the same at every later tick — no creep: SYNA's range-so-far
    would cross 1% at 09:40 and RNW's at 09:45, so a growing window would release real buyouts
    on later ticks).
  - **Flag + anticipation scans — the DAY WINDOW**: the scan date's own daily bar, (high − low)
    / close, **≤ 2.0%** = pinned. The bar is in `mi_daily_closes` from the 17:00 ET pull; the
    flag scan runs 17:25. The low-cap lane (ticks after the open) reads the open window.
- *Reading states (`pin_verdict`) — SUPERSEDED the same evening by HIS TIMING RULING (above):*
  there is no hold. A nominated name with no reader or an unreadable window (pre-market, the
  window still open, a failed fetch, < 4 bars whose range is still ≤ 1.0%, no own-day bar) is BLOCKED on the news
  (`why = news_blocked_price_unread`, a plain `mna_filter_fired` row); a readable window
  releases (`pin_free`) or confirms (`pinned`). The skip reason is the unchanged
  `M&A/buyout catalyst — no momentum trade`.
- *A reverse-merger SHELL keeps blocking on the news alone* (ruling 1, his SUNE 07-04 and CLRO
  08-08 rulings, both approved again 10-03). This deviates from the literal "target/shell …
  AND pinned" wording on purpose: a shell is re-rated, not pinned — SUNE ranged 124% and CLRO
  100% on their days, so any price check would release both against three of his rulings.
- *Unchanged:* the two price-signature paths on the flag detector (`deal_pin_signature` /
  `deal_pin_fresh` + sticky) block on price alone, before the news path; ruling 4 (an
  unanswered headline passes); ruling 5 (grade `mna` with blank deal fields blocks — see the
  decision below); ruling 7 (a headline acts only when the grader found no deal); the
  keyword list; the headline memo / budget / ORB-window skip.
- *Operator surface:* `/why`'s deal line now says "deal-nominated: the M&A filter blocks it
  unless the open price shows it free" for a target (it cannot know the reading — the row
  carries none) and keeps "price pinned, blocks it" for a signed shell. The monthly review
  prints the reading on fired / released rows and marks a pre-market block the price released
  the same day as RELEASED (the HELD section of the hold design is gone — timing ruling).

**Evidence — the backtest (`scripts/probes/_692/pin_backtest.py`, $0, the exported bars
`scripts/probes/_692/pin/`, 151 stock-days; tables in `pin_backtest_measures.json`).**
Candidates computed at each detector's decision time: the gap to the open (pre-market proxy),
the 09:30 ORB bar, the 09:30–09:34 window, the 09:30–09:44 window, and the full-day range
(reference only). Scored on the NOMINATED rows only (the price never acts elsewhere), in two
tiers stated apart: tier 1 = the 25 earlier operator labels + his five 10-03 calls (9 nominated
rows with minute bars, 10 with a day bar); tier 2 = the other rows of the 10-02 replay, which he
approved AS DECIDED (an approval of a list is a weaker fact than a label on a row).
- *The gap cannot separate:* ACVA gapped +45% (pinned), PD +25% (free), THR +0.5% (free).
- *Open window (09:30–09:34), the chosen measure:* tier 1 clean — every pinned name ≤ 0.74%
  (RNW; HZO 0.15, ACVA 0.29), every free one ≥ 2.65% (IMAX; PD 5.36, DSGN 6.60, WAY 5.70) —
  margin 1.91 pp around the 1.0% line, 0 tier-1 rows within ±25% of it. Tier 1+2: 17 pinned /
  11 free, the corridor narrows to 0.74% ↔ 1.24% (MGM 06-01, a non-binding $48.30 cash
  proposal the stock traded through) — 1 row within ±25% of the line, 4 within ±50% (UTZ 0.57,
  SYNA 0.68, RNW 0.74 | MGM 1.24); two tier-2 rows read against the 10-02 decisions he
  approved — NUVL 06-09 (released as a proposal; GSK bid, +39% gap, 0.11% window → pinned)
  and IRDM 06-29 (blocked on a headline "Rocket Lab announced an $8B acquisition"; +19% gap,
  3.28% window → free). False-pin base rate on gappers the day PROVED free (own-day range
  ≥ 3%, gap ≥ 7%, n = 47): 0 of 47.
- *The ORB bar alone (09:30 minute), rejected:* tier 1 also clean but the corridor is 0.59%
  (RNW) ↔ 1.39% (PD) — 0.80 pp, with PD, PYPL 1.42 and IMAX 1.48 within 50% of the line —
  and 6 of the 47 proven-free gappers read under 1.0% (CECO, SBSW, EPC, INMD, BSBR, BOW; three
  are sub-1,000-share bars). It would hold ~1 in 8 free nominated names all day — the PD-class
  miss he named — to gain four minutes.
- *The 09:30–09:44 window:* separates as well but is readable only at the 09:45 ORB cutoff —
  nothing could enter.
- *Day window (evening detectors):* pinned ≤ 1.84% (ROKU 06-24, his approved block; DV 1.17,
  RNW 1.53, SYNA 1.71 if they had been evening decisions) ↔ free ≥ 2.39% (THR) — 0.55 pp,
  2 rows within ±25% of the 2.0% line (ROKU, THR). Thin; the evening news path sees few
  nominated names and the price-signature paths cover the mature cases.
- *Date split (discovery ≤ 07-31, check after), fixed thresholds, not fitted:* open window at
  1.0% — tier 1: 0 errors discovery, 0 check; tier 1+2: discovery 2 (NUVL, IRDM — the two
  approved rows the price reverses), check 0. At 0.75% the pinned side would sit 0.01 pp from
  RNW; at 1.25% the free side 0.01 pp from MGM — 1.0% is the midpoint of the approved corridor
  and 2× the mature pin's 0.5% daily ceiling. Nothing was tuned to a single name; the sample is
  small (9 labelled nominated rows with minute bars) and this entry says so.
- *The 09:35 release path (reframed by his timing ruling):* a nominated-free name was blocked
  all day under the 10-02 rule (or, if proposed, bought unchecked); now it is blocked
  pre-market and, if the window reads free and its grade and score clear, alerts and enters at
  the 09:35 tick through the existing post-open path (`new_highs_post_open` →
  `trigger_orb_entry`) — a gain, not a delay. On the seven EP nominated-free rows, one (DSGN)
  was already above its 09:30 high by 09:35; PD, IMAX, WAY, PZZA, MGM and PYPL were not.
- *Ruling 4's row and a free hit:* when the newest candidate nominates and the price releases
  it, the other candidates left unanswered in the same scan still get their
  `mna_headline_unanswered` row (a separate `if`, not an `elif`), and a signed target the
  price freed does NOT write `mna_grade_without_pin` — its fields do pin by news; the release
  is the `pin_free` row.

**Offline replay under the new rule (`scripts/probes/_692/replay_pin.py`, $0 — the recorded
10-02 answers + the exported bars through the real `is_likely_ma`; output
`replay_pin_2026-10-03.jsonl` + `_summary.txt`):** 151 rows; 34 nominated — 20 pinned, 12 free,
2 blocked with no own-day bar in the export (KALV 05-25 and ROKU 07-03, both market holidays —
blocked either way). His five calls honoured 5 of 5; the 25 earlier labels 25 of 25. **Seven rows change vs
the 10-02 list he signed:** DSGN 05-18, THR 05-22, PD 05-29 BLOCK → PASS (his releases); HZO
08-10, RNW 08-11 PASS → BLOCK (his keeps); **NUVL 06-09 PASS → BLOCK** (0.11% open window on a
+39% gap — the HZO class) and **IRDM 06-29 BLOCK → PASS** (3.28% window on a +19% gap — the
PD class). MGM 06-01 stays released (1.24% — 0.24 pp over the line; listed for him).

**OPERATOR DECISIONS — ALL THREE RULED 2026-10-03 ("Go with rec"; see HIS RULINGS above: 1 →
ruling 1, 2 → kept as built, 3 → ruling 2, built). Kept as written for the record of the fork he
was shown:**
1. **What a news-nominated name does before 09:35.** Today (the 10-02 build): a signed target
   is blocked pre-market and never alerts; a proposed target PASSES pre-market, alerts and is
   bought on the first bar with no price check (HZO / RNW would have been). **Built /
   recommended:** HOLD it out of the alert until the open window is readable (the 09:35 tick),
   then re-score it on that tick like any fresh survivor — it alerts + enters through the
   post-open path only if its grade and score clear (see 3) — and block it if pinned. No
   entry-pipeline change: the existing cached-grade re-filter and post-open entry path do it.
   Alternative not built: alert pre-market and gate only the entry inside the bar stream at
   the first bar close (no delay; touches broker/ on apollo-execution; the HZO-class would
   alert and then "no order").
2. **Ruling 5 — a grade of `mna` with blank / out-of-vocabulary deal fields.** Kept as built:
   it BLOCKS on the grade alone (≈ 0 a week). Fork: should it also require the pin? Rec: keep —
   a blank answer is a model failure with no nomination to price; a price-only arm is a
   separate decision (known limitation 9).
3. **What GRADE a price-released SIGNED target carries — NOT built, his call.** RULE 3 (his
   ruling 6, 10-02) grades `mna` whenever the deal fields pin by the NEWS rule, so PD and DSGN
   carry `mna` (both do in the 10-02 replay). A `mna` grade scores 0 catalyst points
   (`ep_rubric.SCORE_WEIGHTS["catalyst"]`: game_changer 25 / strong 15 / default 0); the raw
   HIGH bar is 40 and a 0-catalyst name tops out at 35 without a theme match (gap 10 +
   liquidity 15 + float 5 + volume 5), 45 with one. **So as built, a price-released signed
   target clears the M&A filter and then fails the score bar — it does not alert.** The
   price layer therefore acts fully on PROPOSED targets (graded on merit; HZO / RNW / NUVL
   blocked, MGM-class released and scored) and on the flag path (THR has no grade), but for
   the PD / DSGN class it only removes the filter kill, not the grade kill. Fork: (a) keep —
   the filter is right but PD-class still never alerts, which is the name he called most
   concerning; (b) re-tie RULE 3 so `mna` is graded ONLY for a signed reverse-merger shell and
   every TARGET is graded on its merit, the filter alone deciding on price — reverses the
   LETTER of ruling 6 ("`mna` means only a signed price-fixing deal") while keeping its
   purpose (a name that is not pinned must not carry a 0-point grade); costs one prompt
   change + the 30-row grade-stability check re-run (≈ $1 by the 10-02 pricing) before deploy;
   (c) re-grade on release at 09:35 — a second model call inside the ORB window, rejected on
   latency (the reason the headline question is skipped there). **Rec: (b).** Not built —
   it changes what the grader says about every target, which is his ruling to reverse.

**Anticipated effect:** on the replayed population, 4 of the 27 non-price-signature blocks
release on price (DSGN, THR, PD, IRDM) and 3 proposals block on price (HZO, RNW, NUVL); the
weekly rate of blocks stays ≤ 1 (the 10-02 EXPECT); forward, a nominated target's pre-market
`mna_filter_fired` row carries `why = news_blocked_price_unread`, its 09:35 read leaves either a
`pin_free` release or an `mna_pin_confirmed` row (timing ruling — no held names, no
`mna_pin_pending`).

**PRE-REGISTERED (written before any live data; supersedes the 10-02 EXPECT where they overlap):**
- **EXPECT (rewritten for the timing ruling):** pre-market, every nominated EP name (a signed
  OR proposed target, a signed shell) has an `mna_filter_fired` row tagged `(ep)` — targets
  with `why = news_blocked_price_unread` and `pin.readable = false`, shells with
  `why = shell_signed` — and NO alert; baseline: a proposed target had no fired row and alerted
  (HZO / RNW class), so the first proposed-target fired row is the positive observable of the
  change. At the 09:35 tick every such target that is still a candidate gets its read: a
  `mna_filter_released` row with `pin_free` (`range_pct > 1.0`) — followed, when its grade and
  score clear, by a HIGH alert at 09:35–09:36 and a post-open entry — or stays blocked, which
  writes an `mna_pin_confirmed` row with the reading (the fired row is deduped, so this row is
  the positive trace of a working reader). A read that still fails after the window opened
  (fetch error, a halt, too few bars) writes `mna_pin_unreadable` with the reason — the block
  stands, and a dead reader now leaves a named row rather than an absence (2026-10-03 review). A target blocked pre-market with neither a `pin_free`
  release nor an `mna_pin_confirmed` row by 09:40 while still a candidate = the reader did not
  run — the thing to look at (in r3, 8 of the 19 EP nominated rows released and 11 confirmed, so
  a week with 2+ pre-market-blocked targets and no trace of either is a dead reader). Price-only
  arm: `open_window_price_pin` fired rows only
  for names FIRST evaluated after 09:35, each with `gap_pct ≥ 20` and `pin.range_pct ≤ 0.5`;
  baseline 0 (source does not exist); expected rare (the seven would not have been caught);
  any such row is read individually. RULE 3: `mna_grade_without_pin` ≈ 0 a week (a target
  graded `mna` = the prompt rule not holding; > 3 a week = defect); `claude_classifier_unanswered`
  fired rows ≈ 0; the regrade already showed no target graded `mna` on 18 nominated rows.
  Unintended, watched together: (a) the count of pre-market HIGH alerts on ≥ 20% gappers is
  UNCHANGED from baseline (no hold exists — a drop here is a defect); (b) `pin_free` releases
  that alert at 09:35–09:36 and enter post-open — count them and their `WINDOW_OUT_OF_ORB` /
  rejected entries (the only alert-timing change, and only for names that were blocked today);
  (c) a `pin_free` release whose grade is still `mna` (RULE 3 not holding) — expect 0.
- **DONE-WHEN:** 20 trading days in which his monthly review labels every pinned block
  (news-arm and price-only) correct, no `pin_free` release as a real pinned target, every
  pre-market-blocked target still a candidate at 09:35 carries a read by 09:40, and the
  pre-market alert count on ≥ 20% gappers matches baseline.
- **WOULD-FAIL-IF:** a nominated EP target that ALERTED pre-market (the news block did not
  engage — HZO class); a fired `(ep)` / `(flag)` target row with a readable `pin` that reads
  free yet no `pin_free` release that day; an `open_window_price_pin` row with `gap_pct < 20`
  or `range_pct > 0.5`, or one on a name that alerted pre-market (the arm reached a name it must
  not); a `pin_free` release he labels a real buyout; a pre-market-blocked target still a
  candidate at 09:35 with neither a `pin_free` release nor an `mna_pin_confirmed` row by 09:40;
  a `pin_free`
  release that never alerts because it landed after 09:44; a `mna`-graded target in
  `mi_catalyst_tier_shadow` after the deploy; any ≥ 20% gapper's pre-market alert missing
  because of this filter.

**Reversion-flag:** REFINEMENT of the 2026-10-02 #692 rule (same question; the verdict moves
from the deal's wording to the price for targets). Why the 10-02 reasoning was incomplete, not
wrong: "signed" was a proxy for "the price is fixed" — true for ACVA / UTZ / DV / SYNA, false
for DSGN / PD / THR (signed, free) and HZO / RNW / NUVL (proposed, pinned). The proxy is now
the nomination; the thing itself is read. **Ruling 2 is a REVERSAL of the letter of 10-02
ruling 6** ("the `mna` grade means only a signed price-fixing deal" → "a signed shell only").
Why the 10-02 reasoning was wrong, not incomplete: it tied the GRADE to the news proxy for a
fixed price, so the grade carried a second verdict the filter had already given up — a
price-released target kept 0 catalyst points and could not alert, which defeated the release.
The grade now says what the catalyst is worth; the filter alone says whether the price is free.
**Ruling 3 is NEW** (a price-only arm never existed); it reads the same open window as the news
arm and, per his timing ruling, never holds.

**Tests:** `tests/test_mna_pin_check_692.py` — the rule and its three states, the readings
(window membership, the 4-bar floor, UTC → ET, bad bars, both daily row shapes), the Alpaca
reader's states and memo, every 10-03 call as a named case through `is_likely_ma` with the
recorded answers AND the recorded readings (carried on the harness cases,
`scripts/probes/_284_mna_acquirer_backtest.py` — now 28 operator-labelled + 7 agent-read incl.
NUVL / MGM / IRDM), the shells, the mutation guard (`pin_verdict` replaced by the news-only
rule → PD / DSGN / THR block and HZO / RNW pass — the five he corrected), no-reader = the 10-02
verdict, the pre-market news block on an unreadable window (no hold, no pending row — the
timing ruling), the `mna_pin_confirmed` trace of a 09:35 confirm, the DECISION-TIMING table for
every labelled case (`TIMING`), the release-only rule across the whole answer vocabulary, the
EP caller's fired row / classifier mapping, the headline path acting on a nomination, ruling 7
intact, the flag
reader's composition through the real `db.get_recent_daily_history`, a price-released signed
target writing no `mna_grade_without_pin` row (the counter still fires on its real case), and
a free hit not swallowing its scan's unanswered row. The AST population test names which of
the six `is_likely_ma` sites pass `pin_reader`. Mutation checks on the live source (each
restored byte-identical; recorded in commit `be483afa`): the price condition removed → 11 red
(PD / DSGN / THR block, HZO / RNW pass); proposed no longer nominating → 14; the ceiling
exclusive → 1; the headline acting only on a signed pin → 10; an unreadable window releasing →
3; the four-bar floor dropped → 2; the EP caller writing a fired row for a hold → 1 (hold design,
since replaced); the shell arm needing the price → 6. **Timing ruling (same evening):** a 09:35
read blocking ANY pinned name, nominated or not → 2 red; a nominated name passing pre-market
with the window unread → 6 red; the arm holding on an unreadable window → 4 red.
**Rulings 2–4 (same day, each restored byte-identical):** the
price-only ceiling 0.5 → 0.05 → 10 red (the seven stop being caught); the arm's gap gate
removed → 2; the arm releasing on an unreadable window → 3; the EP caller not passing `gap_pct`
→ 3 (the arm would go dark live); RULE 3 drifting back to grading a target `mna` → 4; the
judge's rule 6 drifting back → 2; the `mna_grade_without_pin` guard loosened to the news rule →
2. Harness: 43 cases (37 operator-labelled incl. the seven, NUVL, IRDM; 6 agent-read), 0
misses. The paid regrade script has its own suite (`tests/test_mna_regrade_rule3_692.py`:
loads with every repo package unimportable, NEW == the branch grader byte-for-byte, OLD hash-
pinned, the row lists == the replays', a $0 dry run prices 96 calls and makes none, nothing is
called above the ceiling, the paid path asks OLD + NEW on the same text and reports flips).

### 2026-10-02 — #692: the M&A filter asks ONE question — is THIS ticker the TARGET of a SIGNED deal that fixes its price (rulings recorded; replay + his sign-off followed 10-03, DEPLOYED 10-04 — status corrected 2026-10-12)

**Status:** BUILT — his seven rulings recorded 2026-10-02 22:20 PDT and built in the fix round;
the paid replay ran and he signed the list (2026-10-03); superseded by the 10-03 entries and DEPLOYED 2026-10-03.
Branch `692-mna-target-question`. THE LINE: it changes which EP / flag / sugar-baby candidates
are suppressed, so nothing ships before he signs that list (CHANGE_PROCESS rule 3). The filter
line in §Filters item 7 above describes what RUNS today.

**Trigger:** the third round of the same failure. 2026-10-01 he labelled all 11 September
suppressions: *"only ACVA is m&a, none of the others are so our m&a filter is wrong"* — FWDI was
the BIDDER for SkyAI; CHYM, JBS, SWKS buyers; GPRK, IOVA, RGTI no deal at all; VKTX speculation;
WAY exploring a sale; CSR an all-stock merger (ground truth:
`docs/analysis/mna_filter_operator_labels_2026-10-01.md`). 07-04: 3 of 4 wrong → #416 guards
A/B/C. 08-08: 7 of 8 wrong → #516 guard D. Each round added a phrase guard; the error rate did
not fall.

**Evidence:** operator judgment on 23 labelled suppressions across three sittings (20 wrong, 3
right: SUNE 06-08, CLRO 07-02, ACVA 09-11). Regression harness
`scripts/probes/_284_mna_acquirer_backtest.py` (the DoD's home): all 23 as named cases plus 6
agent-read plumbing cases, run through the real `is_likely_ma` with Polygon and the model replaced
by EXPECTED answers ($0). New rule: 0 operator-labelled misses. Against origin/main's module on
the same old-path inputs (`--old-module`): all ten 10-01 wrong blocks flip BLOCK → PASS (FWDI,
CHYM, JBS, GPRK, WAY, CSR, SWKS, IOVA, VKTX, RGTI), WEN and LCID flip too; ACVA, SUNE, CLRO stay
BLOCK on both. ⚠ The harness proves the RULE and the plumbing, not the model: whether the model
answers as expected is the replay's question — `scripts/probes/_692/replay_target_question.py`
(read-only; the model is `GROUNDED_GRADE_MODEL` resolved at run time). On every EP ticker-day it
asks BOTH the grader question and the headline scan (3 newest candidates, stop at the first pin)
and decides with the LIVE rule incl. rulings 4 / 5 / 7, keeping both answers; other days ask the
headline scan as live; price-signature days make no call. Grader text: the stored grade corpus,
else a rebuild with the shadow row's summary + analysis, else that text, else the 200-char audit
excerpt (only when no shadow row exists) — `corpus_source` says which. It also re-grades 30
recent NON-deal rows with origin/main's OLD grader and the NEW one and lists every quality flip
(ruling 6), and prints a MUST-SHOW block (SYNA, DV, UTZ, CRNX, FBRX, NUVL, DFH, BANF, MAIR, THR,
CECO, ROKU, DSGN, QBTS, LBRDA/LBRDK, HZO, RNW, PZZA, PD + any target/proposed answer) for HIS
labelling. Priced whole-path from `pricing_for` before the first call; aborts above $6. Upper
bound on the 151 exported ticker-days: 588 calls = 108 grader + 420 headline + 60 stability,
≈ $4.57 at $2/$10 per MTok if every EP day had a full 6000-char corpus and every day 3+ candidate
headlines; the real count is lower (the dry run prints it, $0). NOT YET RUN.

**The change (plain words first).**
- *The question replaces the words.* Block only when this ticker is the **target** of a
  **signed** deal paid in **cash, cash+stock, or on terms the text does not state** — or the
  listed **shell** of a signed reverse merger. A buyer, a proposal, talks, speculation, a denial,
  a closed deal, an all-stock merger, another company's deal, a funding agreement: never blocked.
- *Two answers, one rule.* The EP grader answers it in the same call that grades the catalyst
  (four new fields: `deal_role` / `deal_status` / `deal_consideration` / `deal_counterparty`,
  after `quality`, before `analysis`). Every detector also asks it of recent Polygon headlines:
  the old keyword list now only CHOOSES which articles get asked ($0), and a small forced-tool
  call (`classify_deal_headline`, the grader's Sonnet tier) answers. A pinning headline blocks
  only when the grader found no deal (role `none`) or did not answer (ruling 7); against a
  grader-answered deal that does not pin it is logged as a conflict and passes. The verdict is
  one pure function in code — `ma_filter.deal_pins_price` — never the model's word.
- *The keyword-in-text path stops blocking.* Since Guard D (08-08) it produced zero blocks; its
  recall (DSGN 05-18 / PD 05-29 class) moves to the grader's fields, which read the same text.
- *The grade is re-tied to the pin.* `mna` is graded only when the fields pin; any other deal is
  graded on its merit (rules 1/2/4/5). Without this a released FWDI keeps a 0-point `mna` grade
  and never alerts (ruling 6 below). A grade of `mna` whose deal fields come back blank / out of
  vocabulary still blocks, as today (ruling 5, source `claude_classifier_unanswered`).
- *Deleted:* Guards A–D, the title / reasoning direction regexes (`classify_direction`,
  `title_implies_acquirer`, the object-form regex), the sister-possessive check. *Unchanged:*
  the deal-pin price-signature paths on the flag detector, the shareholder-litigation prefix
  skip, the #88 rule that a description-only article is asked about a ticker only when Polygon
  insights that ticker, the skip-reason string.
- *Costs and latency bounded:* headline answers memoized per (ticker, article, ET day); a daily
  budget of 400 questions for the whole process, of which 100 are reserved for the EP scan (every
  other caller stops at 300); a spent budget writes one `mna_headline_cap_hit` row per pool per
  day (no Telegram) and the questions it leaves are unanswered (ruling 4 → pass, audited); 2
  attempts per failing article. The ≤ 3 newest candidates are asked CONCURRENTLY under one 20 s
  deadline (an ask still running is recorded unanswered, why `deadline`); older candidates are
  recorded unanswered, why `article_cap` — never dropped. Only the EP scan skips the question
  inside 9:30–9:45 ET, and treats a call whose 20 s timeout would cross 9:30 as inside it
  (`skip_in_orb`, set only by `ep_detector._post_grade_filters`); the low-cap lane, flag scan and
  anticipation are asked at any minute. Typical a few cents a day; worst case at the budget
  ≈ $4/day; the grader's +4 fields ≈ +40 output tokens per grade.
- *Fix round (2026-10-02, the two reviews):* the shared definitions — field description, grader
  RULE 3, headline prompt, the replay's copy — no longer tie `signed` to "terms stated" (terms
  belong to consideration only; SUNE / CLRO state none); `target` now means "another company is
  acquiring all of, or control of, this company, so its holders are paid out", and a minority
  stake, a PIPE / private placement, a government or strategic equity investment, warrants and a
  buyback are named `none` (RGTI's 8-K carries item 3.02). The released comparator also writes a
  row whenever the grader answered a deal that does not pin (`grader_deal_no_pin` — FWDI's
  "proposal to acquire" carries no keyword, so without it the release left no row). The monthly
  review shows unanswered passes as their own under-fire section.

**Operator rulings — RULED 2026-10-02 22:20 PDT** (*"ok"* to the recommendation on all seven; each is a named knob):

| # | Ruling | Before #692 (today) | RULED | Knob |
|---|---|---|---|---|
| 1 | Reverse-merger SHELL (SUNE, CLRO) | blocked, ruled correct twice | **blocks** — without a shell role CLRO reads target/signed/stock = CSR, so no target-only rule keeps both rulings | `ma_filter._SHELL_ROLE_PINS` + prompt RULE 3 |
| 2 | Signed target paid part cash / part stock | blocked | **blocks** — a stated cash component anchors the price | `_PINNING_CONSIDERATIONS` |
| 3 | Signed target, terms not in the text | blocked | **blocks** — pinned unless the text says all-stock | `_PINNING_CONSIDERATIONS` |
| 4 | Headline question UNANSWERED (error / daily budget / EP scan in 9:30–9:45 / beyond the 3 newest candidates / deadline) | **a keyword headline blocks** | **PASS** + an `mna_headline_unanswered` row — CHANGED on his word (the keyword verdict was 3 of 3 wrong in September) | runtime toggle `mna_headline_unanswered_blocks`, default OFF = the ruling |
| 5 | Grade `mna` with the deal fields blank / missing / out of vocabulary / cut off | blocks (grade `mna` blocked) | **BLOCKS, as today** — source `claude_classifier_unanswered` | `is_likely_ma` ruling-5 branch |
| 6 | The `mna` GRADE | any merger involvement → `mna` → 0 catalyst points | **means only a signed price-fixing deal**; everything else graded on merit — with a 30-row non-deal grade-stability check (old vs new prompt) in the paid replay | prompt RULE 3 + `quality` description |
| 7 | A pinning headline against the grader's answer | n/a (the classifier path returned first; Polygon was never consulted) | **overrides ONLY when the grader found no deal (role `none`) or did not answer**; against a grader-answered deal that does not pin (buyer / proposed / speculation / all-stock …) it is logged as `mna_deal_answers_conflict` (`blocked: false`) and passes | `is_likely_ma` `grader_found_deal` |
| — | He signs the replay's released / still-blocked list before deploy | — | required (DoD; CHANGE_PROCESS rule 3) | — |

**NOT RULED (kept as built, listed for him):** grade `mna` while the grader's own ANSWERED deal
fields do not pin (e.g. `mna` + buyer/signed/cash) → the fields decide (pass) + an
`mna_grade_without_pin` row. Today that grade would block (Guard C aside).

**Anticipated effect:** baseline since Guard D (08-08, ~8 weeks): classifier 18 / headline 6 /
keyword 0 blocked ticker-days ≈ 3 blocks a week, 10 of 11 wrong in September. Expected: blocks
fall to ≤ 1 a week, each carrying role ∈ {target, shell} + status = signed + consideration ≠
stock; buyers / proposals / no-deal names appear as `mna_filter_released` rows instead.

**PRE-REGISTERED (written before any data):**
- **EXPECT:** `mna_filter_released` rows for buyer / proposal / no-deal names within the first
  week (the positive observable — NOT alerts: a released name may still fail grade or score);
  every `mna_filter_fired` row carries role ∈ {target, shell} + status signed + consideration ≠
  stock, or source `claude_classifier_unanswered` (ruling 5, ≈ 0 a week); blocks ≤ 1 a week.
  Unintended, watched together: `mna_headline_unanswered` counted by `why` — `error` ≤ 2 a week,
  `daily_cap` 0 (any `mna_headline_cap_hit` row is a defect), `orb_window` / `article_cap` /
  `deadline` counted (no baseline yet); `mna_grade_without_pin` ≈ 0 (> 3 a week = the prompt
  rule is not holding); `mna_deal_answers_conflict` counted split by `blocked` (true = grader
  found no deal, headline blocked; false = ruling 7 acted); classifier latency p90 unchanged.
- **DONE-WHEN:** 20 trading days in which his monthly review labels every block correct and no
  released name as a real target.
- **WOULD-FAIL-IF:** a `mna_filter_fired` row whose fields do not say target/shell + signed; a
  released name he later labels a real target; zero `mna_filter_released` rows in 10 trading days
  (the comparator or the release path is dead).

**Reversion-flag:** REVERSAL of the 2026-07-12 #416 mechanism choice (blacklist guards over a
require-binding whitelist), and supersedes #516 (08-08) and #284 (06-14). Why the prior reasoning
was WRONG, not incomplete: #416 rejected a whitelist because "~890 of 896 fires" carried no
binding WORD in their stored text, and it read that as the whitelist gutting real suppressions.
Both legs fail: (a) it counted words in a 200-char audit excerpt, which measures the excerpt,
not whether a deal was signed — "definitive agreement" sits in RGTI's funding deal and is absent
from ACVA's real one; (b) it assumed the 896 fires were mostly correct suppressions without a
single label — the three sittings since put 20 of 23 labelled blocks WRONG. Phrase rules cannot
fix a population that was never mostly right; asking the question can.

**Deploy (when signed):** weekend slot. `ma_filter.py` and `ep_detector.py` both load in
`apollo-execution` (`scripts/exec_loaded_modules.txt`) → a TWO-STEP deploy (market-agent +
execution) or the execution container runs the old filter silently (the 09-14 class).

**Tests:** `tests/test_mna_target_question_692.py` (the rule's full truth table, the 23 named
cases, memo / cap / ORB / retry / toggle / conflict / released / grade audits, both schemas'
order, the grader's sink and the tier-shadow columns) and `tests/test_mna_replay_692.py` (the
replay's embedded prompt, schemas, keyword list and rule equal the code; its `live_verdict`
equals the real `is_likely_ma` on all 147 cells of a grade × grader-answer × headline-answers
grid; the OLD grader copy is hash-pinned (byte-checked once against origin/main fbf181b7); the
grader text order; a $0 dry run on the exported population makes no model call and no DB write;
a $0 paid-path run with a fake model asks both questions on EP days, decides live, and reports
labelled acceptance / MUST-SHOW / stability flips; above the ceiling nothing is called). Replay
mutations: its ruling 5 or ruling 7 removed → 2 red each; one path only on EP days → 1 red; the
audit excerpt preferred over the shadow text → 1 red. Retired:
`test_ma_filter_direction`, `test_mna_binding_guards`, `test_ma_keyword_veto_516`,
`test_mna_proximity_check` — their SUNE / CLRO true-positive cases live on in the harness.
Mutation-checked on `deal_pins_price` (each restored after): inverting the signed test → 15 red;
dropping it → 6 red (WAY, IMAX released cases among them); dropping the all-stock exclusion → 5
red (CSR); letting a signed buyer pin → 6 red (CHYM, CECO); switching the shell arm off → 6 red
(SUNE, CLRO). Fix round, on `is_likely_ma` / the headline plumbing (each restored after): the
ruling-5 branch removed (= the build) → 1 red (`test_ruling5_grade_mna_with_blank_deal_fields_blocks`);
ruling 7 removed (= the build) → 7 red; its role test inverted → 10 red; ruling 7 not applied to
the unanswered branch → 1 red; ORB skip for every caller (= the build) → 2 red; ORB skip ignoring
the 9:30 crossing → 1 red; no EP reserve → 2 red; article-cap candidates dropped → 1 red; the
`grader_deal_no_pin` reason dropped → 6 red. A named AST population test pins the six
`is_likely_ma` call sites and that only `ep_detector._post_grade_filters` passes `skip_in_orb` /
`budget_pool`.

### 2026-10-02 — #687 cut-back round: review rounds reverted to parts A + B, his four rulings of 2026-10-01 built (depth flow still OFF)

**Trigger**: three review rounds on the #687 build did not converge (each added defence-in-depth to shared broker
code that today's — toggle-OFF — trades use); his four rulings of 2026-10-01 (*"Yes"* to all). `exit_discipline.md`
2026-10-02 owns the mechanism; this entry owns what it means for MAGNA53.

**What changed for MAGNA53 trades (toggle OFF — every trade today, KOD and VICR included):**
- the review-round hunks are reverted; what remains is parts A (six fixes to today's close-below exit) and B (the
  depth flow, inert while no row is stamped), plus one cited sync hunk;
- **ruling (1)**: a loss on a partial sale counts toward the 2% daily loss limit at once (`safeguards.md` item 5);
  **ruling (iv) 2026-10-02**: and only once — netted out of `total_pnl` on the trade's close day;
- **ruling (2)**: no "Position unprotected" page when our own planned sale cancels the stop, and no "No stop on X"
  page for a position held only by its +8R OCO third — a genuinely uncovered position still pages;
- **ruling (3)**: when a planned sale's cancelled stop cannot be put back because the price is already through it,
  the shares are sold at market, as the triggered stop would have;
- **ruling (4)** (depth path): a stale "sell at the next open" mark is cleared, paged, and the next close decides;
- **ruling (ii) 2026-10-02**: a plain resting profit-take limit (no stop) beside a close-below sale is left resting
  and the other shares are sold, as beside the OCO third (replaces the cut-back's skip; `exit_discipline.md`).

**Evidence**: `tests/test_687_toggle_off_convergence.py` — the toggle-OFF path matches the pre-#687 code (pinned
97b08d51 since the 2026-10-02 rebase) on 31 scenarios except a named allow-list (fixes (a)–(f), the sync hunk, rulings (1)–(3), rulings (ii) and (iv) 2026-10-02).

**Before any flip** (follow-ups from the cut-back, depth path): a partly-filled opening-auction sale's sold part is
not recorded by the stream's cancel path; a depth trade held only by its OCO third is marked "sell at the next open"
every evening. Open for him: the four items in `exit_discipline.md` 2026-10-02.

**Reversion-flag**: REFINEMENT of the 2026-10-01 entry below. **Status**: built on branch `687-depth-rule`, NOT
merged or deployed; `magna53_depth_exit` OFF in both modes; paper rehearsal pending.

### 2026-10-01 — #687: the DEPTH exit rule for NEW MAGNA53 trades — BUILT, toggle `magna53_depth_exit` OFF (no live change until he flips it)

**Trigger**: his ruling 2026-09-29 (PLAN.md #687 — *"Aligned"*; *"Ok, let's keep this and monitor how it goes"*),
conditional on the orders executing mechanically. `exit_discipline.md` 2026-10-01 (#687 part B) owns the
mechanism; this entry owns the rule for MAGNA53.

**The rule (new trades only; stamped on the row at entry, kept for life):** the stop rests at max(hard stop
`entry − 2R`, entry once breakeven is armed, round(line × (1 − ADR20%), 2)), line = max(the stock's SMA10, SMA20);
a TRUE close below the line sells in the next morning's opening auction (market-on-open, sent 19:01 ET); a resting
+8R profit-take third keeps its own target and breakeven stop. Entry, the +8R partial, the +3R breakeven arm and
sizing are unchanged. KOD and VICR (and every trade entered before a flip) keep today's stop.

**Evidence**: 1,505 rebuilt EPs +29R vs today's stop (p 0.33), 79 real EPs −1.8R (noise) —
`docs/analysis/687_depth_trail_backfill_2026-09-29.md`; under live timing +51.6R (p 0.087) / −2.5R (p 0.25) —
`docs/analysis/687_depth_trail_mechanics_2026-09-29.md` (CHECKED section). ⚠ In-sample 1-ADR distance (picked after
FTK, INFQ, OKTA); not a clear win on the EPs we trade.

**Anticipated effect (after a flip)**: ~4–5 close-below sales a month instead of ~1; sales at the official open
instead of a queued 16:45 market order; next-morning losses count toward the 2% daily loss limit and the circuit
breaker as normal (ruled — watch it).

**Reversion-flag**: REFINEMENT of the 2026-09-06 era-D exit (same line and close test; the stop rests lower and the
sale moves to the opening auction). Revert = toggle row 'off' (stops stamping new trades).

**⚖ AMENDED 2026-10-10 (his "Ok"):** the stamp ALSO covers NEW `magna53_smallcap` (small-cap paper lane) rows,
read against the PAPER toggle row — see the change log entry of 2026-10-10 at the top of this log. Everywhere this
entry says "MAGNA53 trades", read "MAGNA53 and the small-cap paper lane".

**Status**: BUILT behind `magna53_depth_exit` (OFF, no row), paper rehearsal pending, not deployed. Flip-day duties
(a dated line here, the `rule_eras` exit-era boundary, the live watch's EXPECT / DONE-WHEN / WOULD-FAIL-IF) are in
`exit_discipline.md` 2026-10-01.

### 2026-09-30 — two EP-scan swallows now leave an audit row (#635 F6 + F8, OBSERVABILITY ONLY — no criteria, grade, stop, target, size or admission change)

- **F6 — cached-ticker late-source re-poll.** The `except` around the premarket re-poll (BFLY's mechanism: routine pre-PR, PR at 8:12) was `logger.debug`; because the block marks itself done before the risky call, one failure also switched the upgrade off for that ticker for the day. It is now `logger.error` + an `ep_repoll_upgrade_error` audit row. The latch, the grade, the cache and the control flow are untouched. A DISTINCT event name on purpose: `live_enriched_grade_failed` is counted by #543's grading-health ratio as a grade-decision failure.
- **F8 — per-ticker candidate-build bulkhead.** `except Exception: continue` is unchanged; it now counts, and a tick that drops ≥ `max(50, 1% of the snapshot)` rows writes one `ep_candidate_parse_error` audit row (count split by shape, snapshot size, first error, sample tickers) through a background task. A "drop" is a row whose build RAISED **or** a row that read `prev_close` 0 / had no `prevDay` key (that second shape raised nothing and left no trace at all — `_universe_floor_skip` returns None when it cannot compute a gap); both count into the same tick aggregate. The tally is fail-safe — nothing in it can raise into the scan loop. **The threshold is un-baselined** — no prod data when it shipped; tune it from the first rows. Not read by anything that admits or rejects.
- Tests run the real `run_ep_scan` (test_624 harness) and assert the results, scan log and alert inserts are byte-identical to a control run: `tests/test_501_tier1_silent_failure_surfaces.py::test_f6_*` / `test_f8_*`. Owner doc for the surfaces: `docs/architecture/market_agent_reference.md` §Error Alerting.

### 2026-09-29 — the theme-fit check runs on Sonnet 5.5 without its pre-verdict reasoning field (REFINEMENT of 2026-09-13 late evening; operator-signed)

**Trigger**: claude-sonnet-5-5 (auto-adopted 09-28) refuses prompts that make it write its reasoning out; all 40 fit
checks on 09-29 failed and fell back to list membership (no EP alerted that day, so no alert was affected).

**Evidence**: `docs/analysis/689_sonnet55_theme_package_2026-09-29.md`. 44 real fit cases from
`mi_ep_theme_belonging_shadow` (09-15 → 09-29, safeguard-blocked EPs included), each through the real
`judge_theme_fit`: the new setup is consistent with itself 44/44 (today's 42/44) and matches a theme on 5 vs 0–2 —
MSTR → Bitcoin Treasury & Crypto Proxy, AKAM → Cloud Application Delivery (the live check's own 09-25 verdict),
BFLY → AI Diagnostics & Imaging, ABTC, CBRL. The prompt change drives it (new format on Sonnet 5 matched 5.5 on
43/44). Operator reviewed the five 2026-09-29: *"these 5 matches … is better than what we have in today's setup"*.
None would have crossed the HIGH line (ABTC/BFLY/CBRL stay below 65 with +10; MSTR/AKAM already at or above).

**Anticipated effect**: a few more theme matches at alert time (~+3 per 44 shortlisted names); EP fit checks end
confirmed or rejected, not unjudged; the occasional extra +10 on a near-bar EP.

**Reversion-flag**: REFINEMENT of 2026-09-13 (late evening) — same two-stage rule, same bars, same toggle
(`ep_theme_belonging`); the fit judgement's prompt drops its reasoning field and its model moves to Sonnet 5.5.
Revert = restore `_ROLE_OVERRIDES["THEME_MODEL"] = "claude-sonnet-5"` and the prior tool schema (git revert).

**Status**: shipped, awaiting field validation (#689: three nights, zero refusals).

### 2026-09-22 — the two MAGNA53 near-miss replays price under MAGNA53's CURRENT bracket again (BUG FIX — no criteria, stop, target, size or admission change)

**Trigger**: the `ep_mcap_floor_500m_review` read found every replay row stamped `era_c`, two weeks
after MAGNA53 moved to era D (+8R partial, breakeven armed at +3R) on 2026-09-06.

**Evidence**: `sustain_reject_replay.py` and `gap_near_miss_replay.py` called
`rule_eras.exit_rules_as_of(run_date)` with no `signal_type`, which since the per-strategy flip
returns the GLOBAL stack — the retired +2R partial. Both lanes' own contracts (the 2026-09-03 #593
entry below: *"reconstructs the CURRENT-era MAGNA53 entry … walks the SAME live exit ladder"*) say
MAGNA53's bracket. Prod on 2026-09-22: 130 sustain-reject rows (127 settled) and 419 gap-near-miss
rows (412 settled), all stamped `era_c` — of which the **95 walked on or after 2026-09-07 (37 + 58;
85 settled)** were priced under the wrong bracket; walks before the flip were correctly era_c. (The
fix commit's headline said 539 — that counted every row, not the post-flip walks.) The 09-06 commit kept every pre-existing caller byte-identical;
it did not evaluate these two. The low-cap lane is NOT affected: it is its own strategy
(`magna53_lowcap`), and the flip was scoped to magna53 only (pinned by
`test_era_d_labels_only_the_flipped_strategy_after_the_flip_date` — a record of the flip's scope,
not a ruling on the lane); ⚖ **RULED by the operator 2026-09-22 ("Yes"): the lane follows MAGNA53's
bracket too** — it is "a lane of MAGNA53, not a setup" (§"Low-cap lane"), it "walks the SAME live
ladder", and the floor question (`ep_mcap_floor_500m_review`) is about names that would trade
MAGNA53's exit. It now passes `"magna53"` like the other two. Its 13 existing rows (all walked
under the +2R partial) are deleted after the deploy — backed up first — so the next nightly
re-walks them under era D from stored bars; the 40-session window covers all of them. This
changes only what the REPLAY prices; which exit the lane would trade if it ever went to paper is
a separate question for that promotion.

⚠ **And the stamp alone was not the whole defect — found before the fix deployed.** All three
walkers pinned the partial at a `TARGET_R = 2.0` constant and never passed the stack's
`breakeven_at_r` to `walk_arm`, so passing `"magna53"` by itself would have stamped rows era D
while still walking the +2R stack — a mislabel, worse than the honest era_c stamp it replaced. Each
now builds its target from the stamped stack's `intraday_partial_r` and passes `breakeven_at_r`
with the ORB-R frame (`entry − orb_low`) — since the same evening's review, through ONE helper,
`live_fill_counterfactuals.stack_walk_inputs(rules, entry, orb_low)`, so a lane cannot stamp one
stack and walk another.
Proven by an era D walk of one tape three ways in `test_624_lowcap_lane.py` (no partial and a
gap-through at −1.75R; the +8R partial firing at 18.5; the +3R price arm exiting at breakeven),
each red under its mutation, and by an AST test that every production `walk_arm` call passes
`breakeven_at_r`.

**Anticipated effect**: rows walked from the next nightly run on carry `replay_exit_era = 'era_d'`,
`target_r = 8.0`, a target 8R above entry, and a breakeven arm at +3R. Settled era_c rows keep their stamp and are NOT re-walked: #617's
trigger pools eras by design and segments its action on them, and #593's predicate reads a
trailing 30 sessions, so it rolls onto era D rows on its own. Every caller of either lookup must
now name its strategy (`tests/test_exit_era_callers_name_their_strategy.py`, AST-derived).

**Reversion-flag**: REFINEMENT of the 2026-09-06 per-strategy flip (a caller it missed).

**Status**: shipped, awaiting field validation — the first post-deploy nightly writes era D rows.
WOULD-FAIL-IF: a new row reads `era_d` with `target_r = 2` or a target 2R above entry.
✅ **Low-cap half verified live 2026-09-22 ~21:25 ET:** the 13 rows were deleted (backup
`scripts/probes/_lowcap_lane_replays_backup_2026-09-22.csv`) and re-walked by the deployed code in
`apollo-market` — 13 written, 0 errors, all `era_d` with `target_r = 8`. The other two lanes verify
on the 2026-09-23 nightly.

### 2026-09-13 (late evening, same day) — BELONGING is TWO-STAGE: correlation SHORTLISTS, the nightly assignment judgement DECIDES (bug-fix REFINEMENT, shipped ON, same revert flag)

**Trigger**: the 2026-09-13 replay of the correlation-only rule (n=346 alerts, 120 days) before it
ran a single live tick: belonging at 0.35 would have paid 197 of 346 (57%) against 25 listed, and
the new admissions were wrong on their face — D (Dominion, a utility) → *Hydraulic Fracturing &
Well Completion Services* at 0.45; BKKT (crypto) and QBTS (quantum) → *Satellite Imagery &
Geospatial Intelligence* (0.49 / 0.41); CMPS (psilocybin biotech) → *Custom AI Silicon & Chip
Architecture* (0.38). Operator: *"That is clearly wrong themes for those stocks."*

**What was wrong**: the 0.35 bar was derived for ONE stock against ONE nominated theme (the
assignment gate's sector-test replacement, `docs/analysis/cross_industry_themes_2026-09-13.md`).
The EP read took the BEST correlation across every live paying basket — a mean of 16.9 baskets per
alert (min 4, max 51) — and best-of-many clears 0.35 by coincidence. Raising the bar is not a fix:
at every level it drops IREN 2026-07-20 (a case he wants to work) before BKKT.

**What changed** (`ep_theme_belonging.py`, `theme_engine.judge_theme_fit`, wired in `run_ep_scan`):
- Correlation is now a SHORTLIST FILTER (`BELONGING_SHORTLIST_CORR_BAR = 0.35`, its own constant;
  top `BELONGING_SHORTLIST_THEMES = 3` paying-stage baskets, best first). A shortlist is not
  belonging; `belongs_paying` is False on correlation alone.
- The DECIDER is the fit judgement the nightly assignment pass already makes:
  `theme_engine.judge_theme_fit` asks the SAME question (same prompt body, tool, rules, model —
  since #661, 2026-09-20, through the shared one-call primitive `_assignment_turn`, no longer
  through `_propose_assignment_batch`) against the shortlist only — assign tool forced, no advisor loop, its own
  cost-meter caller `ep_theme_fit` and audit rows `ep_theme_fit_*` (never the nightly's
  `assignment_*` rows, which `data_gated_reviews.yaml` reads as the nightly's health). ONE
  definition of "fits a theme" in the codebase. **belongs = listed OR fit CONFIRMED.**
- Bounded and fail-open to list membership: ≤3 calls per tick (`BELONGING_FIT_CALLS_PER_TICK`),
  ≤40 per day, 15 s timeout, 30 s per-tick wall budget; verdicts cached per (day, ticker,
  shortlist) so a name is judged once a day and a failure is never cached as a verdict; NO call
  at or after 9:30 ET (`_is_premarket` — the #344 posture: the ORB entry path gets cached
  verdicts only); no description → no call; toggle OFF → no call. Every non-verdict
  (`fit_status` failed / timeout / error / budget / off / window / no_description) leaves list
  membership deciding, logged at WARNING with the ticker.
- The call runs inside the scan loop right before the first `_score_ep` — after every gate that
  could still drop the name, with the FMP profile in hand (the nightly one-liner wins where the
  universe has one; the profile paragraph, capped at 300 chars, otherwise). All four scoring
  sites read the verdict through the existing `_theme_bonus_input` seam.
- Shadow row `mi_ep_theme_belonging_shadow` (not yet created in prod, so the CREATE was edited in
  place) records the shortlist (theme/stage/corr JSON), the verdict (`fit_status`, `fit_theme`,
  `fit_stage`, `fit_rationale`) and the UNJUDGED Nascent shortlist — re-readable without a call.
  `reason` vocabulary: listed | fit | shortlisted_rejected | fit_unjudged | below_bar |
  no_history | no_baskets.
- `BELONGING_CORR_BAR` (0.35) stays as the operator-signed single-pair reference for #655's
  assignment-gate swap; the EP path no longer reads it as a verdict.
- What did NOT change: the +10; the stage set (Nascent is still a SEPARATE decision — live, its
  shortlist is recorded unjudged; the backtest judges it with real calls as its own number);
  `_score_ep`; the toggle; every admission gate, stop, target, size.

**Evidence**: stage 1 (correlation, $0 — `scripts/probes/_ep_theme_belonging_backtest.py` on the
2026-09-13 prod pull, `docs/analysis/ep_theme_belonging_backtest_2026-09-13.md`): 346 alerts;
listed 25 by as-of reconstruction (341 of 346 agree with the stored `in_active_theme` flag, which
says 22); **173 unlisted names cleared the shortlist bar = what correlation alone would have
boosted**; 99 carry a Nascent shortlist; 2 have no description anywhere. **Stage 2 — the
judgement — is PENDING: ~US$2 for 171 paying + 99 Nascent calls**, cached to
`fit_verdicts.json` on run one. The sandbox this was built in could neither export the API key
nor sync code to the host, so the one command is recorded in the backtest doc for the operator's
session. Reported the same day it runs: list-only / belonging-with-fit / newly boosted, the four
wrong cases and IREN by name, every new HIGH crossing at each alert's OWN era bar, the Nascent
delta, calls and wall-clock. ⚠ The earlier *"4 HIGHs in 90 days depended on the +10 (SNOW, HOOD
09-03; BLZE 07-31; AEHR 06-17)"* was read at a flat 70: SNOW and HOOD at 77.5 on the separation
side are raw 50, and raw 40 without the +10 presents as 65.0 = the bar, so they do NOT depend on
it; AEHR 06-17 was a MODERATE at 70. The recount at era bars is a line of the backtest.

**Anticipated effect**: newly boosted alerts fall from 173 (correlation alone) to the subset the
judgement confirms — expected a small minority, concentrated in names a theme later filed
(IREN-class); D / BKKT / QBTS / CMPS rejected. Per scan day: ~0.6 unlisted shortlisted ALERTS
(173 over the window's alert days) plus sub-bar graded names, ≤ US$0.30/day at the cap, ~5 s per
call, premarket only. Strictly monotone still: no alert loses a bonus it has today.

**Reversion-flag**: REFINEMENT of the 2026-09-13 entry (same fix; its membership TEST corrected
before it ran live). Not a reversal: the decision to key on belonging stands; only the
correlation-only decider was wrong, for the reason stated above.

**Status**: shipped 2026-09-13 ON (built, NOT deployed), awaiting field validation. VERIFY-LIVE =
on the first premarket after deploy, `mi_ep_theme_belonging_shadow` holds at least one unlisted
shortlisted row with `fit_status` in (confirmed, rejected) — the judgement RAN — the
`EP scan complete` line carries `fit calls N in Nms (c confirmed, r rejected, u unjudged)` with
N ≥ 1, an `ep_theme_fit_llm_proposed` audit row exists, and `api_usage` shows caller
`ep_theme_fit`. WOULD-FAIL-IF: every shortlisted row across a premarket morning reads
`fit_status` in (error, timeout, budget, no_description, window) — the call path is dead; or a
`reason='fit'` row carries `acting_in_theme=false` with the toggle ON — the seam is not wired; or
an `ep_theme_fit` `api_usage` row is stamped at or after 9:30 ET — the window guard failed.

### 2026-09-13 — THEME BONUS keys on BELONGING at alert time, not on last night's ticker list (OPERATOR-DIRECTED BUG FIX, shipped ON, one-flag revertible)

**Trigger**: the operator, 2026-09-13, on the R4 +10 in-theme bonus: *"EP boost should be based on
theme and not stock list."* — *"building a theme is to discover strength in a group, if a stock (EP)
gets recognized to be in the theme, it should get the boost. Otherwise it's kinda backwards, EP will
likely move the stock into a theme but the EP already happened so there's nothing to boost."* —
*"this is a bug, this is wrong, we need to fix it, EP gets boost if it belongs to a theme, regardless
if it's already in a theme or not at the time if EP alert."* On shipping it enabled rather than
dark: *"Is a bug, if we don't like the impact then is a question if themes should boost at all, or
how much, or if themes are right, etc. Those are the legit questions, not if we should boost based
on belonging to theme or it's actually in list, that is the bug."*

**What was wrong**: `run_ep_scan` built `_in_active_theme_set` by unioning the ticker arrays of
Accelerating/Mainstream themes and paid +10 when the alerting ticker was in that set. The arrays
are written by the NIGHTLY assignment pass — membership was a record of what the engine filed last
night. Measured over 120 days, n=346 EP alerts (`docs/analysis/theme_boost_arrives_late_2026-09-13.md`):
22 (6%) were listed on the alert day; 54 joined a paying theme AFTERWARDS, median 4 days later. The
boost systematically arrived after the event it exists to inform.

**What changed** (`agents/market_intelligence/ep_theme_belonging.py`, wired in `run_ep_scan`):
- **Belonging is decided at alert time, NO LOOKAHEAD.** A graded name belongs if it is LISTED (the
  old rule, kept as one way to belong) **OR** its market-adjusted daily log returns (minus SPY's)
  over the 60 sessions ending STRICTLY BEFORE the scan date correlate at ≥ the **co-movement bar
  0.35** with the equal-weight basket of a `THEME_BONUS_STAGES` theme's members (basket needs ≥3
  members with history; ≥30 overlapping sessions; leave-one-out if the name is itself a member).
  Thin history / no baskets / any error → "cannot judge" → list membership decides (today's
  behaviour); the fix can never manufacture a bonus it cannot justify and can never kill a scan.
- **0.35 is the operator-signed bar** for the assignment gate's sector-test replacement, signed the
  same day (admits IREN 0.70+, MSTR 0.65, CMC 0.60, GPN 0.54; rejects OTTR −0.14, ECO −0.11, SEDG
  0.16, AGX 0.29 — `docs/analysis/cross_industry_themes_2026-09-13.md`; reference scale: members
  0.5–0.8, a random board stock ≈0.05). ⚠ Whether it TRANSFERS to this use — a max over ~20
  baskets, not one nominated pair — is what the backtest's null-control curve answers (below).
  Registered in `scripts/gate_provenance_registry.py`.
- **The stage set is ONE named constant** — `THEME_BONUS_STAGES = ("Accelerating", "Mainstream")`,
  read by both the list read and the co-movement read. **Unchanged.** Whether Nascent should also
  pay is a SEPARATE decision (the list read alone would add +32 alerts of 346); it is NOT bundled
  here — bundling two changes made a live flip unreadable and got it reverted earlier the same
  day. The shadow record carries the incl-Nascent read so that decision has live evidence.
- **Toggle `ep_theme_belonging` — REVERSION ONLY, DEFAULT ON** (`db.get_runtime_toggle`, the
  `catalyst_tier_lattice` idiom: `mi_safeguard_state` row `(safeguard='ep_theme_belonging',
  account_mode='global')` > env `EP_THEME_BELONGING_ENABLED` > default true). On a fresh deploy
  with no row and no env the fix ACTS, even if the toggle read itself errors (fail-open to the
  default — the row is the operator's revert lever, not a liveness check). OFF = list membership
  alone, byte-identical to the pre-fix scan (proven end to end in
  `tests/test_ep_theme_belonging.py`). Revert, no redeploy, ~60s cache lag:
  `INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
  VALUES ('ep_theme_belonging', 'global', 'off', NOW(), NOW()) ON CONFLICT (safeguard, account_mode)
  DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();` Nothing in the code writes that row.
- **Shadow record `mi_ep_theme_belonging_shadow`** — one row per scored candidate per day: what
  list membership ALONE and what BELONGING would each have scored (same scorer, same inputs, only
  the theme flag differs), which ACTED (`acting_in_theme`, stamped), the co-movement read behind it
  (best theme / correlation / overlap / basket size), the incl-Nascent read, and the bar / lookback
  / stage set the row was judged under. Writer registered in `preflight_db_updates.SHADOW_WRITER_STATEMENTS`.
- **What did NOT change**: the +10 size; the stage set; `_score_ep` (untouched — the fix changes
  only the VALUE passed as `in_active_theme` at every scoring site); the shortlist pre-score (still
  list membership — the seam is named in the Score section); the `in_active_theme` column's
  meaning on `mi_ep_alerts` / the scan log / the judge payload (list membership, as its DDL says);
  every admission gate, stop, target, size.
- **Cost**: one `mi_daily_closes` query for the board's members + SPY (≈700 tickers × ≈65
  sessions) **per day** — the basket context is cached on (scan date, board signature) because
  neither the board nor prior closes move intraday — plus one ≤20-ticker closes query per tick and
  numpy correlations (≤20 names × ≈120 baskets). Both are logged in ms on the `EP scan complete`
  line; the real number is read from prod on the first market morning (the analysis machine has
  no DB route — see Evidence).

**Evidence**: the DEFECT is measured (n=346, above). The BAR is operator-signed (above). The
BACKTEST — `docs/analysis/ep_theme_belonging_backtest_2026-09-13.md` — replays the same 346
alerts under the new rule with every input strictly before each alert date, recomputes every
score at its OWN era bar (65 presented from 2026-08-22, 50 from the 2026-11-28 scale switch; the per-regime raw bar before — the
earlier "4 HIGHs in 90 days depended on the +10" was read at a flat 70 and must be re-read),
names every alert that would CROSS into HIGH, gives the incl-Nascent number separately, and runs
the null control (the same belonging test on matched non-alerting names the same day, as a curve
over bars 0.30–0.60).

✅ **STAGE 2 RAN 2026-09-14, US$1.79 actual (269 calls, `claude-sonnet-4-6`), verdicts cached —
results: `docs/analysis/ep_theme_belonging_stage2_results_2026-09-14.md`.** Headline: **all four
nonsense matches the operator caught are REJECTED** (Dominion→fracking 0.45, Bakkt→satellites 0.49,
QBTS→satellites 0.41, Compass→AI silicon 0.38), the judgement rejects **160 of the 173** names
correlation alone would have paid, boosted alerts go **25 → 36 of 346**, and the money path is
**ONE definite new HIGH crossing in 120 days** (GFS 2026-05-21, 56.4 → 68.4 at a 65 bar). ⚠ **The
recount corrects our own earlier number DOWNWARD: only 2 alerts are HIGH today because of the +10 at
their own era bar (MRVL 08-19, ERO 09-08), not 4** — the 4 was read at a flat 70.

🔴 **AND THE OPEN ONE: IREN — the #491 case this work came from — is REJECTED, and not by the
judgement.** Its paying-stage shortlist on 2026-07-20 held *Custom AI Silicon* (0.53) and *Wafer
Foundry* (0.44); IREN is neither, so the rejection is correct. Against the **Nascent** shortlist the
judge CONFIRMS it to *Bitcoin Mining & Crypto Infrastructure Operators* at **0.80**. **That theme was
Nascent, and `ep_detector.py:3186` pays only Accelerating/Mainstream** — the #368 exclusion, now
measured on his own must-work case. Letting Nascent pay would add 11 confirmed alerts (11 → 22 of
346) for 1 more new HIGH crossing. ⚖ **That is a detection criterion and stays HIS call — it is NOT
part of this fix and must not ride along with its deploy.**

Per the operator's ruling above the
backtest is a REPORT on a bug fix, not a gate on it: an alarming number is reported the same day
and the revert lever is his; it does not quietly disable the fix.

**Anticipated effect**: the share of alerts carrying +10 rises from 6% (22 of 346) toward the
names the engine already knew a group for (9% paying-stage / 21% any-stage on the day) plus
unlisted co-movers; strictly MONOTONE — no alert loses a bonus it has today (listed still
belongs). The number that matters is HIGHs that clear the bar ONLY because of the +10: the
backtest reports it at the era-correct bar, before vs under the fix. His own pre-registered guess
on the boosted population (cross_industry doc, same day): *"EPs getting boosted shouldn't change
much"* — refuted if bonus-dependent HIGHs rise above ~8 per 90 days.

**Reversion-flag**: REFINEMENT of the 2026-05-17 R4 ship (P2.1c) — same +10, same stage set; the
membership TEST is corrected. Not a reversal of any prior decision.

⚠ **SUPERSEDED 2026-09-13, before a single live tick** — the correlation-only DECIDER below was
replayed and found wrong (a utility in a fracking theme); see the **2026-09-13 (late evening,
same day)** TWO-STAGE entry above — NOT the earlier 2026-09-13 bug-fix entry, which is the one
this text supersedes. The verify condition below refers to a `reason='comoves'` vocabulary that
no longer exists; the live verify is that late-evening entry's.

**Status**: shipped 2026-09-13 ON, awaiting field validation. VERIFY-LIVE = on the first market
morning `mi_ep_theme_belonging_shadow` holds rows for the graded names with at least one
`reason='comoves'` on an unlisted name (or, on a morning with none, rows whose `reason` is
`below_bar`/`listed` with a non-null `best_corr` — the read RAN), and the `EP scan complete` log
line carries the belonging ms. WOULD-FAIL-IF: every row reads `no_history`/`no_baskets`/`no_read`
(the closes query or the basket build is dead), or `acting_in_theme` never differs from `listed`
across a week that includes a `comoves` row with the toggle ON.

### 2026-09-06 (evening PT) — #545 exit tactics are LIVE for MAGNA53 — OPERATOR-SIGNED, supersedes the PROPOSED entry below

**THE RULE BELOW IS NO LONGER A PROPOSAL. It is acting on real money for `magna53` only.**
Operator authorised in-session ("go"). Mechanism, exact SQL, the pre-flip open-position check and
the end-to-end container verification: `exit_discipline.md` 2026-09-06 (evening PT) — that file
owns the mechanism, this one owns the rule.

**What is now live for MAGNA53:**
1. Intraday 1/3 partial at **+8 ORB-R** (was +2 ORB-R).
2. Protective stop moves to entry when price trades **+3 ORB-R** above entry — **whether or not a
   partial has fired**, which was previously impossible (breakeven only existed inside
   `execute_partial_exit`).
3. Trail line and trail timing **UNCHANGED**: still `max(SMA10, SMA20)`, still acting intraday.
   Both alternatives were tested and both lost (loose trail −9.0R, close-only −5.3R, each paired on
   the trades where both arms settled).

**Evidence** (65 admitted MAGNA53 era-C trades, replayed under the era-C stack): **+3.54R → +12.10R**
settled (+5.47R → +15.04R marked across 67 including open rows). Trades reaching 3R **0 → 5**. With
the two biggest winners removed, **−2.40R → +4.78R** — so it is not carried by two names.

**Cost, accepted with eyes open:** winners fall **36 → 23 of 65** (a 55% hit rate becomes 35%) and
the median goes **+0.21 → −0.26**. This is the operator's standing ruling that the tail is the
ingredient and the median can be managed, applied.

⚠ **IN-SAMPLE.** 30+ cells and the selection all ran on the same 65 trades; there is no holdout.
Taking the plateau's middle over its peak mitigates this; it does not make it out-of-sample.

⚠ **KNOWN DEVIATION from the replay:** `scan_profit_triggers` polls every 5 minutes while the
harness arms on the bar's HIGH, so a same-day arm-then-stop that the replay ABSTAINS on will occur
live. Documented before the flip, not discovered after.

**NOT YET VERIFIED-LIVE — a rule is not live until it has fired once.** Confirm on the next MAGNA53
fill that the profit trigger's target is `entry + 8 × (entry − orb_low)`, from the trigger context /
audit row rather than from this file. ~11 fills in the prior 30 days ≈ one every ~3 days.

**Reversion**: `UPDATE mi_strategies SET profit_trigger_r = NULL, breakeven_arm_r = NULL WHERE
strategy_id = 'magna53';` — acts on the next 5-minute poll, no redeploy.

### 2026-09-06 — #545 PROPOSED exit tactics: partial +2R → +8R, breakeven decoupled and armed at +3R on price — PLUMBING BUILT DARK, values NOT changed (NOT LIVE — awaiting operator sign-off)

**Trigger**: the #545 entry/exit-tactics replay (`scripts/ep_replay.py`, 65 admitted MAGNA53
era-C EP trades, the `era_c` rule-set stack) plus the advisor pass recorded in commit
`9111c1c9`: the recommendation stands, but `constants.PROFIT_TRIGGER_R` was ONE global number
and `order_manager.scan_profit_triggers` selects every filled position with no `signal_type`
predicate — only the R FRAME varied per strategy, never the multiple — so the change could not
be applied to MAGNA53 without also moving every other strategy's partial, on evidence that is
MAGNA53-only. That blocking defect is what this entry ships; the rule itself is proposed here
and changes nothing until the operator flips it.

**The proposed rule (NOT yet acting):**
1. Intraday partial (1/3) at **+8 ORB-R** instead of +2 ORB-R. The 5R–12R range is a flat
   plateau in the replay; 8R is its middle — deliberately not the +12.37R peak cell at 10R.
2. **Breakeven DECOUPLED from the partial**: the protective stop moves to entry when the
   position **trades at entry + 3 ORB-R**, whether or not a partial has fired. Today breakeven
   is applied only inside `execute_partial_exit`, so it exists only after a partial.
3. Trail line and trail timing: **NO CHANGE** (both alternatives were tested and lost — commits
   `eccdee91`, `9a55f8df`, `00dd915d`).

⚠ "R" throughout is the **ORB R frame** — `entry − ORB_low` via
`order_manager.profit_target_r_per_share` — NOT the placed stop distance (era C places the stop
at `entry − 2·ORB-R`). Both mechanisms below frame off that function; neither re-derives it.

**Evidence** (all replay, all on the same 65 trades — see the in-sample caveat):
- Settled result across the 65 trades: **+3.54R → +12.10R** (today's +2R partial with
  breakeven-at-partial vs +8R partial with breakeven at +3R on price).
- Trades reaching +3R and finishing at or above breakeven: **0 → 5**.
- Excluding the two biggest winners: **−2.40R → +4.78R** — the gain is not two carriers.
- The cost, stated plainly: **winners 36 → 23** and the **median trade +0.21R → −0.26R**. More
  trades scratch or lose small; the tail pays for it (memory: measure the tail, not the median).
- ⚠ **IN-SAMPLE.** Thirty-odd grid cells and the selection of this cell all ran on the same 65
  trades with no holdout. Taking the middle of the plateau instead of the peak mitigates
  overfitting; it does not make the number out-of-sample. The out-of-sample path is the #482
  live-fill counterfactual recorder (`exit_discipline.md` 2026-09-03) — adding this exact cell
  as a #482 arm accrues live evidence from day one regardless of when any flip happens. That
  arm is NOT part of this entry.

**Known deviation — replay vs live (named here so it is documented, not discovered):** the
harness arms breakeven on the bar's **HIGH**, while live `scan_breakeven_arms` polls every
**5 minutes** on the bars `track_open_position_extremes` has just persisted. A same-day
arm-then-stop that the harness ABSTAINS on (stop and arm level inside one bar/day with no finer
bar to order them) **will actually occur live**: the poll sees the high, moves the stop to entry,
and the next bars can fill it. Small on this population, but it is a fill the replay never
books, so live results will diverge from the +12.10R figure in that direction.

**What shipped (the plumbing, DARK — every default is today's behaviour):**
- `mi_strategies.profit_trigger_r` (NUMERIC, NULL = the global `PROFIT_TRIGGER_R`) — the
  partial's MULTIPLE is now per-strategy (`order_manager.resolve_profit_trigger_r`). The
  ON/OFF SWITCH stays global: `PROFIT_TRIGGER_R = None` still means no intraday partial anywhere
  and the day-3/5 ladder returns (`live_tracker.run_partial_exits`'s
  `skip_partial_decision=bool(PROFIT_TRIGGER_R)` stand-down is byte-identical). No row is
  seeded with a value, so every target today is `entry + 2.0 × R` exactly as before.
- `mi_strategies.breakeven_arm_r` (NUMERIC, NULL = OFF → today's behaviour: breakeven only via
  the partial) — `order_manager.scan_breakeven_arms`, running right after the profit trigger on
  the same 5-minute poll. With every row NULL it returns `[]` before reading a single position
  or touching the broker. When armed it moves the **full-position OTO stop leg** (the stop every
  MAGNA53 entry carries — NOT the reduced stop `execute_partial_exit` handles) to entry via an
  **atomic price-only `replace_order`**: no cancel, no naked window, a rejected replace leaves
  the old stop live. **Raise-only against the LIVE broker stop** (a stop already at/above entry
  is left alone), **idempotent** (the `breakeven_active` flag is the SQL skip AND a live broker
  read is the real guard), and it composes with the EOD trail because the flag it sets is the
  same one `exit_logic` folds into `max(hard_stop, trail, entry)`. Every terminal failure
  Telegrams; transient ones are `mi_audit_log` only. Full contract:
  `docs/setups/exit_discipline.md` 2026-09-06. Tests: `tests/test_545_per_strategy_exit_levels.py`
  (mutation-proven — nine mutations, each red on the test that names it).
- Both columns are `CHECK (… IS NULL OR … > 0)` at the DB, so a typo can never read as "fire at
  entry". Both are read FRESH each poll (not through the registry cache), so the flip acts on
  the next 5-minute cycle with no redeploy.

**THE-LINE proof (why nothing changes today):** (1) `profit_trigger_r` is NULL on every row →
`resolve_profit_trigger_r` returns the global constant → every target is byte-identical.
(2) `breakeven_arm_r` is NULL on every row → `resolve_breakeven_arm_r` returns None for every
strategy → `scan_breakeven_arms` hits `if not armed_types: return []` before its position query
— zero reads, zero broker calls. (3) No constant's value changed (`PROFIT_TRIGGER_R` is still
2.0), no seed writes either column, no `mi_strategies` row's effective behaviour changed.
(4) A read failure on the new columns falls back to `{}` = the globals = today.

**Anticipated effect**: none until flipped. **When flipped for MAGNA53** (the ONLY strategy the
evidence covers): the partial fires at +8 ORB-R instead of +2 (so far fewer partials — most
trades never reach 8R); the stop moves to entry on the first 5-minute poll after the position
trades ≥ entry + 3 ORB-R, so more trades scratch that today would ride back to the 2R stop;
expected settled improvement on the replay population +3.54R → +12.10R with the caveats above.
The flip is one SQL row per column (in `exit_discipline.md` 2026-09-06), reversible with `= NULL`.
Flip-day duties (same day, per the 2026-08-23 discipline): a dated line in BOTH this file and
`exit_discipline.md`, and bump `system_review._PROFIT_TRIGGER_ERA_START` /
`rule_eras` so the weekly review and the #482 recorder stamp the new era.

**Reversion-flag**: NEW for the per-strategy plumbing and the price-armed breakeven.
REFINEMENT of 2026-08-01 (#508, +2R partial) and 2026-08-08 (#548, breakeven at the partial)
**if flipped** — same direction (harvest later, protect earlier), not a reversal.

**Status**: **PROPOSED — NOT LIVE — awaiting operator sign-off** on the values (8R / 3R).
Plumbing built and tested; ships inert. Revert path for the plumbing itself: set the column
NULL (restores today's behaviour with no code change).

### 2026-09-04 — #624: the low-cap lane ships as a SHADOW RECORDER (NO criteria, floor, stop, target, size or admission change)

**Trigger**: CHPT 2026-09-03 — a $134M name that gapped 33%, ran 46% and closed on the highest
volume in its history — was dropped by the $500M market-cap floor before it was ever scored
(`filter:mcap_too_small: $134M < $500M`, every tick). Operator: *"I'd like to look into this
filter to see if there's an edge to trade smaller caps, perhaps there's a separate lane for
it."* #622 asked the question; #623 put the volume rule on the universe we already trade; this
is the lane, approved 2026-09-04 with four rulings (shadow now with exit work in parallel · own
slot allocation · a LANE not a setup · sizing 1.0).

**The change**: nothing in this setup moves. `lowcap_lane.py` records, at every post-open scan
tick over the full candidate list, every sub-$500M name meeting the rule sentence in §"Low-cap
lane" (with every other gate it failed stamped, plus quoted spread and bid/ask size);
`lowcap_lane_replay.py` walks each one nightly under the CURRENT bracket from its own tick.
Registry row `magna53_lowcap` (shadow, median gate nulled), adapter, nightly job, liveness +
deploy-gate registrations, accrual review `lowcap_lane_graduation_624` bound to the **#545
ENTRY/EXIT TACTICS PROGRAM**.

**Evidence**: `_623_master.jsonl` — n=46 +0.527R, two carriers = 94% of the sum, ex-top-2 +0.03R,
4/46 ≥3R; full read in §"Low-cap lane" and `~/.claude/plans/unified-soaring-cascade.md`. The
evidence supports a SHADOW to resolve the tail rate; it does not support a paper flip (nine rows
on the current stack; two carriers at the thresholds' own coordinates).

**Anticipated effect**: none on production behaviour. ~0.7 lane rows a session on the evidence
(max 2/day); per tick ≤6 names enriched (yfinance profile — **not FMP**, `get_fmp_profile` is
yfinance under the name — one Polygon news read, one batched Alpaca minute-bar read, one batched
Alpaca NBBO read), deduped per (ticker, day). Nightly: one Alpaca minute-bar fetch per new lane
name, one SEC submissions read per filled walk.

**Reversion-flag**: NEW — a recorder. Off switch: `mi_strategies.magna53_lowcap.enabled=false`
(`should_run`). No `rule_eras.ADMISSION_SWITCHES` row: not an admission change (see the note in
that table; the row lands with the paper flip).

**Status**: shipped, awaiting field validation (verify-live: the nightly job in `mi_job_runs` and
the first `mi_lowcap_lane_signals` row on the next session with a qualifying name).

### 2026-09-03 — #482: the stop conflict (08-16 read vs Phase 3) now settles on live fills by ACCRUAL, not another re-slice (RECORD ONLY — no criteria, stop, target, size or admission change)

**Trigger**: Phase 3 (`docs/analysis/545p3_day1_stop_target_runner_sweep_2026-09-03.md`) found
the ORB low and entry − 0.5×ADR beat the live `entry − 2R` stop on the population the current
selector admits (bounds +3.9R / +0.5R) — a direct conflict with the 2026-08-16 entry below,
which was signed on 43 reconstructed April–May trades. Two populations, two answers, and
nothing said so. Operator 2026-09-03: *"After every analysis you just give the opposite rec, I
don't trust any of this."*

**The change**: nothing in this setup moves. A recorder
(`agents/market_intelligence/live_fill_counterfactuals.py`) now writes, beside every MAGNA53
fill, what ORB low / entry − 0.5×ADR / entry − 0.75×ADR would have produced under the live
ladder with the +2R target pinned exactly as §Stop-and-sizing states, and what three harvest
variants would have produced at the live stop — settled on the same stored bars through the
same exit ladder. **Every row is stamped with the ADMISSION ERA that produced the trade**
(`rule_eras.ADMISSION_SWITCHES`, each dated by the FIRST SESSION whose ORB admission ran
under the rule — the 08-19 gap floor was committed 15:37 ET and the 08-25 / 08-27 real-time
flips were 11:02–13:55 ET, so those days' fills were admitted by the OLD stack: 08-20 gap
floor 9% · 08-24 lattice/separation/shortlist · 08-26 RT universe · 08-28 rubric v4 + RT gap
authority · 08-31 extension cap 50 + RS slot rank, plus the alert row's own `rubric_version` / `score_tier` / `judge_grade` /
`grade_engine_authority`), because the operator will keep updating the filters as live EPs
are observed and the population under the recorder will move — the rows are read apart, never
pooled. ⚠ **SAME-COMMIT RULE for THIS file**: an admission-criterion change entered below
must also add its row to `rule_eras.ADMISSION_SWITCHES` (test-pinned in the forward
direction). Full entry, arms, THE-LINE proof and the gate: `docs/setups/exit_discipline.md`
change log 2026-09-03; review `live_fill_counterfactuals_first_read_482` fires at 20 live
era-C fills with the stop arms settled. **The 08-16 stop stays as signed** until that read
(THE LINE: sign-off + N≥10 + the harness).

### 2026-08-30 — #533: within-day slot ranking flips from accidental ALPHABETICAL to prior-day RS (OPERATOR-SIGNED, ONE-FLAG REVERTIBLE, watch lane shipped)

**Trigger**: operator 2026-08-05 ("does it capture the main goal of selecting best EPs in a given
day when there's many?") and 2026-08-11 on SE ("the ranking within same day EP is important").
The #533 analysis then found `process_new_alerts_live`'s `DISTINCT ON (ticker) … ORDER BY ticker,
ep_score DESC` leaves the across-ticker order ALPHABETICAL — ticker name was deciding which alerts
got the five position slots. **Operator ruling, verbatim: "switch to RS rank, but observe going
forward if it deteriorates or other ranking starts to do better."**

**Evidence** (`docs/analysis/533_within_day_ranking_2026-08-30.md` — 15 settled multi-alert
mornings, top-2 vs the same morning's rest, ret5 from day-0 open):

| ranking | median edge | mornings positive | sum of top-2 |
|---|---|---|---|
| alphabetical (incumbent) | +1.6% | 8/15 | −22.9% |
| ep_score alone | +1.6% | 8/15 | −5.3% |
| **prior-day RS composite** | **+8.4%** | **10/15** | **+55.1%** |

Robust to best-day removal (+8.1%) and to excluding 08-11, the in-sample day that inspired it
(+11.8%). Both directions (P14): RS's top-2 misses 4 day-best movers in 15 days — the SAME 4-count
as the incumbent, so the edge is not bought with recall; ranking reorders the board and can neither
add nor drop a name (pinned by test).

**⚠ THE HONEST LIMITS — carried here so they cannot be buried:**
- **~15 mornings is a small n; the error bars include zero for every challenger.** They do not
  include anything positive for alphabetical — the claim is "alphabetical is indefensible and RS is
  the best-evidenced replacement," not "RS is proven." Hence the watch lane below IS half the ruling.
- **Not tested by market condition** — too few days to split.
- **The ep_score row describes the OLD score** (pre-2026-08-22 rework); zero settled multi-alert
  days existed since. The watch's `rank_ep_score` column is how the new score gets its read.
- **Ranking chooses which orders get placed; it does not decide fills** — on 08-04 the top RS pick
  (LIFE) never broke its ORB high and cancelled unfilled.

**Anticipated effect**: no change to WHO alerts or HOW MANY orders go out — only the order they
compete for the 5 slots. Binds only on mornings with more board names than free slots (3 such
cap-blocked days in the 63-day evidence window); single-alert mornings are byte-identical. Expect
the LIFE/ZBRA-over-BTDR shape on the next 08-04-like morning, and `mi_ep_slot_rank_shadow` rows on
every ORB invocation with ≥1 HIGH alert.

**Mechanics**: dedup SQL untouched (byte-pinned); ordering applied in Python
(`ep_slot_rank_shadow.slot_rank_key`: RS DESC → ep_score DESC → ticker ASC); RS from
`latest_complete_score_date` strictly before the alert day (#554 guard); missing-RS names ranked
last, never dropped, logged. Toggle `ep_slot_rank_rs` (default ON; OFF = legacy order exactly);
fail direction = legacy order acts loudly (`slot_rank_fallback` audit row). Watch: 5 candidate
rankings recorded per invocation (raw inputs only, #583 class), both toggle sides, SILENT; review
`ep_slot_ranking_watch_533` fires at 10 settled multi-alert mornings with pre-registered
revert/switch bands (RS median edge ≤ 0 → revert; a challenger +5 points and leave-one-out-positive
→ switch proposal). Tests + 4 killed mutations: `tests/test_533_slot_ranking.py`.

**Reversion-flag**: NEW (this ordering was never a decision before — it was an accident of
`DISTINCT ON`; no prior change-log entry governs it).

**Status**: built + tested in tree 2026-08-30; acts on the next deploy with no flip needed —
`ep_slot_rank_rs` defaults ON (operator runs the deploy; scopes `market-agent` AND `execution`,
since `broker/live_tracker.py` runs on apollo-execution). Then "shipped, awaiting field
validation"; verify-live = `mi_ep_slot_rank_shadow` rows exist after the next morning with a
HIGH alert.

### 2026-08-29 — MAX_EXTENSION_PCT REVERTED 75% → 50% (OPERATOR-SIGNED; the 08-22 loosening rested on corrupt evidence)

**Trigger**: #595 found `mi_ep_missed_outcomes` was crediting names whose PRE-MARKET spike faded
before the open — days that were never tradeable setups — as "winners this gate cost us". The
2026-08-22 loosening was built on exactly that table. Operator, on the corrected read: *"go with
rec, and we'll review this again in future when we have more samples; also if/when we miss a real
strong EP because of this."*

**Evidence** (`docs/analysis/577_extension_cap_recheck_2026-08-29.md`):

| | 08-22 claim | corrected |
|---|---|---|
| winners the gate cost us | 21 | **12** |
| of those, inside the 50–75% band the change admits | (not asked) | **3** |
| the other nine | — | had run **128%–2,264%**, still blocked at 75 |

Replayed the band through the LIVE bracket on minute bars fetched from Alpaca (entry = stop-buy
at the 9:30 bar's high, stop = that bar's low, walked in sequence):

| replay | n | winners | expectancy |
|---|---|---|---|
| **the bracket as it was** | 15 | **0** | **−1.00R** |
| with the +2R half-off rule applied retrospectively | 15 | 3 (constructed) | −0.60R |

⚠ **THE CAP IS NOT THE BINDING CONSTRAINT — THE STOP IS.** Five band names ran **2.9R to 15.2R**
(AKTX +15.2R, HCAI +5.3R, WYHG +3.4R, ERNA +3.3R, BRUNW +2.9R) and every one still paid −1R,
because the 9:30 bar's low was taken out first. Reverting stops us paying −1R to discover that;
it does not make the cohort tradeable. **The lever is bracket geometry (#482), not admission.**

**Anticipated effect**: ~18 names blocked over 5 months that 75% admitted — 3 of which reached
+20% on paper and all of which stopped out. No other criterion changes.

**Reversion-flag**: **REVERSAL** of the 2026-08-22 loosening. Why the prior reasoning was wrong,
not merely incomplete: it counted missed winners off a table that scored pre-market fades as
setups, so its "5 names that ran ≥50% against 1 loser" was not measuring the band's tradeable
population at all.

🔭 **RE-OPEN ON EITHER OPERATOR-NAMED TRIGGER** — (a) the band accrues materially more than 15
scoreable names, or (b) **any single real strong EP is blocked by this gate**. Both are watched
nightly by `missed_outcomes.check_extension_cap_revisit`; (b) Telegrams per-name, because a
review he has to remember to call is one that does not happen.
⚠ **2026-09-28:** (b) now counts only EPs the cap ALONE blocked — a name must also pass the live quality filters (`backtester.filters.check_filters`: ADV, ATR, market cap) on its alert date; the rest are recorded as `extension_cap_watch_blocked_anyway`, not sent. The first firing, SVRN 09-21 (+133% in 5 sessions), failed the live $1M dollar-volume floor ($791k by `check_filters`) — the same floor that blocked its 09-17/09-18 gaps — so it was not missed because of the cap. Each name is sent once (`extension_cap_revisit_sent` rows), and trigger (a)'s counter now counts only the 50–75% band — it had counted every extension-blocked name (104 vs 23 on 09-28), so `extension_cap_sample_ready` had logged nightly since 08-31 on a miscount (audit rows only, never sent). No gate changed.

**Status**: shipped, awaiting field validation. Verify-live = the next scan logs
`already up X% in prior 5 days` for a name in the 50–75% range.

### 2026-08-28 — #593: the sustain rule's revert condition is re-stated as a RATE on TRADEABLE misses (OPERATOR-SIGNED)

**Trigger**: the 2026-08-02 pre-registration — *"a rejected name running ≥+20% once is a review,
twice a revert"* — was literally met at 20 names while the reading was an artifact. The operator
ruled the fix and then twice sharpened it, in his own words:
- *"yes, it's more accurate"* — measure the run from **the level the rule declined**, not the open.
- *"those stocks that we turned away has to be theoretically traded before we count them vs just
  admitted in that stage."*
- *"2nd eval check is ratio, if it's 1 of 100 then it's small vs 1 of 5."* → **X = 10%**, and
  *"aligned with your conditions"* on the two guards below.

**Evidence** (`docs/analysis/sustain_revert_rebased_2026-08-28.md`): 128 `ep_rt_sustain_reject`
ticker-days, 2026-08-03→08-28, 19 trading days, 65 scoreable.

| measured how | breaches |
|---|---|
| ≥+20% from the day's OPEN (the original, unnamed baseline) | 39 |
| ≥+20% from the DECLINED LEVEL (`prev_close × (1+rt_gap/100)`) | 13 |
| …that still held the 9% gap floor at the d0 close | 13 |
| …**and** cleared the $50M dollar-volume floor | **2** |
| …**and** traded above the declined level on d0, so an entry was reachable | **2** |

**Eleven of the thirteen were too illiquid to trade** — never a cost whatever the rule did.
**2 of 65 = a 3% tradeable-miss rate.**

**THE AMENDED CONDITION** (supersedes the ≥+20% arm of the 2026-08-02 pre-registration; the
"first 30 live catches vs the replay" arm is unchanged):

> **REVIEW** when *tradeable misses* exceed **10%** of *scoreable declined names* over a rolling
> **30 trading days**, evaluated only when that window holds **≥30 scoreable declined names**.
> A review raises it to the operator. **It never reverts on its own.**
>
> - *tradeable miss* = a declined name that (a) traded ≥+20% above the price the rule declined
>   (`prev_close × (1+rt_gap/100)`, recorded on every `ep_rt_sustain_reject`), (b) still held the
>   9% gap floor at the d0 close, (c) cleared the $50M dollar-volume floor, and (d) traded above
>   the declined level on d0 so an entry was reachable.
> - *scoreable declined name* = a rejection with a `prev_close` and forward bars. **This is the
>   denominator and it is stated deliberately** — "all rejections" would drift silently as data
>   coverage changes.

**Why each guard exists.** (1) **A rate, not a count**: "twice a revert" across 128 rejections is
not a threshold but a certainty — any gate that declines anything accumulates two counter-examples
eventually, so as written it could only ever fire and never clear. (2) **≥30 minimum**: in a quiet
week with 3 declines a single miss reads 33%; the news-source-quality check has 11 `low_n` firings
of 14 for exactly this reason. (3) **Review, never auto-revert**: this governs a live admission
gate — mechanically reverting trade discipline on a metric is precisely what THE LINE forbids.

**Anticipated effect**: no behaviour change today. The rate reads **3%** against a 10% trigger, so
the condition does not fire; the rule stands on honest evidence rather than a bad yardstick. It
now takes a ~3× worsening — about one tradeable miss every three days against one every ten — to
raise a review.

**Reversion-flag**: **REFINEMENT** of the 2026-08-02 pre-registration. The prior form was not
wrong in intent; it was unfalsifiable in practice because it named no baseline, no denominator and
no window. Nothing about the rule itself changed.

**Status**: condition amended, operator-signed 2026-08-28. **Wired 2026-09-03** as a standing
predicate — `sustain_reject_tradeable_miss_rate_593` in `data_gated_reviews.yaml` — so it
self-evaluates weekly instead of requiring a by-hand re-derivation. **Not yet verified-live**: the
predicate has never executed against prod (verify with `scripts/probes/_593_predicate_verify_2026-09-03.sql`
— read-only, $0). Trigger basis is MFE (max forward high), the looser of the two readings and the
one both prior signed reads used; the settled-close reading (~2.3x lower) is surfaced alongside
whenever the review fires, per the entry's `action_when_ready`, but is NOT the trigger — that swap
is a separate operator decision, not made here. Hand-derived reading (docs/analysis/593_sustain_revert_2026-09-01.md):
4/87 = 4.6% (MFE) / 1/87 = 1.1% (settled), both well under the 10% trigger.

### 2026-09-03 — #593: the "tradeable miss" definition is REWIRED from a price-move test to a bracket replay (OPERATOR-DIRECTED)

**Why**: his own framing — *"the two key things to know is 1) did it turn away real EPs, those
that would've made us 4R+ or 2) to a lesser extent those that would've made us positive return at
all."* A price move is not a trade outcome. Two of the four names the ≥+20%-price-move test (leg
(a) of the 2026-08-28 definition above) flagged — IPST (declined level $9.25 → 5th-session close
$4.71) and WETO ($22.74 → $11.50) — both spiked for minutes and closed **~49% below the level they
were declined at**. They would have been STOPPED OUT by our own bracket; turning them away was
correct, and the price-move test counted them as mistakes.

**THE CHANGE**: leg (a) of the "tradeable miss" definition — *"traded ≥+20% above the price the
rule declined"* — is REPLACED by an actual bracket walk. A nightly recorder
(`agents/market_intelligence/sustain_reject_replay.py`) reconstructs the CURRENT-era MAGNA53 entry
(ORB, the admission ATR gate, the stop-limit-buy trigger in the submission window — submitted at
the reject's OWN tick, never a fixed 09:31) for every net-declined `ep_rt_sustain_reject` name,
and — if it would have filled — walks the SAME live exit ladder
(`live_fill_counterfactuals.walk_arm`, reused). A *tradeable miss* is now: (a) the replayed bracket
realized ≥4R (settled) or is currently marked ≥4R (still open — a running winner must never make
the trigger under-fire), OR to a lesser extent any positive return, (b) still held the 9% gap
floor at the d0 close, (c) cleared the $50M dollar-volume floor. Legs (b) and (c) are UNCHANGED.
The retired price-move legs (peak-high MFE and settled-close, both vs. the declined level ×1.20)
are still stored on every row (`breach_mfe_20`, `breach_settled_20`) for a side-by-side report —
retired as the TRIGGER, not deleted as a measurement.

**THE 10%/30-TRADING-DAY/≥30-MINIMUM MECHANICS ARE UNCHANGED** — only what counts as a miss moved.
`sustain_reject_tradeable_miss_rate_593` in `data_gated_reviews.yaml` was rewired in the same
commit to read the recorder's stored columns.

**⚠ THE THRESHOLD QUESTION THIS RAISES, OPEN, NOT DECIDED HERE**: 10% was calibrated against the
price-move definition (4.4% MFE / 1.1% settled, measured 2026-09-01). A ≥4R replay test is a
strictly narrower bar than "ran +20% at any point," so it will trip far less readily than either
retired basis at the same 10% line — the rate this predicate now reports is **not directly
comparable** to that 4.4%/1.1% history. Whether 10% is still the right number for the ≥4R
definition is the operator's call, to be put to him once the predicate has a real reading (THE
LINE — a revert-review threshold on a live admission gate).

**Reversion-flag**: REFINEMENT of the 2026-08-28 rate mechanics (which stand); REPLACEMENT of the
2026-08-28 breach TEST specifically. Nothing about the sustain rule's own admission logic changed.

**Status**: rewired 2026-09-03. ✅ **DEPLOYED AND VERIFIED-LIVE — confirmed on prod 2026-09-08**,
five days after this entry was written; the "not yet deployed" line it used to carry was correct on
its own date and stale by 09-04. `live_rules.py --drift-only` is what caught it, which is the job
that check exists to do. Evidence read from the database, not inferred: `mi_sustain_reject_replays`
holds **99 rows** through decline-date 2026-09-08, and the nightly job (`sustain_reject_replay`,
18:13 ET) ran **tonight at 18:13:00 ET — 6 candidates, 6 written, 0 errors.**
⚠ **Its first run was NOT clean and that matters more than the pass:** 2026-09-04 21:03 processed
95 candidates and wrote **zero**, failing all 95 on `KeyError: 'volume'`. The re-run at 21:29 wrote
all 95 (14 settled, 56 no-trade, 23 unscoreable, 2 open). A recorder that writes only on success
would have shown an empty table and read as "nothing to record" — the same silent-guard class as
#501. The audit summary line is what made the failure legible.
**Still open, and unchanged by this**: the 10% threshold question above is the operator's call once
the predicate has a real reading.

### 2026-08-28 — STATUS RECORD: two real-time toggles went live and the SSoT never said so

**Trigger**: `live_rules.py --drift-only` at OPEN, 2026-08-28. It flagged that every mention of
`ep_rt_volume_authoritative` and `ep_rt_universe_authoritative` in this file still reads OFF/dark
while both are ON in `mi_safeguard_state`. The change-log entries below are accurate *as of their
own dates* — nothing there is being rewritten — but no entry ever recorded the flips, so the
current state was only discoverable from the database. That is the stale-SSoT failure this
project treats as worse than no SSoT.

**Current state, read from `mi_safeguard_state` (all `global`):**

(Each row states the flip on the toggle's own line — `live_rules.py`'s unrecorded-flip check
reads evidence per-line, so a status split across table cells reads as no evidence at all.)

| toggle | status |
|---|---|
| `ep_rt_universe_authoritative` | **went live 2026-08-25 11:02 ET** |
| `ep_rt_gap_down_authoritative` | went live 2026-08-02 |
| `ep_rt_entry_gap_recheck` | went live 2026-08-02 |
| `ep_rt_sustain_enabled` | went live 2026-08-02 |
| `ep_rt_volume_authoritative` | **went live 2026-08-27 11:19 ET** |
| `ep_rt_gap_authoritative` | **went live 2026-08-27 13:55 ET** — see the #559 entry |

**Anticipated effect**: none — this entry changes no behaviour. It records state that was
already live so the document stops contradicting production.

**Reversion-flag**: n/a (a record, not a change).

**Status**: recorded 2026-08-28. Each toggle reverts independently in ~60s via
`mi_safeguard_state`, no deploy.

### 2026-08-27 — #233: the Perplexity agreement boost is RETIRED; the DISAGREEMENT goes to the judge instead (OPERATOR-SIGNED, rubric rule 7)

**Trigger**: operator reframed the question — *"i'm not too concerned about boost giving us
better winrate, where i see potential value is perplexity or any 2nd model giving us
validation vs catching potential errors, can it do that?"* — then *"let's do both and capture
the results going forward, especially the double counting by judge potential."*

**Evidence** (`docs/analysis/pplx_agreement_boost_233_2026-08-27.md`, two measurements):

*The boost, over 419 alerts with the field populated (373 with a forward window).* Boosted
alerts ran a **smaller** 5-day max move than unboosted — **9.17% vs 11.20%**; HIGH-only 9.70 vs
11.14; agreement alone 8.97 vs 11.53. ⚠ Most of that is a **confound**: the boosted group gaps
15.5% against 18.8%, and the metric scales with gap. Controlling for it (same score band):
6.3 vs 9.8 · 10.1 vs 12.4 · 11.4 vs 11.6 · 12.7 vs 10.5 — worse in two, level in one, better
in one. **Within band there is no signal.** So the boost was a 20% score increase whose only
visible effect was lifting smaller movers over the bar.

*The disagreement, n=174 alerts carrying all three reads of one catalyst* (possible only
because `judge_grade` was persisted and backfilled the same day). The judge disagrees with the
grader's label on 45 of 174 = **26% base rate**. Given Perplexity also disagrees: **33%**.
Given it agrees: **18%**. Recall 29/45 = **64%**, precision 29/87 = **33%**. **When both flag
the same alert they agree on direction 25 times out of 29 (86%)**, and both lean the same way —
label too generous.

⚠ **N-honesty**: 174 alerts, and the judge is **not ground truth** — this is model-vs-model.
No claim is made that either critic is right, only that they co-occur.

**Anticipated effect**: (1) every alert's `confidence_multiplier` is now 1.0, so scores fall
~17% for the ~40% of alerts that were being boosted — expect fewer of those to clear the bar,
which is the intended correction, not a regression. (2) On alerts where the second model
disagrees (about half), the judge sees one extra block. Agreement renders **nothing**, so those
prompts are byte-identical to before. `MIN_GAP_PCT`, the tier logic, safeguards, sizing and the
ORB window are untouched.

🔁 **THE DOUBLE-COUNTING WATCH — the operator asked for this by name.** The judge already reads
Perplexity's `[Web summary]` TEXT, so its grade is **not** an independent witness; treating it
as a vote counts one source twice. Two defences shipped: **rubric rule 7** tells the judge to
use a disagreement as a prompt to re-read the evidence and to keep its own read if unmoved; and
the **monthly judge review now reports `sided_with_second_opinion` split on the ship date** —
how often the judge landed on the second model's grade before it was told, versus after. Flat
across that boundary = the instruction is holding. A jump = the judge is voting, and rule 7
needs revisiting. Cohorts under 20 print as "not yet readable".

**Reversion-flag**: NEW for the second-opinion block. **REVERSAL** of the agreement boost, live
since the Perplexity integration — it was shipped on the assumption that two models concurring
is evidence about the catalyst. That was never measured, and the measurement above does not
support it. Reversion = restore `confidence_multiplier = 1.2` on the agreement branch; it is a
code change, not a toggle.

**Status**: shipped, awaiting field validation. Rides the SAME `RUBRIC_VERSION` bump and the
SAME robustness-eval rerun as the #602 axis split rather than paying for a second one
(batch-judge-regrades discipline). Verify-live = the next alert where Perplexity disagrees
shows the block in the judge's prompt, and the monthly review prints both cohorts.

### 2026-08-27 — #559: the real-time gap decides the 9% floor in BOTH directions — `ep_rt_gap_authoritative` ON (OPERATOR-SIGNED, LIVE, one-flag revertible)

**Trigger**: operator, on being told the delayed price still decides the floor for names
already on the morning list — *"justify using a delayed data, i don't get it"*, then
*"bugs need to be fixed, if there's other consequences of the fix, then fix those too."*
The held reason was never data quality; it was grading cost. So the cost got measured.

**Evidence** (`docs/analysis/rt_gap_up_authority_559_2026-08-27.md`): the 2026-08-01 entry
below priced the up-half at **+25.0 candidates/day** and held it on the LLM-latency budget
before the 09:45 cutoff. That counted `ep_rt_floor_flip_up` EVENTS — undeduped across
5-minute ticks, including ticks after 09:45, and without checking whether the name was
already in the funnel. Deduped to ticker-days, in-window only, 40 days to 08-27:

| what the flip-up actually was | ticker-days | per day |
|---|---|---|
| already evaluated, died downstream anyway | 301 | 10.8 |
| alerted anyway (delayed caught up in time) | 49 | 1.8 |
| **never evaluated — the true new admits** | **70** | **2.5** |

**The new grading load is 2.5 names/day, not 25 — the objection was wrong by 10×.** Nine in
ten flip-ups are names already looked at; for those the switch changes WHEN they are seen,
not WHETHER. What the 2.5/day are worth (`mi_daily_closes`, 61 scoreable): hold-to-day-5 is
−0.9%, 28 up / 33 down — a coin flip; but 26 of 61 (43%) traded ≥10% above the day-0 close
within five days (BRUN +26.0, ENTG +21.8, CECO +19.6, TTMI +18.0, BCRX +16.8, PI +16.6).
⚠ Baseline is the day-0 CLOSE, not the ORB entry, and carries no stop — an upper bound on
what the switch can add, NOT a forecast, and the 70 were never graded so an unknown share
would die at the catalyst/score/ADV gates anyway.

**Anticipated effect**: ~2.5 additional graded candidates per day, and earlier evaluation
for ~10.8/day that are currently seen only once the delayed feed catches up — the TWST
2026-08-19 failure mode (admitted 09:45:11, eleven seconds after the ORB window shut). No
threshold moved: `MIN_GAP_PCT` stays 9.0%, scoring, safeguards, sizing and the ORB window
are untouched. Polygon `prevDay.c` remains the sole gap denominator.

📌 **OPERATOR'S STANDING RULE FOR WHAT TO DO IF VOLUME BECOMES A PROBLEM (2026-08-27,
verbatim)**: *"If and when the volume becomes an issue, it means either 1) we need stricter
filters because we're admitting garbage or 2) they aren't garbage and we have genuinely good
potential winners (not that they must win), and that is a good thing but may mean we need to
adjust our holding cap, etc."* — i.e. rising volume is a signal to diagnose WHICH of those
two it is, never a reason to revert the switch. Reverting on volume alone would restore
deciding on a price we know is stale.

**Reversion-flag**: NEW for the flip-UP half. The REMOVE half went live 2026-08-01 (entry
below); this completes the toggle it was split out of. Reversion = set
`ep_rt_gap_authoritative` back off in `mi_safeguard_state` — ~60s, no code change, no deploy.

**Status**: **LIVE — operator signed off 2026-08-27 ("flip it"), flipped 13:55 ET.** Toggle
set in `mi_safeguard_state` (`ep_rt_gap_authoritative` / `global` / `on`); both containers
confirmed reading `full=True down=True universe=True` (apollo-market and apollo-execution).
Awaiting field validation. **Watch, both already instrumented**: (1) latency against the
09:45 cutoff (`ep_rt_admit` + scan-tick timings) — 2.5 extra candidates at 27s median is
well inside budget, but this is the number that would invalidate the decision; (2) whether
the extra 2.5 dilute the 5 entry slots on a ranker not validated out-of-sample — the P9
concern raised 2026-08-19, which the pricing analysis does NOT answer.

**Re-cut under the era-D exits, 2026-10-10 (corrected after independent verification)** (`docs/analysis/559_era_recut_2026-10-10.md`,
alert days 2026-09-08 → 10-09, stored bars only, recommendation only). ESTABLISHED: with both
switches acting, 75 names first crossed the 9% floor in real time at 09:30–09:44 over 24 trading
days (3.1/day); the live scan turned 41 away at mechanical gates and 28 at the grade, alerted 5
(2 HIGH) and 1 never held the floor. Replayed wholesale under the current exits the class still
loses (−0.33R mean over n=39; the 33 that reached the grade or alerted at −0.42R over n=19); the
two ≥8 ORB-R names the grade saw (NUAI, FWDI) were turned away there, and FTK, the third, died at
the volume gate and cooldown before it. The entry-time gap gate's 3 blocks were 2 correct saves
and 1 reclaim that cost nothing. None of the 5 HIGH alerts lost to the 09:45 window was lost to
admission or the feed's delay (SNPS/TLN/VST were below 9% at every earlier 5-minute tick; ONON/ACN
were admitted pre-open and scored under the bar). The switches added PENG for certain and at most
one more live trade (CEG, which the delayed feed read at 9.3% fifteen minutes later). The +8R
partial filled once in 8 fills (KOD); VICR reached the level on 1 share and the partial sizes
`int(remaining // 3)` = 0 below 3 shares (execution fact, no recommendation). Recommendation on the
page: keep both switches ON, no flip proposal in either direction. Nothing flipped.

### 2026-08-27 — #602: the judge's two decisions get two separate vocabularies, and each states its own one-line reason (OPERATOR-SIGNED, rubric v3 → v4)

**Trigger**: an operator triage of the OKTA 2026-08-27 alert, which said *"demoted from
gamechanger to high"* while nothing had been demoted. Tracing it exposed a naming collision in
the judge's own instructions AND a claim we had been making in five places that was simply
wrong ("the judge's view of the catalyst is advisory"). His words after the fourth confusing
answer: *"every question you answer contradicts itself."* Full account:
`docs/analysis/judge_authority_2026-08-27.md`.

**Evidence**: source-level, not statistical — this is a BUG FIX in a prompt, not a criteria
change, so no N≥10 threshold backtest applies (the classification rule: enforcing a spec the
prompt already states needs no new evidence).
  - `_RUBRIC` rule 2 taught PROMOTES / DEMOTES as verbs about the **grade** ("a catalyst that
    is immaterial for a large company DEMOTES it"), while its closing line specified
    `direction_vs_floor` as *"compares your tier to the floor tier given"* — a **tier** field.
    One vocabulary, two axes.
  - OKTA 2026-08-27 is the reproduction: `judge_tier=HIGH`, `baseline_floor_tier=HIGH` (so the
    tier held), `judge_direction=demote`, and a rationale arguing the **grade** down. The model
    answered the tier field on the grade axis, exactly as taught.
  - Prod, 60 days to 2026-08-27: `grade_engine_authority='judge'` on **145 of 147** alerts, and
    the judge's tier differed from our score's on **43**. This field is on a load-bearing path,
    which is why the fix is sign-off gated rather than a wording tidy.
  - Separately measured while tracing: the judge's own catalyst read differs from the stored
    label on **37 of 145** alerts — that disagreement had never been visible on any surface.

**Anticipated effect**: **no change to any grade or tier by construction** — nothing in the
scoring, the thresholds or the tier logic is touched. Two changes only. (1) `direction_vs_floor`
should now agree with the tier movement instead of sometimes reporting the grade axis; the
display-side note that flags the contradiction should stop firing (it fired on OKTA today).
(2) Two new REQUIRED output fields, `grade_reason` and `tier_reason`, render as a one-line
*why* on the alert's `⚖️ Judge:` and `✅ Decision:` lines. Both are display; a model omission
degrades to the previous rendering and never fails a verdict. Watch for: any drift in the
distribution of `grade`/`tier` after the flip, which would mean the reword moved the judge and
not just its reporting — the robustness eval below is the gate for exactly that.

**Reversion-flag**: NEW. No prior change has touched `direction_vs_floor`'s specification. The
2026-08-27 display-side pass earlier the same day is a separate, already-shipped change that
made the alert say what acted; this one fixes the cause rather than the symptom.

**Status**: shipped, awaiting field validation. Gated on a passing
`scripts/evals/run_judge_robustness_eval.py` run against rubric v4 (~36 calls, ~$1.50) —
deploy gate `[5m/7]` hard-fails until the pass record is regenerated, so no rubric edit can
ship ungraded. Verify-live = the next EP alert carries a `⚖️ Judge:` line with its own reason
and a `direction` that agrees with its tier.

### 2026-08-27 — #490 §6.1: the real-time volume read can no longer reject a name on data that does not exist yet (BUG FIX, DARK — no criteria change, toggle NOT flipped)

**The rule, in plain words:** *a volume bucket that contains zero minute BARS has not been
measured; it is not a reading of zero volume. When the bucket the pace gate is about to use has
no bars in it yet, the real-time number is set aside and the old delayed number decides —
exactly as it does today. Bars that are present and happen to carry zero volume are a real
measurement and keep counting.*

**Trigger**: VEEV gapped 10.7% on 2026-08-27 and was rejected `session_rvol_too_low`
(0.27×) while actually trading ~5× its normal pace. The remedy (`ep_rt_volume_authoritative`,
RT-5) was about to be considered — and would have introduced a NEW false-reject in the other
direction on its first tick of every session.

**Root cause (established from data, not assumed)**: the EP scan's 09:30 tick fires 5–25 s
after the bell. Alpaca has published no minute bar timestamped ≥ 09:30 yet (the 09:30 bar only
closes at 09:31:00), so `get_alpaca_minute_cum_volumes` sums **zero bars** into the session
bucket → 0, while the pm bucket from the SAME successful call is full and correct.
`compute_rvol_at_time` then divides 0 by a healthy baseline → 0.00×.
Evidence, 678 recorded `ep_rt_volume_shadow` / `ep_rt_rvol_gate_flip` rows (2026-07-27→08-27):
- 155/155 rt=0.00× rows are at the 09:30 tick, session anchor, `session_vol == 0`, `pm_vol` large.
- 0/523 rows at every other tick (07:00→09:55, **including 09:31**) have a zero acting bucket.
- 0/678 rows have BOTH buckets zero.
Rivals ruled out: a failed batch returns `{}` and the symbol is then absent from the map, so no
shadow row would exist at all (all 155 exist, carrying real pm volume) — not a call failure, not
a feed gap (prod runs `ALPACA_DATA_FEED=sip`). Not an off-by-one on the bar window: the request
passes **no `end`**, the split constant maps a 09:30 bar to the session bucket, and the 09:31
tick never reads zero — dropping the newest bar would make it. Not a timezone error: `tick_et`
(rendered from `now_et`) spans 07:00–09:55 ET and sits 0–9 min before each row's `created_at`
in ET; a UTC `now_et` would render 11:00–13:55.

**Shipped** (`collector.get_alpaca_minute_cum_volumes`, `ep_detector._rt_anchor_measured` /
`_apply_rt_volume`): the collector now returns `pm_bars` / `session_bars` alongside the volumes.
The authoritative substitution is ALL-OR-NOTHING on the acting anchor having ≥1 bar — anchors,
`today_volume`, `rel_volume`, `projected_vol_multiple` and `volume_source` all move together or
none do (half-enabling it would leave a premarket-only sum silently undercounting `rel_volume`
and the open-intensity projection). Absent symbol, empty bar list, missing count key, or an
unparseable count all fail to the delayed read — never a reject.

**Shadow telemetry is ADDITIVE ONLY**: `would_rvol_gate_flip`, the event type and the message
are byte-identical. Two new fields ride alongside — `rt_vol_state`
(`measured` / `no_bars_for_anchor`) and `would_rvol_gate_flip_measured` (the verdict once the
fallback is honoured). Reclassifying the recorded flip list is the operator's call
(CHANGE_PROCESS rule 3), so the code records both readings and decides neither.

**Measured on the recorded flip list** (247 flips): the real-time read would ADMIT **87** rows /
83 ticker-days that the delayed read rejected (VEEV, MBUU, OOMA, CHRN, …), and would REJECT
**160** that the delayed read admitted — of which **153 are the 09:30 artefact this fix
removes**. (153, not 155: all 155 rt=0.00× readings sit at that tick, but on 2 of them — ECG
08-05, EHC 08-06 — the delayed read failed the gate too, so nothing flipped.)
The 7 genuine under-admissions are CDNA 07-31, PAYC · CAI 08-06, PSIX 08-07, ATRO
08-12 (all pm anchor, 100–13k premarket shares, delayed 1.06–3.41× vs rt 0.31–0.99× against a
1.0× bar) and FTK 08-05 09:31 · WPP 08-06 09:35 (session anchor).

**⚠ Separate finding, NOT fixed — admission criteria, operator's call.** The *delayed* side of
the 09:30 flip is also a non-measurement. `c["today_volume"]` is `snap["day"]["v"]`, the
full-day cumulative INCLUDING premarket, and `ep_detector` charges 100% of it to the **session**
bucket once the clock passes 09:30. At the 09:30 tick that number IS the premarket total
(median 0.86× the real-time premarket sum, n=155), so OKTA's "15.14× session pace" is premarket
volume divided by a session baseline. FTK and WPP above are the same inflation one and five
minutes later — there the real-time read is the correct one. Reading the real-time volume at
09:31 instead of 09:30 would also remove the artefact, but that changes WHEN the scan measures
and is likewise the operator's call; the fallback is the correct dark-ship fix.

**NOT changed**: `ep_rt_volume_authoritative` stays OFF (no override row; env unset). No
threshold moved — `MIN_SESSION_RVOL` / `MIN_PM_RVOL` are still 1.0×, `MIN_BASELINE_N_FOR_GATE`
still 10. With the toggle OFF the live gate is byte-identical, freeze-tested by AST (the sole
call to `_apply_rt_volume` is nested inside `if _rt_vol_authoritative:`).

**RT-5 precondition**: the design says flip RT-5 ≥3 market days after the gap flip.
`ep_rt_universe_authoritative` went on **2026-08-25 11:02 ET** (mid-session, so 08-25 is not a
full market day under it). Market days after: 08-26, 08-27, **08-28** → the earliest date the
precondition is met is **Friday 2026-08-28**. Today (08-27) is the 2nd.

**Reversion-flag**: none — this is a bug fix to a dark mechanism, not a reversal. Rollback =
revert the two functions; the toggle was never on.

**Evidence**: `scripts/probes/_490rt_shadow_rows.psv` (all 678 rows, captured once, read many).
14 unit tests in `tests/test_490_rt_volume_nodata_fallback.py` including the load-bearing case —
bars present carrying zero volume MUST keep acting, which is what separates this fix from a
blanket "fall back whenever the volume is zero".

**Deploy scope**: both `collector.py` and `ep_detector.py` are in
`scripts/exec_loaded_modules.txt` → `deploy.sh market-agent` (or `both`) **then**
`deploy.sh execution`, two-step, or the running execution container stays stale.

**Status**: in the working tree, uncommitted, undeployed. Toggle NOT flipped.

### 2026-08-22 — ONE GRADE EVERYWHERE: the admission filters read the corrected (lattice) grade (OPERATOR-DIRECTED, REVERSAL of the same-day flip's scope line)

**The rule, in plain words a trader can repeat back:** *every decision about a candidate —
filter, score, tier — uses ONE catalyst grade: the corrected one. A routine-news name gapping
under 12% is skipped, but "routine" means the corrected grade, so a real EP the news grader
mis-labels routine is no longer thrown away before the correction can save it. Under 25,000
pre-market shares is skipped unless volume is exploding (5× pm RVOL) or the gap is 10%+ with a
strong-or-better catalyst.*

**Trigger**: Operator, mid-review of the flip (verbatim): *"why you think it's ok that we
change grading that it's ok to have places to use old grading, if we change something we
change it everywhere, consistency at all times, no forks"* and *"stop justifying bugs because
it's the way it is, either things are right or not."* The flip-day scope line had deliberately
left `_post_grade_filters` reading the RAW LLM grade while `_score_ep` read the lattice
verdict — so a real EP wrongly graded routine at a sub-12% gap (the typical labelled real EP
gaps ~10%; 4 of the 7 ever-graded labelled real EPs came out routine) was binned at admission
before the correction built the same day to save it could act. MRNA 2026-08-19 scored at its
gap-10.0 tick graded `strong` — one grade notch from dying in that filter.

**Evidence** (read-only prod capture `scripts/probes/_lattice_admission_capture_out.txt` +
the #533 shadow eval `docs/analysis/catalyst_tier_shadow_533_2026-08-22.md`):
- *Real EPs killed by the routine-gap<12 filter, BEFORE:* **0 of the 26 labelled real EPs on
  their recorded prod ticks** (Q4 — their routine verdicts arrived AFTER admission via the
  revenue-gate/prose downgrades, or they died on other gates: RVOL, top-20 cap, score<50,
  M&A). The kill is a standing structural exposure, not a recorded event: 19 of 26 labelled
  real EPs gap under 12% at the open, and the grader hands routine to real EPs — any future
  member whose routine verdict lands AT GRADE TIME dies in this filter with no score, no
  alert row, no recorded text. *AFTER:* still 0 recorded (nothing regresses — the lattice
  never demotes a non-routine grade to routine, so the acting-grade filter is monotonic in
  the ADMIT direction, pinned by `test_lattice_never_demotes_any_grade_to_routine`); the
  routine-graded-real-EP class now reaches the corrective and the scorer instead of the bin.
- *Ordinary gappers stopped by the routine filter, BEFORE:* 75 graded ticker-days per 60d
  (42 scan days) ≈ **1.8 killed per scan day**, 68 of them terminal (never alerted that day)
  ≈ 1.6/day. These produce zero alerts today. *AFTER:* a killed name is admitted only when
  the corrective promotes it (fired on 6 of 45 routine live alerts ≈ 13%) and it then still
  faces the score bar: with flat gap credit 10 + strong 15, only ADV$ ≥ $500M reaches raw 40
  (the bar at regime ×1.0) on those terms alone — 12 of the 75 killed ticker-days qualify.
  Expected new HIGH alerts ≈ 75 × 0.13 × 0.16 ≈ **1.6 per 60d ≈ +0.04/day**; upper bound
  ≈ +0.1/day if the $250-500M-ADV rows cross via float/theme bonuses or a Bull ×1.2 regime.
  Baseline: 111 HIGHs / 38 alert days ≈ 2.9/day → **≈ +1-3% alert volume.**
- *R6 pm-shares carve-out (`game_changer` arm, acting side only):* 40 pm-shares-killed
  ticker-days per 60d (all gap ≥ 10), 18 terminal; their grades were never recorded, so the
  delta is a bound, not a measurement: at the graded-pool top-tier rate (43%) × the lattice
  keep-rate (~40%), ≈ 3 per 60d ≈ **+0.07/day** newly bypass the share floor and still face
  the RVOL gate + score. Corrective-rate caveat: the 13% is measured on routine ALERTS
  (gap ≥ 12) — the killed pool (gap 9-12) may differ; the new filter-kill tier records
  (below) measure both channels exactly from day one.
- *Total priced admission delta:* **≲ +0.1-0.15 HIGH alerts/day against 2.9/day** — the
  "materially more noise" alternative (a different gap threshold on the corrected grade) is
  not warranted at this cost; no threshold was touched.

**Anticipated effect**: (1) the routine-gap<12 filter and R6 carve-out condition on the
acting grade — no candidate is filtered on a grade the score disagrees with; (2) ≈ +0.04 to
+0.15 HIGH alerts/day (both channels, bounds above); (3) filter-killed GRADED candidates now
write `mi_catalyst_tier_shadow` rows (ep_score/live_tier NULL) — closing the ARM-class
evidence hole that made 4 of 7 routine-graded members "undetermined offline"; (4) two rare
consumers change behaviour with the one-grade rule, stated not hidden: a corrective-promoted
routine on an earnings day now enters the revenue gate (≤ ~1 extraction/week, cached
per ticker-day), and a lattice-DEMOTED game_changer with no-fresh-news prose is now eligible
for the #72 prose downgrade (tightening only on the demoted-recap × no-news intersection).

**#72 downgrade Telegram now reports what actually happened, not what the downgrade alone
decided** (Finding 5 fix, 2026-08-2x): two of the #72 downgrade's own prose markers ("no
specific catalyst" / "no specific news") are also rule-4 demotion-marker text, so if the
same prose also names a concrete company event, the lattice can promote the name straight
back out of routine — the message now sends AFTER that final resolve and names whichever
grade actually acted, instead of asserting "will not promote to HIGH" before the corrective
has had a chance to run.

**Reversion-flag**: REVERSAL of the 2026-08-22 "Catalyst tier FLIPPED" entry's scope line
("the flip's re-tiering deliberately does NOT extend into `_post_grade_filters` — the shadow
counterfactual was evaluated within the post-filter pool; extending admission would loosen
unevaluated"). That reasoning was WRONG, not incomplete: it preserved a fork in which
admission killed candidates on the exact grade the flip was signed as too broken to act on —
re-creating the measured failure (a backwards grader deciding life-or-death) INSIDE
admission, where a false exclusion leaves no row and no trace (P1/P14); and the loosening it
feared is measurable and small (priced above). Consistency of the acting grade outranks
counterfactual purity of the evaluation pool. Also extends R6 to `game_changer` on the
acting side only — REFINEMENT of 2026-05-17 P2.1b (without it, a lattice promotion would
strip a name of a bypass its old grade earned: a better grade admitting less).

**Status**: built + suite-verified (6061 passed / 7 skipped; 16 new tests in
`tests/test_lattice_admission_consistency.py` pin behaviour, direction, and the
no-second-grade-path source invariant). COMMITTED 2026-08-23; deploys in the
SUNDAY 08-23 after-hours window (21:15-22:15 ET, scope `both`) so it is live for Monday's
07:00-10:00 ET scan — a Monday-noon deploy would land AFTER the morning scan and push the
first live test to Tuesday.
Same ONE revert flag as the flip: `catalyst_tier_lattice` OFF = the raw LLM grade acts at
every point, byte-identical pre-flip behaviour (the flip-day mixed state — lattice score,
raw filters — is deliberately no longer reachable: it IS the fork the operator forbade).

### 2026-08-22 — Grading shortlist ranks by the three-term PRE-SCORE, not gap size (OPERATOR-DIRECTED, ONE-FLAG REVERTIBLE)

**Trigger**: the same-day #533 separation change deleted gap size from the SCORE for running
backwards on real EPs (AUC 0.34, flat gap points, conviction floors 1–3 deleted — all
operator-signed), yet `run_ep_scan` still SORTED the morning's candidates by `gap_pct` and
graded only the first twenty — the proven-wrong measure kept deciding which names get looked
at at all. Operator, on finding it still live: *"how are we still using it after all this
work… that's like saying this is completely wrong for weeks and fixing it for weeks and then
say we still use it."* Second, forward-looking reason: admitting more candidates via
real-time prices (#584-class widening, separately dated) would push more names into the same
20 slots, still ordered by the wrong key — the shortlist had to be fixed before admission
widens.

**Evidence**: Stage 0 replay of all 16 cap-attributed labelled real EPs
(`docs/analysis/shortlist_survival_stage0_2026-08-22.md`) + the pre-score replay of every
logged scan day (`docs/analysis/shortlist_prescore_replay_2026-08-22.md`). **Stated plainly:
Stage 0 measured the recovery at "at most one name"** (SNOW 05-07, conditional on an ungraded
catalyst; demonstrably recoverable end-to-end: zero — the wall behind the cap is the score
bar, not the cap). **So the justification is COHERENCE (a measure proven backwards must not
decide who is looked at) and FUTURE-PROOFING, not retention recovery.** What the re-ranking
demonstrably improves: the liquidity axis ranks all five of the killed set's biggest
R-winners (MU/SNDK/BE/ARM/SNOW) inside the top 20, where gap ranked them 20th–100+.
Weight-table basis: liquidity (15, weight 3 — ex-ante 20d ADV$ AUC 0.72, the best measured
signal), gap (10, weight 1, FLAT — operator signed "stop paying for gap size"), theme (10,
weight 1 — mirrors the live R4 bonus). `extension` / `prior_3m` / `adv_trend` /
`cooldown_proximity` deliberately EXCLUDED: the prior-momentum penalty was deleted the same
day for firing on real EPs and junk at identical rates (31% vs 32%); the others are
unmeasured — a term enters only with a measured direction. A starting table, not a fitted
one. Tie-break policy (required — Stage 0 found a 9-way tie at the rank-20 cut): continuous
ADV$ desc, then ticker asc; never gap.

**Anticipated effect**: the graded 20 change on flood mornings — liquid moderate-gap names
(the real-EP profile) enter the shortlist; thin max-gap names drop past rank 20 (logged, not
graded). On thin boards (<20 candidates) behaviour is identical — everyone was graded before
and still is. Alert VOLUME should not move materially (the score bar is unchanged); alert
COMPOSITION shifts toward liquid names. Watch: a labelled real EP falling out of the
shortlist · HIGH alerts halving vs the prior 30-day average · two consecutive silent days.
Every candidate + both orderings recorded per tick in `mi_ep_shortlist_shadow` (raw inputs
only), so the counterfactual stays measurable at $0.

**Reversion-flag**: NEW (the ordering had never changed since inception; the cap VALUE 20 is
unchanged, now named `ep_rubric.SHORTLIST_SIZE` + registered in
`scripts/gate_provenance_registry.py`). One revert flag: `ep_shortlist_prescore` runtime
toggle / `EP_SHORTLIST_PRESCORE_ENABLED` env, default ON — OFF restores gap ordering exactly
(~60s, no redeploy), pinned by `tests/test_ep_shortlist_prescore.py`.

**Status**: shipped — `ep_shortlist_prescore` / `EP_SHORTLIST_PRESCORE_ENABLED` confirmed ON
(code default, no DB override, env unset in both containers — prod read 2026-08-23). Field
validation still pending: `mi_ep_shortlist_shadow` holds 0 rows (no trading day has run since
this deployed — today is Sunday). Verify-live = rows for EVERY candidate (not just twenty) on
the next trading morning with `acting_key='prescore'`.

### 2026-08-22 — Near-miss band [50, 65) restored in the morning briefing, VISIBILITY ONLY (operator-directed) [#533 follow-on]

**Trigger**: the rescale below (same day) correctly removed the MODERATE *tier* and, as a side
effect, left `[50, 65)` completely silent — no row, no reason, no trace anywhere the operator
looks. Operator: *"we don't need separate alerts but we have a section for close but misses,
or moderates, can we put them there? I want them recorded in case we miss real EPs there."*
This is P1 in his own words elsewhere: a false exclusion that leaves no trace is invisible and
therefore uncatchable.

**Build**: the morning briefing's existing EP ALERTS section (`_format_ep_section`,
`agents/market_intelligence/briefing.py`) now renders a `👀 Near-miss (50-65, recorded only —
not tradeable)` block sourced from `mi_ep_scan_log` rows where `score_tier IS NULL` and
`50 ≤ ep_score < 65` (presented scale) — rows `ep_detector.py` already writes on every
score-based skip (`_scan_row`, the `continue` at the `ep_score < ep_threshold` check). No new
column, no new table, no new Telegram surface — a pure read of what was already being
recorded. Ticker/score/gap/catalyst per name, capped at 12/day with an overflow count; the
header gains an `N near-miss` count. The pre-existing generic 5-slot "Near misses:" catch-all
line is untouched except that it now excludes tickers already shown in the dedicated block
(no double-count).

**⚠ The trap this build does NOT fall into** (named in the rescale entry below): re-arming
`ep_rubric.resolve_moderate_cutline` to return `50` on the separation side would give these
candidates `score_tier="MODERATE"`, which would (a) re-arm the earnings-day MODERATE→HIGH
override — turning some near-misses into real HIGH alerts / ORB entries, a criteria change the
operator did not ask for — and (b) make them cross-strategy-allocator slot contenders. Neither
happened: `resolve_moderate_cutline(True)` is still `None`, unchanged. The near-miss band is
sourced entirely from rows where the tier decision is ALREADY TERMINAL (`score_tier IS NULL`,
written after the `continue`, before the override or the allocator ever run) — displaying them
cannot retroactively change that decision. Pinned by `tests/test_ep_near_miss_band.py`:
source-inspection pins on `run_ep_scan`'s ordering (skip-continue → tier assignment →
earnings-override, in that order, must not reorder), a boundary sweep of the real
`resolve_moderate_cutline`/skip-condition over the whole `[50, 65)` band proving `continue`
always fires, an end-to-end check through the real `_score_ep` with a gap≥10%/game_changer-
adjacent shape (the override's own trigger condition) landing in-band and still resolving to
`tier=None`, and briefing-level tests that the band never double-counts a real MODERATE/HIGH
row or a legacy-side alert.

**Volume — attempted a $0 measurement, result is INCONCLUSIVE, the 2.3/day figure stands.**
The rescale entry below cites "~2.3 names/day on the #533 corpus" with no saved derivation
(grepped `docs/analysis/` — nothing). First pass (`scripts/probes/_nearmiss_533followon_replay.py`):
pulled every candidate that reached `_score_ep` under the OLD/currently-live rubric in the
trailing 90 days (`mi_ep_scan_log`, last-seen row per ticker/day, 463 candidates over 61
trading days) and re-scored each through the REAL, currently-committed `_score_ep` +
`SCORE_WEIGHTS` (imported, never reimplemented), defaulting `float`/`vol_conviction`/
`theme_bonus`/`confidence_multiplier` to zero/1.0 (none of those inputs are in
`mi_ep_scan_log`): **≈1.4 near-miss names/day** (85/61). Initially read as a correction
(2.02/day HIGH replay landed near the rescale study's modeled 1.81/day, suggesting the
harness was sound) — **advisor review caught that this cross-check doesn't establish
faithfulness**: the omitted inputs are worth up to +25 presented points (theme +12.5, float
+6.25, vol_conviction +6.25, plus the ×1.2 agreement multiplier), against a band only 15
presented points wide, so a coincidental match on HIGH volume says nothing about the
near-miss band specifically.

**The actual faithfulness check** (`scripts/probes/_nearmiss_harness_faithfulness_check.py`):
replayed the same 463 candidates through `SCORE_WEIGHTS_LEGACY` + the per-regime bar (the
rubric that ACTUALLY produced each row's stored historical `ep_score`) and compared
row-by-row against that stored value. Result: **median diff −6.0, mean −5.0, only 27% within
±5 points, 51% under-scored by more than 5** — the harness systematically UNDER-scores
because the omitted inputs matter as much as the advisor flagged. That makes the missing-input
bias larger than the 1.4-vs-2.3 gap itself, in a non-monotone direction (missing points both
keep candidates out of `[50, 65)` from below AND keep them from crossing 65 into HIGH), so
**1.4/day is not reported as a correction of 2.3** — the honest read is "near-miss volume is
probably order 1–3/day, consistent with the cited ~2.3, not shown wrong." The 2.3/day figure
stands uncorrected; this paragraph exists so the next person doesn't re-trust the first-pass
1.4 number without re-running the faithfulness check.

**Does the band have data by 9:00 AM ET send time? Checked, yes.** The EP scan job runs every
5 minutes 7:00–9:55 AM ET (`scheduler.py::_ep_scan_job`; the 09:00 scan is run by the morning brief itself since 2026-10-17); the morning briefing sends at a
fixed 9:00 AM ET (`CronTrigger(hour=9, minute=0, ...)`, `JOB_MORNING_BRIEFING`). Prod check
(trailing 15 trading days, read-only): scored rows (`ep_score IS NOT NULL`) start landing at
7:00–7:20 AM ET on 14 of 15 days, with 5–247 scored rows already recorded before 9:00 AM ET
on every one of those days; the one exception (2026-08-21) was a scan outage (2 scored rows
all day, first at 9:55 AM) unrelated to this change. The near-miss block will have real
candidates to show on ordinary trading days, not render empty by default.

**Reversion-flag**: none needed — this is a display-only read, not a scoring/tiering change,
so it carries no criteria risk and nothing to revert on `ep_score_separation`. On the legacy
side (`ep_score_separation` OFF) the band is always empty by construction: a legacy score in
`[50, 65)` already gets `score_tier="MODERATE"` via the pre-existing cutline-50/per-regime-bar
path (a REAL alert, shown in the main EP ALERTS list, untouched by this change) rather than a
scan_log skip row, so the two surfaces can never collide.

**Status**: shipped (commit `7218aadc`, an ancestor of the running prod checkout `8bcf6ff0` —
verified 2026-08-23). No toggle — display-only read, reversion-flag is "none needed" (above).
Field validation still pending: no trading day has run since deploy (today is Sunday).
Verify-live: first morning briefing with a sub-65 candidate shows the near-miss block;
`mi_ep_alerts` gets zero new `score_tier='MODERATE'` rows on the separation side (unchanged
from today).

### 2026-08-22 — RESCALE: the separation score presents as 1.25×raw+15, bar expressed as 65, dead 50 cutline removed (PRESENTATION ONLY — ALERTING SET PROVEN IDENTICAL) [#533]

**Trigger**: the separation change (below) fixed the ORDERING but broke the READABILITY: every
score fell, the bar had to drop to 40 — BELOW the legacy 50 cutline — leaving the bands
incoherent and the MODERATE band empty. Operator: *"the proper fix to make this make sense is
to increase score of EPs, lower score of non EPs and keep bar at reasonable level... maybe
that's just cosmetics, but it is easier to read and understand."* He reads these numbers on
his phone to judge alerts — a score whose bands mean nothing is a worse instrument even when
the filtering is right.

**Evidence**: this is a presentation change — the evidence burden is the PROOF THE ALERTING
SET CANNOT CHANGE, not new outcome data. (a) By construction: one strictly-increasing affine
transform (`presented = 1.25 × raw + 15`) applied to the FINAL score — after the conviction
floor (which forces raw pre-multiplier) and after the regime multiplier — with the bar mapped
through the same function (65 = T(40)); `s ≥ bar ⟺ T(s) ≥ T(bar)` for any strictly-increasing
T, floor-forced scores included. (b) By test (`tests/test_533_rescale_invariant.py`): decision
identical before/after on the 69-case boundary fixture, the 26 labelled real EPs × 3 grades ×
3 multipliers × 2 liquidity scenarios, a 2,700-shape input grid, and an exhaustive 0.1-step
sweep of the raw axis through the bar (1.25 = 5/4 is binary-exact: raw 39.9 → 64.9 skip,
40.0 → exactly 65.0 HIGH — no rounding flip). (c) Placement on the measured #533 corpus
(existing captures, $0): real EPs at known grades present ≈ 67-105 (alerting members 67.5 /
67.5 / 90 / 105), routine ordinary gappers ≈ 30-52 (median 40.5), scale floor 27.5. The
targeted "ordinary gappers in the 30s" holds for the routine-graded modal gapper; the
strong-graded half of the control mix presents in the 50s-low-60s BELOW the bar — that overlap
is the rubric's real resolution (within-day AUC 0.649), not a scale artifact, and no
order-preserving map can shrink it. The `50` cutline: mapped (T(50)=77.5, above the bar) and
removed are behaviourally IDENTICAL (band empty either way); removed is chosen because a
cutline above the bar is a dead number that misleads. Alert-volume consequence of removal:
ZERO — the band has been empty since the separation flip.

**Anticipated effect**: zero change to what alerts — same tickers, same days, same tiers
(HIGH volume, ordinary share, reachability all exactly as the separation entry priced). What
changes is every operator-facing number on the separation side: HIGH alerts read 65-115ish
instead of 40-72 (MRNA 105 Bull / 90 non-Bull), junk reads ~30s-40s, the bar is a round 65,
and skip reasons read `score N < bar 65` (the reason-string consumers in `missed_outcomes.py`,
`briefing.py`, `ep_selectivity_breakdowns.py`, `ep_latency_audit.py` were taught the new form;
bucket name `score_below_50` kept stable). `mi_ep_score_shadow.sep_score_*` is on the
presented scale from this change on — the row's own `sep_bar` column stamps the scale (40 =
pre-rescale raw rows, 65 = presented). `mi_ep_alerts.ep_score` likewise moves to the presented
scale on the separation side (scale changes at the deploy boundary, as it already did at the
separation flip). MODERATE band: none while the flag is ON (was already empty); reappears
intact on revert.

**Reversion-flag**: REFINEMENT of the 2026-08-22 separation change (numeric expression only —
no weight, tier cut, or raw threshold moved; `SEPARATION_BAR_RAW` stays 40). Rides the SAME
one revert flag: `ep_score_separation` OFF → `SCORE_WEIGHTS_LEGACY` has `output_scale: None`
(explicit override — the `{**SCORE_WEIGHTS}` spread would otherwise inherit the transform), so
flag OFF presents the old raw scale + 50 cutline + per-regime bars byte-identically — still
pinned by the 69-case stage-2 baseline (`tests/test_ep_score_stage2_refactor.py`, green).

**Status**: shipped (commit `ba664767`, an ancestor of the running prod checkout `8bcf6ff0` —
verified 2026-08-23), acting via the same `ep_score_separation` flag as the separation change
below (confirmed ON, code default, no override, env unset in both containers). Presentation
change with a proven-identical alerting set, no new operator sign-off sought on WHAT alerts
(nothing about that moved); the scale choice itself implements his quoted ask. Field
validation still pending: `mi_ep_score_shadow` holds 0 rows (no trading day has run since
deploy). Verify-live: first separation-side HIGH presents ≥65 with `sep_bar=65` in
`mi_ep_score_shadow`.

### 2026-08-22 — SEPARATION: flat gap credit + floors trimmed to branch 4 + uniform HIGH bar 40 (OPERATOR-SIGNED, ONE-FLAG REVERTIBLE) [#533]

**Trigger**: the operator's own frame, which produced the card: *"there's two parts to this
coin, real EP to score higher and non real EP to score lower, the combo will make lowering
the bar, or setting the bar anywhere more meaningful in terms of filtering properly."* The
separation study then measured where an ordinary gapper's HIGH score actually comes from:
**71% of it is payment for gap size** (30 raw points from the 25/20/15/10 ladder + 41 from
the conviction floors, both keyed on gap), and **93% of ordinary HIGHs needed a floor to
clear their bar**. On the priced result the operator signed: **"ok, let's go, similar to
before, we have fixing EPs so bias for action but keep tracking existing if we make
changes."**

**Evidence**: `docs/analysis/score_separation_533_2026-08-22.md` (+ the bar pricing in
`ep_threshold_rederivation_2026-08-22.md`) — 26-member #577 fixture vs the 1,100-row tier-A
gap corpus, all from existing captures, $0:
- Floor branches 1-3 bind on 28% of ordinary admissible gappers vs 8% of real EPs (mean lift
  +9.9 vs +2.1 pts) — only 3 of 25 members gap ≥15%, so those branches are structurally
  reserved for ordinary gappers. Gap ladder: AUC 0.34 on real EPs (runs backwards).
- The package (flat 10 + delete branches 1-3 + keep branch 4): within-day AUC 0.537 → 0.649;
  ordinary gappers scoring above the median real EP 62% → 38%. Each half alone buys ~+0.04;
  together +0.11 — points and floors are BOTH gap payment, one axis.
- **Bar 40 = the volume-neutral choice**: 1.78 modeled HIGH/day vs 1.81 today (about one
  FEWER alert a month) with **all 18 floor-alive real EPs reachable** at a top catalyst grade
  (vs 6 today). It is the ONLY setting that holds today's alert volume — and ONE number to
  change if the operator wants fewer alerts (45 cuts alerts ~55%, 50 cuts ~77%).
- ⚠ Caveats, stated honestly: the label is IN-SAMPLE (discovered on this data), 13 of 26
  members fall on one session, **only 7 of 26 were ever graded**; the reachable-@game_changer
  columns are CONTINGENT on the new catalyst lattice awarding the top grade (the bar buys the
  option, the grader exercises it); **the grade wall still holds QCOM and AMD at any score
  shape or bar** (routine-graded; no score change fixes the grader); and bar 40's ABSOLUTE
  volume rests on the relative anchor (the corpus omits $5-10 and sub-$50M-day names). Honest
  out-of-sample judge: the post-07-16 label window (~mid-October) + the live record below.

**Anticipated effect**: HIGH volume roughly unchanged (~-1 alert/month); the HIGH stream's
ordinary share drops ~97% → ~90%; real EPs stop being arithmetically excluded in non-Bull
regimes (today's Correcting bar 75 sits 10 points ABOVE a perfectly-graded real EP's ceiling);
MRNA-class (gap ≥10 + game_changer) keeps firing via the kept branch 4 (60 ×1.2 = 72). The
score<50 MODERATE cutline keeps its value and its MODERATE role (NOT ruled on) — but the HIGH
decision now runs FIRST, because the priced bar-40 policy counts 40-49 scores as HIGHs
(cutline-first would have silently shipped the bar-50 row, −77% alerts); with the legacy bars
(65-80) the ordering is byte-identical to the old code, so the revert is exact. While the flag
is ON the MODERATE briefing band is empty. Measured from day one by `mi_ep_score_shadow`
(below), not inferred.

**Reversion-flag**: NEW for the flat gap credit and the uniform bar; **REVERSAL of the
2026-03-20 conviction-floor design** (`77179405`/`63eda07a`: "a 20%+ game-changer gap should
score ≥70 on its own", 20%+strong→80) for branches 1-3. Why the prior reasoning was WRONG,
not just incomplete: it took the gap itself as evidence of institutional conviction — bigger
gap, more conviction, floor it above the bar. Measured against the labelled real-EP cohort
five months later, gap size points the OTHER way (real EPs are liquid names at moderate gaps;
the ≥15% region is 3 of 25 members vs 43% of ordinary admissible gappers) — the floors were
calibrated on the big gapper by design and manufactured an ordinary-only tail above every
bar. Branch 4 (10%+gc→60, `ed3e514e` 2026-04-14) is NOT part of that reversal: it was built
as the dead-zone fix FOR a real EP (BE) and is deliberately KEPT (deleting it gains 0.008 AUC
and re-kills MRNA at its 10% read — pinned by `tests/test_533_separation_flip.py`).
**Revert = ONE flag, default ON** (`ep_score_separation` runtime toggle /
`EP_SCORE_SEPARATION_ENABLED` env) — reverts ALL THREE parts together (ladder, floors, bar):
- Instant (≤60s, no redeploy): `INSERT INTO mi_safeguard_state (safeguard, account_mode,
  state, last_transition_at, updated_at) VALUES ('ep_score_separation', 'global', 'off',
  NOW(), NOW()) ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state,
  updated_at = NOW();`
- Permanent: `EP_SCORE_SEPARATION_ENABLED=false` in prod .env + redeploy market-agent.
Flag OFF → `ep_rubric.SCORE_WEIGHTS_LEGACY` (old ladder + all four floors) + the per-regime
bar act — byte-identical old behaviour, proven by the 69-case pre-change boundary sweep
(`tests/test_ep_score_stage2_refactor.py`, fixture captured from the true pre-change code)
+ the end-to-end pins in `tests/test_533_separation_flip.py`.
**"Keep tracking existing" (the operator's condition)**: every scored candidate writes BOTH
sides to `mi_ep_score_shadow` (`ep_score_shadow.py`, catalyst-tier-record pattern) — sep_*
= ALWAYS the separation side at bar 40, legacy_* = ALWAYS the old rubric at the per-regime
bar, and an explicit **`live_side`** column ('separation'/'legacy') stamps which side ACTED,
never inferred from dates. Both sides run through the same `_score_ep`, never a
reimplementation.

**Status**: shipped (commit `51d5200c`, an ancestor of the running prod checkout `8bcf6ff0` —
verified 2026-08-23) — `ep_score_separation` / `EP_SCORE_SEPARATION_ENABLED` confirmed ON
(code default, no DB override, env unset in both containers). Field validation against the
shadow record still pending: `mi_ep_score_shadow` holds 0 rows (no trading day has run since
deploy — today is Sunday). Known seam,
deliberate: display surfaces reading the STORED regime row's `ep_threshold` (briefing regime
line, agent.py why-no-alert prose, allocator's advisory `legacy_eligible` label) still show
the per-regime bar while the flag is ON — `regime.py` and stored rows untouched so the
revert side survives; alerting uses the flag-gated bar. Follow-up if the flag sticks: point
those displays at the acting bar.

### 2026-08-22 — Catalyst tier FLIPPED to the corrected lattice (OPERATOR-SIGNED, ONE-FLAG REVERTIBLE) [#533 Change 6]

**Trigger**: MRNA 2026-08-19 — the operator's canonical textbook EP — graded `strong` at 07:05
and was KILLED at score 21.6 on its 10% gap read; only a freak 33% gap print rescued it. The
clear was luck, not detection — a defect, not an experiment. Meanwhile the live top tier went to
42-44% of ordinary last-60d alerts (near-modal) while at most 1-2 of the 7 graded labelled real
EPs got it. Operator, rejecting the wait-for-October option: *"why wait so long? The premise is
that we got into MRNA by chance, so this is a bug we're fixing, can we do a negative test
instead i.e. flip now and revert when wrong, observe/compare with existing, and have a condition
to test if we're right or not and monitor."* Then, to the flip plan: **"go."**

**Evidence**: `docs/analysis/catalyst_tier_shadow_533_2026-08-22.md` — the shipped lattice
itself replayed (never a reimplementation) over all 264 stored live alerts + the 26-member #577
fixture, one read-only prod capture, $0: (a) MRNA re-tiers strong → game_changer on the
operator's own evidence (unscheduled + forward + 7 other Healthcare names on the day's board)
and clears HIGH at the REAL 07:05 read (72.0 ≥ 65) instead of surviving on the freak print;
(b) ordinary-alert `game_changer` rate 43% → 18% (last 60d; 42% → 19% within HIGHs) — the flip
TIGHTENS, so the risk is missed alerts, not bad ones; (c) the PEG class survives (17 of 52
scheduled GCs keep the top tier on beat+forward; strongs are never demoted); (d) alert volume
≈ neutral on replay (HIGH 187 → 185; +6 MOD→HIGH, −8 HIGH→MOD, −2 MOD→none over ~4 months).
⚠ **HONEST LIMIT: 4 of the 7 graded labelled real EPs (ARM / QCOM / AMD / UMC) are
UNDETERMINED offline** — they died below score 50, so no catalyst text was ever stored and the
routine-corrective cannot be evaluated on them at $0. We genuinely cannot predict the flip's
effect on that class; the monitor below IS the test for it (the negative-test design the
operator chose). Known instrument limits, disclosed not smoothed: the #568 keyword axes missed
INTC 04-24's beat on its truncated surviving text (demoted to strong, still HIGH via the
gap≥20 floor), and sector follow-through is beta-confounded on flood days (raw counts recorded
per row so the lane stays re-cuttable).

**Anticipated effect**: top-tier rate on ordinary alerts drops to ~14-19% (near the 11.6%
graded-candidate base rate — rare again instead of near-modal); scheduled recaps without
beat+forward lose 10 catalyst points (floors intact); MRNA-class strongs promote intraday as
the group repricing fills in (the shadow regrades every tick — the live grade changed intraday
on only 15 of 700 graded ticker-days); net alert volume roughly unchanged. Not fully
predictable: promotions among graded scan-only rows that never alerted (no stored text
offline) — bounded small, measured exactly by the recorder from day one.

**Reversion-flag**: NEW (first live change to tier ASSIGNMENT; the LLM tier definitions,
`_score_ep` weights, thresholds, floors and every filter are untouched underneath — the lattice
is a new one-step re-tier layer on top). **Revert = ONE flag, default ON**
(`catalyst_tier_lattice` runtime toggle / `CATALYST_TIER_LATTICE_ENABLED` env):
- Instant (≤60s, no redeploy): `INSERT INTO mi_safeguard_state (safeguard, account_mode,
  state, last_transition_at, updated_at) VALUES ('catalyst_tier_lattice', 'global', 'off',
  NOW(), NOW()) ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state,
  updated_at = NOW();`
- Permanent: `CATALYST_TIER_LATTICE_ENABLED=false` in prod .env + redeploy market-agent.
Scope lines, deliberate: `_post_grade_filters` still reads the RAW grade (the evaluation
covered only the post-filter pool — extending the flip into admission would LOOSEN
unevaluated); the catalyst cache keeps the raw grade (the lattice recomputes every tick).
Fail direction in code: any lattice error → the raw LLM grade acts that tick, logged loudly.
`mi_catalyst_tier_shadow` keeps recording BOTH sides with CONSTANT column semantics
(`live_quality_*` = raw LLM grade always, `shadow_tier_*` = lattice always) + a `live_side`
column ('llm'/'lattice', pre-flip rows backfilled 'llm') stamping which side ACTED — the
live-vs-old comparison continues uninterrupted and no reader infers the acting side from dates.

**Status**: shipped, awaiting field validation — under the NIGHTLY flip monitor
(`health_checks.run_catalyst_lattice_monitor`, wired into `_post_nightly_audit_job` 17:30 ET,
no new cron; stands down if the flag is reverted). Three revert triggers, any hit → Telegram
naming the trigger + the numbers + the exact revert SQL, plus an audit row: (a) **P1** — a
`tests/fixtures/must_not_miss_eps.py` member graded `routine` by the acting side (announced
once per member; the fixture now ships in the market image so this trigger cannot be silently
dark); (b) HIGH alerts **per stock that gapped** over the last 7 days fall >50% vs the prior 30
days (pooled over trading days, era-scoped to the flip); (c) two consecutive trading days with
zero EP alerts.

**Trigger (b) is measured against GAP SUPPLY, not against a flat baseline (2026-08-26).** It
false-fired twice in two days — 08-24 (`high_volume_drop`) blaming the flip for a fall that
began a week before it, and 08-25 (`zero_alert_days`). Operator: *"we are at the tail end of
earnings season, so gap-ups (and downs) shrink naturally"*, with the constraint that governs
the whole design: *"i don't want to make the assumption that more real EPs happen during
earnings season, just more gap ups (and downs) in general due to earnings, let's not conflate
the two, I don't have any data to say if there's similar effect on real EPs."* So the
denominator is the number of stocks whose OPEN gapped ≥10% above the prior close inside the
D-1 universe floors (prior close ≥ $5, prior-day volume ≥ 50k shares), counted per trading day
from `mi_daily_closes` — a fact we record. **Nothing encodes an expected EP rate, a seasonal
scale factor or a per-month threshold**; the trigger now asks only whether our CONVERSION of
available supply halved. The trigger kind is `high_conversion_drop` (renamed from
`high_volume_drop`, so an audit query cannot silently mix the two statistics).
- **2026-11-28 (#736) — the yardstick was corrected two ways; the 50% bar, the windows, the
  supply count and the lattice are untouched (operator ruling "Aligned": keep the lattice, fix
  the monitor).** The 17:30 run recorded `high_conversion_drop` on all five evenings
  11-23..11-27 while the lattice lowered one name all week. (1) **A market-wide gap day is not
  judged**: SPY open gap ≥ +2% (`_LATTICE_MARKET_GAP_SPY_PCT`) drops the day from numerator AND
  denominator — 11-23 (SPY +5.0%, 524 tickers gapping vs a normal 5–15) was most of the
  window's supply. (2) **A day the scan could not see is not judged**: an
  `ep_candidate_parse_error` row reporting ≥ 1,000 rows with a missing prior close
  (`_LATTICE_PREV_CLOSE_BREACH_MIN_ROWS`) drops the day the same way (11-27: 2,414 rows). The
  breach test uses the worst single scan tick and so errs toward silence. Dropped days are
  logged every run (`trigger (b) judged N recent + M prior day(s); dropped from both sides: …`)
  and carried in the trigger payload (`excluded_days`); a window the exclusions empty is logged
  as "all days excluded". **Supply still counts EVERY ticker, exactly as before. A
  common-stock-only supply (funds/ETFs out of the denominator) was built and DROPPED the same
  day: the replay showed it makes the monitor fire MORE — the denominator falls to single digits
  on quiet days, so one or two alerts swing the rate (it added 09-04, 09-17, 09-29, 09-30 and
  10-05).** The common-stock-only count was carried for one day as a reported-only field
  (`supply_common_stock`); it and the `mi_security_types` join that fed it were removed
  2026-11-29 (no decision used it; the supply filter and count are unchanged). The breach
  threshold has one owner (`_lattice_b_excluded_days`; the audit-row reader returns every
  day's count). **Replay of every
  weekday evening 2026-08-24..11-27** (`scripts/probes/_lattice_fix_1128/replay_out.md`, section
  "SHIPPED RULE (B+C)"): old rule fires 18, shipped rule 13, zero in 11-23..11-27, and it adds no
  evening the old rule was silent on. ⚠ The 2% line rests on ONE day in this data (next-largest
  SPY open gap +1.28%); the 1,000-row line on one day too (10-07 lost 139 and is kept).
  Trigger (c) is unchanged.
- **Why that denominator survives the 2026-08-22 boundary**: the obvious one — candidates in
  `mi_ep_scan_log` — is not comparable across 08-22, because #570 made the two silent D-1
  universe floors log a row and the distinct-ticker count jumps ~18/day to ~222/day for that
  reason alone (213 of 222 rows on 08-24 are `filter:universe_prev_close_too_low`).
  `mi_daily_closes` is a different table written by a different job (nightly_data_pull 17:00
  ET), untouched by #570, complete on both sides. It is also OUTSIDE the funnel, so a break in
  the #489/#490 real-time admission layer cannot shrink numerator and denominator together and
  hide itself.
- **Backtest, 2026-07-30 → 2026-08-25** (real production series, era scoping switched off so
  every day is actually judged): the per-trading-day form fires 3× — 08-21, 08-24, 08-25 — and
  all three are false, the tape. The supply-normalised form fires **0×**. It is not a mute:
  on 08-24 it misses the bar by **one HIGH alert** (it fires at ≤6 in the recent week; we had
  7), and the same thin 08-18→08-24 tape with our alerts removed fires at a 100% conversion
  fall. Same answer for a 9% and a liquidity-filtered denominator, so the choice of yardstick
  is not load-bearing.
- **What it now misses**: any real break whose timing coincides with a supply fall of similar
  size — halve our conversion in a week the tape also halves and it stays silent. It is also
  silent whenever `mi_daily_closes` is too thin to measure (< 2,000 rows carrying an open
  price), rather than falling back to raw counts.
- **⚠ The 30-day prior window is still spike-inflated — on the CONVERSION axis now.**
  Supply-normalising removes the supply half of the early-August burst; the conversion half
  stays in the baseline (the burst weeks were elevated on both — collapse analysis Result 4).
  July converted 6.1 HIGH alerts per 100 gapping stocks; the prior window entering 08-28
  converts 11.6. **A return to exactly July-normal conversion clears the 50% bar by 2.6 points**
  — which is why 08-24 and 08-25 land one alert short. Consequence: on **2026-08-28**, the first
  day era-scoping lets trigger (b) speak (5 post-flip trading days), it fires unless roughly 6
  HIGH alerts arrive across 08-26→08-28, and the honest first reading of such a fire is
  spike-inflation, not a lattice break. The window shape (7 vs 30) is part of the signed trigger
  and was NOT touched — changing it is the operator's call.
- **What it structurally cannot answer**: whether the tape holds fewer real EPs or we got worse
  at finding them. That needs the EP rate per gapping stock, which the operator explicitly said
  we do not have. Conversion also moves on ANY funnel change — a signed change elsewhere (the
  extension cap 50%→75%, 08-22, sits inside the current prior window) would trip it while the
  message prints lattice revert SQL. And the two sides use different price bases: the
  denominator is open-vs-prior-close, the numerator is decided pre-market off live prices
  (07:00–09:55 ticks), so a systematic shift in pre-market-to-open fade — itself plausibly
  seasonal on a thin tape — moves conversion with no funnel change at all.
- **Trigger (c) is deliberately NOT supply-normalised.** Two silent days on a live money path
  is worth a look even when the cause turns out to be the tape. Its firing logic is unchanged;
  the message now carries each day's gap count and the trailing conversion rate as CONTEXT (not
  a forecast) so it can be dismissed at a glance.
- **#611 (2026-09-01) — the supply figure reconciled against `mi_ep_scan_log`, arithmetic
  unchanged, wording fixed.** The alert read "4 and 3 stocks gapping 10%+" for 09-01/08-31;
  counting distinct tickers in `mi_ep_scan_log` with a day-MAX `gap_pct >= 10` instead gives 42
  and 52. Traced end to end (read-only prod SELECTs): both counts are correct for what they
  measure, and they measure different things. Applying the SAME $5/50k floors to the naive
  scan-log count (using its own `prev_close`/`prev_day_volume`) drops 42 → 6 and 52 → 8 — most
  of the "10x" was un-floored penny/micro names. The rest is definitional: `mi_ep_scan_log.
  gap_pct` is `(current_price - prev_close)/prev_close` re-computed on EVERY scan tick, so its
  day-max is the ticker's PEAK pre-market/scan-window reading, not the settled opening print —
  the exact price-basis split already noted above ("the two sides use different price bases").
  Of the 6/8 floor-passers, only the ones whose SETTLED OPEN (`mi_daily_closes`) actually
  gapped ≥10% survive: WETO/YEXT/PXS/GDXD (4) and WETO/MOVE/SAIC (3) — reproducing the alert
  exactly (PRLD peaked +12.3% intraday but opened -0.9%; CRK peaked +10.5% but opened +9.6%).
  **Nothing about the trigger, the flip, or any threshold changed** — the operator-facing
  message now says "opened X%+ above the prior close" and spells out the $5/50k floors inline
  instead of the ambiguous "stocks gapping X%+ past the universe floors", so a future reader
  cannot substitute the scan log's per-tick reading for this measure again. Pinned in
  `tests/test_611_supply_reconciliation.py`.
- **#666 (2026-09-19) — trigger (b) STOPS CORRELATING, STARTS COUNTING; the revert SQL is now
  WITHHELD on a rate comparison alone.** Fired 2026-09-15 at p=0.086 (a coin does this 1 time
  in 12) and printed revert SQL anyway — a conversion-rate comparison, never a named case.
  Operator: *"Don't revert, keep monitoring but make monitor more precise."* The monitor
  already held the data to be precise: `mi_catalyst_tier_shadow` stamps which side ACTED per
  ticker-day and `mi_ep_scan_log` carries the score components that resulted, so for every
  name the LATTICE (never any other grading path) actually moved, the monitor now
  reconstructs — from those recorded rows alone, never a rate — what the presented score
  would have been under the RAW LLM grade instead, and names every alert that reconstruction
  shows the fact-check actually prevented (`_lattice_prevented_alerts`,
  `health_checks.py`). Trigger (b)'s message now states that count and those names, plus the
  SHORTFALL (the alerts the recent window would have needed, at the PRIOR conversion rate, to
  clear the 50% bar) it is being measured against. **The revert SQL prints only when either
  (a) a hard-evidence trigger also fired — a named P1 miss, or the always-armed
  zero-alert-days trigger — or (b) the named prevented count covers the whole shortfall
  (`_lattice_b_accounts_for_shortfall`); otherwise it is withheld and the message says
  exactly why** (`out["revert_withheld_reason"]`, carried into the audit row alongside
  `lattice_inert` — same "a decision surface must record its own input" lesson the
  2026-09-11 `lattice_inert` fix applied one layer up). **Nothing about the 50% threshold, the
  flip, the lattice's own behaviour, or any grading rule changed** — same boundary every prior
  fix to this trigger drew. Tests: `tests/test_666_prevented_alerts_not_correlation.py`
  (the recompute + attribution guards in isolation) and the wiring pins in
  `tests/test_catalyst_lattice_monitor.py`.

### 2026-08-19 — `MIN_GAP_PCT`: 10.0% → 9.0% (OPERATOR-SIGNED, REVERSAL of 2026-05-17 R2)

**Trigger**: `tests/fixtures/must_not_miss_eps.py` (#577) found 15 of 25 evidence-sourced tradeable
≥10R winners (`docs/analysis/winner_r_available_2026-08-16.txt`, GEOMETRY 1) are excluded TODAY by
the 10.0% floor — a false EXCLUSION, the error P1 (`docs/roadmap/ep_profitability_program.md` §
THE PRINCIPLES) says must never happen silently. Operator: *"loosen to what though?"* Priced in
`docs/analysis/gap_floor_decision_table_2026-08-19.md` (749 tier-A gap days, $0, all pre-existing
captures or one-shot read-only prod pulls). Operator, on being shown the table: *"ok, let's take 9
for now."*

**Evidence** (N≥10 met — 749 gap-days, 15 winners in the excluded band): 9.0% recovers 8 of the 15
excluded ≥10R winners (MU 49R, MRVL 35R, SNOW 25R, BE 16R, ALGM 23R, AMKR 20R, UMC 18R, USAR 16R)
for +6-8 candidates/day (≈+25% of daily volume); pool ≥10R density improves 2.0% → 3.0%. 8.0% would
recover all 15 at +18-23/day (density 3.3%) — he chose the smaller option deliberately. 8.5% was
rejected: 56 extra gap-days over 9.0 buy exactly 1 more winner (the band's middle is hollow; winners
cluster at 8.0-8.4% and 9.5-9.9%, not evenly). ⚠ Honest margin: AMKR clears by 0.03pp (9.03% vs the
9.0% floor, on the fixture's session-open psv basis) — one of the 8 is basis-marginal, not a clean
clear like the other 7.

**Why the prior reasoning (2026-05-17 R2, ADR 0003 §3) was WRONG, not merely incomplete**: R2 lifted
8.0→10.0 on a **win-rate read of 8 trades** — the 8-10% gap bucket showed 0/8 (0%) win rate over a
60d cohort. That read predates P3 (`ep_profitability_program.md`, operator 2026-08-16: *"we need to
remember EPs are rare and winrate is low… if we hit a real EP we gain 10X, that's the distinction
here"* — "a median cannot see a 10x"). A 0%-win-rate read is structurally blind to the tail: on this
exact excluded 8-10% band, **337R of R-available sits below the 10% line, against 174R in today's
entire ≥10% pool** — two-thirds of the programme's own ≥10R tail was sitting under a line drawn on
eight losers, because win-rate arithmetic cannot see that a bucket can lose 8 small bets and still
carry the biggest winners. The bucket wasn't mis-measured in 2026-05-17; the measure itself (win
rate, pre-P3) was the wrong instrument for a rare/fat-tailed setup.

**Regime interaction — explicitly checked, NOT changed**: ADR 0003 §3's Phase-1 recommendation read
"lift floor to 10% (or 12% in elevated regimes)". That regime-dependent variant was **never built**
— grepped `ep_detector.py` + `regime.py`: `MIN_GAP_PCT` has always been one flat module-level
constant with no regime branch (confirmed 2026-08-19). The only elevated-regime-flavored number in
the file is `ep_threshold` (the HIGH-tier SCORE cutoff, `regime.py`: Bull=65 / Choppy=70 /
Correcting=75 / Crisis=80) — a completely separate gate, untouched by this change. Nothing to
preserve or migrate; there was no regime behavior on the gap floor to begin with.

**What did NOT change (THE LINE — operator ruled the value, nothing else)**: the R6 pm-shares
carve-out (`gap_pct ≥ 10% AND catalyst_quality == "strong"`, 2026-05-17 P2.1b) — a separately-signed
criterion that coincidentally shares the old 10% number; the "routine + low gap" post-grade filter
(`catalyst_quality == "routine" AND gap_pct < 12%`); the earnings-day MODERATE→HIGH override
(`gap_pct ≥ 10% AND is_earnings_day`); and the `_score_ep` gap-magnitude scoring tiers (8/10/15/20%
point bands). All four independently hardcode a number near the old floor but are distinct,
previously-signed gates — left untouched per the operator's exact instruction.

**Anticipated effect**: universe admission recovers 8 of the 15 named winners (gains a scan row/
trace — not a guaranteed alert; the top-20 gap cap and score<50 gate still stand downstream, per the
decision table §4). Live candidate volume: +6-8 names/day (≈+25%). The RT Pass-2 superset/floor
re-application (`_pass1_gap_floor`, `_apply_realtime_pass2`) and the entry-time re-check
(`entry_pipeline.check_rt_gap_floor`, wired via `live_tracker._MAGNA53_MIN_GAP_PCT`) both read the
same `MIN_GAP_PCT` constant, so they move to 9.0% automatically — no separate wiring change needed
or made.

**Reversion-flag**: REVERSAL of 2026-05-17 R2 (8.0→10.0). Env override for fast rollback:
`EP_MIN_GAP_PCT=10.0` (or any value) — no redeploy for an emergency revert to the constant; a true
revert of this decision also means re-adding the 8 tickers above to
`tests/fixtures/must_not_miss_eps.py::BASELINE_DEBT`.

**Status**: shipped 2026-08-19 (operator-signed), code + SSoT + fixture in the same commit. NOT
deployed — left in-tree per instruction (CLAUDE.md: agent commits, operator deploys). Verify-live at
deploy: first day's `mi_ep_scan_log` gap-candidate count should read ~6-8 higher; `/audit` or a
direct query for any of the 8 named tickers on a future analogous gap should show a scan row instead
of no trace.

### 2026-08-16 — Protective stop moves to entry − 2R at half size; the +2R target does NOT move (OPERATOR-SIGNED, THE LINE)

**Trigger**: the EP profitability program's stop-fork analysis
(`docs/roadmap/ep_profitability_program.md` §0c/§0c-pre, 2026-08-16). The live cohort's shape —
0 winners in 17, 10 of 12 losses at ≈ full −1R, median adverse excursion while held **−1.97R** —
says the ORB-low stop sits INSIDE the normal noise path of a working EP. The operator described the
bounded rule; §0c-pre simulated it as an actual arm (correcting the earlier error of quoting the
no-stop arm's number for it) and he signed it 2026-08-16.

**The change, exactly as signed:**
1. **Stop**: ORB low → **`entry − 2R`**, `R = entry − ORB_low` (so `new_stop = 2·ORB_low − ORB_high`).
   The ORB low still DEFINES R; it is no longer the exit.
2. **Size halves — via the existing formula, NOT a second multiplier.**
   `prepare_orb_order` already computes `shares = risk_dollars / (entry − stop)`; doubling the stop
   distance halves the share count by itself, leaving **dollar risk per trade unchanged**
   (`risk_dollars` still = equity × risk_pct = the dollar loss if the stop fills). An explicit
   halving on top would QUARTER the position — checked for and absent, pinned by
   `test_size_halves_via_the_formula_no_second_halving`.
3. 🔴 **The profit target does NOT move.** 1/3 still comes off at the ORIGINAL
   `entry + 2·(entry − ORB_low)` price. `scan_profit_triggers` previously framed the target off
   `entry − hard_stop` — with the new stop that silently becomes **+4R**, never tested, never
   approved. The frame is now `order_manager.profit_target_r_per_share`: ORB-based
   (`entry − orb_low`) for magna53, `entry − stop` for every other strategy (9M Day 2's
   prior-day-low stop IS its R — leaking the ORB frame there would rewrite ANOTHER strategy's
   target, the #490 latent-defect class). A magna53 row with no usable `orb_low` SKIPS the trigger
   loudly rather than fire at a fabricated level (ADR 0014). Pre-change open rows have
   `stop == orb_low`, so both frames agree — in-flight trades see a byte-identical target at flip.
4. **Breakeven-after-partial, the SMA trail, and `update_stop`'s raise-only broker floor are
   UNTOUCHED** (no diff in `exit_logic.py`, `live_tracker.py` daily pass, `update_stop`,
   `execute_partial_exit` breakeven = `max(stop, entry)` — which equals `entry` under either stop).

**Evidence** (r1 — N≥10; cited from §0c-pre, not re-derived): **matched 43 reconstructed HIGH
trades, identical rows, equal dollar risk** — live ORB-low stop **SUM −6.0R, median −1.00** vs
**2R stop at half size SUM +11.4R, median +0.33**. 3R at a third size: +12.2 sum but lower median
and max → **2R chosen**. The median going positive is the mechanism: a 2R-wide stop simply is not
hit as often, so most trades stop being full losers. **Limits, verbatim from the analysis:** one
regime (April–May 2026), reconstructed not lived, slippage and auction fills unmodelled, **no
out-of-sample until `mi_exit_path_shadow` accrues (review gated at 20 closed positions, ~early
October)** — that shadow frames R off `orb_low` FIRST (`stop_ref`), so its record stays in ORB-R
units across this change.

**Anticipated effect**: the median live trade stops printing an automatic −1.00R; stop-out
frequency falls; share counts halve; dollar risk per trade, alert volume, and admission are
unchanged. The +2R partial fires at the same prices as before.

**What was verified UNCHANGED** (each read in code, not assumed): entry trigger (stop-limit buy at
ORB high) + `stop_limit_buy_price` formula · `stop_too_wide` (`validate_orb_entry`, ORB range vs
1.5×ATR — judges ORB geometry, which did not move) · chase cap (`CHASE_RISK_INFLATION_CAP` —
formula untouched; its planned-risk denominator is now the 2R distance, so the DOLLAR risk it
admits at the cap, planned $risk × 1.5, is identical to before) · gap floor `check_rt_gap_floor` ·
ORB window/cleanup · OCO carve-out #566 + partial accounting #567 (consume `limit_price`/stop from
the row — upstream pin covers them) · all safeguards (max positions, daily loss, drawdown breaker,
circuit breaker, PDT) · 9M Day 2 builder (`prepare_prior_day_low_orb_order`) untouched.

**Downstream stop==ORB-low assumptions found and handled:** (a) `scan_profit_triggers` — THE
dangerous one, fixed above; (b) `/positions` pending-entry render (`agent.py`) displayed
`orb_low` as the stop — now prefers `stop_price` (orb_low kept as legacy-row fallback);
(c) telemetry R units: `mi_sell_discipline_records` / `pivot_stop_shadow` / `giveback_shadow`
define R = `entry − hard_stop` (actual placed risk) → their R for NEW trades is in 2R-stop units
(≈ half the old numeric R for the same move) — deliberate, their stated definition is "actual
initial stop"; `kill_scale_bands` (R = pnl/risk_dollars) and `mgmt_judge` (already
`entry − orb_low` by design) are unit-stable; `describe_stop_move`'s "x.xR beyond breakeven"
Telegram line now reads in placed-stop units (display only). (d) The 5-min shadow ORB variant
(`shadow_orb_tracker`) imports `prepare_orb_order` and inherits the change — correct, it is
defined as apples-to-apples with live. (e) The offline EOD sim (`backtester/tracker.py`,
`mi_paper_trades`) keeps its own old-rule stop — offline lane, out of the signed scope, flagged
here so its divergence is known.

**Reversion-flag**: **REVERSAL** of the founding ORB-low stop rule (operator's own
`EP_TRADING_RULES.md` §B, 2026-03-27; this SSoT's definition since birth 2026-05-07). Per
CHANGE_PROCESS r4, the prior reasoning was WRONG for this cohort, not merely incomplete: it treated
a touch of the ORB low as the setup's invalidation, but the measured excursion distribution says
otherwise — the median trade goes −1.97R against while held, and the 11 of 43 names that dipped
past −2R still summed +13.9R in outcomes. At −1R nothing is yet decided; the old stop was
exiting inside noise. Hard revert = restore `stop_loss_price = orb_low` in `prepare_orb_order`
(the `risk_per_share` line then restores full size by the same formula) + drop the
`profit_target_r_per_share` frame in `scan_profit_triggers` (back to `entry − stop`) + redeploy
market-agent + execution. No toggle — a stop level cannot ship dark; the reversion is a code
revert, which is why the SSoT + tests pin every half of it.

**Status**: **LIVE — deployed and verified 2026-08-16** (operator-signed; commit `561a8c6f`,
"the stop change went live"; no toggle exists for a stop level, so deploy IS the flip). Two of
the three verify-live layers confirmed on real trades (prod read 2026-08-23), the third
partially: (1) placed stop — AMLX 2026-08-18 (ORB H=30.07 L=28.58 → 2R stop 27.09,
`hard_stop`=27.09), MRNA 2026-08-19 (H=120.15 L=115 → 2R stop 109.85, `hard_stop`=109.85), MRVL
2026-08-19 (H=241.53 L=235.84 → 2R stop 230.15, `hard_stop`=230.15) — all three match
`2·ORB_low − ORB_high` exactly; (2) the +2R target frame — the two real `profit_trigger_fired`
fires since 08-16 (`mi_audit_log`) both match `entry + 2·(entry − orb_low)` exactly (AMLX
target $33.473657 = 30.211219 + 2·(30.211219−28.58); MRNA target $132.25 = 120.75 +
2·(120.75−115)) — **not** the +4R a stop-anchored frame would silently produce; (3) breakeven
CONFIRMED, trail NOT YET exercised — both AMLX and MRNA show `breakeven_active=true` with
`stop_price == entry_price` exactly, matching `max(stop, entry) = entry`, but both are still
`status=filled` (open), so the SMA10/20 trail has not engaged on any post-08-16 trade yet —
that piece of (3) stays outstanding until one closes. Tests: `tests/test_2r_stop_change.py` (14,
behavioural), 7 mutations each reddening their named test (recorded per docstring); full suite
green.

### 2026-08-08 — #516: a keyword match may no longer overrule a contrary classification (OPERATOR-SIGNED)

**Ruling:** he judged 8 M&A suppressions across #514 and 2026-08-08. **7 were false positives**
(WEN, UMAC, LCID, FRMI, SOUN, LII, SCZM); **1 was correct** (CLRO). On the last four: *"none of
these are MA."*

**Change:** in `ma_filter.is_likely_ma`, when `catalyst_quality` is present AND is not `'mna'`,
the keyword-scan path is skipped. Our own graded view is no longer overridden by a bare word
match.

**Why this and not the obvious rule.** The obvious fix — *require the classifier to concur* —
would have released **CLRO, the one correct suppression**: CLRO was killed at the `9m_intraday`
detector before grading ran, so it has **no classification at all**. This guard only fires on a
CONTRARY verdict, so a name with no verdict is untouched. That distinction is the design.

**Measured over 73 fires / 60 days:** 28 (classifier agrees) stay suppressed · 27 (no
classification) unaffected · **18 released**. Of the released, the 4 he ruled are confirmed false
positives.

**The case that decided the binding-phrase question.** A prior test asserted that binding wording
should override a `routine` classification. **UMAC disproves it in production:** matched keyword
**"definitive agreement"** — the most binding phrase there is — while the real catalyst was
**Russell 2000 index inclusion plus a drone-sector tailwind**. The classifier said `routine` and
was right. That test is inverted, with the reason recorded in it.

**The safety net:** a veto FALLS THROUGH to the `polygon_news` check, which is deliberately NOT
gated. A genuine deal carrying a real headline still suppresses there. The keyword path simply
may no longer be the sole basis for overriding our own graded view.

⚠ **NOT FIXED, and PARKED by the operator (*"I don't know enough to make a call here yet"*):**
`polygon_news` fired on WEN ×5, LCID ×2 and FRMI — all with **no stored classification and no
stored news summary**. It is simultaneously the worst-performing path and the only one that keeps
no evidence of why it fired, which is why FRMI is unjudgeable after the fact. Separate decision.

**Telemetry:** `mna_keyword_vetoed_by_classifier` is written ONLY when the veto actually changed
the outcome, so the row count is a direct measure of the rule's effect. Isolated in its own
try/except — telemetry can never alter the verdict.

Tests: `tests/test_ma_keyword_veto_516.py` (7), mutation-checked against broadening the rule to
"require concurrence" (which correctly fails the CLRO test) and against removing it entirely.

### 2026-08-07 — #541: the entry trigger is now ASK-aware, not last-trade-aware (OPERATOR-SIGNED, LIVE)

**Trigger**: two live entries killed by the venue in single-digit milliseconds, two days running.

| date | ticker | ORB high (trigger) | last trade | ASK | venue verdict |
|---|---|---|---|---|---|
| 08-06 | INSM | 129.41 | 128.674 | **129.48** | `[6098] Stop Price Already Triggered` |
| 08-07 | QNST | 19.80 | 19.50 | **19.83** | `Unsolicited: Bad Stop 19.8` |

**Root cause**: a buy-stop placed at or below the current OFFER is immediately marketable, so it
is not a stop, and the venue refuses it. `#500`'s price-aware entry guard already owns exactly
this question — *"has price already run past the ORB high, so the trigger would be
in-the-money?"* — but it answered using `get_latest_trade`. On a thin first-minute gapper the last
trade and the offer diverge badly: both names read "not through" on trades and "already through"
on the ask.

⚠ **This is why three months of paper probes never reproduced it.** Paper fills against a synthetic
book with a tight spread; the live failure needs a WIDE ASK, which is what a thin gapper has in its
first minute and what paper does not model. The 08-06 probe deliberately tested the
trigger-already-printed shape on paper and saw it ACCEPTED — a false clear.

**Change**: `_pick_entry` now ALSO switches to the limit-buy fallback when `ask > orb_high`, at
`ask * 1.002`. New `alpaca_client.get_latest_quote` (SIP feed, same discipline as
`get_latest_trade`; a zero/absent ask returns None rather than 0.0, so a broken quote can never
read as a cheap offer).

**Not a new entry rule** — this is `#500`'s signed mechanism given the price reference the venue
actually uses. The trigger LEVEL is unchanged (the ORB high), the protective stop is unchanged (the
ORB low), and sizing is unchanged (planned risk).

**Bounded by the existing chase cap**, recomputed on the two real orders: QNST fallback $19.87 =
**1.12x** planned risk; INSM $129.74 = **1.10x**. `CHASE_RISK_INFLATION_CAP` is 1.5x, so both are
comfortably inside and an outsized chase is still refused.

**Evidence**: n=2, both first-minute gappers, both measured from the SIP NBBO at the exact
submission timestamp plus Alpaca's own event-stream reason. ⚠ **Honest limit — the RATE is not
measured**: how often the ask sits through the trigger on setups NOT worth taking is unknown, and
was offered to the operator as a pre-ship measurement. He ruled to ship without it, on the basis
that the alternative is a known-zero (the order is cancelled and we get nothing either way).

**Ship**: shipped behind `mi_safeguard_state('entry_ask_aware', <mode>)`, DEFAULT OFF, then flipped
ON for `live` by the operator on 2026-08-07 ("deploy and live now"). Fails CLOSED on an unreadable
flag or quote. 7 tests incl. a premise test that fails if the trade-vs-ask divergence ever stops
being the discriminator. Reversible with one row, no redeploy.

**Cost of NOT doing it, measured**: INSM ran +33% intraday; QNST posted record revenue +43% YoY and
net income +496%. Both entries were lost to a mechanism, not to judgement.


### 2026-08-02 — #490: real-time admission requires the level to SUSTAIN 3 bars (BUILT OFF, operator-signed)

**Trigger**: operator 2026-08-02 — *"target should be stable, in fact just a single 1min bar touching
>10% may be too lose especially for premarket, maybe we should see that move sustain with a few
bars."* Prompted by two cases he read himself: **MYGN 07-30** (*"I don't see >10% except for on
specific 1min bar and it crashed back down immediately… next day it dropped 46%"*) and **QURE 07-29**
(touched 12.3% inside the 09:30 bar, closed it at 9.7%, decayed all morning).

**The argument is a priori, NOT the backtest.** A level that holds three consecutive minutes is a
LEVEL; a level touched once and gone is a PRINT. This is the reasoning already embedded in the Q3
print-corroboration guard, applied one level up — Q3 asks *is this print real*, this asks *is this
LEVEL real*. ⚠ **The operator named the central risk himself — *"this is selecting criteria based on
hindsight of wins"*** — so the outcome table below is used ONLY as a safety check that nothing
valuable is destroyed, never to select the rule.

**Evidence** (r1: N≥10; we have 97) — `scripts/probes/_490_sustain_rule.py` over all 97
`ep_rt_universe_catch` events:

| rule | admits | med open→close | med open→high | med open→low | win ≥+5% |
|---|---|---|---|---|---|
| 1 bar (today) | 81 | +3.9% | +9.8% | −1.7% | 41% |
| 2 consecutive | 67 | +4.0% | +10.0% | −1.7% | 45% |
| **3 consecutive (SIGNED)** | **46** | **+5.0%** | **+10.4%** | **−1.2%** | **50%** |
| 3 of last 5 | 50 | +4.1% | +10.0% | −1.4% | 48% |
| 7 of last 10 | 10 | +0.2% | +5.9% | −2.8% | 20% |

Two signs it is not curve-fit: **it reverses** (7-of-10 is worse than doing nothing — a fitted curve
would be monotone), and **risk improves with return** (median open→low −1.7% → −1.2%), the opposite
of what fitting to wins usually buys. **M-of-N was tested as the operator asked and is NOT used** —
consecutive beats it at equal strictness.

⚠ **I recommended N=2; the operator signed N=3.** Recorded as his call. My argument was overfit
exposure — 3 is the argmax of the table and drops 10 good names incl. RACC (+31%) vs 3 for N=2.

**Anticipated effect**: roughly 57% of today's real-time catches survive. **This changes DETECTION
only** — operator ruling the same day, *"once open we are trading 1-min bars as per today"*: the
09:31 ORB entry mechanics are untouched.

**Implementation**: `_sustain_ok` (pure predicate) + a gate at the would-be-catch in
`_apply_rt_universe_overlay`, evaluated BEFORE the catch is logged (test-pinned — after would make
it cosmetic). Bars come from a new `collector.get_alpaca_minute_closes`, batched, memoised per tick,
on the tiny would-be-catch set (~0-3 symbols/tick). **BACKWARD-looking only** — a forward wait would
push detection past the 09:45 ORB cutoff and recreate the miss #490 exists to remove.

⚠ **FAILS OPEN on an undecidable verdict, and this is the load-bearing property.** No bars, too few
bars, a fetch error, or the toggle off ⇒ today's behaviour. Pre-market bars are genuinely sparse
(SCL had no 09:30 bar at all); converting "no data" into "reject" would silently become "reject
everything pre-market" — a far bigger change than the one signed. **Mutation-tested**: making sparse
bars reject fails 2 tests. Both rejects and undecidables are logged BY NAME
(`ep_rt_sustain_reject` / `ep_rt_sustain_undecidable`) so "the rule is on" cannot look identical to
"the rule never had data" — the exact instrumentation trap that made gate 1 unanswerable.

**Reversion-flag**: NEW. Reversion = `ep_rt_sustain_enabled` off (~60s, no deploy).

**Status**: **LIVE — operator signed the flip 2026-08-02 09:53 ET** (*"flip it now, it's more
conservative regardless"*). Shipped OFF, verified inert in both containers, then flipped; both
confirmed reading `True`.

⚠ **Its BLAST RADIUS today is telemetry, not trading, and that should not be misread as "it works".**
`ep_rt_universe_authoritative` and `ep_rt_gap_authoritative` are both still **False**, so a
universe catch is SHADOW — logged, never admitted. The sustain rule therefore changes *which shadow
catches get recorded*, and pre-filters the cohort so that when RT-3 is eventually flipped the
admission set is already correct. **It cannot affect a live trade while the authority toggles are
off.**

**The operator's reasoning is structurally correct**: the gate can only `continue` — it removes
would-be catches and can never admit one. There is no path by which it loosens detection.

15 tests. **Reversion**: `ep_rt_sustain_enabled` off, ~60s, no deploy.

**Watch for** (pre-committed): first 30 live catches vs the replay's prediction — materially worse
means the replay was fitted, revert; a rejected name running ≥+20% once is a review, twice a revert. ⚠ **THE ≥+20% ARM WAS SUPERSEDED 2026-08-28 (operator-signed) — see the change-log entry at the top of this file. It named no baseline, no denominator and no window, which made it unfalsifiable; it is now a 10% rate on TRADEABLE misses over 30 trading days with a ≥30 minimum, and it raises a REVIEW rather than reverting. Do not cite the form below as live.**

⚠ **READ 2026-08-24 — the ≥+20% arm is LITERALLY MET (20 names) AND THE READING IS AN ARTIFACT.
Do NOT revert on it. Operator ruling pending (#593).** The condition never named a BASELINE, so it
was measured from the day's OPEN — and a name that faded pre-market opens depressed, so the fade
manufactures the +20% it is then charged with. 17 of the 20 breaches are that artifact; only 3 names
held the gap floor and ran, and all 3 were caught or killed elsewhere (DCTH alerted via the delayed
path; AVAH and MATV died on the score floor and the top-20 cap). Measured cost of this rule over 16
trading days: **zero names**. 88% of what it declined had already faded below the gap floor by the
opening bell — pre-market prints, not levels, which is exactly what the rule exists to catch.
▶ **The correction, pending his sign-off: measure the run from the PRE-MARKET LEVEL THE RULE
DECLINED, not from the open** — that is where we would have been positioned, and a name that fades
and recovers to it made us nothing. ⚖ Tightening a revert condition makes a safety net LESS likely
to fire, so it is his call and not a doc tidy-up. Evidence: `docs/analysis/sustain_rule_cost_2026-08-24.md`.


### 2026-08-01 — #490: MIN_GAP_PCT now enforced at SUBMISSION, not only at the scan tick (BUG FIX; built OFF)

**Trigger — operator ruling, 2026-08-01**: *"the blocking live path is in fact correct given the
price retreated from the 10% gap, so in a way the current path is a bug."*

**This is a bug fix, not a criteria change, and the distinction is the whole point.** `MIN_GAP_PCT =
10.0` is an existing signed criterion (2026-05-17 R2). `live_tracker.process_new_alerts_live` selects
`FROM mi_ep_alerts WHERE alert_date = $1 AND score_tier = 'HIGH'` — **the alert ROW, written on
whichever scan tick first scored it, often hours before the open** — and submits at 09:31 without
ever re-reading price. A name that retreated below the floor in between was entered **in violation of
the system's own criterion.** Nothing about the 10% threshold is being changed here; it is being
applied at the moment the money moves.

⚠ **I initially framed this as a new filter needing CHANGE_PROCESS r1's N≥10 before it could ship.
That was the wrong standard** — r1 governs *threshold changes*. There is no threshold change here.

**Evidence** (`docs/analysis/490_delay_missed_eps_2026-08-01.md`): FTNT 2026-07-30 — alert written
07:00 on a stale 10.79% gap; at **09:30:05, one minute before entry, the system logged its real-time
gap at 7.77%** — and entered anyway, for −$6.63. All three names that faded below the floor before
entry (WKC −$23.80, QBTS −$22.26, FTNT −$6.63) lost money. A gap that retreats before the open is the
setup failing its own premise, which is what the criterion exists to catch.

**Implementation**: `entry_pipeline.check_rt_gap_floor`, called as stage 4b — beside the fade guard
(same class of gate: setup quality read off live price) and BEFORE sizing and submission. Denominator
is `db.get_prev_close` reading `mi_daily_closes`, i.e. the **same Polygon prev_close the detector
uses as its sole denominator**, so the scan and this guard cannot disagree about one name on one day.
(`mi_ep_alerts` has no prev_close column — an earlier draft read `alert_context["prev_close"]`, which
does not exist, and would have silently failed open and done nothing.)

**FAIL OPEN, deliberately.** It blocks ONLY on a positive, trustworthy real-time read below the
floor. Toggle off, no prev bar, no/zero/negative last trade, or ANY exception → the entry proceeds
exactly as today. Same posture as `check_fade_guard`'s silent-on-data-failure rule: on a guard that
can only remove entries, a failure that blocks is far worse than one that lets a marginal trade
through. `tests/test_490_entry_gap_recheck.py` pins both invariants (21 tests incl. the floor
boundary — at exactly 10.00% it must PASS, not block). **Mutation-tested**: making it fail closed
fails 3 tests.

New skip reason `setup:gap_below_floor`, rendered via `humanize()` (test-pinned) so the machine
prefix never reaches Telegram.

**Reversion-flag**: NEW. Reversion = set `ep_rt_entry_gap_recheck` off — ~60s, no deploy.

**Status**: **LIVE — operator SIGNED OFF 2026-08-01 ("yes"), flipped 20:34 ET.**

Shipped OFF, verified inert in both containers, THEN flipped. Deployed `market-agent` → `execution`
(both green).

**Prod proof the guard is not a silent no-op** (run in-container after the flip, on real data):
```
apollo-execution:
  FTNT -> BLOCK: setup:gap_below_floor: rt 5.6% < 10% floor
          (alert said 10.8%, last $161.80 vs prev close $153.22)
```
FTNT's actual 7/30 entry was $166.65 against a $153.22 prev close = **8.8%, below the floor** — the
entry we should not have taken.

⚠ **The guard only ACTS on apollo-execution, and that is where entries run** (`EXECUTION_MODE=http`,
so `trigger_orb_entry` POSTs there — *"creds + broker live in execution"*). On apollo-market the same
call **fails open**, because that container's Alpaca credentials are deliberately blanked (creds
isolation). That is the designed direction, but it means **if `EXECUTION_MODE` were ever set back to
`inprocess`, this guard would silently stop working** rather than fail loudly. Worth knowing before
anyone touches that env var.

**Reversion**: set `ep_rt_entry_gap_recheck` to `'off'` — ~60s, no deploy.

⚠ **CORRECTED same evening (found by the `/simplify` pass, two reviewers independently): the guard
originally baked MAGNA53's floor into a SHARED pipeline stage.** `submit_trade_entry` is the single
funnel for MAGNA53 **and** 9M Day 2, and `check_rt_gap_floor` imported `ep_detector.MIN_GAP_PCT`
(10%) directly — so it would have applied MAGNA53's criterion to 9M Day 2, whose own signed bar is
**3% gap OR 4% intraday gain** (`ninem_detector._MIN_GAP_PCT`). That is rewriting another strategy's
entry discipline: THE LINE.

**Live exposure was ZERO and that was luck, not design** — 9M Day 2 is `phase=deprecated`, and the
phase gate (`entry_pipeline.py:481`) runs BEFORE stage 4b (line 544), so it never reached the guard.
Both reviewers predicted live 9M skips on Monday; verified against `mi_strategies` and the call
order, that prediction is wrong. The defect was LATENT — it would have fired the moment 9M Day 2 was
ever re-enabled.

**Fix**: the floor is now a per-strategy PARAMETER (`rt_gap_floor_pct`, default `None` = opt out),
exactly the idiom `check_fade_guard` already uses for `ratio`. MAGNA53 opts in at its own 10% from
`live_tracker.py`; 9M Day 2 does not. A test asserts the shared funnel no longer imports any one
strategy's constant, and another asserts the same price blocks at 10% and passes at 3%.

**Verify-live due Monday 2026-08-03**, and the reversion trigger is pre-committed:
1. Expect `setup:gap_below_floor` skips ONLY on names whose real-time gap is genuinely under 10% —
   spot-check each against `mi_daily_closes` prev close.
2. ⚠ **Revert trigger — needs an ABSOLUTE FLOOR before the ratio is allowed to mean anything:
   revert only if `HIGH alerts ≥ 4` AND `>1/3 of them blocked`.** The measured rate is ~1 in 6 live
   entries; a much higher rate means the real-time read or the denominator is wrong, not that the
   cohort collapsed. **Below N=4, do NOT act on the percentage** — with 2 alerts a single correct
   block reads as 50% and would revert a working guard, and with 0 alerts the ratio is undefined
   and passes vacuously. Under the floor, inspect each block by hand against `mi_daily_closes`
   prev close instead. (Same small-denominator trap as `_ROWCOUNT_MIN_MEDIAN` in #340 and the
   negative-control leg above — a percentage carries no signal until the denominator is real.)
3. Negative control: confirm entries still HAPPEN. Zero entries with zero `gap_below_floor` skips
   means the ORB job did not run, not that the guard is quiet.
4. ⚠ **Attribute every skip to WHICH guard fired — the two shadow each other.**
   `ep_rt_gap_down_authoritative` removes a stale name at the SCAN tick, so it never becomes an
   alert and never reaches the 09:31 check; `ep_rt_entry_gap_recheck` only ever sees what survived
   upstream. The measured split is real (WKC + QBTS were caught at the alert tick, FTNT at 09:30),
   but a raw count of `setup:gap_below_floor` will read artificially LOW and must not be read as
   "the entry check is inert" — it may simply be shadowed. Count `ep_rt_floor_flip_down` with
   `"acted": true` separately from `setup:gap_below_floor` skips.

### 2026-08-01 — #490: gap authority SPLIT — the REMOVE half gets its own toggle (built OFF, awaiting sign-off)

**Trigger**: operator, 2026-08-01, on being shown the volume cost of the RT cutover — *"with 30+
more EP that is potentially traded, that's adding a lot if true, may mean we need more filters if we
let this cohort in, not that is a reason to block them if legit"* → *"fix the vol"*.

`ep_rt_gap_authoritative` does two opposite things at once. Measured per-day over 7/21-7/31:

| half | effect | per day |
|---|---|---|
| flip-UP (`rt ≥ 10 > delayed`) | **admits** candidates the stale gap rejected | **+25.0** |
| flip-DOWN (`rt < 10 ≤ delayed`) | **removes** stale false-admits | **−13.9** |

Against a baseline of 1.86 HIGH alerts/day and 0.57 live entries/day, the admit half is a large
expansion — and grading runs only on ADMITTED candidates (`ep_detector.py:1888`), so it lands on the
LLM path whose end-to-end latency (median 27s, max 150s, measured at ~2 candidates/tick) is what
keeps detection inside the 09:45 ORB cutoff. **The remove half has no such cost: it shrinks the
cohort.** They were inseparable only because one assignment drove both.

**Evidence** (CHANGE_PROCESS r1 — N≥10 evaluated; full working
`docs/analysis/490_delay_missed_eps_2026-08-01.md`): 111 `ep_rt_floor_flip_down` ticker-days over
the 8 days the telemetry has existed. Of those, **11 became scored alerts — all 11 HIGH — and 4
reached a live trade row.**

⚠ **Only 2 of the 4 would actually have been prevented, and the timing is why.** `live_tracker.
process_new_alerts_live` selects `FROM mi_ep_alerts WHERE alert_date = $1 AND score_tier = 'HIGH'` —
**it reads the alert ROW, not the current tick's candidate list.** So dropping a candidate only
prevents an entry if the flip-down happens on the tick that would have WRITTEN the alert. A
flip-down after that is telemetry: the row already exists and the 09:31 entry proceeds.

| ticker | date | delayed | RT | flip-down @ | alert written @ | prevented? | P&L |
|---|---|---|---|---|---|---|---|
| WKC | 07-24 | 11.63% | 8.91% | 08:15:00 | 08:15:00 (same tick) | ✅ **yes** | **−$23.80** |
| QBTS | 07-27 | 11.29% | 9.50% | 07:20:01 | 07:20:00 (same tick) | ✅ **yes** | **−$22.26** |
| FTNT | 07-30 | 10.79% | 7.77% | 09:30:05 | 07:00:00 | ❌ no — 2.5h late | −$6.63 |
| ARM | 07-30 | 15.46% | 8.34% | 09:45:10 | 08:55:00 | ❌ no — after entry | $0 (cancelled) |

**Defensible saving: −$46.06 of a −$224.01 30-day total (20.6% of the loss) from 2 of 17 trades** —
neither of which ever qualified on real-time data, and both losers.

⚠ **Honest N**: the criterion is evaluated on 111 events / 11 alerts, but the P&L attribution rests
on **2 filled trades**. Telemetry only starts 2026-07-21, so a longer window does not exist yet.
Two trades is not a distribution — the case rests on the mechanism (these names did not meet the
10% floor on truthful data) rather than on the size of the measured saving.

▶ **FTNT exposes a separate and arguably larger gap, NOT fixed here.** Its alert was written at
07:00 on stale pre-market data; at **09:30:05 — one minute before the entry — the system recorded
that its real-time gap was 7.77%, below the 10% floor — and entered anyway**, because nothing
re-validates an alert against real-time data at submission time. That is an entry-path change, needs
its own sign-off, and is filed under #490 rather than smuggled into this one.

**What shipped**: `ep_rt_gap_down_authoritative` (runtime toggle + `EP_RT_GAP_DOWN_AUTHORITATIVE`
env), consulted ONLY when `ep_rt_gap_authoritative` is off, so full authority still subsumes it.

**Never-loosen, structurally**: the branch is guarded by `rt_gap < MIN_GAP_PCT <= dl` — the flip-DOWN
condition exactly — so it can only push a decided gap BELOW the floor. A superset-only admit
(`dl < MIN_GAP_PCT`) fails `MIN_GAP_PCT <= dl`, is never touched, and `_floor` drops it as today.
`tests/test_490_gap_down_authority.py` pins this with a 144-case sweep over (delayed, rt) pairs on
both the verified and unverified prev_close paths, asserting the admitted set is a SUBSET of today's.
**Mutation-tested**: removing the guard fails 3 tests including the sweep.

`ep_rt_floor_flip_down` now carries `acted` — without it the event read identically in both modes and
verify-live could not tell whether the cleanup was running.

**NOT changed**: `MIN_GAP_PCT=10.0`, the ORB window, scoring weights, safeguards, sizing, and the
flip-UP half — which stays gated behind `ep_rt_gap_authoritative` exactly as before.

**Reversion-flag**: NEW (splits an existing toggle; neither half changes meaning). Reversion = set
the toggle back off — no code change, no deploy.

**Status**: **LIVE — operator SIGNED OFF 2026-08-01 ("yes to both"), flipped 20:00 ET.**

Shipped OFF first and verified inert, then flipped — so the code path was proven live before it was
allowed to act. Deploy sequence (`ep_detector.py` is in `exec_loaded_modules.txt`, so BOTH services
run it): `deploy.sh market-agent` → `deploy.sh execution`, both green. Delta read before deploying —
the only code change in the range was this one. Toggle set in `mi_safeguard_state`
(`ep_rt_gap_down_authoritative` / `global` / `on`); **both containers confirmed reading
`down=True, full=False`** — i.e. the remove half is acting and the flip-UP half is still gated.

**Reversion**: set that row to `'off'` — takes effect within ~60s, no deploy, no code change.

**Verify-live due Monday 2026-08-03** (first market session), THREE legs — the third is the one that
makes the check non-vacuous:

1. `ep_rt_floor_flip_down` events carry `"acted": true` and the summary suffix `REMOVED`. Still
   reading `SHADOW` ⇒ the toggle is not being honoured.
2. The tickers named in those events do NOT appear in `mi_ep_alerts` for that date.
3. ⚠ **NEGATIVE CONTROL — confirm the scan ran at all** (any `ep_rt_*` event for 2026-08-03).
   Flip-downs averaged 13.9/day, but that is an average and a quiet Monday can legitimately produce
   zero. Without this leg, "no flip-down rows" passes legs 1-2 vacuously and is indistinguishable
   from the detector never running. (`shadow-zero-effect-check-instrumentation`: a dark mechanism
   reading zero effect is usually an artifact until the acting population is confirmed.)

### 2026-07-25 — #490 RT-1: full real-time detection built DARK (shadow note only — NO criteria change)

**Trigger**: operator ruling 2026-07-24 ("there isn't a rational reason to not use real-time
data when we are trading real-time") + the signed design
`docs/analysis/490_full_realtime_design_2026-07-25.md` (all 6 forks ruled). Detection reads a
~15-17-min-stale Polygon snapshot while execution is already Alpaca SIP; the class the #489
hybrid structurally cannot catch holds the biggest moves (NVVE +95.3% cross→high; TRAX +46.6%).

**Evidence**: design §9 — N=47 residual (hybrid_caught=false) cases, prod-measured on the
CROSS basis; 190/190 prev_close mismatch events proven to be Alpaca's pre-open T-2 off-by-one
(§1.2), not vendor noise.

**What shipped (ALL dark — `EP_RT_UNIVERSE_ENABLED` default false; runtime toggles
`ep_rt_universe_authoritative` / `ep_rt_volume_authoritative` default off; flags-off is
freeze-tested byte-identical)**: Pass-0 full-universe Alpaca SIP overlay (one fetch/tick,
reused by Pass-2 + the miss watchdog); tick-quality guards Q1-Q4 (NBBO band + quote freshness +
MANDATORY minute-bar corroboration for any RT-only admission + absolute insanity bound
replacing the 30pp clamp on the universe path) with a loud `ep_rt_tick_quality_reject` reason
enum; halt quarantine (heuristic, §4); corporate-action (split) hold (§2.2); G1 scan-log
columns populated (`gap_pct_rt/gap_pct_delayed/price_source/rt_price_age_s/prev_close_alpaca`);
`ep_rt_universe_catch` shadow events (audit-only, digest surfacing per the 7/21 noise ruling);
volume/RVOL shadow (§6.1, own flip); `current_price` coherence under authority (§6.4);
cross-basis residual columns + O-9 retired as a trigger (§9.4).

**Live-behavior deltas that ride the CURRENT hybrid (bug fix + observability, not criteria)**:
(1) the Pass-2 prev_close cross-check is now DATE-KEYED (§2.1) — pre-open, Alpaca's
`previous_daily_bar` deterministically holds T-2, so the old compare silently dropped the RT
read of every candidate whose prior day moved >0.5% (the pre-open shadow was censored:
flip-up 29 RTH vs 2 pre-open). Fail direction unchanged (real mismatches still degrade to
delayed); (2) the Pass-2 30pp clamp emits `ep_rt_gap_clamped` (C1 — clamps were invisible).

**NOT changed**: `MIN_GAP_PCT=10.0` (the 2026-05-17 R2 decision is preserved — and will be
enforced on truthful data post-flip), ORB window 9:31-9:44, scoring weights, safeguards,
sizing, the delayed Polygon path (retained as universe/reference/failure-ladder, §7). The
detection COHORT is untouched until the operator executes RT-3 (`ep_rt_universe_authoritative`
+ `ep_rt_gap_authoritative` on) after the RT-2 shadow packet — that flip gets its own
change-log entry (data source: "Polygon delayed reference + Alpaca SIP real-time universe
overlay").

**Reversion-flag**: NEW (first change to the detection data source; extends #489's shipped
shadow architecture). Rollback: R1-R5 (§8) — every rung instant + independent, landing on
byte-identical prior behavior.

**Status**: deployed, RT-2 shadow ACTIVE — `EP_RT_UNIVERSE_ENABLED='true'` confirmed in both
containers (prod read 2026-08-23). RT-3 (`ep_rt_universe_authoritative` /
`ep_rt_gap_authoritative` on) has NOT happened — neither has an override row in
`mi_safeguard_state`, so both still default **False** (verified same read); a universe catch
is still SHADOW, never admitted. Next: RT-2 gates (≥10 trading days AND ≥5 residual-catch
days, 8 measurable gates, 3 operator-reviewed named lists) → RT-3 operator flip.

### 2026-07-24 — FL-5 reconcile: doc synced to code

Six stale items corrected (no code change): (a) catalyst weights were
documented as multipliers (1.0×/0.7×/0.3×) — code is an ADDITIVE component
(`game_changer`→+25, `strong`→+15, `routine`→+0, ep_detector.py ~1140); (b)
`ep_threshold` range was "65-75" — `regime.py` runs Bull=65/Choppy=70/
Correcting=75/**Crisis=80**, so the true range is 65-80; (c) ORB submission
window text implied the full 9:00 hour — the market-open gate makes the
effective window **9:31-9:44** ET; (d) `MIN_GAP_PCT=10%` hard floor added to
the filter list (was undocumented); (e) the filter list now separates
**pre-grade** filters from the **post-grade** ones (M&A filter, routine+low-gap
skip, pm-shares floor carve-out — all in `_post_grade_filters`, moved
post-classification by #405 2026-07-03 specifically so they can read
`catalyst_quality`) instead of presenting all seven as one undifferentiated
pre-grade cascade; (f) added a note that the Holistic Grade Judge (toggle,
currently OFF) overwrites `score_tier` when enabled.

### 2026-07-23 — #500 Price-aware initial ORB entry: bounded limit-buy fallback when price is already above the ORB high (+ broker-cancel reason capture) [operator-SIGNED]

**Trigger**: ARWR 2026-07-22 (live) — +19.57% gap HIGH EP; the 9:31:00.8 stop-limit bracket
went pending_new → cancelled by Alpaca within ~1 min because price (~$89.06) was already above
the $87.92 ORB-high trigger (an in-the-money buy stop is invalid at the broker); operator saw
"entry cancelled, no reason." SMCI (sitting AT its ORB high) filled the same morning. The
re-entry path has handled exactly this since May (`attempt_day1_reentry` ~615); the initial
entry never did — so the entry mechanism failed preferentially on the most violent gappers.

**Evidence**: `docs/analysis/500_orb_entry_price_aware_proposal_2026-07-23.md` — full-history
cancelled-entry cohort N=11 (read-only prod SQL + SIP tape): in-the-money-stop class **N=2**
(ARWR live, CADL paper) — FLAGGED small-N (below the N≥10 bar; the branch is an order-type
correctness fix per the 2026-05-20 gate-inversion precedent, but the 1.5× chase cap IS a
threshold calibrated on N=2). ARWR fallback sim: +0.16R/−0.16R day-1-close bounds, MFE
+1.7R–2.1R, risk inflation ≤1.37× (admitted). CADL (+14.8% chase, 11.3× inflation, −3R/−11R
sims) is the cap's sole historical drop — **operator reviewed + confirmed the drop list per
rule 3 at sign-off 2026-07-23**. Adjacent classes NOT fixed (named to prevent attribution
drift): LULD rejects (#475 review), gap-through-limit (#22 / known-limitation 4).

**Anticipated effect**: entries where price ≤ ORB high at submit — byte-identical bracket
(zero behavior change; the overwhelming majority). When price > ORB high at submit (~2% of
the 89 historical submissions, concentrated in the strongest gappers): a bounded limit buy
(`latest×1.002`, risk-inflation cap `CHASE_RISK_INFLATION_CAP=1.5` env-tunable, worst case
1.5% equity vs the sized 1.0%) replaces a guaranteed broker cancel; beyond the cap →
`setup:chase_cap_exceeded` skip + Telegram (fail-safe: missed entry, never a bad fill). The
retry re-decides the branch. `mi_live_orders` records the ACTUAL order (type/limit; no fake
trigger row for the limit fallback). Broker cancels/rejects now persist a `broker:*`
skip_reason with a last-vs-trigger diagnosis (`order_manager.broker_terminal_reason`, WS +
polling paths) + Alpaca's terminal order snapshot merged into `mi_live_orders.raw_response`
— "no reason" cannot recur. Hardening ride-along: `place_limit_buy_with_stop` now passes
`OrderClass.OTO` + `StopLossRequest` + the naked-order guard (the alpaca-py
silently-dropped-stop_loss gotcha — a latent NAKED-limit-buy bug on the re-entry path, which
had never fired in prod: 0 limit buys in 89 historical entries). Est. ~1 engaged entry /
6 weeks at current alert volume.

**Reversion-flag**: NEW for `submit_entry` (extends the re-entry's price-aware branch — in
code since May, never fired in prod — to the initial entry, with a chase bound the re-entry
lacks). Hard revert = delete the `_pick_entry`/`_chase_cap_reason` branch in `submit_entry`
(restores the unconditional bracket) + revert the `broker:`/`setup:chase_cap_exceeded`
skip-reason additions. The `place_limit_buy_with_stop` OTO/naked-guard hardening should
survive any revert — it fixes a latent naked-order bug independently of #500.

**Status**: operator-SIGNED 2026-07-23 (decisions §7 of the analysis doc: branch + 1.5× cap +
CADL drop-list + reason capture approved; option B cancel-triggered retry DEFERRED,
data-gated on post-fix residual `broker:entry_cancelled` rows). Deployed (commit `85947a86`,
an ancestor of the running prod checkout `8bcf6ff0` — `_pick_entry` / `CHASE_RISK_INFLATION_CAP`
confirmed present in the prod checkout 2026-08-23; no toggle, code is the flip). Verify-live
layers: (L1) deploy-day below-orbH entries byte-identical brackets; (L2) first engaged fallback
— log line + OTO stop leg + honest mi_live_orders row; (L3) next broker cancel carries a
`broker:*` reason, never a bare "cancelled".

### 2026-07-19 — Large-cap rel_volume floor SHADOW observer added (audit-only, no criteria change)

Telemetry only, no detection-criterion change (operator shadow-approved 2026-07-19).
`_emit_large_cap_relvol_floor_shadow` (ep_detector.py) writes one
`filter:large_cap_relvol_floor_shadow` mi_audit_log row per HIGH alert with ADV$
(`adv_20 * prev_close` — the pre-gap price, matching `mi_stock_scores.close`, NOT
today's gapped `current_price`) >= $50M and rel_volume < 0.5, gated `LARGE_CAP_RELVOL_FLOOR_SHADOW_ENABLED`
(default ON). Does NOT skip the alert or change any grade/gate/entry decision — pure
observation of what a future LIVE floor would have done. See `data_gated_reviews.yaml` →
`large_cap_relvol_floor_shadow_evidence` for the forward-tracking review (N>=10 settled
shadow-flagged entries, ~2026-09-01) that gates any future LIVE flip
(`LARGE_CAP_RELVOL_FLOOR_ENABLED`) — operator-signed only, never auto-flipped.

### 2026-07-18 — Analyst-upgrades bonus REMOVED — dead feed since 2026-03-14 (#332, operator-signed)

**Trigger**: #332 C1 setup-class classifier build surfaced that `_score_ep`'s cached-grade tick
hardcoded `upgrades_30d = 0` (a latent inconsistency vs the uncached path). Gated fix on a
backtest before touching a live-scoring path per CHANGE_PROCESS.

**Evidence**: `docs/analysis/332_analyst_bonus_backtest_2026-07-18.md` (probe:
`scripts/probes/_332_analyst_bonus_backtest.py`, read-only, run over prod postgres + the REAL
production `get_fmp_analyst_ratings` function per memory `rigor-before-paid-eval-spend`):
1. The feed (`collector.get_fmp_analyst_ratings`, yfinance `Ticker.recommendations`) has been
   structurally dead since 2026-03-14 — it returns the AGGREGATE grade-count table (columns
   like `strongBuy`/`buy`/`hold`/`sell`), and the string-matcher compares grade NAMES against
   INTEGER COUNTS, which can never match. Verified by running the real function in the live
   `apollo-market` container for NVDA/AAPL/PLTR (the most analyst-covered names in the
   market) — all returned `upgrades_30d = 0` — plus 20 sampled live-alerted tickers, also 0.
2. **Realized impact of the cached-tick hardcode: 0 alerts, 0 tier flips** across all 251
   retained live alerts (2026-04-13 → 2026-07-17) — the uncached path ALSO always computed 0,
   so cached − uncached = 0 on every tick. The "fix" as originally scoped (thread the real
   cached value) would have threaded a constant 0.
3. Reconstructed counterfactual (a REPAIRED feed's value, had it worked): bonus-eligible
   alerts do NOT outperform (N=203 with fwd-10d outcomes; permutation p=0.29 overall, p=0.18
   within-HIGH; mean fwd-10d direction actually LOWER for eligible). What the live `>=3`
   threshold's grade-set actually selects is analyst-coverage BREADTH (TXN/QCOM/ROKU/DDOG/
   WDAY/ZM class) — a mature-large-cap proxy, the OPPOSITE of this rubric's own neglect thesis
   (`breakdown["neglect"]` already scores 52w-high distance directly). The honest "true
   upgrade" threshold (`>=3` distinct upgrade Actions) occurred once in 3 months of EP
   candidates — nothing to calibrate a bonus on even if repaired.

**Anticipated effect**: NONE on any historical or current alert/tier/score — removal is
**behavior-identical by construction** (the term contributed exactly 0 on every tick, ever,
since the feed always returned `analyst_upgrades=0` and `0 >= 3` is false). Forward-looking
effect: removes the risk of a future yfinance schema change silently re-animating the bonus at
an uncalibrated +5 raw points (worth 5.0–7.2 final points post-multiplier) with no edge behind
it.

**Reversion-flag**: REMOVAL (dead-feed retirement) — not a reversal of a specific prior dated
change; the bonus predates this SSoT's change-log history. Not a REFINEMENT (no repair
shipped) and not a REVERSAL of a deliberate calibration (the backtest's §4 shows no calibration
would have justified keeping/repairing it).

**Status**: shipped, behavior-identical by construction (evidenced against all 251 retained
live alerts, not merely asserted) — no field-validation period needed for a change with a
provably-zero realized delta.

**Scope of removal**: `breakdown["analyst"]` term + the `analyst_upgrades` parameter deleted
from `_score_ep` (`agents/market_intelligence/ep_detector.py`); the now-orphaned
`get_fmp_analyst_ratings` fetch + `upgrades_30d = sum(...)` aggregation removed from the
per-candidate scan loop and from `collector.py` (verified no other LIVE consumer via repo-wide
grep — a pre-existing, already-broken standalone script `backtest_ep.py` also referenced it
but was already non-functional before this change, unrelated missing symbol). The `#332`
classifier's OWN `upgrades_30d` (the `episodic_neglect` low-coverage cut) is UNAFFECTED by this
entry — it now sources independently from `collector.get_recent_upgrade_events` (yfinance
`Ticker.upgrades_downgrades`, dated events), a repair tracked in
`docs/decisions/0028-setup-class-conviction-profiles.md` §2, not this rubric.

### 2026-08-22 — Two backwards-running score components DELETED [#533]

**Trigger**: the same selection study and priced proposal as the liquidity change below. The
operator signed off on continuing: *"do all in order."*

**Evidence**: `docs/analysis/score_redesign_proposal_533_2026-08-22.md`, 26 labelled real EPs vs
1,074 ordinary gap days.
  - **`neglect` (DELETED, NOT replaced)** — scored *"is this stock ≥30% below its 52-week high"*,
    a **beaten-down** detector. The operator's thesis is a long **QUIET** base wherever it sits.
    **MRNA — his own canonical textbook EP — is `Off 52W High 0.0%` and scored ZERO on the
    component named after his own thesis.** 65% of labelled real EPs scored zero. It paid JUNK
    more than real EPs: 48% of controls got points vs 35% of members. **In-package: +0.09 AUC.**
  - **`prior_momentum` (DELETED)** — fired on real EPs and ordinary gap days at the **same rate
    (31% vs 32%)**, subtracting up to 25 points while separating nothing. It drove **ARM to −12,
    dead last on its board**, on a real EP that had already beaten the admission cap at rank 18.
    **In-package: +0.04 AUC.**

**Anticipated effect**: scores rise slightly across the board (two subtractive/zero-heavy
components removed); ranking improves. No change to throughput beyond the bar effect.

**Reversion-flag**: NEW for both — neither component had been changed since inception.

**Status**: shipped, awaiting field validation.

⚠ **WHY `neglect` GOT NO REPLACEMENT — the important part.** The pre-registered quietness
measure WAS built and calibrated to his own MRNA annotations (it finds his 106-day base exactly)
and scored **AUC 0.42 — real EPs have SHORTER quiet bases than their board rivals.** That is the
**third null/backwards read across three definitions and two labels.** The base thesis stays in
the VISION lane and the rank shadow until something measures it that does not run backwards.
Deleting a broken proxy is not the same as abandoning the idea.

⚠ `prior_3m_change` is still computed and still logged — it is simply no longer SCORED.

### 2026-08-22 — Score ranks on LIQUIDITY, not relative volume [#533]

**Trigger**: the selection study (`docs/analysis/selection_layer_533_2026-08-22.md`) found the
composite score **anti-selective** — AUC 0.37-0.41 against 26 labelled real EPs, where 0.5 is a
coin flip. Of 26 real EPs the funnel kept ZERO. The operator signed off after reviewing the
priced proposal: *"sign off on the liquidity change."*

**Evidence**: `docs/analysis/score_redesign_proposal_533_2026-08-22.md`, measured on 26 labelled
real EPs vs 1,074 ordinary gap days.
  - Old `rel_volume` ladder scored *"how unusual is today's volume for this stock"* — **AUC 0.31,
    i.e. it ran BACKWARDS.** The labelled cohort's MEDIAN is **1.8× — which earned ZERO** — while
    a sleepy micro-cap at 3× scored 10.
  - **Ex-ante 20-day ADV$ separates at AUC 0.72**, better than same-day dollar volume (0.65),
    needs no intraday projection, and is already computed per scan row (`adv`).
  - **It is the load-bearing change**: the full proposed package scores 0.33 WITHOUT it and
    0.63-0.70 with it.
  - Within-day slot ordering (the MRNA-vs-MRVL problem): a real EP's median board percentile
    goes from **28th (worse than random) to 75th**.

**Anticipated effect**: alert volume roughly flat-to-down — the full package is 2.07/day vs
today's 2.46. This change alone moves ranking, not throughput. Tiers: ≥$500M→15, ≥$250M→12,
≥$100M→10, ≥$50M→7, else 0. A second tier set (1B/500/250/100) gives the same package AUC, so
nothing hinges on the exact cuts.

**Reversion-flag**: NEW — first change to this component since inception.

**Status**: shipped, awaiting field validation.

⚠ **Four limits stated, not buried.** (1) **In-sample**: the liquidity axis was DISCOVERED on
these same 26 names; true out-of-sample is the post-07-16 label window (~mid-October) plus the
rank shadow. (2) The label is outcome-conditioned and its R-geometry favours liquid names, so
**part of this separation may be the label itself**. (3) It selects mega-caps on beta days — the
catalyst grader downstream must still separate real news from sector sympathy, and that grader is
currently the wall (a `routine` grade still kills a real EP under every variant tested).
(4) **The separate 2.0× session-RVOL GATE is untouched** — this changes RANKING only; whether
that gate should stay is not priced here.

⚠ **Unknown ADV falls back to the OLD RVOL ladder rather than scoring 0** — a data gap must never
silently sink a candidate (P1: a false exclusion leaves no trace). Mirrors
`_check_adv_dollar_volume`, which also passes an unknown-ADV name rather than dropping it.

### 2026-08-22 — Extension cap loosened 50% → 75% [#577A]

**Trigger**: the #577 gate-pricing sweep. The extension gate ranked first of eleven gates by how
many of its excluded names later reached a ≥100% 20-day peak (29). The operator then signed off
on the loosening after reviewing the banded evidence: *"ok, signed off on the change to 75%."*

**Evidence**: `docs/analysis/gates_extension_top20_577_2026-08-22.md`, 170 blocked rows over four
months. The gate as configured is **91% redundant** — that share of its kills would have died at
ADV / ATR% / market-cap anyway; its UNIQUE kills are 15 rows. Banded:
  - **50-75%**: 5 names ran ≥50%, including 2 doublers (FCEL, MRAM), against 1 loser. This is the
    slice being recovered.
  - **75-100%**: the dead zone, and it holds the disasters the gate genuinely prevents —
    CAR −80%, SPCE −60%. **This is why the new cap is 75 and not 100.**
  - Whole-gate population median 20-day close is −44%, with 63% falling ≥30% — the gate as a
    whole is sound; only its bottom band was mispriced.

**Anticipated effect**: ~2 extra HIGH alerts per 4 months (~0.5/month). Expected converted
doublers per loosening ≈ 0.4-0.6 after the remaining catalyst/score funnel (~24% pass). This is a
SMALL, bounded loosening — not a throughput change.

**Reversion-flag**: NEW — first change ever to `MAX_EXTENSION_PCT`, which has been 50.0 since
inception.

**Status**: shipped, awaiting field validation.

⚠ **Two limits stated, not buried.** (1) All five recoverable names sit in ONE April macro
regime; the next flood day is the out-of-sample test. (2) The only recoverable winner with minute
bars (MXL 04-24) fills at **−1R under the stop rules in force and ≈+3.5R under the current 2R
stop** — so whether a recovered winner actually pays is decided by CONVERSION (#562), not by this
admission change. Loosening the door does not by itself make money.

### 2026-07-18 — Extension-rule wording corrected (transcription fix, NOT a criterion change) [#481]

The "Extension" rule (Universe eligibility line 19 + Filter 4 line 30 + score-factor list line 53)
was mis-transcribed at this doc's birth (2026-05-07, `59e4601`) as `prev_close ≤ 1.50× SMA-10` — a
rule that has **never existed in the code** (`git log --all -S "sma_10 * 1.5"` → no commit, ever).
The LIVE guard, since inception, is `MAX_EXTENSION_PCT=50.0`: skip if `prev_close` is ≥ 50% above the
MIN(close) of the last ~5 trading days (`ep_detector.py:99`, gate `:1858-1866`; MIN, not a single
5-days-ago point). Operator ruled 2026-07-18 (#481) that the live 50%/5-day rule is the intended
criterion → corrected the wording to match the code. **No detection behavior changed** — this is a
documentation/provenance fix. Also corrected line 53's score-factor list to name `prior_momentum`
(the 3-month extension PENALTY, −25/−15) rather than a non-existent "extension" component. The
constant is now cited in `gate_provenance_registry.py` against this corrected SSoT.

**Reversion-flag**: N/A (doc-only correction; the code has always been the 50%/5-day rule).

### 2026-07-04 — #347: LIVE enriched grade corpus + acting re-poll (operator-approved flip)

- **What changed:** premarket EP grades now use the ENRICHED corpus (SEC 400d filings
  + content-bearing primary-subject Benzinga + Perplexity, graded at the 12k window)
  instead of the legacy 6k grounded_text; the catalyst-cache re-poll now ACTS — a valid
  late-source upgrade (the BFLY class) rewrites the grade cache (quality+analysis, boost
  reset to 1.0, filters_cleared=False → the S6 machinery re-filters and proceeds as a
  fresh survivor). In-window (9:30+) first-seen names keep the legacy corpus (the shadow
  never validated in-window grading — latency + fidelity to evidence).
- **Evidence:** 10-day prod shadow — 183 grades; the 32 raw changes collapse to 5 distinct
  events, ALL correct-direction in the operator walkthrough (CMCSA spin-off un-mna'd;
  ZSQR deflated; LBRDK caught; RKLB un-suppressed; APOG = the fail-routine case, see
  guard); dilution suppression 10/10; re-poll fired exactly once, cleanly. Operator
  sign-off 2026-07-04 AM ("flip approved").
- **Guards:** APOG-class — the enriched classify's fail-routine sentinel triggers a
  LEGACY-corpus fallback + `live_enriched_grade_failed` audit (never a silent
  fail-to-routine). The enrichment shadow auto-resumes in reversion mode.
- **Reversion:** runtime toggle `live_enriched_corpus` (mi_safeguard_state row, ≤60s, no
  redeploy — the #400 pattern) with `LIVE_ENRICHED_CORPUS` env fallback; flipping it off
  restores the legacy corpus AND re-arms the validation shadow.
- **Reversion-flag:** none prior — this is the first corpus change since the shadow began.

### 2026-06-20 — Live AUTO-ENTRY for the real-money cutover (operator-signed)

MAGNA53 at `phase=live` + `live_real_enabled=True` now **auto-enters real money** through
the shared `entry_pipeline.submit_trade_entry` funnel (previously every live entry sent a
manual [Confirm] Telegram proposal — auto-entry was never wired for live). START-SMALL =
the **$5,000 account** itself (operator 2026-06-20): `position_size_multiplier=1.0` (full
1% risk/trade) + NO tight count cap (`max_concurrent_positions=NULL` → global 5) for broad
participation on a low-WR strategy (#197). Entry detection/criteria are UNCHANGED — this is
an entry-MECHANIC change only. Full design,
safety envelope, reversion path, and the `/pause` HARD-gate reaffirmation live in
`safeguards.md` change log 2026-06-20 (the portfolio-entry SSoT). Verify-live = first
auto-entry Monday.

### 2026-06-19 — #344 catalyst corpus-completeness — SHADOW (live flip GATED)

**Trigger**: BFLY 6/18 ran +56% with no alert. Graded `routine` because (1) at the
7:00 ET grade its corpus was EMPTY (the Midjourney PR hit Benzinga at 8:12 ET, after the
grade) and the per-day catalyst cache pinned that routine grade all day, and (2) the
6/18 news was an *update to an existing material partnership* — the $74M Midjourney
co-development/license ($15M one-time + $10M/yr + $9M milestones) was disclosed in a
PRIOR 8-K (2025-11-18, item 1.01), never in the grade corpus. Operator labeled BFLY a
real EP (HARD gate); `routine` was wrong. Evidence: `docs/analysis/missed_ep_bfly_2026-06-18.md`,
`docs/analysis/late_source_replay_344_2026-06-19.md`. Cache re-poll ALONE recovers
nothing (the 8:12 PR is headline-only → re-grading it stays routine; proven 0/12 in the
replay) — its value is conditional on the enrichment.

**Change (SHADOW only — live grade UNCHANGED)**:
- `collector.get_alpaca_news(include_content=True)` — stop discarding full Benzinga PR
  bodies (grade path only; default off elsewhere).
- `ep_detector.assemble_grade_corpus` (SSoT; the #344 replay imports it) — anchors the
  grade DATE and appends age-labeled PRIOR item-1.01 agreement + item-2.02 revenue
  context for MATERIALITY sizing, explicitly NOT as today's catalyst (prevents the
  date-confusion that mis-dates stale filings as fresh). **Window budgeting (6/19 fix):**
  the grader slices `grounded_text[:max_chars]`; the appended context would be truncated by
  a long today's-news 8-K, so today's-news is capped to `_GRADE_TODAY_MAX_CHARS=6000` (the
  lean live grader's effective today-window) and the enriched corpus is graded with
  `_GRADE_ENRICH_MAX_CHARS=12000`. The live non-enriched path is unchanged (`max_chars`
  defaults to 6000).
- **#238 dilution feed** (2026-06-19): `assemble_grade_corpus(dilution_filing=)` also appends
  a dated, age-labeled NEGATIVE-context block when a recent 424B5 (priced takedown) or 8-K
  item 3.02 (actual equity sale) is on file — point-in-time (filed ≤ grade), 21-day recency
  window (`recent_dilution_filing`). Framed "weigh AGAINST today's move … but do NOT
  auto-reject — a real EP can coincide with an opportunistic raise": the LLM stays JUDGE (a
  deterministic skip would violate `feedback-catalyst-sourcing-direct-over-llm`). Separate
  tight 424B5/8-K fetch so a prospectus can't crowd the 400d agreement-finder; `has_dilution`
  / `dilution_form` on the shadow rows. Offline canary 6/19 (`docs/analysis/dilution_canary_238_2026-06-19.md`),
  block confirmed IN the grade window (after the truncation fix below): SAFETY direction
  PASSED — 4 names / 6 alerts incl. the false-positive-risk WDC, **0 wrong suppressions**; the
  one change (ELVN game_changer→strong) is a conservative temper that STILL FIRES and matches
  the live grade; SHAZ game_changer + 3.02 unchanged, WDC strong×2 + stale 8-K/A 3.02 unchanged.
  Suppression value (a catalyst-less pump held routine) was unexercised offline → watched on
  the live `has_dilution` rows at the #347 flip.
- `ep_grade_enrich_shadow` (uncached, once/ticker/day): current vs enriched grade,
  web-inclusive. `ep_repoll_shadow` (cached path): re-grade ONCE when a new primary-subject
  source lands after a routine grade in the ORB window (`should_repoll_shadow`; never
  re-polls a firing grade). Flag `ENRICH_SHADOW_ENABLED`; error-wrapped.

**Hot-path safety (advisor 6/19)**: the shadow runs SYNCHRONOUSLY on `run_ep_scan` (the
order-submission path), so it is **PREMARKET-ONLY** (< 9:30 ET) — it never adds SEC GETs /
a Sonnet call inside the 9:30–10:00 ORB entry window, and never contends with the live
grade's EDGAR fetch during entries. The 400d SEC fetch is bounded (`max_filings=8`) and
fetched once/ticker/day (the re-poll reuses it). Latency is logged (`shadow_latency_s`);
Monday verify includes a scan-wall-time check, not just "rows wrote". Cost: grade-path LLM
+ SEC calls roughly double premarket (acceptable for telemetry; killable via the flag).

**Anticipated effect**: ZERO live grade-VALUE change (shadow writes audit rows only). Offline
two-case: BFLY routine→strong (cites today's news sized by the deal), BTQ ATM-dilution
canary stays routine. Offline 60-name cohort: BFLY-rise + AEHR-restore + CASY gc→strong
(conservative, still fires), 0 inflation — BUT the offline baseline is no-web and can't
measure web×enrichment double-counting, so it is NOT the flip gate.

**FLIP GATE (load-bearing — make enriched the live grade)**: requires Monday+ live shadow
data showing production net-correctness (enriched lifts true catalysts, inflates nothing —
read via `scripts/probes/_344_shadow_verify.py`), re-poll fires once with tolerable latency, then
CHANGE_PROCESS + operator sign-off. Until then the live grade is byte-identical to before.
**⚠️ The flip MUST carry the grade window**: the validated shadow grades the enriched corpus
at `max_chars=_GRADE_ENRICH_MAX_CHARS` (12000); the live path defaults to 6000. The flip has
to pass `max_chars=_GRADE_ENRICH_MAX_CHARS` on the live `_classify_catalyst_claude` call, or
the appended dilution/agreement context truncates and the live grade won't reproduce the
measured shadow (the original truncation bug, re-introduced at flip).

**REVERSION**: set `ENRICH_SHADOW_ENABLED=false` (kills the shadow); the live grade path
is unchanged regardless.

### 2026-06-14 — M&A filter: acquirer-direction on the TITLE path (#284) — AWAITING SIGN-OFF

**Trigger**: 6/14 materiality dig (advisor-prompted, off the Sunday weekly review)
found the M&A pin filter suppresses **acquirer-side** names via TITLE match (Path A).
`_ticker_is_acquirer` only inspects per-ticker REASONING, so when reasoning is
absent/ambiguous an acquirer-side title leaks through. Material case: **ONDS 2026-05-28**
graded `strong` on a real Q1 earnings blowout ($50.1M rev), suppressed by the stale
(5/18) title *"Ondas Bets Big On AI Battlefield Software With Omnisys Buyout"* (Ondas is
the BUYER), then ran **+24%** (open-based, 5 sessions). Also **MYRG** (*"MYR Group …to
Acquire Valley Electric"*, +6.5%) and **CECO** (acquirer of THR — but CECO is a
multi-ticker title *bleed*, out of scope here → Path B). This is the residual the
2026-05-13 fix left: that fix only removed bare `"acquire"/"acquisition"` keywords;
`buyout`/`merger`/`definitive agreement`/`takeover` stayed **direction-blind on titles**.

**Fix**: `title_implies_acquirer(title, filing_company_name)` — anchored on the filing
company's POSITION in the headline (a title is not per-ticker, so "BigCo to Acquire
Acme" filed under target Acme must NOT read as acquirer). Target-guard FIRST. Two acquirer
signals, both requiring the filing co to appear BEFORE them: (1) verb form (acquirer verb
after the co — MYRG); (2) object form (acquirer-noun preceded by a capitalized non-filing
entity, after the co — ONDS "Omnisys Buyout"). Wired into Path A after `_ticker_is_acquirer`;
company name fetched lazily + memoized cross-call; emits `mna_acquirer_title_skipped`
(trading-day-deduped) on activation.

**Safety is NOT uniform (corrected 6/14 after /simplify — the original "never converts a
target" claim was WRONG):** the VERB form IS asymmetric-safe (target-guard first +
verb-must-follow-co). The OBJECT form is a BENIGN-FAILURE heuristic, NOT bulletproof — a
Title-Case headline verb/adjective before the noun ("Acme Mulls Buyout", "Acme Spurns
Sweetened Buyout") can be misread as a bought entity and mis-pass a noun-form target (the
`_GENERIC_ACQ_PRECEDERS` stoplist narrows but cannot close this — no NER/name-map).
Operator-signed KEEP 6/14: the failure is benign (a mis-passed target is price-capped ->
small/quick loss, paper-only) and every pass is surfaced for FP review by the recurring
`mna_filter_accuracy_review` (the monitored backstop). Verb-form-alone would be bulletproof
but would re-defer the material ONDS case.

**Evidence**: real title-fires are **N=3 in 120d** (KALV/MYRG/ONDS) — BELOW the N≥10 ship
bar, so flagged augmented-with-synthetic + shadow-validate (per sample-size discipline).
Labeled backtest **N=14 (6 acquirer / 8 target)** incl. the positional trap and CECO
out-of-scope: **14/14** (`scripts/probes/_284_mna_acquirer_backtest.py`). **16/16** unit tests
(`tests/test_ma_filter_direction.py`, incl. updated `test_title_acquirer_*` reflecting the
new behavior + ONDS/MYRG pass + Acme-target still fires + conservative-without-name).

**Anticipated effect**: acquirer-side title-match fires drop (ONDS/MYRG-class pass to
alert/entry); CECO-class title bleed UNCHANGED (still fires — needs Path B subject-relevance,
deferred under `mna_filter_direction_blindness_path_a`). Net ~1–2 fewer acquirer
suppressions/month (rare). Fail-direction is benign: a mis-passed target is price-capped
(small/quick loss, paper-only pre-6/22), vs the +24% winner the leak was costing.

**Reversion-flag**: REFINEMENT of the 2026-05-13 direction fix (adds title-direction
handling for the keywords that fix left direction-blind). Hard revert = drop the
`title_implies_acquirer` block in `polygon_news_has_mna_headline` Path A.

**Status**: OPERATOR-SIGNED 2026-06-14 (filter list reviewed; object-form KEEP after the
safety correction above). Committed `28c4e59` + `/simplify` cleanup (cross-call name memo,
trading-day audit dedup, precompiled object-form regex, honest docstring). Backtest 14/14,
16 unit tests. **Deployed and field-validated**: `title_implies_acquirer` /
`mna_acquirer_title_skipped` confirmed wired in the running prod checkout (verified
2026-08-23); the live wiring has fired for real, 4 times, 2026-06-24 through 2026-07-07
(`mi_audit_log`, prod read-only). Monthly accuracy review continues as a standing check.

### 2026-06-12 — Rubric v3: catalyst FRESHNESS clause (judge + fallback grader)

**Trigger**: AKTS 2026-06-12 — the judge's first WRONG live load-bearing promote
(MODERATE→HIGH, `materiality=transformative`), caught same-day by the OPERATOR:
the "$1.1B Lilly partnership" was announced **2024-05-21** (two years pre-gap;
$60M upfront, $1.1B = milestones). The corpus was web-only
(`sources: {web_perplexity: 1}, has_direct_source: false` — no 8-K/wire existed
that day, which was itself the signal); Perplexity surfaced the old deal undated
as "the clearest catalyst"; the judge flagged the verifiability concerns in its
own rationale and promoted anyway. Neither rubric layer required the catalyst to
be NEW.

**Evidence**: single operator-labeled live case (flagged single-case-tune per
CHANGE_PROCESS rule 2) — but the change is a CORRECTNESS rule (freshness is
definitionally part of "a real catalyst" for an *episodic pivot*), not a
threshold tune; same class as the 2026-05-20 gate-inversion precedent. Catalyst
attribution correctness is the stated goal of the program
(`feedback_catalyst_correctness_is_the_goal`).

**Anticipated effect**: undated/stale catalysts can no longer justify HIGH from
either layer; web-only-sourced materiality promotions get explicit skepticism
(prefer floor tier). Expected effect size: rare (first occurrence in 3 days of
load-bearing operation) — but it is exactly the fail-open-to-floor direction:
worst case is a missed alert, never a bad entry.

**Reversion-flag**: REFINEMENT of the judge rubric (v2→v3) + grade prompt.
Prompt-era versioned: `RUBRIC_VERSION/RUBRIC_HASH` + `CATALYST_GRADE_PROMPT_VERSION`
both bumped to `v3-2026-06-12-catalyst-freshness` — every decision row stamps its
era; instant revert = restore the v2 text (hash flips back).

**Status**: shipped 2026-06-12 (operator-signed in-session). Field validation:
AKTS = named regression probe in the eval probe library; watch the next
`has_direct_source=false` promote candidate's `ep_grade_decision`.

### 2026-06-08 — Holistic Grade Judge supersedes the conviction floor (W2c, ADR 0011) — toggle-gated, SHIPPED DORMANT

**Trigger**: Operator directive (2026-06-08, memory `feedback_build_toward_vision_not_piecemeal` + signed ADR 0011): the conviction floor promotes to HIGH on **gap % + a catalyst enum alone** — materiality, theme, narrative, and structure are decorative. By the operator's framing the materiality-less grade is "definitionally incomplete" for the EP method. The North Star is ONE holistic LLM judge over the full rubric that moves the grade **bidirectionally** (promote an under-rated material-small-cap outlier / demote an immaterial big gap) and becomes the live **paper** grade.

**Evidence**: This is a **methodology-completeness** change, not a threshold tune, so it is NOT gated on backtested R-superiority (forward-from-gap is the saturated metric that killed the #189 materiality R-gate, ADR 0010). The operator SIGNED the 5-point rubric (ADR 0011 §Rubric). Field validation = the W1 shadow cohort (judge_tier vs floor delta) + operator review of the promotion/demotion delta lists + the **Unjustified Demotion Sweep** (`scripts/unjustified_demotion_sweep.py` — every judge `demote` whose ticker then ran ≥+18% MFE/5d) BEFORE the toggle is flipped ON. The agent never self-certifies the demotion list (HARD gate).

**Architecture**: the judge runs in the existing **post-loop** concurrent gather (own `_JUDGE_SEMAPHORE`, 15s `wait_for`). When `holistic_judge_enabled` is ON it OVERWRITES the authoritative `score_tier` (the single field the caller reads for alert+entry, and the downstream ORB job reads from the row) and stamps `grade_engine_authority ∈ {judge,fallback}`; `baseline_floor_tier` is preserved as the counterfactual. Judge `none` → suppression (no alert/entry); judge promote MODERATE→HIGH → flows into the ORB path as a floor-HIGH would. **FAIL-OPEN**: judge error/timeout → floor tier kept, authority `fallback` (counted). **FAIL-CLOSED toggle**: any toggle-read error → floor.

**Anticipated effect**: with the toggle OFF (current, SHIPPED DORMANT) — **zero behavior change**, byte-identical to W1 shadow; the judge writes only its own `judge_*` columns + `ep_grade_decision` audit traces. ⚠ 2026-08-27: the toggle is ON and has been for months — `grade_engine_authority='judge'` on 145 of the last 147 alerts; this paragraph describes the pre-flip state only. With the toggle ON (operator-gated, paper-only) — the paper HIGH set is re-graded: gap-only HIGHs with no material catalyst demote out of entry; material-relative-to-size MODERATEs promote into entry. Net HIGH count change unknown until the live cohort accrues (first judge fire 2026-06-09).

**Known limitation**: the judge scope is the **score≥50 cohort** (MODERATE+HIGH results) — it can demote HIGHs and promote MODERATE→HIGH, but cannot rescue a name the floor scored <50 (those never reach the result dict). Sub-50 small-cap rescue is a future widening (cost/scope tradeoff). The cross-strategy allocator shadow-enqueue + scan_log record the floor tier (in-loop, pre-override) — acceptable (allocator is shadow-only #31).

**Reversion-flag**: NEW. Reversion = `docker exec apollo-market python scripts/set_holistic_judge.py off` (instant, no redeploy — the toggle is the kill switch). Hard reversion = drop the `_judge_authority` override block in `run_ep_scan`.

**Status**: SHIPPED DORMANT 2026-06-08 (toggle OFF, byte-identical). The flip to ON is operator-gated on the delta-list + Unjustified-Demotion-Sweep review (ADR 0011 go-live gate); PAPER-only; 6/22 real-money decision stays decoupled.

### 2026-05-27 — M&A filter Part B: sister-ticker possessive proximity check (#119)

**Trigger**: RGTI 2026-05-11 EP alert path still saw Polygon news-tagged M&A interpretation after Part A (#88) shipped. Part A required ticker in `insights` array AND M&A keyword in `sentiment_reasoning`. But the article's `reasoning` for RGTI was "Stock gained 8.29%...following IonQ's merger approval" — keyword present, but the deal belonged to IonQ (a sister-tagged ticker), not RGTI.

**Fix**: `reasoning_other_entity_owns_deal` — sentence-bounded look-back for `[CapitalizedWord]'s` possessive immediately preceding the M&A keyword. Block only when the possessor (case-insensitive) matches a sister ticker symbol from `insight_tickers` (with `.WS` warrant suffix stripped). Narrow by design — does NOT catch arbitrary company-name possessives (no name→ticker map available; e.g., "Hewlett-Packard's deal" on HPQ-tagged article passes through).

**11-case replay verification** (`scripts/_replay_88_mna_filter_fix.py`): 11/11 pass. D + EL TPs kept (zero regression), QBTS/RGTI/MNST/ONDS/INFQ/NBIS/NXT/IREN/FOUR FPs blocked (one via Part B specifically, others via existing Path B keyword-absent gate). PINS = ARTICLE_NOT_FOUND in Polygon (corpus issue, not logic).

**Position in Path B flow**: between the `matches_mna_keywords(reasoning)` check and the existing direction check — additive gate, doesn't restructure Part A. Per advisor 2026-05-27.

### 2026-05-27 — Override respects revenue-weak downgrade + Claude text fallback (#131/#132)

**Trigger**: BBWI 2026-05-27 fired HIGH EP at 9:51 ET despite the revenue-growth gate downgrading it at 7:20 ET (`q_rev_yoy_missing_no_prior_year_comparable`). Override path was unconditional on catalyst quality.

**Fix #132** (override-respects-downgrade): before applying `earnings_override_applied`, query mi_audit_log for a same-ET-day `catalyst_earnings_revenue_weak_downgrade` row for this ticker. If present, skip the override + emit `earnings_override_skipped_post_downgrade`. Tier stays MODERATE. Fail-open on DB error (preserves news-ingest-lag tolerance — the original override design goal).

**Fix #131** (Claude text fallback for extraction + boost): CRSR 2026-05-27 had no rubric block — extraction gated on `earnings_today_match` from yfinance, which missed CRSR's Q1 date. Added `_claude_text_signals_earnings(claude_analysis)` regex (conservative — only matches `Q[1-4] earnings`, `EPS of $X`, `revenue of $XM`, `beat/missed consensus`, `earnings release`). Applied to BOTH the boost gate (line 1229) AND the extraction gate (line 1280) so yfinance ingest-lag doesn't silently kill the rubric OR the catalyst quality lift.

**Override hierarchy after these fixes** (in evaluation order on a MODERATE+gap≥10 alert):
1. `is_earnings_day` via yfinance OR Claude text signal → check
2. If revenue-weak downgrade present today → skip override (tier stays MODERATE), audit `earnings_override_skipped_post_downgrade`
3. Else → fire `earnings_override_applied`, tier=HIGH

**Why these aren't band-aids**: BBWI's downgrade was an active quality decision (no prior-year revenue comparable = can't verify YoY growth = can't grade the earnings). Honoring it preserves the rubric's gating value. CRSR's missing rubric was pure ingest lag at yfinance — Claude's prose had the data the structured-metrics extractor needed.

### 2026-05-23 — M&A filter: Polygon news multi-ticker-tag-bleed fix (#88)

**Trigger**: 2026-05-22 L2 anomaly fired `mna_filter_fired` at 210 events vs 10 median (21× normal). Investigation surfaced 3 of 4 affected tickers (INFQ/QBTS/RGTI — all quantum names in our persistent Sugar Babies cohort) were false positives from a single 2026-05-11 Motley Fool sector roundup tagged with their symbols but only *about* IonQ/SkyWater. QBTS — the Pradeep Sugar Baby example shipped 2026-05-22 #80 — was being silently filtered out of 9M EP alerts. 90d audit walk surfaced ~77% FP rate on this polygon_news layer (3 TPs / 13 cases = 23% TP rate).

**Bug class**: Polygon's `/v2/reference/news` API returns articles tagged with multiple tickers. The previous filter ran `matches_mna_keywords(title) or matches_mna_keywords(description)` on each tagged article without verifying that *this* ticker was the article's M&A subject. Distinct from the closed `perplexity_hallucination_keyword_leak` review (Perplexity disclaimer text leak; that's catalyst_texts path, not polygon_news path) and from the 2026-05-13 NBIS direction-blindness fix (which removed keywords; this preserves keywords but adds an article-subject discriminator).

**Fix** (`ma_filter.polygon_news_has_mna_headline`, two-path acceptance):
- **Path A — title match**: M&A keyword in article TITLE → accept (high specificity, preserves existing behavior for explicit-target articles like EL "Walks Away From Merger Talks").
- **Path B — description-only match**: requires (i) ticker in article's `insights` array (Polygon's per-ticker AI tagging, a proxy for "article is about this ticker"), AND (ii) ticker's `sentiment_reasoning` itself contains an M&A keyword (proxy for "Polygon's AI thinks this ticker's move is M&A-driven").
- Missing `insights` field → SKIP article (conservative; emits `polygon_news_insights_missing` audit event for false-negative quantification).
- Loop semantics: continue past Path-B-rejected articles, don't terminate at first rejection.

Companion change in `collector.get_polygon_news`: expose `tickers` array + `insights` per-ticker structure that the API already returns (previously dropped).

**Evidence (backward-replay against 13 historical mi_audit_log cases via `scripts/_replay_88_mna_filter_fix.py`)**:
- 2/2 TPs preserved (D ×2 Dominion, EL via Path A)
- 8/10 FPs blocked (QBTS, MNST, ONDS, INFQ, NBIS, NXT, IREN, FOUR) — including the QBTS Pradeep-cohort case
- 2 still-FP: RGTI sympathy-merger reasoning bleed (Polygon's AI tagged "IonQ's merger" in RGTI's reasoning); PINS article not found in 21d window (data gap, not logic gap)

**Residual class** filed as #90 (M&A filter direction-blindness through Polygon news description matches) — covers RGTI sympathy-bleed + future cases where reasoning text mentions a competitor's M&A.

**Reversion flag**: REFINEMENT (narrowing FP class without changing detection criteria semantics). No backward action required if reverted — filter would just over-fire as before.

**Status**: shipped 2026-05-23.

### 2026-05-21 PM — REVENUE_STAGE_MIN_USD code default REVERTED to $5M (#68, advisor flagged)

**Trigger**: Today's earlier #63 ship (lower default to $0.01) was based on yesterday's #50 verdict that pre-revenue ($0 Revenue Avg) band had 67% 5d WR. Today's #59 hygiene fix (dedup mi_ep_alerts duplicates) revealed yesterday's cohort was polluted by KOD ×6 + KPTI ×4 + TH ×16 duplicate rows. Clean cohort puts $0 band at 14% WR / -8% avg — a LOSER band, not a winner.

**Decision**: The evidence supporting #63 ($0.01 default) has been retracted. At N=7 clean we don't have evidence supporting EITHER threshold, so the code default reverts to the conservative-block stance ($5M, what the original IMVT/ROIV ratchet aimed at). Prod env override stays at `REVENUE_STAGE_MIN_USD=0.01` as operator-pinned, explicitly provisional pending #55 at 2026-06-20.

**Status**: shipped 2026-05-21 PM (pending).

### 2026-05-21 AM — REVENUE_STAGE_MIN_USD code default lowered to $0.01 (#63, since reverted)

**Trigger**: Advisor review 2026-05-20 PM flagged that the code default ($5M) and prod env-var override ($0.01) had diverged. A fresh prod rebuild without the env-var set would silently regress to the over-blocking $5M value. Backward check (#50, 2026-05-20) showed the $0 Revenue Avg band had 67% 5d WR — $5M would have over-blocked profitable EPs.

**Fix**: changed code default from `5000000` to `0.01`. Documentation, function docstring, and SSoT updated. Operators wanting to TIGHTEN (experiment) override via env var; conservative default protects against rebuild regression.

**Status**: shipped 2026-05-21 commit (pending).

### 2026-05-20 — Pre-revenue gate: skip earnings boost + rubric for clinical-stage / SPAC

**Trigger**: IMVT 2026-05-20 morning. Catalyst classifier graded `routine` (no qualifying news), but `is_earnings_day=True` boosted it to `strong`. Q-rev YoY rubric then engaged, found no revenue data in news (because IMVT is a clinical-stage biotech with $0 expected revenue per yfinance Revenue Average), downgraded back to `routine` with reason `q_rev_yoy_unextractable_quality_low`. Net: same final state (routine) but operator-facing message blamed the wrong cause — implied rubric/extraction problem when the real issue was that the boost shouldn't have fired for a pre-revenue company.

**Bug class**: structural gate inversion (same as 2026-05-19 RVMD flag-universe fix). The earnings boost + Q-rev gate assume revenue-stage business. Pre-revenue companies (clinical-stage biotech, SPAC, blank-check) structurally can't satisfy the gate; applying it produces misleading downgrades. Sample-size discipline doesn't apply to gate inversions — fix is correctness, not threshold tuning.

**Architecture**:
- New helper `is_revenue_stage(ticker)` in `earnings_calendar.py` — reads `yfinance.Ticker.calendar.Revenue Average`. Returns True if ≥ threshold (default $0.01 as of 2026-05-21 — see change log below), False otherwise (pre-revenue / pipeline-driven). Threshold env-tunable via `REVENUE_STAGE_MIN_USD`. Fail-soft to True on any error.
- Earnings boost in `ep_detector.py` now gated on `earnings_today_match AND revenue_stage`. Pre-revenue companies on earnings day get `catalyst_earnings_boost_skipped` audit event (operator visibility — explains why no boost fired).
- Q-rev rubric gate ALSO gated on `revenue_stage` (belt-and-suspenders). Even if Claude graded strong on an organic clinical-stage catalyst (FDA, trial, M&A), the rubric won't engage and produce misleading downgrades. Claude's verdict stands.
- Per-ticker cache `_REV_STAGE_CACHE` (same lifecycle as `_CACHE` in earnings_calendar.py) — single yfinance call per ticker per day.

**Anticipated effect**: clinical-stage biotechs, SPACs, blank-check companies gapping on earnings-day news will no longer get spurious "Q-rev YoY un-extractable" downgrades. Catalyst grade stays at Claude's organic verdict. Final HIGH-alert behavior unchanged for the IMVT-class (catalyst remained routine pre-fix, will remain routine post-fix — just with cleaner audit message).

**Reversion-flag**: NEW (introduces revenue-stage check). To revert: set the gate booleans to `revenue_stage=True` unconditionally.

**Status**: shipped 2026-05-20.

### 2026-05-17 PM — P7.2: MAGNA53→flag carryforward (R3 alpha-slip hedge)

**Trigger**: R3 shipped this morning leaves a known alpha-slip window — 65% of failed-Day-1 alpha names made +5% within 21d, only 34% caught downstream. P7.1a sugar baby analysis confirmed loosening doesn't address the structural gap. Architectural hedge: feed R3-stopped MAGNA53 names into the continuation-flag detector's universe so the basing/tightness state machine catches the delayed-EP breakout.

**Evidence**: Block D audit (60d cohort) + P7.1a sugar baby recovery analysis (22.4% recovery at 0.50 cutoff, mostly fails 9M-volume gate not close_in_range).

**Anticipated effect**: ~1.3 R3-stopped names enter the flag scan's universe per day (bursty around earnings). Flag detector evaluates organically; most enter as `unqualified` initially, progress through stages over 1-3 weeks. Targets ~60-70% downstream capture lift from current 34%.

**Code**: see `docs/setups/flag_continuation.md` 2026-05-17 entry for implementation details. MAGNA53 detector itself unchanged — this is a downstream-detector universe expansion.

**Reversion-flag**: NEW (paired with R3 ship). Env `MAGNA53_FLAG_CARRYFORWARD_ENABLED=false` reverts.

**Status**: shipped 2026-05-17 commit `370aed1`. Verification at Day 7-14 (Stage 1 plumbing) and Day 21+ (Stage 2 alpha capture re-measurement).

### 2026-05-17 — EP Selectivity Phase 2 — five filter ships (R2/R6/R4/R1/R3) + bug fixes

Bundle commit per `~/.claude/plans/i-want-to-plan-groovy-horizon.md`. Phase 1 diagnostic in `docs/decisions/0003-ep-selectivity-overhaul.md`. Phase 2 ships these in risk-ordered sequence as separate commits with feature flags. Each entry below has its own block per CHANGE_PROCESS format.

---

#### P2.0a — Fundamentals fetcher temporal-mismatch fix (commit `68ae8d8`)

**Trigger**: 2026-05-17 user asked "what made VSNT a game_changer, I can't see it?" — VSNT scored composite=32.5 from fabricated 40,000%+ revenue growth via index-based `[i+4]` Y/Y lookup that compared 2026 Q1 ($1.687B) to 2012 Q3 ($3M). Polygon's `sort=filing_date` interleaves late-filed Q4 with current quarters.

**Evidence**: 25 of 97 cohort tickers had temporal-mismatch class: VSNT (14yr gap), ARX (11.5yr), TE (8.7yr), VG (3yr), TTMI (1.5yr), KALV/YSS (1yr), HUT/KYTX/NMAX/ORKA/PACS (out-of-order duplicates), 17 names with annual-only gaps. Affects rubric scoring on the cohort that contains the next NBIS-class winner.

**Anticipated effect**: catalyst rubric scores trustworthy across 100% of cohort. VSNT 32.5 → 17.3 (routine_correct). ARX 24.4 → 17.3. KLAR 0.0 → 17.3 (matches user expected). AEHR contracting -44% now correctly captured (was fabricated). Label distribution: 0/3/14/33 → 0/10/35/52 (gc/strong/RC/weak) — more honest spread.

**Reversion-flag**: REFINEMENT of `fetch_polygon_quarterlies` (no prior version).

**Status**: shipped 2026-05-17. Field validation: re-run rubric scorer on cohort N≥20 next month; verify no fabricated game_changer/strong from temporal mismatch.

---

#### P2.0b — Leveraged ETF universe gap, fail-safe (commit `68dc6da`)

**Trigger**: USAX + USGG admitted as MAGNA53 EP candidates on 2026-04-20 (operator labeled "N/A — leveraged ETF, should not be evaluated"). Root cause: `mi_security_types` weekly Monday refresh hadn't classified them yet; the existing `WHERE security_type NOT IN ('CS', 'ADRC')` filter only catches names ALREADY in the table.

**Evidence**: 2 confirmed cases in 30d label cohort. Polygon issues ETF classification within hours of listing; old weekly refresh leaves a 7-day gap.

**Anticipated effect**: unclassified tickers (not in either `_non_stock_tickers` nor `_known_stock_tickers`) skipped per scan tick. Aggregate counter logged at scan end so we know if the weekly refresh is overdue. Fail-safe direction: prefer to miss a new IPO Day-1 than admit an ETF.

**Reversion-flag**: NEW (no prior unclassified guard).

**Status**: shipped 2026-05-17. Followup filed in BACKLOG: if `_unclassified_skipped` consistently ≥10/scan, bump weekly→daily refresh cadence.

---

#### P2.1a (R2) — Lift gap floor 8% → 10% (commit `9787527`)

**Trigger**: ADR 0003 §3 cohort breakdowns: 8-10% gap bucket had **0/8 win rate** over 60d. 10-15% bucket 51.2% WR. Cleanest single-threshold cut.

**Evidence**: 60d cohort (165 alerts) breakdowns:
- 25%+ : 41.7% WR
- 15-25% : 51.2% WR
- 10-15% : 43.9% WR
- **8-10% : 0.0% WR (n=8)**

**Anticipated effect**: -8 alerts / 165 cohort = -5% direct volume reduction + downstream tightening of top-20-gap filtering.

**Reversion-flag**: NEW. Env override available: `EP_MIN_GAP_PCT=8.0`.

**Status**: shipped 2026-05-17. Field validation: 7-day post-ship HIGH-alert volume drop expected.

---

#### P2.1b (R6) — PM-shares carve-out for high-conviction names (commit `939c314`)

**Trigger**: CPA 5/14 (gap 13.12%, score 67.7, catalyst strong) was held 24 min by pre-catalyst pm-shares floor. Class B miss. Existing carve-out only bypasses on `pm_rvol ≥ 5x` — doesn't catch CPA-class where pm volume hasn't built relative ratio yet despite real catalyst.

**Evidence**: 3 documented cases (CPA + 2 others) in 60d where pm-shares floor blocked clean Class-A entries. Per pre-ship LLM-cost analysis: moving gate post-catalyst adds ~3-10 LLM calls/day (trivial).

**Anticipated effect**: new carve-out admits names with `gap ≥ 10% AND catalyst_quality='strong'`. Original `pm_rvol ≥ 5x` carve-out preserved. Architectural change: pm-shares gate moved from pre-catalyst (line 818) to post-catalyst (after routine-catalyst skip ~993).

**Reversion-flag**: REFINEMENT of 2026-05-08 (original pm_rvol carve-out). Env override: `R6_PMSHARES_CARVEOUT_ENABLED=false` disables NEW carve-out only.

**Status**: shipped 2026-05-17. Field validation: monitor for false-positives (low-pm-volume names admitted that fade).

---

#### P2.1c (R4) — In-theme +10 scoring bonus (telemetry-only) (commit `cf9167c`)

**Trigger**: Catalyst label cross-tab §4: in-theme alerts 67% WR vs uncovered 40% WR. 27pp lift. Theme heat is the single cleanest separator between real-strong and mislabeled-strong (30% in-theme rate for "strong" vs 7.1% for "routine_mislabeled").

**Evidence**: 60d cohort with operator labels.

**Pre-ship verification** (per `feedback_sample_size_discipline`): SQL check found **0 MODERATE-in-theme alerts would have crossed ep_threshold=70 with +10 bonus** in 60d cohort. R4 is decorative under current thresholds; shipped for telemetry/visibility only.

**Anticipated effect**: zero immediate selectivity change. Score breakdown captures theme context in `mi_ep_alerts.breakdown` JSON. Phase 5 meta-rubric will compose theme_context as separate input with calibrated weights. Paired-data signal for Phase 5 regression.

**Reversion-flag**: NEW. Env override: `R4_THEME_BONUS_ENABLED=false`.

**Status**: shipped 2026-05-17 as telemetry. Phase 5 calibration will determine production weighting.

---

#### P2.1d (R1) — Drop MODERATE auto-actions (investigated, NO CODE CHANGE)

**Trigger**: ADR 0003 R1 recommendation based on observed 28% WR for MODERATE vs 52% for HIGH.

**Investigation finding**: every entry pipeline already filters `score_tier = 'HIGH'`:
- `live_tracker.py:324`, `backtester/tracker.py:251`, `backtester/engine.py:534`
- `broker/shadow_orb_tracker.py:346`, `audit_invariants.py:387/404`
- `scheduler.py:1621`, `system_audit.py:188/196/354`

Data confirmation: **0 MODERATE alerts in mi_live_trades over 60d** (paper account, entry_price NOT NULL). Cross-strategy allocator enqueues MODERATE but is shadow-only.

The earnings-boost MODERATE→HIGH promotion path (line 1276) is preserved as methodologically correct per CLAUDE.md B12.

**Anticipated effect**: none — current architecture already enforces R1.

**Reversion-flag**: n/a (no change shipped). Defensive env-flagged guard filed in BACKLOG as low-priority follow-up.

**Status**: verified 2026-05-17 — no code change required.

---

#### P2.1e (R3) — Drop Day-1 same-day re-entry (commit `643a577`)

**Trigger**: ADR 0003 §3 — 0/6 re-entry win rate over 60d cohort. Methodology: failed first breakout invalidates the setup; same-day re-entry chases the failure.

**Evidence**: 6 re-entry attempts in 60d, all losers, avg ret -6.0%.

**Implementation**: env-flagged early gate in `attempt_day1_reentry()` (broker/order_manager.py:430). When R3 active (default): record stop_hit exit, close trade with `skip_reason='block:r3_reentry_disabled'`, emit `r3_day1_reentry_blocked` audit event.

> ⚠ **Amended 2026-08-24 (#591, operator-signed).** That close now runs only when the
> stop fill leaves NOTHING outstanding. If shares remain — a +2R carve-out limit still
> resting at the broker, ETON 2026-08-14 — the row stays OPEN at those shares and no
> re-entry is attempted; whatever exit owns them closes the trade. Re-entry is a
> full-stop-out concept, so the R3 decision itself is unchanged. SSoT:
> `docs/setups/exit_discipline.md` change log, 2026-08-24 (#591).

**⚠ Known alpha-slip risk window** (per Block D audit):
- 112 MAGNA53 HIGH alerts failed Day 1 in 60d (97.4%)
- 76 of those (69%) made +5% within 21d
- Only 34% captured by downstream detectors (continuation flag 31.6%, sugar baby 0%, next MAGNA53 EP 0%)
- 66% of alpha slips through entirely
- Back-of-envelope: ~$625/day expected uncaptured alpha at typical position size

**⚠ PAIRED PHASE 7 WORK BUMPED TO NEXT-UP** (target completion 2026-05-24):
- P7.1 Sugar baby filter audit (0% capture is structurally broken)
- P7.2 MAGNA53 → continuation-flag carryforward (lift 31.6% → ~60-70%)
- P7.3 9M cohort delayed-EP audit

**If Phase 7 slips beyond 2026-05-24**: reconsider R3 reversion (set `R3_DAY1_REENTRY_ENABLED=true`) until paired work closes the gap.

**Reversion-flag**: NEW. Env override: `R3_DAY1_REENTRY_ENABLED=true` re-enables re-entry.

**Status**: shipped 2026-05-17 with paired-Phase-7 dependency. Field validation: monitor `r3_day1_reentry_blocked` audit events + Phase 7 Block D re-run after P7.2 ships.

---

### 2026-05-13 — M&A filter: drop direction-blind keywords (NBIS class)

**Trigger**: NBIS 5/13 was filtered as `M&A/buyout catalyst — no momentum trade` despite being the **acquirer** (bought Eigen AI for $643M). The keyword scanner in `ma_filter._MNA_KEYWORDS` matched bare `"acquire"` / `"acquisition"` regardless of which side of the deal the ticker was on — direction-blind substring scan. NBIS gapped +15.79%, pm_rvol 6.4× — clean EP setup lost.

**Evidence**: 90d audit-log backtest (`mna_filter_fired` events, 2026-02-12 → 2026-05-13). 16 distinct tickers caught by bare `"acquire"`/`"acquisition"`:
- **13 false positives** (acquirer or unrelated keyword mention): NBIS, WAT, MNST, FOUR, RKLB, IREN, VEEV, KGS, NXT, PINS, QBTS, QUBT, RAL.
- **3 nominal true positives**: EBAY (still caught via Claude `catalyst_quality='mna'`), WEN (recovered by adding `"take-private"`), GLIBK (the keyword matched accidentally in unrelated biotech chatter — Perplexity returned "no info"; structurally a FP that happened to land on a real target).

Other keywords spot-checked (90d): `buyout` (GBTG, WEN — both TP), `halper sadeh` (OGN — TP), `takeover` (WEN — TP), `merger` (KALV TP, RAL FP), `strategic transaction` (P FP, N=1). Retained — true-positive yield holds.

**Anticipated effect**: ~13 false positives / 90d eliminated (~1 per week). Zero genuine M&A targets lost — EBAY-class caught by Claude classifier branch; WEN-class caught by new `"take-private"` / `"private deal for"` phrasings. The 2 minor non-`acquire` FPs (RAL/P) are Perplexity-hallucination leaks (separate bug class).

**Reversion-flag**: REFINEMENT of `is_likely_ma` (no prior change to keyword direction-handling).

**Status**: shipped 2026-05-13. Field validation: monitor `mna_filter_fired` events for residual acquirer-side hits.

### 2026-05-08 (session 2) — Aligned `is_earnings_day` fail-soft direction across all 4 sites

**Trigger**: Advisor flag — three EP sites (boost, cooldown bypass, MODERATE→HIGH override) plus parabolic detector all handled yfinance errors with `False`, but the operational meaning of `False` differed per site (some permissive, some restrictive). Inconsistent and hard to reason about under outage.

**Evidence**: Logical.

**Anticipated effect**: on yfinance error → `earnings_today = True` everywhere. EP boost fires, cooldown bypasses, MODERATE→HIGH override promotes — all defensive (rather over-allow on data outage than miss a real earnings EP).

**Reversion-flag**: REFINEMENT.

**Status**: shipped.

### 2026-05-08 — Earnings-day pre-score catalyst boost

**Trigger**: DDOG 5/07 scored 30 every tick (gap 19-31%, pm_rvol 30-89×) — blocked by `score < 50 catalyst=routine`. AAON same. Both had earnings catalysts but the LLM classifier returned `routine` on hedged news scrape. Existing earnings-day MODERATE→HIGH override fires too late (requires score ≥ 50 first).

**Evidence**: Single-day case study (DDOG + AAON 5/07). 30d backtest in `mi_ep_scan_log` showed ~75-100 names blocked by `catalyst=routine` with score ≥ 30 + gap ≥ 10%; estimated 50-70% would be earnings-day matches under the boost. Live false-positive rate to be measured via `catalyst_earnings_boost` audit events on 5/8+ sessions.

**Anticipated effect**: ~40-70 boost firings per 30d. DDOG/AAON-class names promoted from score ~30 to ~70+ → cleared 50 threshold.

**Reversion-flag**: NEW.

**Status**: shipped (commit f5d1977). Field validation pending 5/8+ session.

### 2026-05-08 — EP cooldown bypass on fresh earnings catalyst

**Trigger**: HIMX 5/07 every tick blocked by `EP cooldown — alerted within last 60 days`. New earnings catalyst (gap +28%, pm_rvol 65×) doesn't reset cooldown. 60-day cooldown blocks legitimate quarterly re-firings.

**Evidence**: Single-day case study (HIMX 5/07).

**Anticipated effect**: cooldown bypassed when `gap_pct ≥ 15% AND is_earnings_day`. Routine post-news bumps still respect cooldown.

**Reversion-flag**: REFINEMENT of 60-day cooldown (no prior change to bypass logic).

**Status**: shipped (commit f5d1977). Audit event: `ep_cooldown_bypassed_earnings`.

### 2026-05-08 — Pre-market shares floor relative-anomaly carve-out

**Trigger**: AAON 5/07 early ticks blocked by `pre-mkt volume X < 25,000 shares` despite pm_rvol 32-60×. Absolute floor redundant with relative pm_rvol gate; low-float names always trip absolute regardless of relative anomaly.

**Evidence**: Single-day case study (AAON 5/07).

**Anticipated effect**: skip absolute floor when pm_rvol ≥ 5×. Keep absolute as fallback for names with no pm_rvol baseline.

**Reversion-flag**: NEW.

**Status**: shipped (commit f5d1977).

### 2026-05-08 — `is_earnings_day` window tightened ±1 day → {yesterday, today}

**Trigger**: advisor flag — earnings on `scan_date + 1` cannot have produced today's gap; matching them was over-permissive (sector-sympathy + earnings-later-in-week could false-positive).

**Evidence**: Logical (correctness fix, no quantified backtest needed).

**Reversion-flag**: REFINEMENT of CLAUDE.md 2026-05-05 ±1 day window.

**Status**: shipped (commit 035ad85). Affects EP boost + EP cooldown bypass + parabolic earnings exclusion.

### 2026-05-06 — Wave B #2: Unify EP volume gate to RVOL@T (one primitive, two anchors)

**Trigger**: HUT/BLMN/GLW HIGHs detected late at ~09:52 ET on 5/6, missing 9:45 ORB cutoff. Investigation surfaced three structurally distinct volume gates (pre-9:30 RVOL@T, 9:30-9:45 no gate, 9:45+ raw `today_5min_vol / 390min_ADV` ratio).

**Evidence**: Polygon minute aggs discriminator: HUT 9:31 → 7.29× RVOL@T, BLMN 9:31 → 11.84×, GLW 9:31 → 0.72× → 9:35 → 2.41× — all clear ≥1.0× before 9:45 cutoff.

**Anticipated effect**: collapsed three gates to one (RVOL@T with anchor selection — pm pre-9:30, session 9:30+). Threshold 1.0× for both anchors. Names like HUT/BLMN/GLW now qualify within first session minute.

**Reversion-flag**: REVERSAL of the prior three-phase architecture per user mandate ("having something the first 15 min makes no sense").

**Status**: shipped + validated against 5/7 morning session (no 09:52 pile-up; ep_filter_session_rvol firing correctly on SEZL/BLBD/ACVA/DGII at 09:46).

### 2026-05-03 — Catalyst hedge-phrase downgrade

**Trigger**: RDDT 5/01 catalyst pipeline returned "strong" with Evercore-initiation blurb instead of identifying the real driver (Q1 earnings beat). Perplexity returned hedged synthesis → Claude classified hollow news_summary as "strong".

**Evidence**: 1 case study + the structural argument that chained LLM calls hide their own data quality.

**Reversion-flag**: NEW.

**Status**: shipped + validated (CLAUDE.md 2026-05-05 confirmed firing).

### 2026-05-03 — pm_rvol gate universe: top-500 → $5M $-vol floor

**Trigger**: OMCL 4/28 HIGH alert (gap +22%) lost $1506. 30d audit showed 84.2% of HIGH alerts and 97.4% of MODERATE alerts silently bypassed the pm_rvol gate (rank 501+ outside top-500 universe). pm_rvol baseline was structurally non-functional for 85% of EP candidates.

**Evidence**: 30d audit: 32/38 HIGH, 37/38 MODERATE bypassed.

**Anticipated effect**: universe expanded ~5.3× (500 → 2647 tickers). Newly-included tickers warm up over ~10 trading days.

**Reversion-flag**: NEW.

**Status**: shipped (CLAUDE.md 2026-05-03).

---

Pre-2026-05-03 history is in CLAUDE.md "Recent Changes" / `CHANGELOG.md`. Backfill into this file as each section is touched.
