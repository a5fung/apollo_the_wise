# Catalyst Rubric — Multi-axis fundamentals grader

---

## ⚖ OPERATOR RULINGS 2026-09-05 — read these before proposing ANY change to this rubric

Full text + the evidence behind them: `docs/methodology/operator_shared_notes.md`
§"WHAT FUNDAMENTALS ACTUALLY MEASURE".

**1. The edge is SURPRISE vs expectation, not absolute fundamental quality.** *"the gap between the
fundamentals vs the expectation, which is partly expressed in the gap on day one, future price rise
is the continued closing vs expectation."* ⚠ **Every axis here except axis 4 (beat-vs-consensus)
measures ABSOLUTE magnitude.** Under his model that is measuring the wrong quantity, and it matches
what the 2026-09-05 analysis found: absolute revenue growth does not sort forward returns (93% growth
worked on PLTR; the 50%+ band as a whole was the worst at 32% still up).

**2. Earnings is ONE type of EP — a non-earnings EP must never be penalised for lacking earnings
data.** *"bfly is a concern, earnings EP is just one type, we can't penalize non earnings EP with
this."* BFLY 2026-06-18 was downgraded `strong`→`routine` on `news_corpus_sparse_no_q_rev` because a
partnership catalyst has no revenue line. **The same gate stands in front of every FDA, M&A and
partnership EP.** ⚠ **MRNA is the middle case he named: earnings were present but the vaccine news
drove the move — so "did it report earnings" is NOT a clean partition, and a fix that branches on it
will mis-handle MRNA.**

**These define intent, not implementation.** Any change still needs CHANGE_PROCESS + backtest +
sign-off (THE LINE).

---

**Phase**: LIVE — production gate. `CATALYST_RUBRIC_GATE_ENABLED` defaults
`true` (`constants.py`); the gate downgrades real grades
(`catalyst_quality → "routine"`, feeds `score_tier`) in `ep_detector.py`
(~line 2858). Shipped 2026-05-19 (Phase 5); operator-signed fixes
2026-06-28 (#320/#321, see change log).
**Origin**: ADR 0003 EP Selectivity Phase 1 (2026-05-16), user mandate
2026-05-14 for "rare EPs, not 100+/quarter."
**Design doc**: `analysis/2026-05-16/catalyst_rubric_design.md`
**Code**: `agents/market_intelligence/catalyst_rubric.py` + `scripts/fetch_ep_fundamentals.py`

## Definition

A multi-axis fundamentals scorer that grades each EP candidate's
**catalyst component** for the eventual meta-rubric. Output is a
**fundamentals_grade** (0-39 weighted composite), NOT the final EP
verdict — the final verdict composes catalyst + theme heat + technical
structure + gap alignment (Phase 4+).

**Methodology anchor**: Pradeep Bonde "neglect → acceleration → EP" —
the edge is when fundamentals **inflect**, not when absolute growth
is high. A name growing 50% accelerating to 100% is structurally
different from one growing 200% decelerating to 150%. Both have
triple-digit Y/Y; only the first is the EP setup.

## Architectural constraint (CRITICAL — read first)

This rubric grades the **fundamentals component only**. It MUST NOT be
the sole input to the final game_changer / strong / routine label.
NBIS at strong-not-game_changer per fundamentals is correct because
op_margin = -110% (no operating leverage yet) — composition with
theme heat + technical structure lifts it to game_changer.

**Do not over-tune the catalyst rubric to compensate for missing
upstream signals.** Add those signals as separate inputs, each with
their own SSoT + quarterly review.

## The 6 axes

### Axis 1 — Revenue trajectory (weight 2×, max 10 weighted)
Inputs: last 4-8 quarters from Polygon `/vX/reference/financials`.
Computed: `rev_yoy_q0`, `rev_yoy_q1` (Y/Y), `rev_qoq_q0`, `rev_accel`
(pp delta), `rev_accel_streak`.

Score bands (0-5):
| Score | Condition |
|---:|---|
| 5 | rev_yoy_q0 ≥ 50% AND rev_accel ≥ +10pp |
| 4 | rev_yoy_q0 ≥ 25% AND rev_accel ≥ +5pp |
| 3 | rev_yoy_q0 ≥ 15% AND rev_accel ≥ 0 |
| 2 | rev_yoy_q0 ≥ 10% AND rev_accel < 0 |
| 1 | rev_yoy_q0 > 0 |
| 0 | rev_yoy_q0 ≤ 0 (contracting) |

### Axis 2 — EPS trajectory (weight 1×, max 5 weighted)
Same shape as Axis 1 (Y/Y + acceleration). Weight 1× because EPS is
manipulable (buybacks, accounting). Score table parallels Axis 1.

**Small-base guardrail**: when `|EPS_q-4| < $0.10`, cap Axis 2 at
score 3 — Y/Y on tiny absolute bases is structurally unstable
(NBIS-class first-profitable cases get routed through Axis 6 bonus
instead).

### Axis 3 — Margin trajectory (weight 1×, max 5 weighted)
Inputs: gross / operating / net margin for q0, q1, q2.

**Threshold definitions**:
- "expanding" = `Δmargin ≥ +100bps` QoQ
- "contracting" = `Δmargin ≤ -100bps` QoQ
- "flat" = `|Δmargin| < 100bps`

Score (0-5):
- 5: all three tiers expanding for ≥2 consecutive quarters
- 4: op + net expanding q0 vs q1
- 3: at least one tier expanding, others flat
- 2: all flat
- 1: 1-2 tiers contracting
- 0: all 3 contracting

**De-correlator role**: Axis 3 catches "revenue growing but margins
shrinking" failure mode. Hard caps protect against extremes.

### Axis 4 — Beat vs consensus (weight 1×, max 5 weighted)
Inputs: revenue beat %, EPS beat % from yfinance estimates.

| Score | Condition |
|---:|---|
| 5 | rev ≥ +10% AND eps ≥ +30% |
| 4 | rev ≥ +5% AND eps ≥ +15% |
| 3 | rev ≥ +2% AND eps ≥ +5% |
| 2 | mixed (one beat, one in-line) |
| 1 | in-line ±2% |
| 0 | miss |

### Axis 5 — Guidance change (weight 2×, max 10 weighted)
Inputs: guidance text from earnings press release.

| Score | Condition |
|---:|---|
| 5 | Raised ≥ +20% above prior consensus |
| 4 | Raised 10-20% |
| 3 | Raised 5-10% |
| 2 | Reaffirmed (no change) |
| 1 | Reaffirmed with caveats |
| 0 | Lowered |

Weight 2× because guidance is the forward-looking signal institutional
algos react to. **NULL ≠ score 0** — missing guidance data triggers
missing-data scaling (see below), not the lowered-guidance hard cap.

### Axis 6 — Magnitude inflection bonus (weight 1×, max 4 bonus)
Boolean flags that boost score, layered on top of the 5 numeric axes:

- `first_profitable_quarter`: crossed from loss to profit AND remained
  profitable for ≥1 subsequent quarter (+1)
- `growth_milestone`: Y/Y revenue or EPS growth crossed a major
  threshold (25%, 50%, 100%) **by ≥+5pp AND beat the prior 7
  quarters' max by ≥+5pp** (+1) — persistence buffer prevents
  oscillation triggering/untriggering
- `sustained_acceleration`: `rev_accel_streak ≥ 3` consecutive
  quarters of positive Y/Y delta (+1)
- `structural_inflection`: headline-level cues like "first ever" /
  "new segment launch" (LLM-extracted; optional) (+1)

## Composite computation

```
composite = (
    2 × axis1 +        # max 10
        axis2 +        # max 5
        axis3 +        # max 5
        axis4 +        # max 5
    2 × axis5 +        # max 10
        axis6          # max 4
)
# Range: 0 – 39
```

**Label band cutoffs** (locked 2026-05-16):
| Composite | Label | Target frequency |
|---:|---|---|
| 30+ | `game_changer` | ~5-10 per quarter (NBIS-class) |
| 22-29 | `strong` | ~30-50 per quarter |
| 14-21 | `routine` | low-action; watchlist only |
| <14 | `weak` | filter out entirely |

## Missing-data scaling (Option A — LOCKED)

When some axes can't be scored (consensus data missing, etc.):

```
composite_scaled = sum_of_available × 39 / max_of_available_axes
```

Example (NBIS-class with strong Axes 1-3 but missing 4-5):
- Available: A1 (max 10), A2 (max 5), A3 (max 5), A6 (max 4) → max 24
- Scored: 10 + 5 + 4 + 4 = 23
- composite_scaled = 23 × 39 / 24 = 37.4 → `game_changer` ✓

This avoids structurally under-grading small-caps without consensus
data. Risk acknowledged: rewards data thinness slightly. Hard caps
still apply on raw axes.

## Hard caps (LOCKED)

Applied AFTER composite computation, regardless of score:

1. **Axis 6 `growth_milestone=False` AND `rev_yoy_q0 < 25%`** → cap
   at `strong` (no game_changer without crossing a magnitude threshold)
2. **Axis 1 = 0 (rev contracting)** → cap at `routine`
3. **Axis 3 = 0 (all margins contracting)** → cap at `routine`
4. **Axis 5 = 0 (guidance LOWERED, not missing)** → cap at
   `routine` (institutional algos sell lowered guidance
   unconditionally; setup will fail)

## Known limitations / open questions

1. **Polygon `/vX/reference/financials` coverage gaps**: ~12% of
   cohort tickers fall back to yfinance (recent IPOs, restated
   companies). yfinance lacks fiscal_year/fiscal_period attributes;
   fetcher falls back to index-based Y/Y lookup with
   `data_quality_flag='fiscal_attrs_missing_fallback_index'`.

2. **Axes 4-5 coverage**: only ~60-70% of cohort has consensus
   estimates + parsed guidance text. Missing-data scaling handles
   it, but partial-axis scoring is structurally noisier than
   full-6-axis scoring.

3. **Single-input limitation**: composite is the FUNDAMENTALS grade,
   not the final EP verdict. Phase 5 meta-rubric combines with theme
   heat (Phase 3 telemetry), technical structure (Phase 4.1), and
   gap alignment (Phase 4.2) for the actual production label.

4. **Operator-label divergence cases** (filed for quarterly review):
   VSNT, VIAV, ARX where rubric and operator labels diverge — useful
   calibration data for Phase 9 quarterly review.

5. **DEPLOYED 2026-09-05 and ACTING IN PROD — `yoy_recovery_before_carveout` → `global:on`.**
   (Approved and built 2026-09-04, shipped the next day.) **The #321 live prior-year recovery runs BEFORE the 2026-05-28 beat+guidance
   carve-out** — see the
   2026-09-04 change-log entry "Scoring order: #321 recovery before the carve-out" below for the
   Trigger/Evidence/Reversion-flag/Status record. Before the fix the carve-out ran first and,
   when it fired, set `_downgrade_reason=None` so the recovery never looked up the real number —
   12 of the 19 missing-YoY cases in the 30d review were waved through on the heuristic with a
   computable real YoY sitting unchecked. New order: recovery first; carve-out only when recovery
   returns None (unchanged condition), or the `yoy_recovery_before_carveout` revert toggle is
   OFF. Evidence retained here as the backing replay. **$0 replay, 2026-09-04**
   (`compute_yoy_from_prior_year` offline against `mi_ep_catalyst_metrics` fiscal_period +
   q_revenue value, prior year from yfinance; the review's 12 = 8/06→9/04, plus the same
   cohort's three cases on 8/04-8/05). Forward returns from `mi_daily_closes`, close-to-close.

   ```
   ticker  date   kept grade    beat   guidance          recovery FIRST would…            fwd5d
   VOYG*   08-04  game_changer  +9.4%  raised/high       keep,  real +15.4%               +28.1%
   HGTY*   08-05  strong       +13.0%  raised/high       DOWNGRADE, real  -6.5%            -5.7%
   PRGO*   08-05  strong        +1.0%  reaffirmed/med    DOWNGRADE, real  -3.2%            -4.4%
   INSM    08-06  game_changer  +8.3%  raised/high       keep,  real +296.2%              -4.7%
   RPD     08-11  strong        +1.3%  raised/high       DOWNGRADE, real  -1.5%            -5.9%
   EROC    08-12  game_changer +46.0%  initiated/med     no prior-year row → carve-out     +3.9%
   GLBE    08-12  game_changer  +5.6%  raised/high       keep,  real +39.1%                +1.7%
   HRB     08-12  strong        +2.4%  raised/high       DOWNGRADE, real  +3.1% (<5 floor) -3.6%
   CRMD    08-13  strong        +6.6%  reaffirmed/high   keep,  real +156.8%               +1.1%
   SCSC    08-20  strong       +18.8%  initiated/med     keep,  real +17.2%                +3.0%
   CRWD    08-27  strong        +2.1%  raised/high       keep,  real +25.7%                -5.7%
   DG      08-27  strong        +0.8%  raised/high       no prior-year row → carve-out     +4.3%
   MBUU    08-27  strong       +12.0%  initiated/med     keep,  real +42.8%                -7.4%
   OKTA    08-27  game_changer  +1.2%  raised/high       keep,  real +10.6%                -1.4%
   VEEV    08-27  strong        +2.6%  raised/med        keep,  real +17.6%                +0.8%
   * outside the review's 12 (same cohort, one day earlier)
   ```

   Read: within the review's 12, only RPD and HRB flip; across the 15, four flip — and all
   four fell over the following week (mean -4.9%), none had a live entry (HGTY was
   `window:out_of_orb`; PRGO, RPD and HRB never reached the pipeline). Nine keep the same grade on a
   real number; two fall through to the carve-out unchanged. The four flips are verified real
   numbers: the extraction's current-quarter value equals yfinance's own current-quarter
   figure where present (HGTY 354.8 = 354.8, PRGO 1023.0 = 1022.8; RPD/HRB consistent with
   their series). Recommendation: approve — this is the 2026-06-05 "gate better in BOTH
   directions" case with N=15 replayed and zero cost to the eleven names that deserved to
   pass. Caveat: the replay used today's yfinance history; for the four flips the prior-year
   row was present on the alert day too (it is ≥4 quarters deep). Built: the #321 block moved
   above the carve-out block; the carve-out's own condition is unchanged — and the carve-out
   entry below is now belt-and-suspenders (except when the revert toggle is OFF), as its
   2026-05-28 architectural note anticipated.

## Forward-estimates backbone (#333) — the data the unbuilt durability axis will read

**DATA CAPTURE ONLY.** No axis, score or admission rule reads it (THE LINE). Pradeep's durability test is
forward (~2 quarters realized + ~4 projected high revenue growth); the rubric above scores only the
trailing leg because we had never stored a single analyst estimate. The axis stays gated on **≥60 distinct
`as_of_date`s** in `mi_analyst_estimates` (review `analyst_estimates_60d_accrual_333`, earliest 2026-11-30),
then STEP-0 → operator sign-off → CHANGE_PROCESS. Code: `agents/market_intelligence/analyst_estimates_recorder.py`
(its module docstring is the mechanism SSoT); job `analyst_estimates_snapshot`, 18:12 ET Mon-Fri.

**What is recorded, and from where (current, 2026-10-16):**
- **yfinance** `revenue_estimate`/`earnings_estimate` (`source='yfinance'`) — the primary and the ONLY source
  carrying an analyst count, so the only one `estimate_for_scoring`'s `n_analysts < 3 → None` rule can admit.
  Two forward quarters (`0q`, `+1q`), labelled to an absolute period end per ticker (SEC EDGAR cadence),
  **plus the annual `0y`/`+1y` rows (built 2026-10-16, next bullets) from the same two frames.**
- **Finnhub** `/calendar/earnings` (`source='finnhub_calendar'`) — free, two forward quarters, **no analyst
  count**; an independent cross-check, stored beside yfinance with a divergence row where both land on the same
  quarter. `/stock/revenue-estimate` is premium-walled (403 on 7/7) — never call it.
  - **Label rule (quarters), stored date stabilized 2026-10-17 (#333):** the fresh label is
    `fiscal_quarter_end_from_label(quarter, year, EDGAR fiscalYearEnd MMDD)`, and that MMDD drifts a day or two
    at a 52/53-week filer's first-quarter 10-Q (COST 0831 -> 0830, AAPL 0927 -> 0926; due Dec / late Jan), which
    would split one fiscal quarter's revision series across two `period_end_date` keys. So the STORED Finnhub row
    reuses that ticker's own already-stored Finnhub date within 15 days (`stabilize_period_end`, most recently
    written first, one history read per ticker per run: `get_recent_quarterly_period_ends(source='finnhub_calendar')`),
    exactly as the yfinance rows already do against yfinance history. Never against yfinance history (a 15-day
    window must not pull a Finnhub label onto an uncorroborated yfinance reconstruction). A genuinely new quarter
    (>= 16 days from every stored date) is kept as is; no history = the fresh label. The corroboration step
    (`pair_finnhub_periods_to_slots`) still pairs on the FRESH Finnhub dates, unchanged; a corroborated yfinance
    quarterly row then starts from the Finnhub row's STORED date (so on a drift night both sources share one key and
    the divergence join survives — only `period_end_date` of a corroborated quarterly yfinance row can differ from
    before, never an annual row). Measured before the fix (2026-10-17, prod): 0 split pairs in 1,680 Finnhub rows
    over 105 tickers — the table only starts 2026-09-03 and no MMDD changed in it, so this is prevention, not a
    repair (module docstring, "FINNHUB ROWS ARE STABILIZED TOO"). Pinned in
    `tests/test_analyst_estimates_recorder.py`.
- **SEC EDGAR** — the honest-window anchor (last filing date) and the cadence facts. Every row carries the date
  it was READ and `valid_from = last filing` (zero window when no anchor) — the lookahead rule.
- **FMP `/analyst-estimates` was REMOVED 2026-10-16.** The free tier serves ~1 ticker in 12 (symbol allow-list,
  `limit` 0-10, measured 2026-09-03), so it produced 21-26 `api_failure_fmp` rows a night for no estimate. His
  ruling 2026-09-03 (*"start with what yfinance gives… re-test at 60 days"*). Deleted, not flagged off: the leg,
  its pacing, its 402 handling and the `analyst_estimates_plan_change` alarm. Stored `fmp_stable` rows stay valid
  history. `collector._fmp_get`/`FMP_API_KEY` now have no live caller.
- **Annual leg — BUILT 2026-10-16 on yfinance `0y`/`+1y`** (his ruling 2026-09-03 (1): *"two forward quarters plus
  the annual"*). It replaces the removed FMP annual leg in the same deploy (Sat 2026-10-17), so capture has no
  gap; first run Mon 2026-10-19 18:12 ET. Read out of the SAME two frames the quarterly leg
  already downloads — yfinance serves all four periods from one `earningsTrend` fetch, probed 2026-10-16 on 7 of 7
  names with analyst counts — so **zero extra Yahoo requests** (a test spies the `Ticker` reads: exactly
  `revenue_estimate`, `earnings_estimate`, `earnings_dates`). Rows: `period_type='annual'`, `source='yfinance'`,
  `period_label_method='yf_fiscal_year_end'`, `fiscal_quarter`/`fiscal_year` NULL; same columns, same honest-window
  stamp; `RECORDER_VERSION` stays `v4` (no existing row changed). Read quarterly and annual apart by `period_type`,
  and always filter `source` (any FMP-era `fmp_stable` annual rows are a different source).
  - **Label rule** (`resolve_annual_period_ends`): `0y` = the first fiscal-year end MORE than 30 days after the
    ticker's last reported quarter end (EDGAR `reportDate`); `+1y` = the year after. A year end is
    `fiscal_quarter_end_from_label(4, Y, fiscalYearEnd)` — the Finnhub leg's resolver on EDGAR's own MMDD, so
    day-clamping is shared — **snapped to the NEAREST month end** (`nearest_month_end`: 0830/0831/0901/0903 -> 08-31,
    0926/0927 -> 09-30, 0103 -> the preceding 12-31; nearest, not end-of-the-containing-month). The snap exists
    because EDGAR's `fiscalYearEnd` MMDD **drifts a day or two for a 52/53-week filer** (COST 0831 -> 0830, AAPL
    0927 -> 0926, at each Q1 10-Q) and `period_end_date` is part of the row's key: unsnapped, one fiscal year would
    split into two keys the day the MMDD moved. It is the annual label only; the Finnhub quarterly resolver is
    unchanged (its stored date is stabilized instead, in the Finnhub bullet above). The 30 days absorb EDGAR's approximate MMDD when picking WHICH year is current.
  - **Gate** (the quarterly leg's own bound): `last_actual_release_date − last_reported_quarter_end` must be 0-75
    days. It rejects the reporting-gap race — year results released (Yahoo's `0y` has rolled) but the 10-K not yet
    filed (EDGAR still shows the third quarter), where the rule would name the year that just ended. Skipped and
    counted (`annual_yf_no_label`), never guessed; **expect a nonzero nightly baseline**, like `quarter_yf_no_cadence`.
    Deterministic in two EDGAR facts, the one that moves (the MMDD) absorbed by the month-end snap, so there is no
    stabilization pass.
  - **10-K cross-check** (2026-10-16): EDGAR's `fiscalYearEnd` can be stale after a fiscal-year change — AEHR's 8-K of
    2026-04-07 moved its year end from late May to late June, its last 10-K `reportDate` is 2026-05-29, EDGAR still
    reads `1231`, so the label came out 2026-12-31 against Yahoo's 2027-05-31 (the other 304 annual labels in the
    176-ticker sample matched Yahoo exactly). New fact `last_annual_report_end` (max `reportDate` over 10-K / 10-K/A): if its
    snapped month differs from the month of the year end `fiscalYearEnd` implies, one fact is stale — skip (counts in
    `annual_yf_no_label`), never guess. No 10-K on record (recent IPO) -> unchanged. Annual path only; the quarterly
    and Finnhub paths never read it. Pinned in `tests/test_analyst_estimates_recorder.py`.
  - **Checked against Yahoo's own `endDate`** (private payload, observed 2026-10-16, not used in production):
    AAPL `0y` 2026-09-30, COST 2027-08-31, WMT 2027-01-31, NRIX 2026-11-30, AMLX/ETON/ABCL 2026-12-31 — **our label
    equals Yahoo's date exactly on all seven** (before the snap AAPL read 09-26 and COST 08-30). Pinned in
    `tests/test_analyst_estimates_recorder.py`.
  - **Unverified assumption:** Yahoo's `0y` rolls to the next year at the Q4 RELEASE, as `0q` does. Seen so far
    (AAPL, FY ended 09-26, unreported): `0q` and `0y` both still end 2026-09-30, i.e. `0y` holds the just-ended year.
    The after-roll side is not yet observed; September/June/October year-end names cross it inside the first 60 days.
  - **Pre-registered bar** (`docs/analysis/333_free_estimate_sources_2026-10-16.md` rec. 1): after one night, annual
    rows for **≥ 85%** of the tickers that have quarterly yfinance rows that night. **Fails if** the annual frames
    come back empty or all-NaN for thin-coverage names. A ticker counts only with a revenue or EPS average
    (`_has_estimate`) — an all-NaN row is stored ("we asked, nothing") but cannot pass the bar. The ratio is printed
    nightly on its own audit row `analyst_estimates_snapshot_annual`; it could not ride the main summary row, which
    `log_audit_event` cuts at 500 characters (that row is ~600 characters on any night, so its tail is already cut).
    **Reading the main row:** its leading `N row(s)` count now INCLUDES the annual rows (the parenthetical still lists
    only the quarterly sources, left byte-identical on purpose); the annual row says so and gives the annual count —
    subtract it to compare with nights before the annual leg.
- **Pace.** The job sleeps `YFINANCE_PACE_SECONDS` (24s) between tickers — the cadence the FMP sleeps used to
  impose on every vendor, kept so the removal changed no request pattern. Not a measured Yahoo limit; lowering
  it is a separate, measured decision.
- **Failure is loud on purpose.** A run in which yfinance wrote no quarterly row for the whole population writes
  ONE `analyst_estimates_error` audit row (counts: unavailable / no-cadence / EDGAR anchor-error / Finnhub rows).
  Per-ticker rows would be noise (an ETF legitimately has no estimates). Silent, no Telegram.

**What the measurements established (findings; each is a dated snapshot, not an owner):**
- `docs/analysis/analyst_estimates_backfill_reach_2026-08-31.md` — the per-ticker backfill (an estimate persists
  until the period reports) buys a mean 28 days / median 25 across the 305 resolved of 335 alert tickers, not the ~45 first assumed;
  only 29% of past alerts fall inside an honest window. Moves when the axis becomes buildable.
- `docs/analysis/estimates_free_sources_333_2026-09-03.md` — nothing free beats yfinance for our population (it
  covers 7/7 named small caps; FMP free covered ~1/12); Tiingo/Polygon/Alpaca have no forward consensus;
  Finnhub's consensus series is premium (its calendar is free but carries no analyst count). Stop shopping.
- `docs/analysis/analyst_estimates_coverage_accuracy_333_2026-09-03.md` — on 176 live-source alert tickers 91%
  pass the n≥3 rule and 86% are usable for a growth axis; yfinance and Finnhub agree on 156 of 159 comparable
  quarters; the one confirmed vendor error was yfinance on NRIX (21× high on 3 analysts). **The low-to-high
  spread flags both known-bad cases while touching 3% of the population; the analyst count flags 26% for the
  same two.**

**Open, and HIS at the 60-day read (none now):** the spread bar; flag vs exclude; how a $0 forecast reads on a
growth axis; whether two forward quarters (not four) separate winners at all — Pradeep's four-quarter shape has
never been measured here because nothing was stored; whether the annual `+1y` (a coarser proxy for the quarters
beyond the second) adds anything the two quarters do not.

## Quarterly Review Protocol

Per `user_quarterly_rule_review.md` discipline: rubric reviewed
quarterly, NOT for frequent tuning, but to **know deeply what we
filter and why**.

**First review fires**: Phase 6 ship date + 90 days (~late December
2026 / early January 2027).

**What the review produces**:
1. Rubric output × actual outcome cross-tab (21d max-favorable-excursion)
2. Per-axis Spearman correlation with forward returns
3. False-positives: composite ≥ 30 (game_changer) that didn't work
4. False-negatives: composite < 14 (weak) that WERE winners
5. Coverage report per axis (data-source improvement priorities)
6. Threshold drift candidates (require N≥30 evidence per
   `feedback_sample_size_discipline`)
7. Decisions: ship tweak / keep / file as long-term

**Output location**: `docs/decisions/0003-quarterly-review-YYYY-MM.md`
short doc. Logged in this file's change log.

**Anti-pattern explicitly avoided**: "we lost on KLAR therefore relax
X" single-case rule changes. Batch quarterly evidence, not single-
trade reactions.

**Data-gated review key**: `data_gated_reviews.yaml::catalyst_rubric_quarterly`
(to be filed when rubric ships to production gating in Phase 6).

## Change log (newest first)

### 2027-01-01 — where a downgrade is announced (messages only; no grade change)

- The 10:10 ET digest now lists all three downgrade events (revenue gate, no-fresh-news prose, hedged search answer) and failed metric extractions, one line per stock. A prose or hedge downgrade that did not stick says so (acting grade read from today's scan rows). Failed extractions come from both rows: `extraction_error` (raised) and `catalyst_extraction_failed_grade_kept` (returned).
- The per-ticker pings (prose downgrade, extraction failed) go only for a stock in `shared/operator_labelled_eps.py`. The revenue gate and hedge paths never pinged and still do not. A scan run after 10:10 ET (or on a weekend) pings for any stock, since no digest will list it; so does a downgrade or failed extraction whose audit row could not be written.
- A digest that cannot be sent pages (`catalyst_downgrade_digest`). Audit rows are unchanged.

### 2026-12-28 — the PASS audit row now records the six axis scores (telemetry only)
- **What:** `catalyst_rubric_passed` rows store `rubric.axes_scored` as a1..a6 (`null` = axis not scored). Both rubric audit rows (pass and downgrade) now build it with one helper, `ep_detector._rubric_axis_scores`.
- **Why:** the pass row read an `axes_scored` key the scorer never returns (its scores are `a1_score`..`a6_score`), so it always stored `{}`. The #448 test only checked that the word was present in the source.
- **Evidence:** prod, read 2026-12-28: 74 of 74 pass rows empty since the row shipped 2026-09-05. The downgrade rows were always right. Old rows are not backfilled: an axis read on passed names starts from the deploy of this fix.
- **Effect:** telemetry only. No grade, score, threshold, cap, order or trade state changes; `/why` is unchanged (it reads this field from the downgrade row only).
- **Reversion-flag:** none. **Test:** `tests/test_rubric_pass_axes_recorded.py` runs the real scan and the real scorer and compares the stored scores on both rows.

### 2026-11-19 — fork B (neutralise the composite's downgrade) BACKTESTED; no change — gate stays 22
- **What:** measurement only, on his "aligned on backtest". Prereg `docs/analysis/b6_forkB_backtest_prereg_2026-11-19.md` (frozen before the data); result `docs/analysis/b6_forkB_backtest_2026-11-19.md`.
- **Result:** the downgraded names that would have entered (27 in 12 weeks) total −5.2R, 3 at +3R, all three in one earnings week. Frozen rule: CLOSE, by one trade; a like-for-like comparator reads IN BETWEEN. One re-read at 30 added entries (`b6_gate_inversion_post_rescale`, ~12-07).
- **Reversion-flag:** none (nothing changed). **Evidence:** N=27 added entries, all five replay fidelity checks passed.

### 2026-09-04 — Scoring order: #321 recovery now runs before the beat+guidance carve-out (operator-approved)

**Trigger**: the operator's 2026-09-04 approval ("go with rec") of the scoring-order recommendation
in Known limitations #5. Before this, the 2026-05-28 beat+guidance carve-out ran FIRST and, when
its heuristic fired, set `_downgrade_reason=None` — which made the #321 recovery block's own
top-level condition (also gated on `_downgrade_reason == "q_rev_yoy_missing_no_prior_year_comparable"`)
false, so the real prior-year revenue number was never looked up at all. 12 of the 19 missing-YoY
cases in the 30d review were waved through on the heuristic with a computable real YoY sitting
unchecked.

**Evidence**: $0 offline replay of 15 carve-out-eligible names (`compute_yoy_from_prior_year`
against `mi_ep_catalyst_metrics` fiscal_period + q_revenue value, prior year from yfinance; full
table and method in Known limitations #5 above). **9 keep their grade on a real number** (VOYG,
INSM, GLBE, CRMD, SCSC, CRWD, MBUU, OKTA, VEEV). **4 get downgraded on a real number — HGTY, PRGO,
RPD, HRB — and all four fell over the following week (mean -4.9%)**, none with a live entry
attached (HGTY was `window:out_of_orb`; PRGO, RPD and HRB never reached the pipeline), so
approving this costs nothing historically. **2 are unchanged** (EROC, DG — no prior-year row, so
recovery returns None and the carve-out still applies exactly as before). The class this fixes
is the one that skipped BE on 2026-08-12 — a HIGH-tier candidate, five minutes too late (same
review, in-window entry below).

**What shipped**: the #321 recovery block (in `run_ep_scan`, `ep_detector.py`) was moved to sit
immediately BEFORE the 2026-05-28 carve-out block; the carve-out's own `if` condition is
byte-identical to before the move. Recovery now always gets a chance to look up the real
prior-year YoY for a `q_rev_yoy_missing_no_prior_year_comparable` name; the carve-out only ever
sees the ones recovery couldn't resolve (no prior-year row at all, or the revert below is ON).
Plus ONE new clause on the recovery block's own top-level condition, `and (yoy_recovery_before_carveout
OR not _should_apply_yoy_carveout(_extracted))` — see Reversion-flag.

**Anticipated effect**: on the historical rate (4 of 19 in 30d, ~1/week), a beat+guidance name
with a real, computable, below-floor YoY revenue number gets downgraded instead of waved through
on the heuristic; zero change for names recovery cannot resolve (falls through to the carve-out
unchanged) or where the real number clears the floor anyway (9 of 15 in the replay).

**Reversion-flag**: NEW — a DEDICATED toggle, `yoy_recovery_before_carveout` /
`YOY_RECOVERY_BEFORE_CARVEOUT` (`get_runtime_toggle`, DB row or env, ≤60s instant, no redeploy,
default ON). Flip OFF:
```sql
INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
VALUES ('yoy_recovery_before_carveout', 'global', 'off', NOW(), NOW())
ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();
```
Deliberately NOT the existing `live_yoy_recovery` toggle: that one gates the whole #321
mechanism (fetch + write-back + in-window background fill, spanning 6/28 through today); turning
it OFF would revert all the way to pre-2026-06-28 (no #321 at all) and would ALSO silently drop
the live rescue for every carve-out-INELIGIBLE name (the QFIN/ESLT/LION class — no guidance
signal, so the carve-out never touches them and #321 alone rescues them) — a much bigger,
unintended blast radius than "undo the ordering decision." The dedicated toggle instead adds
`not _should_apply_yoy_carveout(_extracted)` to the recovery condition when OFF, which skips the
recovery block for exactly the names the carve-out would have claimed (letting the now-second
carve-out decide them precisely as it did pre-2026-09-04) while leaving carve-out-ineligible
names — and the rest of the #321 mechanism — untouched. That is the byte-identical
pre-2026-09-04 order; `live_yoy_recovery` OFF is not.

**Status**: ✅ **DEPLOYED AND VERIFIED-LIVE 2026-09-08** — the "awaiting deploy" line was correct
on its own date and stale since; `live_rules.py --drift-only` caught it at CLOSE. **The verify below
was RUN, not assumed:** across 21 days of `catalyst_downgrade_carveout_applied` rows (7, newest ERO
today) **not one has an earlier same-day `catalyst_yoy_recovered_live` row for the same ticker** —
the condition this entry named. ⚠ **The check was proved able to FAIL before its pass was believed:**
the same ticker-match pattern hits all 26 `catalyst_yoy_recovered_live` rows, so an all-false result
is a real pass and not a format mismatch that could never match. Original verify text kept below. Verify-live: the next `catalyst_downgrade_carveout_applied` audit row for an earnings
name should show no earlier same-day `catalyst_yoy_recovered_live` row, and no same-day
`catalyst_earnings_revenue_weak_downgrade` reason ending `_recovered`, for the same ticker — the
HGTY/PRGO/RPD/HRB class (a real, computable, below-floor YoY on a carve-out-eligible name)
firing that `_recovered` reason live is the positive confirmation the fix is acting.

### 2026-09-04 — #321 write-back: a recovered YoY now survives to every later tick (NSSC bug) + DG date guard

**Trigger**: the 30d data-gated review `yoy_missing_data_quality_investigation` (N=19). NSSC
2026-08-24 was recovered +10.1% at 07:25 ET (`catalyst_yoy_recovered_live`), then re-derived
from scratch at 09:30:07 — inside the 9:30-9:45 ORB window, where the fetch is off by design —
and DOWNGRADED `q_rev_yoy_missing_no_prior_year_comparable`. The 6/28 code comment claimed the
rescued grade "caches in `_catalyst_cache` for the in-window scans"; it did not on this path:
the gate block re-runs every 5-min tick from the DB-cached extraction (which never had the
YoY) and the recovered number was written nowhere a later tick could see.

**Evidence**: prod audit + `mi_ep_catalyst_metrics` rows for NSSC 8/24 (07:25 recovered, 09:30:07
downgraded, same extraction row `extracted_at` 07:25:27). Bug fix in an operator-approved
mechanism (6/28: "it's a BUG"), not a criteria change — no new evidence gate.

**What shipped**: `persist_yoy_recovery` writes the recovery result to a NEW column
`mi_ep_catalyst_metrics.yoy_recovered_json` (added at boot by `initialize_schema`; registered in
`scripts/preflight_db_updates.py`); `lookup_cached_metrics` carries it back as `_yoy_recovered`;
the #321 block reads it FIRST on every tick — a dict read, no latency, so it is honoured in the
ORB window — and fetches only when nothing is in hand and the window is closed. Written back
for BOTH outcomes (≥ floor and < floor) so a real below-floor number survives too. The carrier
is deliberately NOT `q_revenue_yoy_pct` / `raw_json.q_revenue_usd.yoy_pct`: if
`get_q_revenue_yoy_pct` returned the recovered number on later ticks the 6-axis rubric would
score and its composite gate could downgrade a name the recovery tick kept — a different gate
acting than the one that decided. Behaviour is identical except that the right number survives.

**Also (same commit, same bug class)**: `compute_yoy_from_prior_year` takes `alert_date` and
rejects a prior-year row whose period end is not roughly one year (+ reporting lag) before the
alert. DG 8/27 "Q2 FY2026" names the fiscal year by its STARTING calendar year; yfinance's
end-year labels put `prior_key (2, 2025)` on the quarter ending Jul-2024 — two years back. It
returned None on 8/27 only because yfinance carried five quarters; with eight it returns a
confidently-wrong number (the TAL 7/30 class). The band is deliberately loose
([−200d, +60d] around alert−1y): a $0 replay of all 102 prior-year matches in the 35-day cohort
changes NONE of them (a tighter 110-day band rejected three stale-but-correct fills —
BRUN/COHR/FN — and freshness is rubric semantics, not this guard's). Fail-closed: only ever
turns an answer into None.

**Anticipated effect**: zero change for every name recovered outside the window (18 in 30d);
a name recovered pre-market keeps its grade through the 9:30-9:45 ticks instead of being
re-downgraded (NSSC class: 1 in 30d). Verify-live: a populated `yoy_recovered_json` row, and
no same-day `catalyst_earnings_revenue_weak_downgrade` with reason `q_rev_yoy_missing…` for a
ticker that has an earlier `catalyst_yoy_recovered_live` row.

**Reversion-flag**: REFINEMENT of the 2026-06-28 #321 entry (same rule, the answer now persists).

**Status**: ✅ **DEPLOYED AND LIVE — confirmed 2026-09-08.** `live_yoy_recovery_inwindow` reads
`on` in `mi_safeguard_state` on prod (re-checked tonight after the 21:15 redeploy, since a flag that
does not survive a restart is the failure this class keeps producing), and the sibling entry above
carries the run verification. The "awaiting deploy" line was stale, not wrong on its date.

### 2026-09-04 — In-window #321 recovery, DETACHED, behind `live_yoy_recovery_inwindow`

⚠ **STATUS UPDATED 2026-09-06: THIS TOGGLE IS ON IN PROD — `live_yoy_recovery_inwindow[global]`
flipped on 2026-09-05 13:45, on the operator's instruction (*"fix YoY once and for all"*).** The
entry below was written while it was dark and says `default OFF — operator flip`; that described
the ship state, not today's. **It is acting.** Caught by `live_rules.py --drift-only` at the
2026-09-06 OPEN — the doc had been stale for a day, which is exactly the window in which an
analysis citing it would have been wrong on arrival.

**Trigger**: same review. BE 2026-08-12 (game_changer, first seen 09:30:42 inside the ORB
window) and GPRK 8/31 (09:40:37) were downgraded `missing` because the fetch is off in-window;
both recovered on a later tick (+166.7%, +24.7%) once outside it. BE's HIGH alert fired at
09:50 — `window:out_of_orb`, the one confirmed pipeline consequence in the review (BE then fell
12.9% over the next five sessions, so the miss cost nothing — calibrates urgency, not the fix).

**Why not the calendar pre-fetch the review floated**: it cannot compute anything ahead of
time — `fiscal_period` and the current-quarter value only exist after the in-window Sonnet
extraction — so it could only warm the prior-year side; it needs a "who reports today" list
the code does not have (`is_earnings_day` is a per-ticker yfinance check; `get_fundamentals`
has no cache); and it would spend hundreds of speculative yfinance calls (~6 HTTP each)
pre-open with 429 risk to the 07:00-09:30 scan itself. Not built.

**What shipped instead**: when the block is in-window with no persisted answer, it starts the
SAME fetch as a detached task (`_spawn_yoy_recovery_background`: per-ticker-per-day dedup,
concurrency 2, 20s cap, loud on failure) and never awaits it — scan latency is untouched, which
is the 6/28 guard's whole reason — and the write-back lands for the next 5-min tick. BE would
have had its number by the 09:35 tick, inside the window. A name first seen at 09:40+ gets it
at the 09:45 tick and the existing ORB cutoff rule decides, as today.

**Bucket, plainly**: the signed #321 rule acting in the window it was excluded from purely for
latency, with the latency guarantee preserved — not a new criterion, no N≥10 needed. But it
changes in-window ACTING behaviour on the money path (a routine can become a HIGH → live ORB
entry), so it ships OFF. **Operator flip** = a `mi_safeguard_state` row
`('live_yoy_recovery_inwindow','global','on')` (or env `LIVE_YOY_RECOVERY_INWINDOW=true`);
nested inside the existing `live_yoy_recovery` toggle, so that kill switch still stops
everything. Recommendation: ON.

**Anticipated effect when ON**: ~2 names per 30d (BE/GPRK class) recovered one tick later
instead of 15-20 minutes later. Zero extra yfinance calls — the same fetch that runs at 09:50
today, started at 09:30.

**Reversion-flag**: NEW (toggle; default preserves today's in-window behaviour byte-for-byte).

**Status**: built + tested, default OFF, awaiting the operator's flip.

### 2026-07-24 — FL-5 reconcile: doc synced to code

Header was stale: read "PROVISIONAL — telemetry-only, not yet a production
filter" long after the Phase 5 ship (2026-05-19). `CATALYST_RUBRIC_GATE_ENABLED`
defaults `true` and the gate downgrades `catalyst_quality` to `routine` in
`ep_detector.py` (~line 2858), which feeds `score_tier` — this is a live
production filter, not telemetry-only. Also corrected the `Code:` pointer
(`scripts/score_catalyst_rubric.py` → `agents/market_intelligence/catalyst_rubric.py`,
which holds the live axis-scoring/`LABEL_BANDS`/composite logic that
`catalyst_rubric_runtime.py` calls at the gate call site). No code changed.

### 2026-07-13 — #416: M&A-filter binding-context guards A/B/C (operator-signed 7/12, rulings-pack R6)

**Trigger**: 7/4 Tier-2 sitting ratified 3 M&A-filter false-positives that suppressed real momentum
runners — FRMI +25%, ONDS +23%, MMED +23% (SUNE +216% correctly suppressed as the TP). #416 chartered
the amendment; signed 7/12 (all 3 §6 forks: IMAX confirmed FP · Guard-C = surgical port · priced FN tail).

**Evidence**: 896 historical `mna_filter_fired` rows. The 3 FPs root-caused to 3 DISTINCT fire-paths
(one guard each). Mechanism chosen by data — a "require-definitive" whitelist would flip ~890/896
(guts the filter; most real M&A suppress via buyout/tender-offer/going-private, binding but not
"definitive") → BLACKLIST of 3 narrow reject-guards instead. Full-text N-gate sim (prod): **7 flips /
5 distinct** — all 3 ratified FPs (MMED guard-A · ONDS guard-C · IMAX guard-A) + 2 proxy-missed finds
(WEN, IMVT) + FRMI (guard-B, proven separately — its audit row is truncated-at-write so the sim
couldn't parse it; guard-B REJECTS its reasoning, and the live guard runs pre-write). Blast radius
**≥~0.8% (a FLOOR** — the corpus replay under-counts on the 500-char-truncated rows; the live guard
runs pre-write on full text). ⚠ **PRE-DEPLOY GATE (advisor 7/13):** the N-gate sim used its OWN inline
regexes — before deploy, re-run the replay importing the SHIPPED `ma_filter` guard functions over the
896 rows, confirm the flip set still contains all 5 ratified FPs, and hand-classify every EXTRA flip:
if bare `could` / `talks` / `potential` drags in a REAL binding deal, that's a new false-negative
(entering a deal-pinned stock) → tighten `_MNA_SPECULATION` before shipping. Detail + tables:
`docs/analysis/416_mna_fp_amendment_2026-07-12.md`.

**Anticipated effect**: suppression rate falls ≤~1% of historical fires — negated/speculative
(guard A), exploration/agitation (guard B), acquirer-side/completed-deal (guard C) contexts stop
suppressing. Genuine binding target-side deals unchanged (SUNE + a plain "acquired by X" still fire).
Each guard is a per-path veto that falls through to the other independent paths.

**Reversion-flag**: REFINEMENT of the #410 pin-guard / polygon Path-B logic (tightening the fire
condition in the accuracy direction #410 intended). Guards A + C are NEW paths. Revert by removing the
3 guard predicates + their call sites in `ma_filter.py` (all tagged `#416 R6`).

**Status**: built + tested (15 guard tests + 29 ma_filter regression + suite 3089 green). **PRE-DEPLOY GATE PASSED 7/13** (shipped-code replay over 896: same 5-ticker flip set as the signed sim, SUNE preserved, the 2 extras are speculation not binding → no FN). PRE-DEPLOY
= the shipped-code corpus replay above (evidence must match code). NO same-day urgency — today's EP
scan window (7–10 ET) already ran, so this affects the NEXT day's scans; verify-live per path is
next-day regardless. Deploy market-agent on operator go after the replay confirms.

### 2026-06-28 — #321 + #320 LIVE: recovered YoY DRIVES the gate + stale-boost reset (operator: these are BUGS)

**The flip shipped (operator 6/28, `64e8ed4`).** The #149 shadow (below) accrued the cohort; the operator reframed both as BUGS, not strategy tuning: (a) #321 — the gate fired "no prior-year comparable" when the comparable IS available, just not in the news corpus; (b) #320 — the `confidence_multiplier` agreement-boost wasn't reset on the revenue-weak / prose-mismatch downgrades (only the pplx-hedge site reset it), so a routine name kept a 1.2× boost and phantom-alerted past the `score<50` skip.

**#321 — recovered YoY now DRIVES the gate.** In the downgrade block, when `_downgrade_reason == q_rev_yoy_missing_no_prior_year_comparable`, `fundamentals.compute_yoy_from_prior_year(ticker, fiscal_period, value)` matches the extractor's CURRENT quarter (new `fiscal_period` field, emitted by `catalyst_metrics_extractor`) to yfinance's PRIOR-YEAR same quarter (a year old → reliable; the staleness is in the MATCH not the value — validated prod 20/21 covered cases <3% vs the extraction truth), computes YoY, unit/scale-guarded. `>= EARNINGS_REVENUE_GATE_MIN_YOY` → clears the downgrade (real growth); `< floor` → keeps it with the real number; `None` → stays the conservative downgrade (NEVER fabricates). LATENCY GUARD: the fetch is SKIPPED in the 9:30–9:45 ORB-cutoff window (earnings classify pre-market; the rescued grade caches in `_catalyst_cache`). Toggle `live_yoy_recovery` / `LIVE_YOY_RECOVERY` (default on; revert = env + redeploy).

**#320 — `confidence_multiplier = 1.0` reset** added at the revenue-weak + prose-mismatch downgrade sites (mirrors the existing pplx-hedge reset). Shipped ATOMICALLY with #321 because the two MASK each other: of 16 phantom alerts since 5/14 (3 HIGH), 11 were #321-rescuable — the stale boost had been accidentally keeping the wrongly-downgraded winners alerting, so #320 alone would have dropped the rescues.

**Verify:** the 10:10 catalyst-downgrade digest surfaces a "🟢 N rescued" line (from `catalyst_yoy_recovered_live` audit). Follow-up #400: a DB toggle (instant revert) + retire the now-redundant #149 shadow block.

### 2026-06-05 — #149 SHADOW: deterministic yfinance YoY recovery (advisory; gate UNCHANGED)

**Root-cause framing.** The 5/28 carve-out (below) is LLM-corpus-dependent: it skips the downgrade only when the SAME news extraction that failed to produce `yoy_pct` *also* yields a beat + guidance signal. When the corpus is sparse, both fail → carve-out doesn't fire → downgrade stands. So the carve-out is a partial band-aid, not the root fix.

**The data isn't missing in the world.** Probe 2026-06-05 ran the 8 distinct affected names (HSAI, SNOW, BBWI, QFIN, ESLT, JOYY, LION, RL — all `q_rev_yoy_missing_no_prior_year_comparable`, all earnings catalysts) through `fundamentals.get_fundamentals` → `quarterly_revenue[-1].yoy_pct`: **8/8 (100%)** returned a usable prior-year-comparable YoY. The LLM extracts the current-quarter revenue from the press-release corpus but often can't compute the prior-year comparable; yfinance's `quarterly_income_stmt` carries 8 quarters incl. the same quarter 1yr prior — a deterministic, corpus-independent source for exactly the missing piece.

**What shipped (SHADOW only — `ep_detector.run_ep_scan`):** missing-prior-year-YoY earnings downgrades are captured in the gate block (cheap append, no I/O) and processed in a decoupled post-scan block (off the 9:45 ORB-cutoff path, bounded 30s, fail-open) that fetches the yfinance YoY and writes a `catalyst_q_rev_yoy_shadow_recovered` audit row with the recovered YoY + what the gate decision WOULD be (`_yoy_shadow_decision` helper, unit-tested). **The live gate is byte-identical — no name's grade changes.**

**Why the live flip was GATED (not shipped) as of 2026-06-05:** reversing the downgrade lets recovered-YoY names clear back to HIGH → auto-enter → real trades. That is a grade-gating change requiring CHANGE_PROCESS + operator sign-off + N≥10 backtest with forward-return evidence. Current cohort N=8 (< 10). Directional caution: 5 of 8 recovered YoYs are positive (would ADMIT more names to HIGH in a system currently over-trading non-EPs at realized −$10,124/24% WR), 3 are below threshold (BBWI −3.2 / QFIN −26.6 / LION −15.3 → correctly STAY DOWN on real data, not a missing-data proxy). The value is **gating better in BOTH directions**, not "un-downgrade more names." Shadow accrues the cohort; re-evaluate the flip at N≥10 with settled forward returns. **SUPERSEDED 2026-06-28** — the operator reframed this gate as a bug, not a strategy call needing the N≥10 methodology bar; see the entry above ("#321 + #320 LIVE"). The flip shipped, `live_yoy_recovery` / `LIVE_YOY_RECOVERY` acts live (default on, confirmed unset/no-override in both prod containers 2026-08-23), and is no longer gated.

### 2026-05-28 — Safety-net carve-out: guidance + beat overrides missing-YoY downgrade

**Trigger**: SNOW 2026-05-28 false negative. +37.5% gap on a Q1 beat (revenue $1.39B, +5.3% vs est) with raised guidance (4-source corroboration, high confidence) got downgraded to `routine` by the safety net in `ep_detector` purely because `q_revenue_usd.yoy_pct` was null (no prior-year SNOW Q1 in the structured fundamentals fetcher). Operator-identified blast radius: downgrade dropped `score_tier` from HIGH to MODERATE → Telegram alert suppressed → ORB entry pipeline never fired. Lost-alpha class, not cosmetic mislabeling.

**Evidence (data-gated review `rubric_safety_net_yoy_required` predicate fired N=10)**:
- Cohort: 10 cases since 2026-05-14 where extraction captured Q-rev value + beat-vs-est but `yoy_pct` was null
- Carve-out subset (beat>0 + guidance signal + conf ≥ medium): 6 — SNOW, BBWI, JOYY, RL, TATT, KLAR
- Mature subset of carve-out: 3 cases with ≥5d fwd returns settled — all positive (RL +4.59% / TATT +5.87% / KLAR +1.08%, +8.56% fwd_10d). Mean +3.85% fwd_5d.
- 4 cases still downgrade (no guidance signal): QFIN, ESLT, LION (+11.9% beat but no guidance → flat +0.37% fwd), ROIV (−34% miss → correctly suppressed). Confirms the safety net's intended catch zone.

**Spec** (in `ep_detector` downgrade block, applied AFTER `_downgrade_reason` is set):
```
SKIP downgrade IF:
  _downgrade_reason == "q_rev_yoy_missing_no_prior_year_comparable"
  AND q_revenue.beat_vs_est_pct > 0
  AND guidance.direction IN ("raised", "initiated", "reaffirmed")
  AND guidance.confidence IN ("high", "medium")
```

Scope deliberately narrow: only the `q_rev_yoy_missing_no_prior_year_comparable` reason is carved. Other downgrade reasons (`news_corpus_sparse_no_q_rev`, `extraction_failed_*`, `non_earnings_catalyst_no_q_rev_in_news`, `q_rev_yoy_X%_below_floor`) still fire as before — the safety net only loosens for the specific case where structured-extraction succeeded enough to capture a beat + guidance but couldn't compute YoY.

**Note on dropped clause**: original spec included `q_revenue.confidence == "high"` but verification showed 28/28 of beat-extracted alerts since 2026-04-15 have `confidence='high'` — the clause is decorative. Dropped to keep the spec honest. If future extraction calibration starts producing medium/low-confidence beat values, re-evaluate.

**Anticipated effect**:
- Today: SNOW would have stayed `game_changer` → HIGH score_tier → ORB-eligible (SNOW's existing 5/28 row is not retroactively updated, see ship discipline below)
- Forward: ~6 of every 10 missing-YoY-with-beat cases re-promote. The other 4 of 10 (no guidance signal) still downgrade per safety-net intent.
- Audit event `catalyst_downgrade_carveout_applied` emitted whenever carve-out fires, for telemetry/calibration.

**Reversion-flag**: NEW (loosens an existing filter; revert by removing the `if _downgrade_reason == "q_rev_yoy_missing_no_prior_year_comparable"` block in ep_detector.py).

**Status**: shipped 2026-05-28. Closes `data_gated_reviews.yaml::rubric_safety_net_yoy_required` with cohort evidence locked. Operator sign-off on the 4-case still-downgrade list confirmed 2026-05-28 in-session.

**Ship discipline note**: today's SNOW row in `mi_ep_alerts` stays `MODERATE`/`routine` by operator decision — the fix protects future cases only. Re-firing the rubric retroactively against today's row was offered but declined (operator: "leave SNOW as is for today").

**Per advisor 2026-05-28**: discipline rule (`feedback_sample_size_discipline.md`) for methodology changes (N≥10 backtest) IS met here via the data-gated review's `action_when_ready` clause; the review's predicate and forward-return criteria are the backtest. Honest count: full cohort N=10, carve-out subset N=6, mature carve-out N=3 (all positive). Conservative ship size; widening cohort over the next 30 days will validate.

**Architectural note (operator reframe 2026-05-28)**: this carve-out is a band-aid, not the principled fix. Missing data is its own state — `UNKNOWN`, not evidence of weakness. The right architecture treats:
- "Strong evidence of weak catalyst" (lowered guidance, miss, sparse news) → downgrade
- "Strong evidence of strong catalyst" (full rubric ≥ threshold) → keep grade
- "Missing data" → **fill the gap upstream**, then grade; only fall back to safety-net when the data is genuinely unrecoverable (recent IPO, restated, ticker change)

The carve-out is necessary today because the upstream data-fill isn't reliable. It should become belt-and-suspenders once `fetch_ep_fundamentals.py` is audited and the recoverable-but-missing cases are plumbed correctly. Filed as `data_gated_reviews.yaml::yoy_missing_data_quality_investigation` (earliest 2026-06-28). Until that investigation completes, the carve-out is load-bearing.

### 2026-05-17 — PROVISIONAL doc created

**Trigger**: Phase 2 SSoT discipline. ADR 0003 §5 produced Phase 1
diagnostic; rubric design locked yesterday (2026-05-16) with three
advisor refinements (EPS small-base guardrail, Axis 6 milestone
persistence buffer, Axis 3 +100bps margin threshold) and Gemini's
weighting revision (2× Axis 1 + 2× Axis 5, not 2× Axis 1+2).

**Status**: PROVISIONAL — running as one-shot analysis only. Production
wiring (Phase 3 telemetry) ships next week. Production gating (Phase 6)
gated on N≥20 settled advisory alerts in Phase 5.

**Anticipated effect at ship**: none — telemetry-only doc reflects the
analysis-only state today.

**Reversion-flag**: NEW.

---

### 2026-05-16 — Initial design locked (see `analysis/2026-05-16/catalyst_rubric_design.md`)

Design iteration covered:
- 6-axis structure (advisor + Gemini reviewed)
- Weighting (2× Axis 1 + 2× Axis 5 per Gemini)
- 4 hard caps including lowered-guidance cap (Gemini addition)
- Missing-data scaling Option A locked by user
- Quarterly review protocol per user discipline
- Architecture: rubric is ONE INPUT, not the final verdict
