# Exit discipline — SSoT

**What this file owns:** how an open position is reduced or closed once it is filled — the
profit-take, the breakeven arm, the trail, and the time-stop. It does NOT own entry criteria (see
`magna53_ep.md`, `ninem.md`) or portfolio-level blocks (see `safeguards.md`).

Created 2026-08-01. **⚠ It is NOT true that the exit rule was undocumented — that was my error, twice.**
The operator wrote it down in **`EP_TRADING_RULES.md` §B5** (repo root) on 2026-03-27; I missed it by
searching only `docs/setups/`. What was missing is a file under the CHANGE_PROCESS discipline — with a
change log, a limitations section, and the measured record — which is what this file adds.
`EP_TRADING_RULES.md` remains the methodology statement; this file is the operational SSoT and defers
to it on intent. Read this
file **entirely** before changing any exit behaviour, per `CHANGE_PROCESS.md`.

---

## Current deployed behaviour

**Two cadences, one owner each (corrected 2026-08-23 — this section previously said "nothing in
the exit path sees intraday price", which stopped being true on 2026-08-01):**
- **The PARTIAL is INTRADAY**: `order_manager.scan_profit_triggers` polls every 5 minutes
  (9:30–16:00 ET) and fires on the in-hold minute HIGH — live since `PROFIT_TRIGGER_R = 2.0`
  (2026-08-01). The day-3/5 time gate below stands down while it is on (§1). Since
  2026-09-06 (#545) the MULTIPLE resolves per strategy from `mi_strategies.profit_trigger_r`
  (NULL on every row today → the global 2.0 for everyone); the switch stays global.
  **SIZE (2026-10-10, operator-signed): a third, rounded down to whole shares — except that a
  MAGNA53 (or small-cap-lane) position holding exactly 2 shares sells 1; holding 1 it sells nothing.**
  One sizer, `order_manager.profit_take_shares` (→ `plus8r_partial_shares`); every order shape
  (market, resting limit, OCO) takes the count from it. Entry: `magna53_ep.md` change log
  2026-10-10 (+8R on a 2-share position).
- **A PRICE-ARMED breakeven is ON at +3R** for `magna53` and `magna53_smallcap`
  (`mi_strategies.breakeven_arm_r = 3.0` on both, read from prod 2026-10-16):
  `order_manager.scan_breakeven_arms` (same 5-minute poll, after the partial) moves the
  full-position stop to entry at `entry + breakeven_arm_r × R`. A strategy with a NULL value is
  skipped. Change log 2026-09-06. *(This bullet read "OFF — NULL on every row" until 2026-10-16;
  the runner re-cut pre-registration found it stale.)*
- **The TRAIL is DAILY**: `exit_logic.py` is *"pure daily-exit-step decision logic"*;
  `apply_daily_exit_step(state, daily_bar, …)` consumes **one daily bar** — the SMA-trail /
  stop-update decisions are evaluated once, against the close, not on the touch.
- **A DEPTH variant of the trail is ON for NEW MAGNA53 trades and NEW small-cap paper lane
  (`magna53_smallcap`) trades since 2026-10-12 09:39 ET** (his "go live"; both
  `magna53_depth_exit` rows 'on', read from prod 2026-10-16; first acting session 10-13 =
  `rule_eras.DEPTH_EXIT_LIVE_DATE`) (#687 B, operator-ruled 2026-09-29; the lane joined
  2026-10-10, his "Ok"): toggle `magna53_depth_exit` (per mode, no row = OFF; the ROW'S own mode —
  MAGNA53 follows the 'live' row, the lane the 'paper' row) stamps `mi_live_trades.exit_rule
  = 'depth'` at entry; a stamped trade's stop rests one ADR20 under the line and a close below the
  line sells at the next open (order sent 19:01 ET): LIVE sends an opening-auction order, PAPER a
  regular DAY market order (#687 (c), his "got it, c" 2026-10-10 — paper's simulator never fills an
  opening-auction order). Trades opened BEFORE 10-13 keep the plain trail described here (the
  stamp is set at entry; an open trade is never switched).
  Change log 2026-10-01 and 2026-10-10 / 2026-10-11.

**Jobs:** `track_position_extremes` every 5 min (bars + the #508 profit trigger);
`run_partial_exits` 3:45 PM ET (the time-gated partial — standing down while the intraday
trigger is on); `update_open_positions_live` 4:45 PM ET (SMA trail + stop update + summary;
passes `skip_partial_decision=True` so the partial cannot double-fire).

For the always-current view generated from code + prod state, run `python scripts/live_rules.py`
(built 2026-08-23 after this file's own §0 carried a week-stale deploy caveat).

**Stop-move invariant (2026-08-10): a protective stop is RAISE-ONLY, enforced against the BROKER,
in `update_stop` itself.** Before cancelling anything, `order_manager.update_stop` reads the live
stop from the broker; a requested price that is not strictly above it is refused (no cancel, no
re-place, `stop_update_aborted` audit row, returns False — the existing stop stays). An unreadable
broker stop refuses the same way — we cannot prove the move is a raise, and leaving protection
unchanged is the safe direction. A TERMINAL old stop (expired/cancelled/filled) or a NULL pointer
has nothing live to floor against, so the re-protect paths (`_stop_refresh` re-placing at the DB
price after a DAY leg expires; post-remediation naked re-protect) are exempt and unchanged. The
floor lives in `update_stop` — the one place that talks to the broker — so every current and
future caller inherits it; callers may still DECIDE against `mi_live_trades.stop_price`, which is
deliberately allowed to UNDERSTATE protection (#548 uncertain branch). Defect story: change log
2026-08-10. Tests: `tests/test_update_stop_raise_only_floor.py`.

**Stop-move mechanism (2026-11-21, #728): a PRICE-ONLY move replaces the live stop in place.** Every
stop move from `live_tracker` (the 16:45 trail / breakeven / depth lifts, the stop refresh) calls
`order_manager.move_stop_price_only`: one atomic price-only `alpaca.replace_order` on the live stop
(same price, same share count, raise-only against the broker stop). `update_stop`'s cancel-then-place
runs only when nothing was changed at the broker — no live stop (the re-protect), a share-count
change, not a raise, or a provably refused replace — and never after an accepted replace. **Outside the
regular session a raise the broker refuses as "above the market" stops at the replace: nothing is
cancelled, the OLD stop keeps resting, the row's stop is unchanged, and the 09:35 `morning_stop_refresh`
makes the recorded raise in the regular session — refused there, it follows the in-session path
(`update_stop` → the #687 ruling (iii) sale) (operator 2026-11-21).** Change log 2026-11-21 (#728, and the after-hours entry above it). Tests:
`tests/test_stop_price_only_replace_728.py`.

### 0. Initial protective stop — `entry − 2R` (MAGNA53, operator-signed 2026-08-16)

**`R = entry − ORB_low` and the ORB low still DEFINES R, but the placed stop is `entry − 2R`
(= `2·ORB_low − ORB_high`) at HALF size** — the sizing formula (`shares = risk_dollars /
stop_distance`) halves the count by itself when the distance doubles, so dollar risk per trade is
unchanged. 🔴 **The +2R partial target did NOT move**: it still fires at the ORIGINAL
`entry + 2·(entry − ORB_low)` price — `order_manager.profit_target_r_per_share` frames the target
off `entry − orb_low` for magna53, never off the placed stop (which would silently make it +4R).
The hard stop consumed by `exit_logic` / the trail floor / re-protect paths is this 2R stop.
Full entry: change log 2026-08-16 below + `magna53_ep.md`. 9M Day 2's stop (prior day low) is
untouched. Pre-2026-08-16, the placed stop was the ORB low itself.
✅ **LIVE.** Confirmed in production 2026-08-23 (`magna53_ep.md` records the same verify: AMLX's
placed stop equals `2·ORB_low − ORB_high` in prod trade data from 2026-08-18). This line said
"Built, NOT yet deployed" for a week after it was live — caught by `scripts/live_rules.py`.

### 1. Partial profit — day 3-5
```python
if hold_days >= 3 and not partial_taken and entry_price:
    take_partial = (hold_days <= 4 and bar_close > entry_price) or hold_days >= 5
```
- Day 3-4: take 1/3 **only if the close is above entry**.
- Day ≥5: take 1/3 **unconditionally, even underwater**.

  ⚠ **CORRECTION 2026-08-01: I twice called this undocumented. It is not.** It is the operator's own
  rule, written by him on 2026-03-27 (commit `bbbd442`, "v2 rules") and documented in
  **`EP_TRADING_RULES.md` §B5** at the repo root — which I missed because I searched `docs/setups/`
  only. Verbatim there: *Day 1-2 hold full · Day 3-4 sell 1/3 only if in profit · Day 5 sell 1/3
  regardless · after partial move stop floor to breakeven.* It is Qullamaggie methodology, not an
  accident.

  ⚖ **OPERATOR RULING 2026-08-01: the day-5 unconditional sell is NOT needed.** *"We don't need to
  sell on day 5, especially given we have breakeven stop and have taken profit if it survived 5d
  likely. Not that this is a bad rule per se — it may be a good one for example for biotech which
  tends to run just for days per Pradeep, but we can look into that later not now."*

  **His premise is confirmed empirically, and more strongly than he put it.** Every partial that has
  ever fired — all 10 across both cohorts — fired **while IN PROFIT**, at 1.24% to 23.00% above
  entry, on calendar days 4-7:

  | fire day | tickers | price vs entry at fire |
  |---|---|---|
  | 4 | BW, RCAT | +11.04%, +18.38% |
  | 5 | CRSR, TEAM, GOOGL | +23.00%, +5.07%, +2.83% |
  | 6 | SMCI, FTRE | +1.24%, +2.94% |
  | 7 | IBM, QURE, PURR | +10.75%, +7.76%, +5.60% |

  **So the "regardless" property has never once been exercised.** The day-5 branch has fired 8 times
  and every one of them was already profitable — the branch that makes it unconditional has no
  observed effect in 43 recorded trades. Removing it would have changed nothing that has ever
  happened.

  ▶ **Status: ruled, rides the profit-trigger change** (`508_change_proposal_profit_trigger_2026-08-01.md`,
  which removes the time-based partial entirely). It is not being ripped out separately.

  **What IS undocumented is the interaction**: at day 5 while underwater, taking 1/3 arms breakeven,
  breakeven sits above the current close, so the effective stop (`max(hard_stop, active_sma,
  entry_price)`) exceeds price and the remaining 2/3 closes in the same step. So the two documented
  rules together behave as a **day-5 full exit when the trade is underwater** — a consequence neither
  rule states on its own.
- `hold_days` is **calendar** days from `alert_date`, not trading days — a Friday entry reaches "day
  3" on its second trading day.
- Sizing: 1/3 of remaining, integer shares live. `scale_fraction` overrides the FRACTION only; it
  does not affect the trigger.

### 2. Breakeven — armed by the partial, not independently.

### 3. SMA trail — ⚠ NOT the stock's moving average. It averages OUR HOLDING PERIOD.

**Found 2026-08-08 by the operator**, and this line previously described the symptom as if it
were the design: *"requires ≥10 daily closes, so it cannot act before day 10."* That is true of
the code and false of the rule.

**The rule** (`EP_TRADING_RULES.md` §B4, his own file, Qullamaggie): *"Trail your stop with the
10- or 20-day moving average… Exit on first daily close below the active MA."* A stock's 10-day
MA exists every day, with or without our position.

**The code**: `sum(running_closes[-10:]) / 10`, where `running_closes` starts EMPTY at fill
(`JSONB NOT NULL DEFAULT '[]'`) and gains one entry per day WE held. It is the mean of our
holding period. Verified in prod — **nothing seeds it anywhere**: BW held 15d → 10 closes ·
GOOGL 17d → 11 · FPS 23d → 16 · every live trade → **0**.

**Consequence:** the trail cannot exist until ~10 TRADING days held (~14 calendar). Live max hold
is 2 days, so it is structurally dead there — **0 fires in 17 live trades**. It has fired twice
in the system's history, both paper, both at **exactly 10 closes** — it fired the first day it
was permitted to exist.

**What is NOT wrong:** `max(SMA10, SMA20)` is faithful to §B4 ("use 10-SMA when 10 > 20, else
20-SMA") — max() picks exactly that. Do not "fix" it.

**FIXED 2026-08-08 — operator: *"fix it, it's a bug"*.** `apply_daily_exit_step` takes a new
`prior_closes` kwarg (the stock's closes from BEFORE entry) and the trail now averages
`prior_closes + running_closes`. `live_tracker._load_exit_state` fetches a 40-calendar-day window
ending the **day before** `alert_date` — the entry day's own close arrives via `running_closes` on
the first pass, and including it here would double-count it.

**Three deliberate properties:**
- **`prior_closes=None` is byte-identical to the old behavior**, so every non-live caller
  (backtester, shadow trackers, sweep harnesses) is untouched.
- **The prior closes feed the TRAIL INDICATORS ONLY.** `giveback_floor` and its peak
  (`max(running_closes)`) still see the held period alone — a pre-entry high is not a gain the
  position ever had, and folding it in would arm the giveback floor against a peak we never
  reached. Seeding `running_closes` itself would have fixed the trail and silently broken this;
  a test pins it.
- **The fetch is FAIL-SOFT.** Any history error leaves `prior_closes` empty (= old behavior) and
  logs. That pass also carries the hard stop; an indicator input must never abort it.

Tests: `tests/test_ma_trail_uses_stock_history_548.py` (6), mutation-checked against reverting the
trail, leaking prior closes into the peak, and swapping `max()` for `min()`.

**REPLAYED against every recorded trade** (`scripts/probes/_548_seeded_ma_trail_replay.py`,
read-only). This answers the operator's own concern from the same morning — *does a trail that is
live from day one cut the runners short?*

| | n | trail fires | mean actual | mean with seeded trail | better / worse |
|---|---|---|---|---|---|
| paper | 33 | 10 | +0.64R | **+1.27R** | 8 / 2 |
| live | 17 | 3 | −0.74R | +0.31R | 1 / 2 |

**It does NOT cut the runners — it improves them.** The clearest case is **CRSR (peak +12.36R):
actual +1.80R → +3.31R**, because the trail held the position through a move the day-3/5 partial
had already clipped. QURE +0.49 → +1.14, IBM +0.47 → +0.72, FPS +0.16 → +0.50.

**Where it is worse, recorded rather than buried:** KURA +0.13 → −1.00 (fired d+4) and RCAT
+1.24 → +0.62 (d+8) on paper; MANE −0.23 → −0.92 (d+1) on live. The MANE shape is the one to
watch — a same-day round-trip can close below the trail on day one, and there the trail exits a
position the old code would have held.

⚠ **The live row is 3 trades.** 15 of 17 closed the same day, before any daily pass could run, so
the live cohort still cannot exercise this and the +0.31R is carried by QBTS alone (−1.00 →
+2.86). Paper is the only cohort with enough hold time to judge it.

Worth stating for that sign-off: §B4 activates the trail only once it **surpasses the hard-stop
floor**, and the effective stop is `max(hard_stop, active_sma, entry_price)` — so a seeded MA can
only ever RAISE the stop, never exit earlier than the hard stop already would. Seeding is
protective, not premature. ⚠ But what seeding would have done to the recorded cohort has **not
been replayed**, and that replay is the evidence the change needs.

### 4. Time-stop — 9M Day-2 only; does not apply to MAGNA53.

### 5. Giveback hook — present but **default-off with no live caller**.

**Consequence of 1-5 together:** between day 1 and day 3 there is **no mechanism that can reduce a
losing position** other than the original stop. That is the mechanical reason 10 of 12 live MAGNA53
losses printed almost exactly −1R.

---

## Measured behaviour (live MAGNA53, n=12 closed, through 2026-07-31)

| | |
|---|---|
| mean hold | **1.50 calendar days** |
| trades that ever reached day 3 | **1 of 12** |
| partials ever fired on live money | **0** |
| closed at ≈ full −1R | 10 of 12 |
| reached ≥ +2R intraday and round-tripped | 4 of 4 |
| measured value of the deployed rule | **+0.09R/trade** (last of 34 candidates replayed) |

**The deployed rule is effectively inert on live money.** It is gated at a day count the trades do
not survive to reach.

Full evidence, all figures independently recomputed twice:
`docs/analysis/508_exit_discipline_STATE_2026-08-01.md`.

---

## Known limitations / open questions

1. **Daily cadence vs intraday reality.** Trades round-trip inside day one (MANE touched +7.92R
   intraday, closed −0.23R). Any profit trigger evaluated at 3:45 PM will miss most of what the
   backtest models as a resting-limit fill. **A profit rule and a daily decision cadence are close to
   incompatible on this setup.**
2. **Recorded peaks are floors.** The peak instrumentation reads `highest_price_seen` and is blind
   under ~10 minutes; four live trades lived 0.8-11.7 minutes, so their recorded peaks are not
   trustworthy. CRCL's true intraday peak was +1.62R against a recorded 0.00.
3. **The unit question is unresolved.** Entry-to-stop distance spans 0.15-1.17 ADR (7.7×), so "+2R"
   is not one distance. Whether the trigger should be in R or in daily ranges cannot be settled with
   current data — see the state doc §3.2.
4. **DEFERRED (operator 2026-08-01, "later not now"): a character-conditioned time exit.** He noted
   the day-5 rule "may be a good one for example for biotech which tends to run just for days per
   Pradeep." So the question is not whether a time exit is wrong, but whether it should be keyed to
   the NAME's character rather than applied flat. This is the same axis as the exit review's
   segmentation item (c) — fast/gappy/small-cap/high-ADR names needing different handling from slow
   large caps. **Not being pursued now.** Revisit alongside that segmentation once the cohort supports
   it; do not re-open it earlier.
5. **The strategy's problem is probably upstream of exits.** The shadow ORB control — same alerts,
   same gates, no broker — shows **zero winners across bull AND correcting months**. Exit changes
   make losses smaller; they are not expected to make the strategy profitable.

---

## Exit counterfactuals — ONE recorder, ONE read (#631, 2026-09-09)

**Operator, verbatim:** *"aren't we logging all entry and exit rules together and reviewing them
together. Multiple entries and exits. Why are you doing this one off analysis with this
particular"* … *"stop one off, consolidate."* Said after a one-off offline replay had to be
retracted the same day — `docs/analysis/508_exit_regime_interaction_n28_2026-09-09.md`
(**established: the ERA ERROR** — its 28-trade baseline had 27 trades under the exit rule the
2026-09-06 flip replaced; every comparison in it measured a system that no longer exists).

**What existed before (measured 2026-09-09):** FOUR tables recorded per-arm exit counterfactuals
on the same live MAGNA53 fills, and TWELVE gated reviews read them one at a time — one question,
*which exit does better on the fills we actually took*, asked twelve times against four
populations that cannot be compared to each other.

**What exists now — ONE recorder.** `agents/market_intelligence/live_fill_counterfactuals.py` →
`mi_live_fill_counterfactuals` (job `live_fill_counterfactuals`, 18:04 ET Mon–Fri). Every arm is
recorded beside the SAME fill, on the SAME stored bars, through the SAME `exit_logic` ladder, with
the SAME era stamp (`exit_era` / `exit_rules` / `admission_era` from `rule_eras.py`, `regime` =
the entry stamp). Twelve arms, each one plain sentence, each varying ONE thing:

| arm | kind | what it varies |
|---|---|---|
| `live_actual` | control | what the real trade did |
| `live_replay` | control | the live rule walked on the same bars — the fidelity check |
| `stop_orb_low` | stop | stop at the ORB low (−1R; the rule retired 08-16) |
| `stop_adr_050` · `stop_adr_075` | stop | stop at entry − 0.5 / 0.75 × ADR20$ |
| `stop_orb_3r` | stop | stop at entry − 3R — the "−3R does not pay" rung, checked forward (new) |
| `harvest_no_breakeven` · `harvest_trail_only` · `harvest_t3` | harvest | what happens after the partial |
| `harvest_legacy_2r` | harvest | the RETIRED +2R / breakeven-at-partial rule, fixed forever — old rule vs new on every fill |
| `trail_pivot_swing` | trail | the confirmed-swing-low trail (was `mi_pivot_stop_shadow` P1, ADR 0031) (new) |
| `trail_character_ma` | trail | the stock's own respected MA × (1 − its undercut) (was P2); no profile → `unscoreable`, counted (new) |

**Three BOOK arms and one fill-facts row beside them (2026-10-26, #482 — his 10-06 book comparison; RECORD
ONLY).** Written to the SAME table by a sibling module, `agents/market_intelligence/book_geometry_arms.py` (rides
the same 18:04 ET job, after the twelve), NOT added to `ARMS`: `live_fill_counterfactuals.py` is hash-pinned by the
#705 v2 freeze, and `db.BOOK_MODULE_ARMS` keeps all four out of that recorder's own `n_arms` count. Full entry,
the selection effect and the day-0 gap rule: `docs/setups/magna53_ep.md` change log 2026-10-26.

| arm | kind | what it varies |
|---|---|---|
| `stop_low_of_day` | stop | the live entry; the stop at the lowest 1-min low of the session strictly BEFORE the fill bar (regular session only; equals `stop_orb_low` on a 09:31 fill) |
| `entry_first_hour_bar` | entry | the ENTRY moves to a stop-limit buy at the first 60-minute bar's high (09:30-10:29, submitted 10:30, day order to the close); the live 2R bracket rule restated on that bar; never retaken = `unscoreable` / `no_entry:…`, not a loss |
| `book_first_hour_low_of_day` | book | the book as a unit: the first-hour entry WITH the low-of-day stop before its own fill bar; target/breakeven on the hour bar's R (vs `entry_first_hour_bar` only the stop moves) |
| `fill_facts` | fill_facts | NOT walked: one row per fill on its first night with the LIVE fill's fill-vs-trigger facts (`fill_vs_trigger_pct`, `real_risk_vs_budget`, …) |

The three walked arms carry capped-dollar columns (`risk_frac_capped`, `realized_r_capped` — H10's definition,
sized off the trigger, result off the fill, the fill day's risk %); NULL on every row of the twelve above, by
construction. None of the four is in the nightly digest or in the ONE read's control-pair predicate. These
arms see ONLY the fills we took (the 1-minute ORB filled), never the full alert population.

**Deliberately NOT an arm: the +6%/60% peak-lock giveback.** Ruled out 2026-08-11 — *"no, we let
winners run"*, *"do not re-propose it"* (§ below). An arm would put a ruled-out rule in front of
him on every read. `live_fill_counterfactuals.RULED_OUT_ARMS` records the omission; adding one is
his call alone.

**ONE read.** `data_gated_reviews.yaml` → `live_fill_counterfactuals_first_read_482`, gated on
fills under the **CURRENT exit era** (`exit_era = 'era_d' AND alert_date >= 2026-09-06`, the
control pair `live_actual` + `live_replay` settled), threshold 20, recurring 20 → 40 → 60. Never a
raw count — a count predicate is what let the retracted analysis fire. **The era literal is pinned
to `rule_eras.py` by `tests/test_exit_counterfactual_consolidation_631.py`:** the next exit-rule
flip goes RED there until the predicate moves with it. (The prose version of that rule — "bump
`_EXIT_ERA_START` in the same commit" on `exit_tune_cohort_review` — was missed on 09-06 and sat
stale for three days; both `exit_tune_*` predicates were repointed to 09-06 and are under the same
pin.) Six sections, read PAIRED per fill and segmented by admission era FIRST: fidelity · stop ·
harvest · trail (incl. the tail-clip test and the abstention rate) · regime (entry-stamped cells,
n stated, thin cells named) · the running read.

**The running read** (operator 2026-08-16: *"we should make frequent comparisons vs waiting for x
samples since it's live"*): the nightly sell-discipline digest's *"WOULD A DIFFERENT EXIT HAVE KEPT
MORE?"* block (`sell_discipline._exit_counterfactual_running_read`) renders every arm after every
close — mean change vs the real result in % of entry, and the count of fills the arm would have
CHANGED (measured against `live_replay`, the same engine on the same bars, so "changed 0" is exact
and is the finding — the #508 lesson). Current exit era only.

**Coverage map — the 13 reviews (the 12 named plus the one that produced the retraction):**

| review | verdict | where it lives now |
|---|---|---|
| `pivot_stop_shadow_review` | FOLDED | section 4 — `trail_pivot_swing` / `trail_character_ma` |
| `exit_path_shadow_first_read` | FOLDED | section 2 — `stop_orb_low` / `stop_orb_3r` vs `live_actual`; day-0 coverage = `day0_bar_count` |
| `stop_2r_running_comparison` | FOLDED, running half kept | section 2 + the digest block above |
| `harvest_rule_effectiveness` | FOLDED (its predicate was DEAD — keyed on an audit event nothing emits) | section 3 — `harvest_legacy_2r` vs `live_actual`, recurring |
| `exit_regime_interaction_review` | FOLDED (the retracted run's gate) | section 5 — `regime` segmentation, entry stamp not date join |
| `regime_conditional_exit_grid_parked` | FOLDED | section 5 — its "≥10 per cell" is a reporting rule inside the read |
| `giveback_shadow_review` | CLOSED BY RULING (2026-08-11), not folded | — |
| `exit_tune_cohort_review` · `exit_tune_bull_regime_read` | KEPT — different instrument | the wide-grid offline forensic (`_508_exit_rule_replay.py`, 34 candidates, character / holding-period axes); era repointed to 09-06; quotes the ONE read's arms as primary evidence where they overlap |
| `runner_rule_sweep_recut` | KEPT — different population | a backtest population (Run-U, n=194), tripwire on a rules change |
| `bracket_geometry_variants_parked` | KEPT — not an exit question | ENTRY geometry (5-min ORB bar, ATR ladder, established-low entry, re-entry) |
| `delayed_entry_adr_stop_variant_616` · `_025_545` | KEPT — a different signal's recorder | `mi_delayed_entry_trigger`, the delayed re-entry lane's own stop variants |

**The old tables — history preserved, nothing migrated.** `mi_pivot_stop_shadow` and
`mi_giveback_shadow` are RETIRED READ-ONLY: their jobs are unregistered, every row they wrote stays,
and no row was migrated because the semantics do not match — the pivot shadow walked the ladder's
day-3/5 partial on daily bars with the row's share count (no day-0 minute walk, no intraday
partial); the giveback shadow synthesised `l=c` bars from `running_closes`. Neither is the
recorder's walk, so their rows cannot sit beside its rows. Their last reads stand as history
(2026-08-08: p1 changed 0 of 12, p2 changed 0 of 5 — both inert under the old rule).
**`mi_exit_path_shadow` KEEPS RUNNING** — it records the PATH (daily excursions, R-touches,
gap-throughs), not a rule, and remains the substrate for scoring any rule not yet proposed
(`scripts/stop_2r_counterfactual.py` reads it). It is not an arm table and was never the
duplication.

**One stated deviation from the old pivot shadow.** That shadow exited P1/P2 on *close-below* the
trail line ("recorded deviation", ADR 0031). Here the trail arms get the same raise-only
resting-stop overlay every other arm gets — the trail level becomes the next session's resting
stop, which is what the live tracker does with the SMA trail and what a live pivot stop would do at
the broker. So the trail arms exit on the TOUCH of a confirmed pivot the following session, not
only on a close below it. Faithful to live; slightly stricter than the old shadow.

⚖ **THE LINE.** Recorder + read + digest are evidence only. A stop, harvest or trail change is
CHANGE_PROCESS + N≥10 + the #151 harness + operator sign-off; a pivot flip additionally needs the
ADR 0029-D1 `update_stop` hardening before a second live stop authority exists. Nothing here changes
what any live position does.

---

## Change log (newest first)

### 2026-12-26 — the before-the-close scan stands down on a market holiday (BUG FIX in the job's TIMING — no exit rule, level, share count, target or safeguard changed; deployed 2026-12-25 21:25 ET, execution and market-agent)

**Classification** (CHANGE_PROCESS): BUG FIX, the rest of the 2026-11-30 one below. No criterion or threshold moved,
so no N≥10 backtest applies. **Single case:** Fri 2026-12-25.

**Trigger**: `trading_calendar.session_close_time` falls back to 16:00 on a day with no session, so 15:45 ET on
Christmas read as "15 minutes before the close" and the scan ran. It sold nothing: each open trade's one-day bar
request was refused by Polygon (403), and a trade with no bar for the day is skipped. The refusals paged as a
"POLYGON DATA-API FAILURE".

**Change**: `_partial_exit_scan_due` returns `market_closed` on a non-trading day (`get_market_status`, which fails open
to "trading day"): one log line, no page. `collector.get_index_history` returns `[]` without a request when the range
holds no NYSE session (fails open to requesting). The 16:45 update still runs on a holiday and still skips each trade
for want of a bar, now without the page. Regular and half days are unchanged (29,892 session-day clock points compared).

**Deploy**: `execution` && `market-agent`, his OK pending; next exposure Fri 2027-01-01. **Tests**:
`tests/test_closed_day_polygon_1226.py`.

### 2026-11-30 — the before-the-close scan (`partial_exit_scan`) runs before the REAL close: 12:45 ET on a half day, 15:45 ET otherwise (BUG FIX in the job's TIMING — no exit rule, stall-cut rule, level, share count, target or safeguard changed; built on a branch, not deployed)

**Classification** (CHANGE_PROCESS): BUG FIX — restores the intended timing ("DURING market hours", #361). No
criterion or threshold moved, so no N≥10 backtest applies. **Single case:** TENB 1579 (breakout v1 PAPER).

**Trigger**: Fri 2026-11-27 was an NYSE half day (close 13:00 ET). The scan's only slot is 15:45 ET mon-fri with
no half-day handling, so it ran on a shut market: the breakout stall cut cancelled the stop and queued a market
sale that could not fill until Mon 11-30 09:30. The cut is meant to be taken at the close of the cut session.

**Change** (`scheduler.py`):
- The job acts only in the 15 minutes before today's real session close (`_partial_exit_scan_due`, close from
  `trading_calendar.session_close_time`). Regular day: 15:45:00–15:59:59 — the 15:45 slot and its whole 600 s
  misfire grace, unchanged.
- A second slot, `partial_exit_scan_early_close`, 12:45 ET mon-fri, same job, same 600 s grace
  (execution-owned). On a regular day it is a no-op; on a half day it is the day's run and the 15:45 slot
  stands down — one scan per session, before the close.
- A session that shuts at a time neither slot precedes (no scheduled NYSE early close is not 13:00) is paged
  through `notify_job_failure`, not skipped quietly.
- Calendar unreadable → `session_close_time` falls back to 16:00 → the 15:45 run goes ahead as before.

**Day 3-5 partial ladder on a half day** rides the same job, so it also moves to 12:45 on those days (it was
firing after the close there too — the `pending_replace` problem #361 moved it to avoid).

**Next half day**: Thu 2026-12-24. **Deploy**: `deploy.sh execution` first, then `deploy.sh market-agent`
(`scheduler.py` is shared; the jobs are execution-owned — same order as the 2026-10-28 entry).
⚠ The 12:45 slot sits inside the weekday 12:00–13:00 deploy window: an execution restart at 12:45–12:55 on a
half day would drop that day's only scan (the 15:45 slot stands down with a log line only).

**Tests**: `tests/test_partial_exit_scan_half_day.py` (real NYSE calendar for 2026-11-27, 2026-12-24 and a
regular day).

**Not fixed here — other jobs that still fire between 13:00 and 16:00 ET on a half day** (derived from what
`start_scheduler` really registers, fire times on 2026-12-24; none of them reads the real session close;
listed for his call):
- *Can place or change an order, NOT verified whether it does after a 13:00 close:*
  `track_position_extremes` (every 5 min to 15:55 — it runs the +2R profit-take poll `scan_profit_triggers`
  on the bars it just read); `breakout_v1_entry` (every minute, own window 09:35–15:55, trading-day check
  only: buys, and the 15:55 cancel of unfilled buys); `stop_coverage_repair_retry` (every 5 min, own window
  to 15:55: re-places stops); `stop_ack_timeout_watchdog` (every 30 s: fallback stop / sale — its refused-stop
  sale IS gated on the real close since 2026-11-21, `_regular_session_open_now`); `stuck_fill_watchdog`
  (every minute).
- *Pages only:* `position_coverage_check` (every 15 min, own window to 15:55) and
  `naked_position_pre_close_check` (15:55) — both run ~3 h after a 13:00 close, where an expired DAY stop
  reads as a gap until the 16:20 refresh.
- *Reads only:* `check_fills_1300/1400/1500`, `order_status_reconcile`, `stream_health_watchdog`,
  `sdk_pool_rollup`.

### 2026-11-21 — Follow-ups to the after-hours stop deferrals: a deferred RAISE is made at the 09:35 refresh, in the regular session; the evening "UNPROTECTED" pages name the reason (OPERATOR "Let's do it" 2026-11-21; BUG FIX — no stop level, share count, raise-only rule or safeguard changed; built, not deployed)

**Classification** (CHANGE_PROCESS): BUG FIX on the two entries below, approved by him today. No criteria or
threshold moved, so no N≥10 backtest applies.

**Trigger**: (a) a raise the broker refuses at 16:45 keeps the old stop resting (entry below, change B) and was
retried only by the next 16:45 run — which is itself after hours, so on a stock that keeps printing lower after the
close it could defer every evening and never be made. (b) the "Known, not changed" line of the #687 entry below:
the live 17:00 / 19:00 / 21:10 "UNPROTECTED" pages did not say why a deferred position has no stop.

**Change (a) — the 09:35 `morning_stop_refresh`** (`live_tracker._stop_refresh`, morning pass only, and only while
`order_manager._regular_session_open_now()` is True — the cron also fires on a market holiday). For each open trade
whose stop is live, it reads the trade's LATEST stop-move event of the last 5 days (`_deferred_stop_raises`: one
read of `stop_raise_deferred_extended_hours` against `stop_updated`, `stop_update_retry_succeeded`,
`breakeven_armed`, `partial_exit_breakeven_armed`, and a `breakout_pp_stop_to_fill_after_third` that moved). If
that latest event is the deferral, and the level RECORDED on it (`new_stop_price`, already written by the deferral;
nothing is recomputed) is still above both the row's stop and the price the broker shows on the live stop, it calls
`move_stop_price_only` to that level with the recorded `stop_source`. Raise-only is enforced again inside.
- **⚠ Stated plainly — in the regular session a refusal sells.** If the broker still refuses the raise as above
  the market at 09:35, the move follows today's in-session path: `update_stop` cancels the old stop, two refused
  placements, then #687 ruling (iii) — the shares are sold at market. That is exactly what a refused 16:45 raise did
  before 2026-11-21 (then against an after-hours price); it now happens at the open, against a regular-session
  price. No new rule: the level is the one the 16:45 job chose, the sale is the signed one.
- Outcomes are recorded on the pass's `stop_refresh_ran` row (`deferred_raise_retried`: ticker, from, target,
  stop source, outcome `raised` / `sold_at_market` / `not_raised_stop_resting` /
  `not_raised_covered_by_resting_exit` / `not_raised_no_stop`). A retry that leaves no stop is paged "No stop on X"
  like any position the refresh cannot protect. A failed log read skips the retry (`deferred_raise_read_error` on
  the row) and never the refresh.
- Not retried: at 16:20 (after hours); when a later stop move succeeded; when the stop is already at or above the
  recorded level; a deferral older than 5 days. The next 16:45 run still re-evaluates the trail as before.

**Change (b) — the coverage pages** (`scheduler._coverage_watch_job`, all three slots): each gap line is followed
by `Why: ` + the shared `stop_breach_deferred_note` wording when the trade's latest stop event in the last 8 hours
is `stop_breach_sale_deferred_extended_hours` or `stop_ack_deferred_extended_hours`
(`order_manager.stop_deferral_reasons`). A stop placed or adopted afterwards, or a sale, ends the deferral
(`stop_updated`, `stop_update_retry_succeeded`, `stop_coverage_repaired`, `stop_coverage_adopted`,
`stop_ack_timeout_remediated`, `breakeven_armed`, `partial_exit_breakeven_armed`, `stop_breach_market_sale`,
`stop_ack_breach_sold_at_market`); `stop_update_failed` / `naked_position_detected` do not (`update_stop` writes
them right after its own deferral row). The pages are NOT suppressed, their slots and cadence are unchanged, a gap
with no deferral reads byte-for-byte as before, and an unreadable log sends the page without the reason. A deferred
RAISE is never given as the reason — its old stop is resting.

**2026-11-28 (#730, refactor — NO behaviour change).** The two event lists above are no longer two hand-kept SQL
strings: both, their windows (8 hours / 5 days) and the one "newest row per trade decides" scan come from ONE
table, `order_manager._STOP_DEFERRAL_EVENTS`, read through `order_manager.pending_stop_deferrals(conn, kind)`
(`stop_deferral_reasons` and `_deferred_stop_raises` are thin wrappers over it). Membership is exactly as listed
above — to change which event ends a deferral, change that table (a deferral-semantics change: his sign-off), not
a reader. The "no stop resting, no sale queued" page has one builder (`order_manager.stop_deferred_page`) and the
"refused outside the regular session → audit row, no sale" check one function
(`order_manager._defer_breach_sale_outside_session`). Proof: `tests/test_730_stop_deferral_golden.py` (98
scenarios captured on the pre-refactor code — orders, audit rows, Telegram text, audit-log SQL — byte-identical
after) and `tests/test_730_stop_deferral_registry.py` (a new stop-writing audit event must be classified).

**(c) NOT changed — the breakout stop-to-the-fill at a third's fill** (`_breakout_pp_stop_to_fill_after_third`):
it still calls `update_stop` on a refused replace. It runs only when a third FILLS, in full, on the paper account,
and no order this system places is eligible to fill outside the regular session (no `extended_hours` order
anywhere in `broker/`, pinned by a test), so the after-hours rule could never act there. Routing it through
`move_stop_price_only` would also swap its `_mark_breakeven_armed` write and its own pages — not a clean change
for no effect.

**Reported, not changed**: the 21:10 page's closing line still says the 09:00 watchdog re-arms "at the ORIGINAL
stop, not the trailed one" — false since #728 (it goes at the trade's last stop).

**Evidence**: operator approval; no backtest (no threshold moved).

**Reversion-flag**: REFINEMENT of the two entries below (supersedes "It is not retried in the morning session" and
"whose wording does not name the reason").

**EXPECT (BASELINE: 0 `stop_refresh_ran` rows carrying `deferred_raise_retried`; 0 coverage pages with a `Why:`
line):** (a) the morning after a `stop_raise_deferred_extended_hours` row, the 09:35 `stop_refresh_ran` row
carries `deferred_raise_retried` for that trade, and either a `stop_updated` row (mechanism `price_only_replace`)
at the recorded level or a `stop_breach_market_sale` row with site `order_manager.update_stop` stamped inside
09:30–close ET. Unintended to watch for: a retry on a trade whose stop already moved (none expected — superseded).
(b) the evening after a `stop_breach_sale_deferred_extended_hours` row on a live position still without a stop,
the 17:00 / 19:00 / 21:10 page carries the `Why:` line. **WOULD-FAIL-IF:** (a) a deferral row is the trade's latest
stop-move event at 09:36 on a trading day, the recorded level is above its stop, and that morning's
`stop_refresh_ran` row has no `deferred_raise_retried` entry for it; (b) a `coverage_*` page for a trade whose
latest stop event is a deferral has no `Why:` line, or a slot that found a gap sent no page. **DONE-WHEN:** the
first deferred raise is seen retried at 09:35 and its outcome checked against the broker, and the first deferred
live position's evening page is read.

**Tests**: `tests/test_stop_deferral_followups_1121.py` (26: the real 16:45 deferral then the morning retry — one
price-only replace at the recorded level; still refused in session → the ruling (iii) sale; the newest of two
deferrals; no retry after hours, on a holiday, at 16:20, after a later move, or at/above the level by row or by
broker; a book with no deferral makes no broker write; unreadable log; a retry that leaves no stop is paged; the
real 16:20 refusal then each coverage slot's page with the reason; a gap with no deferral byte-identical; the
watchdog's deferral; a later placement ends it; a deferred raise is never the reason; another trade's row is not
borrowed; unreadable log still pages; the no-extended-hours-orders premise of (c)). Mutation-checked: each new
guard disabled → its tests fail. Deploy: `broker/` + `scheduler.py` → market-agent, then execution.

### 2026-11-21 — After hours: a DEAD queued sale's stop restore refused "above the market" queues NO new sale; a refused stop RAISE leaves the OLD stop resting (OPERATOR "ok and deploy" 2026-11-21; BUG FIX on the triggers of signed rules — no stop price, share count, target or safeguard changed; built, not deployed)

**Classification** (CHANGE_PROCESS): BUG FIX, the same class as the two 2026-11-21 entries below, each approved by
him today. No criteria or threshold moved, so no N≥10 backtest applies. (A) is single-incident (EVER 1427), flagged.

**Trigger (A)**: EVER paper trade 1427 still has the market sale the 16:05 after-hours refusal queued on 11-20 (order
76faeb36). He cancels it at the weekend. The cancel event reaches the stream's dead full-exit restore
(`trade_stream._handle_cancel_or_reject` §3, site `trade_stream.full_exit_cancel_restore`), which re-places the stop
at $28.68; the broker refuses it against the after-hours $27.50 — and ruling (3)'s direct sale there would queue the
same sale again. **Trigger (B)**: the "for him" line of the #728 entry below — at 16:45 (after hours) a raise the
broker refuses fell back to `update_stop`, which cancels the live stop first and, deferred, left none resting.

**Why the earlier text was wrong, not just incomplete** (this REVERSES part of the "NOT gated" bullet in the entry
below): it treated both of ruling (3)'s sites as "an exit rule had already decided to sell". That holds for a sale
that FAILED at 16:45 / 19:01 (decided moments ago). It does not hold for a queued sale that DIED later — cancelled
by him, expired, rejected: the decision to sell is exactly what was just withdrawn or lapsed, so the after-hours
refusal is again the only evidence of a breach, the case his 11-20 ruling excludes.

**Change (A) — the stream's dead full-exit restore** (inline first attempt AND its background held-shares retry,
`_restore_stop_after_dead_sale_in_background` → `order_manager._retry_restore_while_shares_held` with the stream's
opt-in `defer_breach_sale_outside_session_site`): refused as above the market while
`order_manager._regular_session_open_now()` is False → nothing sold; audit `stop_breach_sale_deferred_extended_hours`
with `site: trade_stream.full_exit_cancel_restore` (one shared writer, `_audit_stop_breach_sale_deferred`; the
background path also ends its `stop_restore_retry_ended` row with outcome `deferred_extended_hours`); page "Close
order CANCELLED, no stop resting, no sale queued" + the shared `stop_breach_deferred_note` wording. In the regular
session, and for any other refusal: unchanged (pages frozen by `tests/test_687_stream_restore_pages_frozen.py`).
- **NOT changed: `_restore_stop_after_failed_exit`** (the 16:45 close-below / 19:01 depth sale that failed). It shares
  the retry helper; without the opt-in argument that helper sells after hours exactly as before (tested).
- **The dead sale's own row is terminal before the restore runs** (the claim writes `cancelled` / `expired` /
  `rejected`, all in `PENDING_EXIT_TERMINAL_STATUSES`), so no later pass counts it as a pending exit:
  `get_pending_exit_qty`, the sync's `_pending_exit_reservation`, `_queued_full_exit_qty` (also needs the order live
  at the broker). The stop is then re-placed by the same passes as the entry below: 16:20 refresh, 21:00 sync, the
  09:00 watchdog, 09:35 refresh; the first in-session refusal still sells.

**Change (B) — `order_manager.move_stop_price_only`**: when the price-only replace is PROVABLY refused (old stop read
back live at its old price), the refusal is "above the market", and now is outside the regular session →
`update_stop` is NOT called. Nothing is cancelled, placed or sold; the old stop keeps resting; `stop_order_id` and
`stop_price` are untouched (the row still describes the resting stop); audit `stop_raise_deferred_extended_hours`
(new/old price, the broker's stop price, the old stop id, the error); returns False; no page (nothing is unprotected
and nothing waits on him). In the regular session: unchanged — `update_stop` → cancel, two refused placements →
ruling (iii)'s sale. Any other refused replace (held shares): unchanged, at any hour.
- **What retries the raise**: the next 16:45 run re-evaluates it from that day's close (the stop refresh skips a
  stop that is live). ~~It is not retried in the morning session.~~ **SUPERSEDED the same day (entry above): the
  09:35 `morning_stop_refresh` makes the recorded raise in the regular session; refused there, it sells.**
- **Not covered, reported to him**: when the replace is not attempted at all (the stop's share count is not the
  rest of the position, or the stop cannot be read) `update_stop` still cancels first, after hours too; and the
  breakout stop-to-the-fill at a third's fill (`finalize_partial_exit`) calls `update_stop` directly on a refused
  replace (fills happen in the regular session).

**Evidence**: operator approval on one incident (A) and on the open fork of #728 (B). No backtest: no threshold moved.

**Anticipated effect**: (A) EVER's weekend cancel leaves the position open with no sale queued; Monday's 09:00
watchdog / 09:35 refresh place the stop, or sell in the regular session if the price is still below it. (B) on an
evening the after-hours price is below a raised trail level, the position keeps its old stop instead of none.

**Reversion-flag**: (A) PARTIAL REVERSAL of the "NOT gated" bullet of the entry below (the stream site only);
(B) REFINEMENT of #728, resolving its open "for him" line.

**EXPECT (BASELINE: 0 `stop_raise_deferred_extended_hours` rows; 1 queued after-hours sale, EVER 76faeb36):**
(A) cancelling 76faeb36 outside the session writes `stop_breach_sale_deferred_extended_hours` with site
`trade_stream.full_exit_cancel_restore` and no new order — or, if the broker accepts the stop, a "Stop re-placed"
page. (B) a refused after-hours raise writes `stop_raise_deferred_extended_hours` and the old stop id is still live
at the broker. **WOULD-FAIL-IF:** (A) a new `stop_breach_market_sale` row for trade 1427 stamped outside 09:30–close
ET; (B) a `stop_update_started` row for the same trade and price right after a refused after-hours replace.
**DONE-WHEN:** (A) the EVER cancel is observed; (B) the first `stop_raise_deferred_extended_hours` row is checked
against the broker (old stop live).

**Tests**: `tests/test_stop_breach_extended_hours_1121.py` (+7: dead full-exit cancel after hours → no
`close_position`, the deferred row, the wording, the dead row terminal; in session the sale unchanged; another
refusal unchanged; the background retry after hours / in session; a later refresh re-places the stop; the shared
retry helper still sells without the opt-in) and `tests/test_stop_price_only_replace_728.py` (two tests rewritten to
the new contract, +2: refused raise after hours → no `cancel_order`, stop id and price unchanged, the new row;
a held-shares refusal after hours still falls back; the next pass completes the raise; in session unchanged).
Mutation-checked: with the three new checks disabled, 7 of the new tests fail. Deploy: `broker/` → market-agent,
then execution.

### 2026-11-21 — #728: a PRICE-ONLY stop move is ONE atomic price-only replace on the live stop, not cancel-then-place; the stop-ACK watchdog's fallback goes at the trade's LAST stop (BUG FIX + OPERATOR RULING 2026-11-20 (1) — no stop price, share count, raise-only rule, target or safeguard changed; built, not deployed)

**Classification** (CHANGE_PROCESS): BUG FIX in the MECHANISM of an already-signed rule (the trail / breakeven /
depth stop is raised to the same price, on the same share count, raise-only) plus his ruling (1) of 2026-11-20 on
the watchdog's fallback level — not a criteria or threshold change, so no N≥10 backtest applies.

**Trigger**: the 2026-11-18 advisor review of the CAKE 788 fix (entry of that date / `1f0b2286`): only the breakout
stop-to-fill and the on-partial breakeven used the atomic replace; the 16:45 job's four stop moves and the stop
refresh still went through `update_stop`, which CANCELS the old stop and then PLACES a new one. The broker can still
hold the cancelled stop's shares when the placement arrives.

**Evidence** (prod, 90 days to 11-18 — `scripts/probes/_advisor_1118/q.out`, `live.out`): 43 LIVE first-attempt
refusals (40310000, shares held by the cancelled stop; the 3-second retry recovered them) and 9 LIVE
`stop_update_failed` — no stop at all until the next pass (ABCL 08-21, AMLX 08-25..08-28, MRNA 08-31..09-02, OKTA
09-04).

**Change (A) — `order_manager.move_stop_price_only(trade_id, price, stop_source)`**, the one entry point
`live_tracker` now calls for every stop move (5 call sites: the 16:45 trail raise, the depth stop, the breakout
stop-to-the-fill on a later day and on the breakout day, and `_stop_refresh`; `live_tracker` no longer imports
`update_stop`):
- It reads the live stop and, when that stop is live, below the new price and sized to exactly the rest of the
  position (remaining − pending exits), sends ONE `alpaca.replace_order(stop_id, stop_price=…)` — the share count is
  not sent, so the broker never releases and re-takes the shares. The mechanism is `_replace_stop_price_only`, the
  2026-11-18 breakout helper generalised (`_breakout_pp_replace_stop_price` is now a thin wrapper over it; #545 /
  #548 pattern: read-back on a raised replace, ~3 s confirm-live, the unverified branch).
- **Confirmed live** → pointer + price written by `_mark_stop_replaced` (those two columns ONLY — it never sets
  `breakeven_active`, which the breakout writer does), the `mi_live_orders` row inserted, audit `stop_updated` with
  `mechanism: "price_only_replace"`. Silent, as a first-attempt `update_stop` success was.
- **`update_stop` — untouched — still runs, and its return comes back unchanged**, whenever nothing was changed at
  the broker: no stop pointer / the stop is not live (the re-protect after a dead stop — the stop refresh's ordinary
  case), the price is not a raise against the BROKER stop (its raise-only floor records the refusal, as before), the
  stop's share count is not the rest of the position (a share-count change needs cancel-place), or the broker
  PROVABLY refused the replace (it raised and the old stop read back live at its old price). A share-count
  mismatch, a refused replace and a failed read write `stop_price_replace_fallback` (why) first; the routine
  re-protect and a not-a-raise write nothing extra (`update_stop`'s own rows record them).
- **After an ACCEPTED replace `update_stop` is never called** (the old stop is consumed; a cancel-then-place could
  only double the stop or be refused). Successor not confirmed live in ~3 s, or the replace raised and the old stop
  no longer reads live at its old price → the pointer follows the broker where known, the PRICE IS WITHHELD (the
  books understating the stop is the safe side), audit `stop_price_replace_unconfirmed`, one page asking him to
  verify. Successor read back dead → pointer nulled, re-protected from broker truth at the unchanged row stop
  (`_ensure_stop_coverage`), paged. The entry point never raises (the 16:45 loop has no per-trade try).
- **#687 ruling (iii) is reached exactly as before** (site 3, `order_manager.update_stop`): a raise the broker
  refuses as "above the market" is a provably refused replace → `update_stop` → cancel, two refused placements →
  `_sell_at_market_for_refused_stop` — sold in the regular session, deferred outside it (the 2026-11-21 entry
  below). The sale is never called from the replace step: the old stop still holds the shares there.
  ✅ **DECIDED 2026-11-21 (his "ok", entry above): after hours the refused raise keeps the old stop resting —
  `update_stop` is not called.** As written before his ruling: ⚠ **For him (not decided here):** the 16:45 job runs after hours, so on that path the fallback cancels a stop
  that is still live and — deferred — leaves NO stop resting until the next pass, exactly as before #728. The
  replace now tells us the raise is refused BEFORE anything is cancelled, so keeping the old stop resting after
  hours is possible; that is a change to what ruling (iii) / the 11-20 ruling do and is his call.

**Change (B) — the stop-ACK watchdog** (`scheduler._stop_ack_timeout_watchdog_job`; his ruling (1), 2026-11-20:
*the fallback places at the trade's own LAST stop, not `orb_low`*): the fallback stop goes at the row's `stop_price`,
passed through `_apply_reprotect_floor(…, consult_dead_stop=True)` — never below the last level the broker held —
which is exactly how the coverage repair and the sync's orphan repair place (so all three re-protect at one level).
`orb_low` is used only when the row has no stop price; the audit rows carry `stop_target_source`
(`last_stop` / `last_stop+broker_floor` / `orb_low_no_last_stop`) and the page names which. Why it mattered: `orb_low`
is ABOVE a MAGNA53 `entry − 2R` stop (a tighter stop than the signed one) and far BELOW a trailed stop.

**Anticipated effect**: live `stop_update_retry_triggered` / `stop_update_failed` rows on a trail or breakeven move
stop appearing; `stop_updated` rows from the 16:45 job carry `mechanism: "price_only_replace"`. No stop level, share
count or exit decision changes.

**Known, to watch at the first live move**: the replace is sent at 16:45 ET (after hours). If the broker leaves the
successor in a not-yet-live status past the ~3 s check, the move is recorded as unconfirmed (page, price withheld)
rather than moved — the stop IS at the broker; the row understates it until a later pass.

**Reversion-flag**: REFINEMENT of 2026-11-18 (the same mechanism, extended from the breakout stop-to-fill to every
price-only move); (B) REFINEMENT of the 2026-05-17 watchdog entry in `safeguards.md` by his ruling.

**EXPECT (BASELINE, 90 d: 43 live first-attempt refusals, 9 live `stop_update_failed`):** the next live trail /
breakeven move writes `stop_updated` with `mechanism: "price_only_replace"` and no `stop_update_retry_triggered`
for it. **WOULD-FAIL-IF:** a live `stop_update_retry_triggered` on a price-only move (no
`stop_price_replace_fallback` row naming a share-count change or a refused replace before it).

**Tests**: `tests/test_stop_price_only_replace_728.py` (28: one per caller — no `cancel_order` / `place_stop_order`
on a price-only move; the dead-stop re-protect, a share-count change, not-a-raise and a refused replace still
`update_stop`; ruling (iii) sold in session / deferred outside it / from the 16:45 job; accepted-but-unconfirmed,
ambiguous and dead successors never cancel-then-place; the watchdog at the last stop, the broker floor, the
`orb_low` fallback named). The #687 convergence harness gained a real `replace_order`; its baseline was re-captured
(scenarios byte-identical) and four differences from main are pinned by name (s16 / s36 watchdog level, s27 the
16:45 raise, s35 one more read). Mutation-checked: with the replace disabled and the watchdog back on `orb_low`,
19 of the 28 fail. Deploy: `broker/` + `scheduler.py` → `deploy.sh market-agent && deploy.sh execution`.

### 2026-11-21 — #687 ruling (iii): a stop refused as "above the market" OUTSIDE the regular session does NOT sell (OPERATOR RULING 2026-11-20; BUG FIX on the rule's trigger — no stop price, share count, target or safeguard changed; built, not deployed)

**Classification** (CHANGE_PROCESS): BUG FIX on the trigger of a signed rule, by his ruling — not a criteria or
threshold change, so no N≥10 backtest applies. Single-incident (EVER 1427), flagged as such.

**Trigger**: EVER, paper trade 1427, Fri 2026-11-20. Its entry bracket's DAY stop leg expired at 16:00 ET. At 16:05
the position sync's orphan repair (site 2 below, 2026-10-03) re-placed the stop at $28.68; the broker refused it as
"stop price must be less than current price" against an AFTER-HOURS print of $27.50 — the regular close was $29.00
and the regular session never traded through the stop. Ruling (iii) queued a market sale for Monday's open (order
76faeb36). His ruling 2026-11-20 (PLAN.md #728, "so with rec" / "aligned"): *an after-hours / extended-session
"stop above market" refusal must not trigger the #687 market sale — leave it to the 16:20 post-close refresh / next
session.*

**Why the 2026-10-03 text was wrong, not just incomplete** (this REVERSES one bullet of that entry): its "After
hours" bullet said the sale queues for the next open at ruling (iii)'s sites and called that "the same property
ruling (3) has … Not a new decision". The two are not the same. At ruling (3)'s sites an EXIT RULE had already
decided to sell and the refusal only changes how. At ruling (iii)'s sites the refusal is the ONLY evidence of a
breach — and outside the regular session that evidence is one extended-hours print on thin volume, which a resting
stop would not have triggered on (a stop order triggers in the regular session only).

**Change** — one gate, inside `order_manager._sell_at_market_for_refused_stop`, so all six ruling (iii) sites have it:
- The refusal is still recognised by `_is_stop_above_market`. When it is, and now is NOT inside the regular session
  (`order_manager._regular_session_open_now`: a trading day, 09:30 ≤ now < the session close in ET — 16:00, 13:00 on
  a half day; a calendar failure degrades to the plain weekday 09:30–16:00 clock, never to "closed"), NOTHING is
  sold: audit `stop_breach_sale_deferred_extended_hours` (detail: trade, site, stop price, ET time, the broker's
  error) and the falsy marker `STOP_BREACH_SALE_DEFERRED` comes back.
- Inside the regular session: unchanged — sized, sold, paged and de-duped exactly as 2026-10-03.
- Any other refusal: unchanged, whatever the clock says.
- ✅ **CHANGED 2026-11-21 (his "ok", entry above): the stream's dead full-exit restore now defers outside the
  regular session too; `_restore_stop_after_failed_exit` stays ungated.** As written before:
- **NOT gated — ruling (3)'s two direct sites** (`_restore_stop_after_failed_exit`, the stream's dead full-exit
  restore — they call `_sell_free_shares_after_stop_breach` themselves): there an exit rule (the 16:45 close-below
  sale, the 19:01 depth sale) had already decided to sell, after hours by design; the refusal is not the trigger.
  ⚠ For him: those restores can therefore still queue a sale off an after-hours print. Not ruled on 11-20.

**What each site says on a deferral** (one shared wording, `stop_breach_deferred_note`: the stop could not be placed,
the price outside regular hours is below it, NO sale was queued, no stop is resting, when it is retried):
1. Coverage reconciler → `COVERAGE_FLAGGED`, reason `stop_breach_sale_deferred_extended_hours`, and NO
   `stop_coverage_breach` row (the position is not "through the stop").
2. Position sync orphan repair → a digest line "⏸ Orphaned position X …"; no "Failed to remediate" line and no
   `stop_ack_remediation_failed` row. The pointer stays NULL, so the next pass sees the orphan again.
3. `update_stop` → the pointer is nulled and `stop_update_failed` / `naked_position_detected` are written exactly as
   on any failed re-place (the position IS without a stop); the page reads "No stop resting, no sale queued" instead
   of "STOP FAILED — position NAKED"; returns `STOP_BREACH_SALE_DEFERRED` (falsy). The stop refresh records it under
   `no_stop_sale_deferred_extended_hours` and does not add its own "No stop on X" page.
4. Stop-ACK watchdog (cron from 09:00 ET, so 09:00–09:29 is pre-market) → audit `stop_ack_deferred_extended_hours`
   + one page, both deduped to one an hour. Deliberately NOT `stop_ack_remediation_failed`: that row is in the
   once-per-day dedup set and would stand the watchdog down for the session. It retries every 30 seconds.
5. Stream partial-exit restore → "Partial exit CANCELED, no stop resting, no sale queued"; the pointer keeps naming
   the cancelled stop, so the sync's orphan repair picks it up.
6. OCO-cancel handler → inherits site 1's line.

**What re-places the stop afterwards** (traced, all existing jobs — nothing new was scheduled):
- 16:20 ET `post_close_stop_refresh` (`live_tracker._stop_refresh` → `update_stop`), both accounts.
- 17:00 / 19:00 ET coverage slots (`scheduler._coverage_watch_job` → `_ensure_stop_coverage`), LIVE account only.
- 21:00 ET `sync_positions` (orphan repair + coverage pass), both accounts.
- Next session 09:00–09:29 ET the stop-ACK watchdog, every 30 s (at the trade's last stop since #728, the entry
  above; it placed at the entry's `orb_low` before).
- Each places the stop at the trade's own stop price (`_apply_reprotect_floor`: never below the last level the
  broker held) as soon as the extended-hours price is back above it. A refused 16:45 TRAIL RAISE never moved
  `stop_price` (only a placed stop writes it), so the later passes re-place at the OLD level and the next 16:45 run
  re-evaluates the raise. (Since the 2026-11-21 entry above, a raise refused after hours no longer cancels the old
  stop at all, so there is nothing for these passes to re-place.)
- **The first in-session act, if it is still refused:** the watchdog's 09:30:00 tick (site 4), then 09:35
  `morning_stop_refresh` → `_stop_refresh` → `update_stop` (site 3) → the ruling (iii) sale, in the regular session.
  The signed rule still acts; it only waits for a regular-session price.

**Known, not changed here** (reported to him): a deferred position pages about once per pass through the evening
(16:05 digest, 16:20, and on the live account 17:00 / 19:00 / 21:10 "UNPROTECTED" pages whose wording does not name
the reason; 21:00 digest), and it has no resting stop through extended hours until a pass succeeds.
✅ **CHANGED 2026-11-21 (follow-up entry at the top): those three pages now name the reason; still sent, same slots.**

**Evidence**: operator ruling on one incident (single-case). No backtest: no threshold moved.

**Anticipated effect**: rare. A `stop_breach_market_sale` row from a ruling (iii) site can no longer be stamped
outside the regular session. On the evenings it would have been, the position keeps its shares and the stop is
re-placed by the next pass that the broker accepts.

**Reversion-flag**: PARTIAL REVERSAL of 2026-10-03's "After hours" bullet (see above); the rest of that entry stands.

**EXPECT (BASELINE: 1 after-hours ruling (iii) sale, EVER 11-20 16:05 ET):** the next extended-hours "above the
market" refusal writes `stop_breach_sale_deferred_extended_hours` and no order. **WOULD-FAIL-IF:** a
`stop_breach_market_sale` row whose `site` is not `…failed_exit…` (and, until the 2026-11-21 entry above deploys,
not `trade_stream.full_exit_cancel_restore`), created outside 09:30–close ET on a trading day, after the deploy.

**Tests**: `tests/test_stop_breach_extended_hours_1121.py` (28: the clock edges incl. the half day and an unreadable
calendar; per site — sync orphan, reconciler, `update_stop` / the refresh, watchdog, partial restore — after hours no
sale + the deferred row + the wording, in-session the sale unchanged, any other refusal unchanged; the next
session's 09:35 refresh still sells; ruling (3)'s failed 16:45 sale still sells after hours). The #687 harness
runs every existing scenario in-session (`World.regular_session`, default True). Mutation-checked: with the gate
disabled the 9 after-hours tests fail. Deploy: `broker/` + `scheduler.py` → market-agent, then execution.

**EVER itself** (his call, not this change): cancel order 76faeb36 and put the $28.68 stop back before Mon 09:30 ET.

### 2026-11-18 — the +2R poll records a third that is ALREADY RESTING as `profit_trigger_resting`, not `profit_trigger_failed` (BUG FIX in the record only — no order, price, share count, target or trigger changed; built, not deployed)

- **Incident (paper, CAKE trade 788, 09:45:01 ET; `scripts/probes/_pt_fail_1118/t.out`):** the third's limit had been resting since
  09:40. `partial_taken` stays false until it fills, so the next 5-minute poll re-selected the trade, `execute_partial_exit` stopped at
  its dedup guard (`partial_exit_aborted`, `stage=dedup_pending_exit` — designed), and `scan_profit_triggers` wrote
  `profit_trigger_failed`, which the nightly `%_failed%` sweep pages on. Nothing had failed.
- **Fix:** before the (unchanged) `execute_partial_exit` call the poll reads the trade's non-terminal partial/full exit order
  (`_pending_exit_order_for` — the dedup guard's own query, `PENDING_EXIT_TERMINAL_STATUSES`). When the call returns False AND that
  order exists the row is `profit_trigger_resting` (detail adds `pending_order_id`, `pending_purpose`; result action
  `partial_resting`). A failed read keeps `profit_trigger_failed` (the louder label); a placement that went out is still
  `profit_trigger_fired`. `_profit_trigger_already_announced` counts the new row, so the Telegram stays once per trade.
- **Reversion-flag:** NEW. **Status:** deployed 2026-11-18 23:10 ET (`1f0b2286`, market-agent + execution); verify-live on the next resting partial (#717). **Evidence:** single incident (CAKE 788) — a label fix, no rule
  touched.
- **Same incident, the stop move after the third:** owner `docs/setups/consolidation_breakout.md` change log 2026-11-18.
- **Tests:** `tests/test_breakout_stop_to_fill_replace_1118.py`.
- **EXPECT (BASELINE: 1 false `profit_trigger_failed`, CAKE 11-18):** a trade with a resting third writes `profit_trigger_resting`
  each poll until it fills and no `profit_trigger_failed`. **WOULD-FAIL-IF:** a `profit_trigger_failed` row within 5 minutes after a
  `partial_exit_aborted` `dedup_pending_exit` row for the same trade; or a second "Profit target hit" Telegram for one trade.

### 2026-10-28 — the trailing line governs only after the trade was ABOVE it (OPERATOR-SIGNED "clear + fix + read" 2026-10-28, on live CLS; BUILT, DEPLOYED 2026-10-29 12:00-12:06 ET, VERIFIED LIVE 10-29 16:45 ET (status corrected 2026-10-30 at the #687 close) — deploy Thu 10-29 12:00 ET: `deploy.sh execution` FIRST, then `deploy.sh market-agent`)

- **Trigger (his words):** *"I think this is a bug, cls has always been under 10ma, never above when we entered, and we just set
  breakeven stop at 272, so this is wrong"* — on the 16:45 ET page *"CLS closed below its trailing line ($299.80 < $330.52)"*.
  Read from prod (`scripts/probes/_cls_1028/q1.out`): trade 429, live, entered 2026-10-27 at $272.005, 2 shares, hard stop
  $250.26, resting stop $272 (breakeven armed), `exit_rule='depth'`, marked for the 19:01 opening-auction sale on its FIRST close.
  Its bars (`bars.out`, through the app): every close from 10-09 to 10-28 under its 10/20-day line — entry day $276.54 vs $329.36,
  10-28 $299.80 vs $326.28.
- **The defect (a BUG FIX, not a criteria change):** since #548 the line is the stock's REAL 10/20-day from day one, which is right for
  a stock bought above its averages (the EP norm) and wrong for one bought below them: a "trailing" line above the price sells on the
  first close whatever the trade does. §B4 (*"Trail your stop with the 10- or 20-day moving average… Exit on first daily close below the
  active MA"*) presumes the price above the line.
- **What changed:** `exit_logic.apply_daily_exit_step(trail_arm_on_close_above=True, entry_day_close=…)` — the line governs only once
  the trade is ARMED (`_trail_armed`): bought at or above the line it entered under (the line on the closes before the entry day), OR
  the entry day closed at or above its own line, OR a held day — today included — closed at or above that day's line. A close at or
  above the line is never an exit, so counting today only lets the line raise the stop the evening the stock reclaims it. Until armed,
  the effective stop is the hard stop and the breakeven floor alone (the depth rule's resting stop rests on that floor; `update_stop`
  is raise-only, so nothing is lowered). **A trade bought above its line is exactly as before** (armed from the fill; the review's
  53,745 constructed steps: 0 differences). **No prior closes (the history fetch failed) → arming skipped**, so the documented
  pre-#548 fallback stays byte-identical. Default False = byte-identical for every non-live caller. The live tracker passes it on all
  three calls (the 16:45 pass twice, the 3:45 partial pass) and loads `entry_day_close` (its history window now reaches the entry day;
  that bar is split off, so the line and ADR20 read exactly the closes they read before). It runs on BOTH books (live and paper rows,
  including `magna53_smallcap`) — they share the tracker.
- **Tonight's action (his OK, prod write, 2026-10-28 ~17:30 ET):** trade 429's `depth_sell_pending_on` cleared (one row,
  `scripts/probes/_cls_1028/clear.out`); the $272 stop stayed on.
- **DEPLOY (the review's high finding — the jobs are execution-owned):** `live_position_update` (16:45) and `partial_exit_scan`
  (15:45) run on apollo-execution (`scheduler.EXECUTION_OWNED_JOB_IDS`). Order: `bash scripts/deploy.sh execution`, poll the box, then
  `bash scripts/deploy.sh market-agent` (the 10-27 simplify `7e44b589` rides along, behaviour-neutral). Before 16:45 ET, the check a stale
  container cannot pass: `docker exec apollo-execution python -c "import inspect; from agents.market_intelligence.broker import
  live_tracker as l; print(inspect.getsource(l).count('trail_arm_on_close_above=True'))"` must print 3. **If the deploy misses the noon
  window**, the fallback is HIS call (live trade state): repeat the one-row clear between 16:45 and 19:01 ET, or an operator-only
  `APOLLO_DEPLOY_ANYTIME=1` deploy before 16:45.
- **EXPECT (written before the deploy; BASELINE = today: CLS marked on its first close; every bought-above trade unaffected):**
  (a) Thu 16:45 ET: CLS is NOT marked while unarmed, and its stop stays at $272 (no `depth_close_below_line` row for trade 429); if it
  closes at or above its line it is armed that evening and its stop may rise (depth: one ADR20 under the line); (b) every open trade bought
  ABOVE its line: armed from the fill, its 16:45 log line shows the same `sma` line value and the same decision as before; (c) unintended:
  a trade that never closes above its line rests on its hard / breakeven stop for its whole life.
- **DONE-WHEN:** CLS's next 16:45 pass reads as (a) AND one bought-above trade's next 16:45 log line shows a non-zero line and the same
  decision the old code would take.
- **WOULD-FAIL-IF:** a `depth_close_below_line` (or a same-day trail full exit) on trade 429 while unarmed; any bought-above trade holding
  through a close below its line; the running container printing 0 for the check above.
- **VERIFY-LIVE:** after Thursday's 16:45 ET pass, trade 429's row (`depth_sell_pending_on` NULL, `stop_price` ≥ 272) and the pass's log
  line for CLS.
- **Known divergence (recorded 10-28; CLOSED 2026-11-01, the #482 weekend follow-up):** the #482 recorder's arms (`live_fill_counterfactuals.py`,
  freeze-hashed), the book arms and `scripts/ep_replay.py` called the ladder without the flag, so from the deploy they differed from live on
  trades bought below their line. **Now:** every replay passes the flag on every SESSION on/after `exit_logic.TRAIL_ARM_LIVE_FROM =
  2026-10-29` (the first close the live code decided with it — the 16:45 ET pass after the 12:00-12:06 ET deploy; the 10-28 close was decided
  by the old code) and adds nothing before it, so a walk whose sessions precede the switch is byte-identical (the #705 frozen reads walk
  2016-2022). A per-SESSION boundary, because live applied the fix to every open trade from the pass it shipped in (CLS, bought 10-27).
  `entry_day_close` is split off the same daily read the line uses, as `_load_exit_state` does. Every sma-line arm gets it (the harvest arms
  are "the live ladder minus ONE element", like `trail_prior_closes`); the two trail_* lines never had the rule. **The date is deliberately
  NOT a `*_DATE` in `rule_eras`** — this entry classifies the change as a BUG FIX, and a rule_eras date is read as an exit-ERA switch that
  re-anchors the #482 gated read (#631's `*_DATE` scan) — the `ep_replay.PARTIAL_MIN_ONE_SHARE_FROM` precedent. The one honest fidelity
  delta: trade 429 (CLS) — the walk sells on the 10-28 close as the code did; live held because of the hand clear above, so `live_actual`
  ≠ `live_replay` on that row and that is correct. Walks settled on the 10-29 and 10-30 nights (before this shipped) that crossed the
  switch on a below-line buy were walked without the flag — write-once, not rewritten; the live_actual-vs-live_replay pair is the
  check. The three replay LANES (`stack_walk_inputs`: gap_near_miss / sustain_reject / lowcap) still walk without it — a named
  follow-up on the #482 line, not touched here (the frozen cb runner calls that function). Tests:
  `tests/test_482_trail_arming_era_switch.py` (11). Owner of the recorder change: magna53_ep.md 2026-11-01.
- **For HIS call, separate (it moves live stop values):** the live 10/20-day line itself has excluded the entry day's own close since
  #548 (the window ends the day before entry; the comment that it "arrives through running_closes" is wrong) — CLS's line read $330.52
  where the true 10/20-day is $326.28. Including it changes the line on every open trade.
- **Reversion:** pass `trail_arm_on_close_above=False` at the three live calls — no data to migrate.
- Tests: `tests/test_trail_arming_on_close_above.py` (9: the CLS shape, armed-then-below still sells, unarmed across days, today's
  reclaim arms today, the entry-day close arms, bought-above exactly as before, no-history fallback byte-identical, default off + other
  modes refuse, the live call population incl. attribute calls); the exit / trail / live-tracker suites pass.

### 2026-10-14 — #687: the shares a PART-FILLED dead full-exit sale sold are BOOKED as one exits leg + P&L; `remaining_shares` is NEVER written (BOOKKEEPING ONLY — rule unchanged; no exit rule, stop level, target, size or safeguard threshold changed; BUILT, DEPLOYED (status corrected 2026-10-30 at the #687 close: shipped 2026-10-14))

**Trigger**: prod paper trade 421 (KO), 2026-10-13. A planned full-exit sale (3 sh, `purpose='full_exit'`) part-filled
1 sh @ $90.36 at the open and the other 2 EXPIRED at 09:31:30. `trade_stream._handle_cancel_or_reject` §3's full-exit
branch correctly re-placed a stop sized from the BROKER (2 sh), but the 1 sold share was never recorded: no `exits[]`
leg, no realised P&L (`remaining_shares` stayed 3 until sync healed it toward the broker). The cancelled PARTIAL-exit
branch has committed its fill since #566; the full-exit branch had no mirror.

**The change**: at a dead full-exit sale (`expired` / `cancelled` / `rejected`) with `filled_qty > 0` AND a fill
price, a background task (`trade_stream._book_dead_full_exit_sale`, scheduled as the FIRST statement of the branch,
before any await) calls `order_manager.book_dead_full_exit_leg` under the per-trade #151 lock. It appends ONE leg
`{time, price, reason, shares, pnl, order_id, attempt, source: 'dead_order:<event>'}` to `exits[]` (reason = the
sale's own `exit_reason`, else `exit`; never `stop_hit` — that would count as a prior attempt — and never
`partial_profit` — that infers `partial_taken`) and sets `total_pnl` = the sum of the legs' pnl (recomputed, never
added). Idempotent per `order_id`: a duplicate delivery, or a late 'fill' of the same order into
`finalize_full_exit`, finds the leg and writes nothing. Outcomes: `full_exit_dead_fill_booked` + one page (the sold
shares, price, P&L — "now in the books"); `full_exit_dead_fill_duplicate` (no page); `…_booking_error` /
`…_unpriced_error` (audit `_error` row, picked up by the nightly sweep) + a page telling him to fix the trade by hand.
No page when nothing sold.

**What it WRITES**: `mi_live_trades.exits` and `.total_pnl` of ONE row (`WHERE id AND account_mode`), plus new-named
`mi_audit_log` rows and one Telegram page. **What it NEVER writes**: `remaining_shares`, `status`, `closed_at`,
`stop_price`, `stop_order_id`, `partial_taken`, `breakeven_active` — enforced by `scripts/audit_column_writes.py`
(`_book_dead_full_exit_leg_locked` is allow-listed under `exits` and `total_pnl` ONLY; deploy step `[5c]` fails the build
if it ever writes another column). It places, cancels and resizes NO order. The stop-restore code path is
UNCHANGED (the diff to `trade_stream.py` is additions only; inside the branch, ONE added line). Sync
(`_sync_positions_for_mode`, 16:05 / 21:00 and `/sync`) keeps healing the share count exactly as before.

**Why the first design was parked, and replaced**: the first design (parked branch `worktree-wf_a8a2e5e1-5d6-1`, last
commit `c5bf1dfa` — never merged) LOWERED `remaining_shares` at booking time. The stop restore's database fallback
reads `remaining_shares` (`remaining − pending exits`), so a lowered count persisted into a duplicate delivery, a
later sync, a stale pending row, and the restore protected FEWER shares than today's code — five Opus review rounds
each found a new such case (the last: a duplicate delivery after a sync left NO stop). The lesson: correct only
fields the safety path does not read. Every reader of `exits` / `total_pnl` was enumerated for this design; none of
the restore's inputs (`remaining_shares`, `stop_price`, `stop_order_id`, `signal_type`, `dead_stop_*`, `mi_live_orders`
pending rows, the broker) is among them. The booking runs BESIDE the restore, never in front of it (the trade lock
is blocking with no timeout, #621).

**Safeguards (existing rulings applied, not changed)**: a booked losing leg counts toward the 2% daily-loss gate the
moment it is booked (`docs/setups/safeguards.md`, #687 ruling (1) 2026-10-01 / (iv) 2026-10-02: a sale that sells part
of a position at a loss counts AT ONCE, once) and toward the circuit-breaker outcomes (2026-08-05: realised partial
sales count). These are the same dollars `finalize_full_exit` counts when the same sale fills completely; base simply
missed them. Visible effect: a real loss booked at 09:31 can block a later entry in the 09:31–09:45 window where base
let it through.

**Anticipated effect (EXPECT)**: the first part-filled dead full-exit sale writes exactly ONE leg (source
`dead_order:*`) at the broker price, one `full_exit_dead_fill_booked` row and one 📤 page. Stop size, restore page,
`remaining_shares`, `status` and the pointer stay exactly as base (the count heals at the 16:05 sync). **WOULD-FAIL-IF**:
two legs for one `order_id`, any column other than exits / total_pnl written, or a stop size that differs from a
booking-stubbed run. **DONE-WHEN**: the equivalence matrix is green AND the first real event shows one leg
(event-gated).

**Residuals (known, identical to or visible beside today's code)**: (1) if the REST of the position exits (the
restored stop fills) before the 16:05 sync heals the count, the row stays OPEN with phantom shares (`remaining_shares`
3 → 1), pointer NULL, legs + total P&L correct; 16:05 pages "Books vs broker" — same as base. (2) The 16:45
`inferred_close` then books `filled_qty = remaining_shares` under a synthetic id, so `order_id` idempotency does not
apply: on a later 16:45 with the bar low at or below the hard stop those phantom shares are booked AGAIN at the
hard-stop price. Base writes the same phantom leg silently at a wrong price; with the real leg present the legs add up
to more than `entry_shares`, so `audit_invariants.check_exit_share_sum` (L1) now PAGES it. The clean fix — sync closes a
row the broker shows flat once its legs already account for every entered share — changes WHEN a row closes, which
#597 treats as THE LINE: his call if ever proposed; NOT part of this build. (3) A stream event lost entirely books
nothing (same as base; `reconcile_order_states` books nothing, #123). (4) A leg landing after `sell_discipline`'s
once-written realised-R record leaves that record stale (same residual class as the phantom shares). (5) LOCK HOLD (advisor 10-13): the booking task holds
the per-trade #151 lock for its two inner reads/writes, each pool acquire bounded at 5 s (`_REPROTECT_DB_TIMEOUT`), so a
stop FILL on the same trade (`trade_stream._process_stop_fill`, the only stream path taking that lock) can wait behind it
for up to ~10 s plus the SELECT/UPDATE. The stop RESTORE never waits: it takes no blocking lock (verified 10-13 by reading
`_apply_reprotect_floor`, `_broker_free_qty_for_restore`, `_retry_restore_while_shares_held`). The lock's OWN acquire
(`_trade_advisory_lock`, `pool.acquire()`) stays unbounded — pre-existing, the #621 ruling.

**Tests**: `tests/test_687_dead_sale_pnl_leg.py` (KO world; the booking-stubbed-vs-real equivalence matrix over
worlds × deliveries × restore-read modes; duplicate delivery; nothing sold / no price; closed row; the double-count
paths — later stop fill, sync heal then stop fill, `_resolve_position_gone`, `check_exit_share_sum`; the SET-clause
and column-write gate; daily-loss gate counts the leg). The convergence harness is NOT edited.

### 2026-10-11 — #687 / #482 flip-day duty: the replay walkers model the DEPTH exit, and era E is stamped from the ROW (or the toggle), never from a hand-typed date (ANALYSIS / REPLAY CODE ONLY — no live order, entry, exit, stop, target or size path touched; BUILT on branch `wk1011/depth-era-replays`, NOT DEPLOYED)

**Trigger**: the flip-day duty this file's 2026-10-01 entry left open (*"add the exit-era boundary to
`rule_eras.py` for depth-stamped trades so the #482 recorder and era-scoped reviews stamp the new rule"*),
due before his Monday 2026-10-12 noon-ET switch. Until now NO replay or counterfactual walker modelled the
depth exit: `live_fill_counterfactuals` (the #482 recorder), `lowcap_lane_replay`, `gap_near_miss_replay`
and `sustain_reject_replay` all priced the bracket from `rule_eras.exit_rules_as_of(date)`, none read
`mi_live_trades.exit_rule`, and `rule_eras` had no depth era — so from the first stamped trade every
comparison against actual would have been era-mixed (the check-the-rule-era failure).

**What changed (replay / analysis code; the live path is untouched and pinned so by the recorder's own
import test):**
- **`rule_eras.py` — era E, ROW-STAMPED.** `exit_era_label(d, signal_type, exit_rule)` /
  `exit_rules_as_of(d, signal_type, exit_rule)`: `exit_rule='depth'` → `era_e` and three extra fields
  (`exit_rule`, `stop_rest='one_adr20_under_line'`, `close_below_sale='next_open'`); `None` or omitted →
  byte-identical to before (the #631 dict pin still holds). The depth rule is the first exit switch that is
  NOT a function of the date — a runtime toggle read once per trade at entry — so a REAL trade's era comes
  from its own row and a date never overrides it (a trade entered before Monday's noon flip, or one whose
  stamp failed closed, stays era D). `DEPTH_EXIT_RULE` / `DEPTH_EXIT_SIGNAL_TYPES` mirror
  `order_manager.DEPTH_EXIT_RULE` / `_DEPTH_EXIT_STRATEGIES` (pinned equal; `rule_eras` may not import the
  broker). `first_acting_session_after(T)`: a flip at/after 09:30 ET stamps nothing until the next
  session's ORB (the ADMISSION_SWITCHES convention) — his Monday-noon switch → **first acting session Tue
  2026-10-13**; the trading calendar is injected, Labor-Day-class holidays skip correctly.
- **The ONE shared walker (`live_fill_counterfactuals.walk_arm(depth_exit=True, depth_adr20_pct=…)`)**
  walks the depth exit with the SAME two pure functions the 16:45 job calls — `exit_logic.depth_stop_price`
  for the resting stop (one ADR20 under today's line, ratcheted like the broker's raise-only `update_stop`)
  and `exit_logic.adr20_pct_from_bars` for the ADR (the same ≤20 pre-entry sessions; live reads 40 calendar
  days of bars, the recorder 60, both take the last 20) — so a replay cannot diverge from live. A close
  below the line (the ladder's unchanged `sma_trail_stop`) books the sale at the NEXT session's open
  (`exits[-1].fill = 'next_open'`, `exit_session` = that session), `pending` until that bar is stored,
  never settled at the close, never leapt; a sale decided on the last horizon session is written `horizon`
  with the mark and the reason says so. Day 0 is unchanged (the 16:45 job skips the alert day). The +3R
  breakeven arm still floors the stop at entry (raise-only). No ADR20 → the hard/breakeven floor, as live.
  Default off = byte-identical. Only the live ladder on the SMA line hosts it (ValueError otherwise).
- **The #482 recorder — the ROW decides.** `get_counterfactual_fills` now selects `t.exit_rule`
  (`db.py`, a SELECT column); `_record_one_fill` stamps `exit_era_label(alert_date, sig, row.exit_rule)` and,
  on a depth row, walks depth on every follows-live arm on the live SMA line (`live_replay` and the four
  `stop_*` arms — "the live ladder" IS depth for that row). The two `trail_*` arms keep resting ON their own
  line (the depth rule is defined on the SMA line; one ADR under a swing low or a character MA is a
  hypothesis nobody studied) and the four fixed harvest arms keep their declared rule.
- **The three lanes — the TOGGLE decides, read once per run.** Each runner calls
  `lfc.load_lane_exit_rule(conn, strategy_id, run_date)` on its own connection (the two bulk readers the
  nightly drift check uses): `'depth'` iff the `magna53_depth_exit` row for the account mode the strategy
  trades in (its `mi_strategies` phase → `resolve_account_mode_for_strategy`, never a typed `'live'`) is on
  AND `run_date` ≥ the flip's first acting session; else today's rule. The gap-near-miss and sustain-reject
  lanes and the low-cap SHADOW lane price MAGNA53's bracket → MAGNA53's row; the low-cap PAPER lane reads
  `magna53_smallcap`'s (its real rows are stamped from the PAPER row). `replay_exit_era` / `replay_exit_rules`
  store it exactly as today's era is stored; the run's `_recorded` audit summary names the evidence
  (`exit rule: magna53_depth_exit[live] on since 2026-10-13 — depth`, or why not). Unreadable → today's
  rule for that run, said so in the summary.
- **The dated record + the mechanical nag.** `rule_eras.DEPTH_EXIT_LIVE_DATE: date | None = None` is the
  ONE hand-set date, for the readers that hold neither a row nor a toggle (the weekly review's era counts
  and `split_current_vs_older`, `exit_era_start('era_e')`, `EXIT_SWITCHES` / `rule_switches_since`, the
  #482 gated review's SQL literal). It is set AFTER his switch, on the first acting session itself —
  **TUESDAY 2026-10-13, not Monday** (never guessed today; the #631 pin asserts the pinned era equals TODAY's
  era, so a Monday commit is red by construction) — and the readers that run inside `apollo-market` (the
  nightly drift check, `sell_discipline`'s `cf_era`, the weekly review) see it only after a `market-agent`
  deploy: `scripts/live_rules.py` drift rule `depth-era-unpinned` (`scan_depth_era_pin`) reports DRIFT at every
  session open and in the nightly drift check from the flip until the constant equals the toggle's first
  acting session, and again if the constant is set while the toggle is off. `test_exit_counterfactual_consolidation_631` reads every
  `*_DATE` in `rule_eras`, so setting the constant turns the ONE read's era literal RED until the YAML moves
  with it — by design.

**Byte-identity, proven on prod's own rows** (`scripts/probes/_wk1011_depth_era/before_after_replay.py` →
`before_after_replay.out`): origin/main's recorder vs this branch's on the SAME captured inputs (the 15 live
MAGNA53 fills since 2026-08-16, 5,845 day-0 minute bars, 4,287 daily rows, the overrides; read once,
`q2_replay_inputs.out`) — **144 (trade, arm) rows × 54 fields, 0 differences**; `rule_eras` origin/main vs
branch swept 2026-07-01..2026-12-31 × 5 signal types — 0 differences. Prod state at the capture
(`q1_state.out`, 2026-10-11): no `magna53_depth_exit` row in either mode, 0 stamped rows, KOD / PENG / HUM
open on today's rule.

**Deliberate deviation (stated):** the next-open sale fills at the DAILY bar's open; live's opening-auction
order fills at the official open, a paper DAY market order ~09:31–09:32 — `live_replay` mirrors the live
book. **Second stated deviation (review 2026-10-11, pre-existing on both paths):** the walk's resting-stop
ratchet raises on ANY higher stop, while live moves the broker's stop only when the new one is MORE than
1 cent above the current one (`live_tracker`: `depth_stop > current_stop + 0.01`) — a 1-cent raise is applied
in the replay and skipped live (1 of 5,000 random tapes differed, stop_hit 26.19 vs 26.18; 0 of 10,000 with
live's threshold removed). Left alone: it would change the non-depth path too and break the byte-identity proof
below; a later change may add the threshold to both paths together.
**Not covered here (a follow-up, not a defect of the walkers):** `system_review`'s per-trade era
fetch (`db.get_setup_era_trades`) does not select `exit_rule`, so its era counts use the dated record — an
unstamped post-flip MAGNA53 trade (stamp failed closed) would be counted era E there once the constant is
set; the recorder and the lanes are unaffected.

**Tests**: `tests/test_depth_era_replays.py` (23; 22 RED on origin/main, the unstamped CONTROL green there by design — the row-stamped label,
the dated-record fallback, the first acting session incl. the Labor-Day skip, the depth walk's resting stop
= `depth_stop_price` to the cent, the next-open sale / pending / horizon edge, the +3R floor, no-ADR floor,
default-off byte-identity, the recorder's arm selection, the lanes' toggle rule and once-per-run read — and
its fall-back to today's rule on a row of an unexpected shape (review fix: RED on the first commit with a
KeyError) — the live_rules drift rule). The two label/stack tests set or bypass the dated record themselves
(`monkeypatch` / an explicit `None`) so they stay green on and after flip day, and
`test_weekly_review_report_layout` derives its rule-change count from the switch tables. The existing 96 recorder/era tests and 191 lane/depth tests pass unchanged except
four runner-test fakes that now accept the `exit_rule` keyword and the recorder's source pin, which now
also requires the row's `exit_rule` at the stamp site.

**Deploy**: `market-agent` (the recorder, the lanes, `rule_eras`, the drift check run there) **then
`execution`** — `db.py` is on `scripts/exec_loaded_modules.txt` (the added SELECT column), so the
scope-drift guard demands the second step (the #482 precedent); execution's behaviour is unchanged. **A
second, later deploy: the Tuesday constant commit (below) needs `bash scripts/deploy.sh market-agent` only —
`rule_eras.py` is not on `scripts/exec_loaded_modules.txt` — in the Tue 12:00–13:00 ET window (fallback
21:15–22:15 ET).**

**EXPECT (written BEFORE the deploy; BASELINE 2026-10-11 = `q1_state.out`: 144 recorder rows, era_c 83 /
era_d 61, 0 era_e; lane rows era_c / era_d only; 0 stamped trades; no toggle row):** nothing changes until
he sets the rows Monday noon ET. After the FIRST stamped MAGNA53 fill (Tue 2026-10-13 ORB at the earliest)
and its first settled night: its 12 recorder rows carry `exit_era='era_e'`, `exit_rules->>'exit_rule' =
'depth'`; its `live_replay` / `stop_*` legs on a close-below carry `"fill": "next_open"` and an
`exit_session` one past the decision session, while `live_actual` closes on the next-open fill the broker
reports (the fidelity pair agrees on R within the existing 0.25R gate); the three lanes' rows written from
the Tue 2026-10-13 run on carry `replay_exit_era='era_e'`, and the `_recorded` audit summary of a run that
processed AT LEAST ONE candidate ends `exit rule: magna53_depth_exit[live] on since 2026-10-13 — depth`
(paper lane: `[paper]`; a night with no candidates ends `exit rule not read (no candidates)` — the toggle is
read only when there is something to walk, so that line is NOT a failure; the paper lane had 0 rows at
baseline and fills ~1 a month, so it will read that way for weeks). Unintended, to watch:
`live_rules --drift-only` reads one `depth-era-unpinned` DRIFT row from Monday noon until the constant is
deployed (expected — the nag); **the nightly 18:02 ET drift check Telegrams `🔴 DOCS-VS-REALITY DRIFT — 1
NEW` on Monday night (the constant cannot ship before Tuesday) and again on Tuesday night only if the
Tuesday deploy missed its noon window — expected, and it is the agent's task, not his: no action from him;
a THIRD night's page means the constant did not ship**; era_d counts stop growing for MAGNA53 (every new
live row is era_e).
**DONE-WHEN**: the first depth-stamped MAGNA53 fill has its recorder rows era_e with a `next_open` fill on
a settled close-below (or a `stop_hit` at the depth stop), AND one lane run after Tue 10-13 THAT PROCESSED AT LEAST ONE
candidate shows era_e rows with the audit evidence line — then `DEPTH_EXIT_LIVE_DATE` set and deployed, the
YAML literal moved, the drift rule quiet (the 18:02 ET check sends no page). Event-gated (MAGNA53 fills ~1–3 a week); a quiet week is not evidence.
**WOULD-FAIL-IF (positive signatures of the BROKEN system):** a recorder row with `exit_era='era_d'` on a
trade whose `mi_live_trades.exit_rule='depth'`; a `live_replay` row on a depth trade whose close-below leg
has no `fill` key / an `exit_session` equal to the decision session (sold at the close, today's rule); a
lane row written after Tue 10-13 with `replay_exit_era='era_d'` while the audit summary says `— depth`
(stamp and walk disagree); `exit_rules` of an era_d row carrying any depth key (the byte-pin broke).
**VERIFY-LIVE**: (1) after the deploy, no market needed — `docker exec apollo-market python -c "from
agents.market_intelligence.rule_eras import exit_era_label; from datetime import date;
print(exit_era_label(date(2026,10,13),'magna53','depth'), exit_era_label(date(2026,10,13),'magna53',None))"`
prints `era_e era_d` (the explicit `None` = "the row says today's rule", true before AND after the Tuesday
constant ships; an unspecified call would read the dated record); (2) `python scripts/live_rules.py --drift-only` on the first OPEN after his switch
shows exactly one `depth-era-unpinned` row naming Tue 2026-10-13 (the broken system shows none);
(3) after the first stamped fill settles: `SELECT trade_id, arm, exit_era, exit_rules->>'exit_rule',
final_reason, exit_session, exits FROM mi_live_fill_counterfactuals WHERE trade_id IN (SELECT id FROM
mi_live_trades WHERE exit_rule='depth')` — every row era_e / depth.

**The TUESDAY step (2026-10-13, after his switch — ONE commit, then ONE deploy):** Tuesday, not Monday: the
#631 test asserts the pinned era equals TODAY's era, so a Monday commit is red by construction (and the
first acting session is Tuesday). (1) set `DEPTH_EXIT_LIVE_DATE = date(2026, 10, 13)` in `rule_eras.py` (the
drift rule prints the exact date from the live row's `last_transition_at`). (2) Move the YAML literals the
four `test_exit_counterfactual_consolidation_631` tests name (`test_the_one_read_predicate_is_scoped_to_the_
current_exit_era` + the three `test_the_kept_exit_tune_predicates_track_the_latest_exit_switch`):
`live_fill_counterfactuals_first_read_482.predicate_sql` → `exit_era = 'era_e' AND alert_date >= DATE
'2026-10-13'`, `exit_tune_cohort_review.earliest_review_date`, the `runner_rule_sweep_recut` /
`exit_tune_bull_regime_read` literals, and that test's own `assert latest == rule_eras.PARTIAL_8R_DATE`
line (~178). These four go red BY DESIGN. The review's scratch run (constant set, full suite) found three more
— `test_depth_era_replays` ×2 and `test_weekly_review_report_layout` — which no longer depend on it (that
fix was verified by reading and by running them with the constant unset, not by re-running the constant-set
suite).
(3) The PLAN.md `#482` line: add one sentence pointing to `magna53_ep.md` 2026-10-11 for the recorder's
count (15 fills / 144 rows: 83 era C / 61 era D / 0 era E — the 55 already on that line is the 5-minute
shadow lane's closed-trade count, a different number). (4) Commit, then `bash scripts/deploy.sh
market-agent` in the Tue 12:00–13:00 ET window (fallback 21:15–22:15 ET): the nightly drift check, the
weekly review and `sell_discipline` read the constant only inside `apollo-market`, so the commit alone does
not quiet the 18:02 ET page. Until then the drift rule nags.

### 2026-10-11 — #687 (c): the PAPER lane's 19:01 depth sale is a regular DAY market order; LIVE keeps the opening-auction order (OPERATOR-RULED "got it, c" 2026-10-10; BUILT, DEPLOYED 2026-10-11 (status corrected 2026-10-30 at the #687 close))

The rule, the derived call-site population, the EXPECT / DONE-WHEN / WOULD-FAIL-IF / VERIFY-LIVE and the
deploy scope live in the owner of the MAGNA53 rule: `magna53_ep.md` change log 2026-10-11. In this
file's terms: **the vehicle of the 19:01 sale only** — `order_manager.depth_sale_vehicle(account_mode)`
returns `day_market` iff the trade row's account mode is exactly `paper`, else `opg`;
`execute_depth_open_sale` sends `alpaca.place_market_sell` (TIF DAY) for paper and
`alpaca.place_market_on_open_sell` (TIF opg) for live. Why: Alpaca's paper simulator never fills an
opening-auction order (PEP, queued 10-08 19:01 ET, EXPIRED 10-09 09:30:57 ET unfilled; KO's DAY market
sale queued 16:45 ET filled 09:32:04 ET). Unchanged and shared by both vehicles: the 16:45 decision and
mark, the per-trade lock, the broker-truth sizing, cancel-the-stop-first, the wait for the shares, the
mode-bound client order id, the `full_exit` row, and the restore after a rejected, expired or cancelled
sale (the stream keys on the `full_exit` row, never on the TIF). Everywhere in this file "sells in the
next opening auction" for a depth row is the LIVE vehicle. Read-only prod evidence that the orders
endpoint queues an after-hours DAY market sell on paper and fills it at the next open: six
`execute_partial_exit` sales (SMCI, FTRE, BW, PURR submitted 16:45 ET; TEAM, GOOGL submitted 22:33 ET)
all filled 09:31-09:37 ET the next session (`scripts/probes/_wk1011_depth_paper_day/q3_afterhours_market_sells.out`);
the 19:01 minute itself is first observed on the first real paper depth sale.

### 2026-10-10 — #687 / #624: the DEPTH exit's stamp also covers the small-cap PAPER lane (OPERATOR-SIGNED "Ok"; BUILT, DEPLOYED (status corrected 2026-10-30 at the #687 close), INERT until the 'paper' toggle row exists)

The rule, its derived downstream population (every path that acts on a `depth` row, file:line), the
known gap (no replay walker models a depth row yet), the live expectations, and the two statements he
runs Monday noon ET (the 'live' and 'paper' `magna53_depth_exit` rows) live in the owner of the
MAGNA53 rule: `magna53_ep.md` change log 2026-10-10. In this file's terms: **the stamp scope only** —
`order_manager.resolve_exit_rule_stamp` tests a SET {`magna53`, `magna53_smallcap`} and reads the toggle
for the ROW'S own account mode; the resting stop, the 16:45 decision/mark, the 19:01 opening-auction
sale and the restore after an expired or rejected sale are unchanged and already strategy-free (they
read `exit_rule` + `account_mode` from the row). The mechanism below ("Stamp at entry", the 2026-10-01
part B entry) reads "MAGNA53" as "MAGNA53 and the small-cap lane". ⚠ **Paper's opening auction is
unproven:** the only opg sale ever sent on the paper account (PEP, 10-09) EXPIRED unfilled, so the lane's
depth sale is expected to expire and be re-decided daily; the PAPER toggle row waits on his decision
(`magna53_ep.md` 2026-10-10, the ⚖ block).
**Superseded on the sale vehicle by the 2026-10-11 entry above** (his ruling (c): the paper sale is a DAY
market order); the paragraph is kept as written on 2026-10-10.

### 2026-10-10 — the +8R profit-take on a 2-share MAGNA53 position sells 1 share (OPERATOR-SIGNED "go with rec"; DEPLOYED 2026-10-10)

The rule, its population (every sizing site, file:line), the thin evidence, the reversion and the
live expectations live in the owner of the MAGNA53 rule: `magna53_ep.md` change log 2026-10-10. In
this file's terms: **sizing only** — `order_manager.profit_take_shares` replaces the poll's inline
`int(remaining // 3)`; the level (+8 ORB-R), the breakeven arm (+3R), the trail and every stop are
untouched. 2 shares → 1 sold; 1 share → nothing (trail/breakeven handle it); 3+ unchanged (KOD's
5 shares still sell 1, PENG's 10 would sell 3). The day-3/5 ladder (§1) and `/partialnow` size
their own thirds and are NOT part of this change.

### 2026-10-10 — #687: an EXPIRED / cancelled full-exit sale re-places its stop (the stream's dead-sale branch counts the dead sale as free, and waits out a held-shares refusal in the background) (TRADE STATE — no exit rule, stop level, target or size changed)

**Trigger**: paper Day B, Fri 2026-10-09 (`scripts/probes/_1008/dayB_pep_expiry_*.out`) and his ruling the same day
(*"we keep delaying, what's the ultimate fix and launch"* → *"ok, monday"*).

**The gap**: PEP's opening-auction sale EXPIRED unfilled at 09:30:57. `trade_stream._handle_cancel_or_reject` §3
(`purpose == 'full_exit'`) sized the restore with `_broker_free_qty_for_restore(..., exclude_ids=(stop_order_id,))`,
which still counted the JUST-EXPIRED sale as holding all 3 shares → "no free shares" → paged *"No stop re-placed"*
and returned. PEP had no stop 09:30:57 → 09:35:00 (the morning refresh).

**The change (the branch STAYS — its pages, pointer reason `cancel_or_reject_restored`, audit site and the
convergence cases s14/s15/s40 are unchanged)**: (1) the event's own sale id joins `exclude_ids`; (2) a placement
refused because the broker still HOLDS the shares (`_is_shares_held_refusal`) hands off to
`order_manager._retry_restore_while_shares_held` (0.5 s polls, ≤ 15 s; new `also_exclude_ids` keeps the dead sale out
of its own free-share reads) in a BACKGROUND task — alpaca-py awaits stream handlers one at a time, so an inline wait
would stall every other fill at the open — held by a module-level strong-ref set (`_RESTORE_RETRY_BG_TASKS`); its
outcomes map to the branch's existing pages (placed / sold at market / covered / broker-flat / FAILED) and the
`stop_restore_retried` / `stop_restore_retry_ended` rows; (3) `signal_type` joins the branch's SELECT so the retry's
mode-bound order id names the strategy. The first attempt and every other refusal stay inline and unchanged. No lock
is taken (unchanged from today; an unbounded `_trade_advisory_lock` from the stream is the #621 bound question).
`_RestoreRetry.placed` now carries the market SALE's order on `RESTORE_SOLD` (the existing caller returns on the
outcome before reading it) so the stream's sold page can name the order.
**Known gap**: the retry's audit rows carry `site = order_manager.restore_after_failed_exit` (the helper hardcodes it),
including when the stream spawned the retry.

**Tests**: `tests/test_687_stream_dead_sale_restore_retry.py` (the dead sale listed live no longer hides the stop;
a held refusal retried in the background with the handler returning first; the strategy on the retry's order id; the
poll read excluding the dead sale; window spent → existing FAILED page + ended row; breach during the retry → the
sold page; flat → the flat text; another refusal stays inline; an exception in the task → the FAILED page); the
convergence harness is NOT edited (its sha256 is pinned) and s14/s15/s40 pass unchanged. One existing test's premise
moved: `test_687_ruling3_stop_through_price_sells.py::..._keeps_mains_page` used `"insufficient qty"` as "any other
failure", which IS a held-shares refusal — it now uses a refusal waiting cannot cure.

**Monday paper test** (ruled: one test of this path at Monday's open, then the switch-on):
`scripts/probes/_687/expiry_path_test.py` — 3 KO bought pre-market on PAPER with no stop, a sale that cannot fill
queued for the open, expires ~09:30:57; PASS = a 3-sh stop at the row's price ≤ 15 s after the expiry, on the row,
with the restore's pointer row (and whether `stop_restore_retried` appeared is recorded). Runs from the SERVER; the
pure parts are unit-checked in `tests/test_687_expiry_path_probe.py`.

### 2026-10-06 — #687: the failed-exit stop restore WAITS for the broker to release the cancelled stop's shares (TRADE STATE — no exit rule, stop level, target or size changed)

**Trigger**: his ruling of 2026-10-06 (*"aligned with rec"*, then *"Ok, move it to Wednesday"*) on the paper
rehearsal's Day A finding: build the stop-restore retry; deploy Wed 10-07 21:15 ET; full paper rehearsal Day A Thu
10-08, Day B Fri 10-09. Built exactly that, nothing wider.

**The gap** (paper Day A 2026-10-06, step B2 — PEP, 4 sh: a 3-sh stop for the row + one extra 1-sh resting sell;
`scripts/probes/_1006/rehearsal_dayA_final.log`, `a2_why.out`): `execute_full_exit` cancelled the stop at 09:35:43;
the broker confirmed the cancel only at 09:35:50. `_await_shares_released` gave up after 5 s, the sale was refused
(`held_for_orders 4`) and `_restore_stop_after_failed_exit` made ONE attempt at 09:35:48, refused the same way — the
cancelled stop's shares were not released yet. Page: STOP NOT RESTORED; the stop-ACK watchdog placed a fallback at
09:36:30 — ~40 s with no stop.

**The change** (`order_manager._restore_stop_after_failed_exit` → `_retry_restore_while_shares_held`):
- a placement refused because the shares are still HELD (`_is_shares_held_refusal`: the text `insufficient qty` /
  `held_for_orders` — NOT the bare code 40310000, which Alpaca also uses for refusals time cannot cure, e.g. the same
  day's opg-cutoff probe) is retried: every `_RESTORE_RETRY_SLEEP_S` = 0.5 s, at most `_RESTORE_RETRY_POLLS` = 30
  polls (~15 s), one `get_position` read per poll; once `qty_available` ≥ the restore's count, the SAME stop is
  placed again (same price, same count, sized once as before). The window is ALSO capped by the wall clock
  (`_RESTORE_RETRY_WINDOW_S` = 15 s from the first refusal — no poll starts after it; review 2026-10-06), so slow
  broker reads (a hung one is up to ~90 s) cannot stretch 30 polls into minutes while the lock is held. The retry
  carries a mode-bound client order id; the first attempt keeps today's call exactly.
- a poll whose position read is empty asks the shared sizing (`_broker_free_qty_for_restore`, same exclude id):
  flat → nothing placed (ruling (i)'s `restore_skipped_broker_flat` row, RESTORE_FLAT); every share held by OTHER
  live orders → RESTORE_COVERED; unreadable → keep waiting.
- a re-attempt refused because the price is already through the stop → ruling (3)'s market sale, as the first
  attempt would; refused for anything else → RESTORE_FAILED.
- the window spent → RESTORE_FAILED and today's page, unchanged.
- rows: `stop_restore_retried` when a retry PLACED the stop (attempts, polls, seconds slept, wall-clock seconds,
  order id — the positive observable for the live check); `stop_restore_retry_ended` (outcome) otherwise.
- both callers — the 16:45 sale (`execute_full_exit`) and the 19:01 opening-auction sale (`execute_depth_open_sale`)
  — hold the per-trade lock through the wait, so a failed exit can hold it up to ~15 s longer than before; the
  re-protect paths try-lock and defer, as they already do.

**Unchanged**: a first attempt that succeeds (byte-identical — `tests/test_687_toggle_off_convergence.py`, 43
scenarios, no re-pin and no allow-list entry), every other refusal, the price-through-the-stop branch, flat,
covered, the no-order-id case, the pointer write. `_await_shares_released` and the SALE are outside the ruling: a
cancel that takes longer than 5 s still fails the sale — what changes is that the stop comes back.

**Known, NOT changed (his call if it matters)**: the stream's cancel handler (`trade_stream._handle_cancel_or_reject`
§2) finds the trade by the CANCELLED stop's id and nulls the pointer unconditionally. A retry lands as the cancel
settles — the same moment that event arrives — so the two can interleave: (a) the restore re-points the row first →
the stream matches nothing (no page, no `stop_cancel_by_planned_sale_silent` row); (b) the stream reads the row
first and nulls it after the restore's write → pointer NULL while the restored stop is live. The immediate repair
for (b) is the SAME handler's #646 (e) fill (`expected_prior=None`): its broker check (immediate, then the 3 s
re-check) finds the restored stop and writes it back (`cancel_or_reject_restored`); only if that check misses it
does the pointer stay NULL until the stop-ACK watchdog's backstop (09-15 ET, try-lock, `watchdog_synced_from_broker`)
re-adopts the live broker stop. When the stream nulls FIRST and the restore writes after (the likeliest order for a
restore that works), the fill defers to the restore's write (`stop_pointer_repair_deferred`). Pre-existing for any
restore that succeeds; the retry makes it more likely.

**Reversion-flag**: REFINEMENT of #646 / #687 (c) — the same stop, at the same price, for the same count; it waits for
the broker before giving up. Not a reversal.

**Status**: built on branch `worktree-wf_ab25af87-43d-1` (2026-10-06), MERGED and DEPLOYED (status corrected 2026-10-30 at the #687 close; this line was written before the merge) (deploy Wed 10-07 21:15
ET: `broker/` → both + execution, two steps). Tests: `tests/test_687_restore_retry_held_shares.py` (13: the B2 shape
restores the same stop on the poll that shows the shares free + one `stop_restore_retried` row; a refusal that
outlasts the window → today's page + `stop_restore_retry_ended`; a first attempt that succeeds never polls and makes
today's exact call; the price-through-the-stop and any other refusal → today's branch at once; a retry refused through
the price sells; a flat broker seen while waiting places nothing; the opening-auction sale's restore retries too —
6 red with the window set to zero polls, 7 with the held-shares classifier off; +2 for the wall-clock cap: 5 s reads
end the retry after 3 polls, and 2 s reads still restore inside it),
`tests/test_646_full_exit_never_returns_naked.py` (`_wire` zeroes the retry sleep).
The rehearsal (`scripts/probes/_687/paper_rehearsal.py`) changed with it: steps wait for orders to be routed (never
`pending_new`), A4 (market-on-close) is informational, and Day A cleans up only when Day B has nothing left to test.
Review fixes (2026-10-06): **B2** is judged by the path that ran — the restore's FIRST attempt worked → the spec's ≤ 5 s
after the rejected sale, and the detail says the retry was NOT exercised live (unit-tested only); the first attempt
was refused and the retry placed the stop → ≤ `RETRY_BAR_S` (the 15 s window + 2 s of broker round trips) after that
first refusal AND a `stop_restore_retried` row (the retry PROVEN live). Thursday's 10:15 spacing likely settles the
cancel before the sale, so the first-attempt path is the expected one. **B2b** passes on any of the stream's three
no-page outcomes for the restored stop — the planned-sale silent row, `cancel_or_reject_restored`, or
`stop_pointer_repair_deferred` — and FAILS only when none appears in 30 s (before, it required the silent row, which a
WORKING restore never produces: the stream takes its replacement branch). The dry-run fake now runs the real
`trade_stream._find_replacement_stop` (knobs `stream_null_late`, `stream_sees_replacement`). A8's 18:50 readiness
accepts a stop reading `accepted`/`held` (re-placed after the close), never `pending_new`.

**R1 — the retry given a real chance live (his "Ok", 2026-10-06; INFORMATIONAL only).** Because B2 now waits for
routed orders, its restore will most likely work on the first attempt and never exercise the retry against the real
broker. R1 re-creates 10-06's timing at 09:35:30 ET, before A1, on a DEDICATED ticker (default CL, `--r1-ticker`;
checked at launch and again right before it places — not held, no open orders, no trade rows — a ticker that fails is
skipped as INFO): 4 sh at market, then with NO wait for routing the 3-sh GTC stop, the extra 1-sh resting sell and the
`integration_test` / `paper` row of 3 (exactly as B1), and `execute_full_exit` at once. It records which path ran
(`stop_restore_retried` → "retry PROVEN live", a first attempt that worked → "retry NOT exercised",
`stop_restore_retry_ended` + outcome), any STOP NOT RESTORED page, any `stop_ack_timeout_remediated` row, and the
times of the cancel request, the broker's own cancel stamp (`canceled_at`) and the restore. R1f then leaves the ticker
flat under the per-trade lock (so the try-locking stop-ACK watchdog cannot re-protect the row mid-flatten): cancel the
restored stop and the extra sell, sell every share once the broker frees them, wait until it shows no position and no
open order, delete the row as cleanup does. Every R1 line is INFO — never a FAIL, never in Day A's tally, never a Day B
dependency, never the reason Day A cleans up; a failed flatten is INFO too, and `cleanup` covers R1's ticker and order
ids (kept in the state) with its own INFO line `R1c`. The R1 row is one more open paper row for ~1-2 minutes inside the
ORB window. Tests: `tests/test_687_paper_rehearsal.py` (R1 in the retry / first-attempt / restore-lost / skipped /
crashed shapes; the same Day A with and without R1 gives identical statuses, exit code and cleanup decision; `cleanup`
flattens R1's ticker after a refused flatten).

### 2026-10-04 — #687 ruling (a): the stop-coverage repair reads the broker before it places — a FLAT broker gets no stop (TRADE STATE — no exit rule, stop level, target or size changed)

**Trigger**: his ruling of 2026-10-04 (his word: *"A"*) on the fork ruling (i)'s review opened the same morning (the
entry below, **THE ROW IS NOT RESOLVED**): *(a) the coverage repair also reads the broker and places nothing when it
shows no position* — chosen; *(b) closing the trade row at once* — NOT chosen. Built exactly (a), nothing wider.

**The gap**: ruling (i) taught the failed-exit stop restore to tell a flat broker from an unreadable one and place
nothing on a real zero. The stop-coverage reconciler (`order_manager._ensure_stop_coverage_outcome`, its PLACE branch —
no live stop, under-covered) sized its target from whatever the caller handed it and placed with no position read of
its own. Seven callers reach that branch; six of them read the position themselves first (the sync's per-mode list,
the partial-exit abort and breakeven re-protects, the breakeven arm, the stream's OCO-cancel handler, the coverage
retry) so a flat broker there is a race; the seventh — the 17:00 / 19:00 ET coverage slot (`_coverage_watch_job`,
repairs ON, live only) — hands it `remaining_shares` from the BOOKS (`check_position_coverage`, no position read), so
on a broker that held nothing it re-placed the very 10-share sell stop ruling (i) had just withheld at 16:45 (the s39
case), and if that was the last position it rested on an empty account overnight.

**Evidence**: operator ruling, not a threshold. No price, size, target or trigger moved: on a readable broker the
place branch places the SAME quantity at the SAME floored price as before (the target is deliberately NOT re-sized
from the position it reads — that would be a sizing change, his, not this ruling's); on an unreadable broker the
books stand in exactly as before.

**Change** (`broker/order_manager.py`, `broker/trade_stream.py` comment only):
- **ONE shared helper, `_read_broker_position(ticker, account_mode) → (state, pos)`**, factored out of ruling (i)'s
  `_broker_free_qty_for_restore` (which now calls it; its broker call sequence and its three answers `broker` /
  `broker_flat` / `fallback:position_unreadable` are unchanged — s39-s41 are byte-identical to main). States:
  `BROKER_HELD` (the single read, or the list, shows the position), `BROKER_FLAT` (the list read succeeds and has no
  such position), `BROKER_UNREADABLE` (the list read fails; the deduped alpaca API alert fires inside it). `get_position`
  stays untouched for its ~30 other callers. A test pins that neither consumer carries a second copy of the read.
- **The place branch reads it BEFORE placing** (after the no-price return, which places nothing either and so does not
  read; before the #600 floor and the placement):
  - **FLAT → nothing placed.** `CoverageOutcome(COVERAGE_FLAGGED, …, "broker_flat")` whose message says, in plain
    words: *"⚠️ KOD: the broker shows no position, so no stop was placed. Our records still show the trade open
    (10 sh) — run /syncnow to book the exit from the broker, and reconcile the row by hand if it is still open."*
    ONE audit row `coverage_skipped_broker_flat` (trade_id, ticker, account_mode, target_qty, db_stop_price, site).
    NO `stop_coverage_repair_failed` row and no `stop_coverage_breach` row (no stop was ever sent), so a flat never
    STARTS a retry; and `retry_failed_coverage_repairs` now fetches the flat row and treats a flat recorded at/after
    the failure as TERMINAL for that trade (`continue` before `examined`), exactly as it treats a breach — no attempt
    spent, no broker read, no loop. The stop pointer is not written. (One race, intended: the retry's OWN position
    read shows the position, it drives the reconciler, and the position is gone by the reconciler's read — that pass
    is a FLAGGED outcome and writes one `stop_coverage_retry_attempted` row with `healed=False` as any flagged pass
    does; the flat row it also wrote ends the retry from the next cycle on.)
  - **UNREADABLE → exactly today's behaviour** (the books' target at the floored price; the row's pointer set; the
    `stop_coverage_repaired` row). The only visible difference from main is the confirming positions-list read.
  - **HELD → exactly today's behaviour**; one `get_position` call before the placement is the only difference.
- **Only the place branch reads.** The resize/replace branch (a live under-covering stop → `replace_order` / the
  leg-safe widen), the no-price return and the detector-only path (`check_position_coverage`, repairs OFF — the
  09:31-15:55 job) are byte-identical to main, each pinned by test.
- **`FLAT_RESTORE_PAGE_BODY`** (ruling (i)'s shared flat sentence) told the truth of the day — *"…the after-close
  coverage repair (17:00 / 19:00 ET) may re-place a stop from the books."* That is no longer true; it now ends *"The
  after-close coverage repair (17:00 / 19:00 ET) also reads the broker and will not re-place a stop while it shows no
  position."* The `restore_skipped_broker_flat` audit summary says the same.
- **The 17:00 / 19:00 slot's own page** (its re-check is the books-sized detector, so it still pages UNPROTECTED AFTER
  THE CLOSE for the open row) names the flat broker on that ticker's line instead of the books' count — *"KOD: the
  broker shows NO position, so no stop was placed; our records still show 10 sh open — `/syncnow` books the exit, or
  reconcile the row by hand"* (s43). The slot recognises the flat result by `COVERAGE_BROKER_FLAT_PHRASE`, the one copy
  of the reconciler's flat sentence, so it keeps driving the signed `_ensure_stop_coverage` (#649). Wording only (added
  in review, 2026-10-04). Likewise the row is still NOT resolved by any automatic path (ruling (i)'s **THE ROW IS NOT RESOLVED** stands; (b)
  was not chosen).

**Anticipated effect**: rare — it needs a live row still open after its position is gone (ruling (i)'s own case, or
a stop that filled and a sync that did not book it). When it happens, the 17:00 / 19:00 repair, the sync's coverage
pass and every other caller of the reconciler place NOTHING on the empty account; the audit row names the trade; the
slot pages UNPROTECTED from the books once as today; the row waits on /syncnow or his hand. Cost: one extra
GET /v2/positions/{ticker} per place-branch pass (and one GET /v2/positions when it returns nothing) — the place
branch runs only when a position has no live stop, a handful of times a month. No change to any day every position
has its stop, and none to the replace branch.

**Reversion-flag**: REFINEMENT of ruling (i) (same day) — the same flat/unreadable/held read, one more consumer.
Not a reversal.

**Status**: built on branch `687a-coverage-flat` (2026-10-04), MERGED and DEPLOYED (status corrected 2026-10-30 at the #687 close; this line was written before the merge). Tests:
`tests/test_687_ruling_a_coverage_repair_reads_broker.py` (14: flat → nothing placed + the outcome + the one audit row +
no failure row; the retry's terminal; unreadable and held → the same placement as main, with the read pinned in the
call list; a held count that differs from the books does NOT re-size the target; the replace branch, the no-price
return and the detector read no position; a stubbed helper steers both consumers (one shared read); the helper's three answers; the
page sentence; the 17:00 slot end to end — 9 red against origin/main 4e454395, 5 pin unchanged behaviour),
`tests/test_687_ruling_i_flat_vs_unreadable.py` (the page-sentence pin flipped to the new truth),
`tests/test_687_ruling_iii_stop_breach_everywhere.py` (the de-dupe test's site 1 now records the flat row instead of
reaching the refused placement). Convergence: baseline re-pinned to origin/main 4e454395 (ruling (i) merged; its
s39-s42 entries left the list as identical to main — s41 entirely); 43 scenarios, 36 byte-identical to main, seven
allow-listed by name under *"ruling (a) 2026-10-04 — the coverage repair reads the broker before placing"*: s19, s32,
s38 (the place branch with the broker HELD — exactly one `get_position` inserted before the stop, the test proves the
rest of the call list equals main's), s42 (the reconciler on a flat broker — the stop is never sent; main sent it, had
it refused and returned "position breached the stop" on an empty account), s43 NEW (the 17:00 slot on a flat broker —
main placed a 10-share stop on the empty account and stayed silent; the branch places nothing and the slot pages
UNPROTECTED from the books), s39 and s40 (ruling (i)'s two flat pages — only the last sentence). Deploy: `broker/` →
both + execution (two steps; the slot, the retry and the stream run in `apollo-execution`).

### 2026-10-04 — #687 ruling (i): the failed-exit stop restore tells a FLAT broker from an UNREADABLE one — a real zero places nothing (TRADE STATE — no exit rule, stop level, target or size changed)

**Trigger**: his ruling (i) of 2026-10-02 (PLAN.md #687), verbatim: *"failed-exit stop restore on a flat/unreadable
broker read → keep restoring from the books for now; later separate 'no position' from 'can't read' so a real zero
places nothing (follow-up after the ship)"*. The cut-back had listed it as open (the 2026-10-02 entry's item (i));
Saturday's ship kept main's behaviour; this is the follow-up, approved for Sunday 10-04.

**The defect**: `alpaca_client.get_position` returns None for BOTH "the broker says no position" (HTTP 404) and "the
read failed", so the restore's sizing (`_broker_free_qty_for_restore`, #687 c) treated both as UNKNOWN and fell back
to the books (`remaining − pending exits`). On a genuinely FLAT broker — the stop filled between the exit's cancel and
its sell, say — the restore then placed a SELL STOP on shares we do not hold (a trigger would open a short or be
rejected), the page said "Stop RESTORED — position is protected" for a position that no longer existed, and ruling
(iii)'s shared sale path, sized by the same helper, would have SOLD those phantom shares at market (its flat test was
red before this change: 10 sh sold on a flat broker).

**Evidence**: operator ruling, not a threshold. No price, size, target or trigger moved; the restore's count on a
readable broker is unchanged (position minus shares held by live resting sells), and on an unreadable one the books
stand in exactly as before.

**Change** (`broker/order_manager.py`, `broker/trade_stream.py`):
- **`get_position` is UNTOUCHED** — signature `(ticker, account_mode)` and its None-for-everything contract pinned by
  test, so its ~30 other callers (the agent, live_tracker, the sync, the stream, the probes) bind and behave exactly as
  before. The task's example (an opt-in `raise_on_error` flag on `get_position`) was NOT taken: the convergence
  harness records every bound argument with defaults applied, so a new parameter would have re-stamped every
  `get_position` record in 10 existing scenarios and widened the ruling-(iii) entries — the opposite of "identical
  except the new scenarios".
- **The disambiguation lives in the restore sizing only.** When `get_position` returns None,
  `_broker_free_qty_for_restore` reads `get_all_positions(raise_on_error=True)`, which already has the exact semantics
  (#184 inc. 2): the list read FAILS → `fallback:position_unreadable`, the books stand in as before (never zero —
  a read hiccup must not leave a position bare), and the deduped alpaca API alert fires inside that read (a restore-time
  read failure now pages the API alert that `get_position`'s silent None never did); the list has NO such position →
  `(0, 'broker_flat')`; the list still SHOWS it → the broker is readable after all, sized from it as a readable broker
  always was (`broker`). Cost: one extra GET /v2/positions, only when the single read returned nothing.
- **Every consumer places NOTHING on `broker_flat`:**
  - `_restore_stop_after_failed_exit` → new outcome `RESTORE_FLAT` (no stop, no sale), one audit row
    `restore_skipped_broker_flat` (trade, ticker, mode, stop price, site, the count the books would have placed);
  - `_restore_outcome_line(RESTORE_FLAT)` — the failed-exit page says, in plain words (`FLAT_RESTORE_PAGE_BODY`, the
    ONE sentence both flat pages share): *"No stop placed: the broker shows no position, so there is nothing to
    protect. Our books still show the trade open — run /syncnow to book the exit from the broker, and reconcile the
    row by hand if it is still open (if this was the only open position, the sync will not act). Until the row is
    resolved, the after-close coverage repair (17:00 / 19:00 ET) may re-place a stop from the books."* (that last
    sentence was replaced the same day — ruling (a), the entry above: the repair now reads the broker too) — NOT the
    UNPROTECTED / manual-action page, NOT "covered by resting orders", and (review 2026-10-04) NOT the first draft's
    *"the position sync reconciles the books"*, which was false — see **THE ROW IS NOT RESOLVED** below;
  - the depth flow's failed-sale page (toggle OFF) no longer appends "The position stays open…" after it;
  - the stream's full-exit restore (`trade_stream._handle_cancel_or_reject` §3) → the same audit row, its own page with
    the same sentence, no stop, no "STOP RESTORE FAILED";
  - ruling (iii)'s `_sell_at_market_for_refused_stop` already sold nothing at 0; its `stop_breach_sale_skipped` row
    now names `qty_source='broker_flat'` (before: `fallback:position_unreadable` for the same zero).
- **THE ROW IS NOT RESOLVED by this path — stated after the 2026-10-04 review caught the first draft claiming it was.**
  The books still say the trade is open with N shares, and nothing downstream is guaranteed to close it:
  - the position sync's #597 "gone from Alpaca" resolution books the exit ONLY off a broker-confirmed fill of the
    tracked stop (`_finalize_stop_fill_locked`); otherwise it pages *"Books vs broker … row left OPEN"*; and when the
    vanished position was the account's LAST one, the sync reads 0 broker positions against active books and ABORTS
    without touching anything (`sync_positions_aborted_alpaca_empty`, the 2026-05-27 mass-close guard) — an audit row,
    no page;
  - the 17:00 and 19:00 ET coverage slots (`_COVERAGE_SLOTS`, repairs ON, live only) size their target from the BOOKS
    (`check_position_coverage`: `target = remaining_shares`, no position read) and `_ensure_stop_coverage` places from
    `get_open_orders` alone — so on the s39 case (16:45 sale refused, broker flat) **the 17:00 repair re-places the
    10-share sell stop this ruling withheld at 16:45**, and if that was the last position it rests on an empty account
    overnight. Not a money regression against main (main placed it at 16:45; the branch's repair places it at 17:00),
    and the intraday coverage detector pages UNPROTECTED once a day for the same row.
  Hence the page's words: the row is open, /syncnow then by hand, and the coverage repair may re-place a stop until it
  is resolved. ⚖ **OPERATOR DECISION (THE LINE — both are safeguard changes, NOT made here; main's repair kept):**
  (a) the coverage repairer also reads the broker and skips its place branch when the broker is flat (consequence:
  no stop on an empty account, but the row stays open until he or the sync resolves it, and its 17:00 digest line
  still reads main's *"position breached the stop. Operator decision needed"* on a flat broker — s42); or
  (b) the flat result resolves the row at once (consequence: an automatic close of a live-trade row from a positions
  read, the exact class #597 removed from the sync because it booked wrong P&L). Rec: (a) — it withholds an order, (b)
  books money. Until he rules, the page tells him exactly what happens next. **→ RULED 2026-10-04, his word "A": (a).
  Built the same day — the entry above this one; the page's last sentence now says the repair reads the broker too.
  The predicted s42 "breached the stop" digest line did NOT materialise: the build reads the broker BEFORE the
  placement, so on a flat broker the stop is never sent and s42 returns the flat message instead.**

**Anticipated effect**: rare — it needs a failed planned sale whose position is already gone (or, through the shared
sizing, a refused stop at any ruling (iii) site on a flat broker). When it happens, no stop is placed on air and no
phantom shares are sold at market; the page names the case and says the row is still open. The row then closes
through the sync ONLY if the broker confirms the stop's fill, else it waits on him (and the 17:00 / 19:00 coverage
repair may re-place a stop from the books meanwhile — the open decision above, **closed by ruling (a) the same day: the
repair now reads the broker too and places nothing on a flat one**). No change on any day the broker shows the
position, and none when the broker cannot be read.

**Reversion-flag**: REFINEMENT of #687 (c) (2026-10-01) — same sizing, one more source it can name. Not a reversal.

**Status**: built on branch `687i-flat-vs-unreadable` (2026-10-04), MERGED and DEPLOYED (status corrected 2026-10-30 at the #687 close; this line was written before the merge). Tests:
`tests/test_687_ruling_i_flat_vs_unreadable.py` (16: the sizing's three answers; the restore flat → nothing placed +
RESTORE_FLAT + the row; unreadable → the books, unchanged; the 16:45 exit, the stream path and the depth page end to
end; ruling (iii)'s path sells nothing on a flat broker; `get_position` refuses an opt-in flag and keeps its
404/other-error → None behaviour; the SALE-sizing path still treats a blank read as unreadable and lists nothing — 9 red
without the change, 7 pin unchanged behaviour),
`tests/test_646_full_exit_never_returns_naked.py` (`_wire` lists the position; unreadable = the list read fails; a new
flat test), `tests/test_687_ruling_iii_stop_breach_everywhere.py` (two de-dupe assertions now read `broker_flat` for a
gone position; the unreadable fake fails the list read too). Convergence: baseline re-pinned to origin/main 76e2ce4b
(ruling (iii) merged, its seven s32-s38 entries left the list as identical to main); 42 scenarios, the 38 existing ones
byte-identical to main, four NEW allow-listed by name — s39 (16:45 sale refused, broker flat), s40 (stream dead sale,
broker flat), s42 (the coverage reconciler's refused stop on a flat broker — ruling (iii)'s shared sale path, added
after the 2026-10-04 review: main SOLD 10 sh it did not hold at market; the branch sells nothing) "ruling (i)
2026-10-02 — a flat broker read places nothing", and s41 (unreadable: differs from main only by the confirming list
read; same stop, same page). Main's own log in those scenarios shows the 10-sh stop it placed on a flat broker and
the 10-sh phantom sale. Deploy: `broker/` → both + execution (two steps; the stream and the restore run in
`apollo-execution`).

### 2026-10-03 — #687 ruling (iii): a stop the broker refuses because the price is already through it → SELL AT MARKET at the other stop-placing sites too

**Trigger**: his ruling (iii) of 2026-10-02 (PLAN.md #687): ruling (3) — *"a stop that cannot be placed because
price is already through it → SELL AT MARKET, as a triggered stop would"* — was built 2026-10-01 only where a
planned sale's cancelled stop is put back (`_restore_stop_after_failed_exit`, the stream's full-exit restore). The
cut-back listed the other stop-placing sites as "not extended — his call"; his answer to extending it: YES, as a
separate change after Saturday's ship ("the rest is ok" to the rec).

**Evidence**: operator ruling, not a threshold. No price, size, target or trigger moved: the trigger is the
broker's own refusal, recognised exactly as ruling (3) recognises it (`_is_stop_above_market` — "stop price must be
less than current price"); any other refusal never reaches the sale.

**Change** — one shared path, `order_manager._sell_at_market_for_refused_stop`, handed the site's own refusal
and acting only when `_is_stop_above_market` recognises it (the check lives in the helper, not at each site):
- SIZING is ruling (3)'s: `_broker_free_qty_for_restore` (the broker position minus the shares live resting sell
  orders hold — a resting +8R profit-take third keeps its OCO), with its book fallback re-read at sale time
  (`remaining − pending exits` on a still-open row, else 0). Nothing free → nothing sold, the site's own
  behaviour stands (`stop_breach_sale_skipped` audit).
- The SALE is ruling (3)'s helper unchanged (`_sell_free_shares_after_stop_breach`): `close_position(qty)` on the
  trade's own account client, a `full_exit` row labelled `stop_hit` (the sale stands in for the triggered stop,
  so its fill commits through `finalize_full_exit`), the `stop_breach_market_sale` audit. The sale failing →
  `stop_breach_sale_failed` and the site's page exactly as before.
- It PAGES the sale itself ("Price already below the stop: … selling N sh at market now"): the 17:00/19:00
  coverage slots discard the reconciler's message and re-check the broker, which counts our queued sale as
  coverage — so without its own page the sale would be silent there. Where a site also pages or digests, the sale
  is mentioned twice; that is accepted.
- ⚠ **SUPERSEDED 2026-11-21 (his ruling 2026-11-20, change log above): outside the regular session these sites
  no longer sell** — nor, since his "ok" of 2026-11-21, does ruling (3)'s stream site (a queued sale that died
  unfilled); only `_restore_stop_after_failed_exit` still sells after hours. As written 2026-10-03: **After hours** (the 16:05/21:00 sync, the 17:00/19:00 coverage slots, the 16:20 refresh, the 16:45 trail) the
  market order queues and sells at the next open, at the opening price even on a gap back above the stop — the
  same property ruling (3) has and his 09-29 auction ruling accepted. Not a new decision.
- **De-dupe**: a sale already placed by any site — ruling (3)'s included — is (a) a live sell order holding the
  shares at the broker, (b) a pending `full_exit` row in the books, (c) once filled, a closed row. Each reads as
  0 free at the next site, and the sites' own guards stop earlier (the reconciler's `target ≤ 0.5`).

The sites:
1. **The coverage reconciler** (`_ensure_stop_coverage_outcome`, its place branch — no live stop, under-covered),
   under its per-trade try-lock. Sold → `COVERAGE_REPAIRED`, reason `stop_breach_sold_at_market`, and still the
   `stop_coverage_breach` row (the coverage retry stops on it). Nothing free / the sale fails → main's
   `COVERAGE_FLAGGED` "Operator decision needed (no auto-exit)", unchanged. Every caller inherits it: the sync's
   coverage pass, the coverage retry, the 17:00/19:00 coverage slots, the partial-exit re-protects, and site 6.
2. **The position sync's orphan repair** (`_sync_positions_for_mode`, 16:05 + 21:00 ET and `/syncnow`; a filled
   position whose stop is dead or missing). Keyed on the LAST of its 3 attempts. Sold → a digest line "Orphaned
   position X: … SOLD AT MARKET", no "failed to remediate" line / `stop_ack_remediation_failed` row; the same sync's
   coverage pass then sees the sale as a pending exit and places nothing (one sale per sync). No lock is held here
   today; the sale replaces the placement in the same context. Nothing free / the sale fails → today's line.
3. **`update_stop`** (the 16:45 trail raise; the 16:20 / 09:35 stop refresh re-placing an expired stop; the depth
   trail when on). Keyed on the TERMINAL refusal — the existing 3-second retry runs first; attempt 2 refused
   through the price → sell (attempt 1 through the price but attempt 2 refused otherwise → today's NAKED path).
   **A trail raise refused this way means the trail WOULD have triggered at the new level** — so it sells, as he
   ruled; the page says so. The cancelled old stop is excluded from the broker's held count only when our cancel
   went through (a cancel that failed leaves the old stop holding the shares → nothing free → today's path).
   Sold → the stop pointer is nulled (as the NAKED path does — a dead id left behind would make the 16:05/21:00
   sync page "NAKED LIVE POSITION"), no `stop_update_failed` / NAKED page, and it returns the falsy
   `STOP_SOLD_AT_MARKET`: the stop refresh records it as `sold_at_market` and does not page "No stop on X" (at
   09:35 the sale fills in milliseconds, so the broker re-check would find neither a stop nor a covering order).
   No lock is held here today; the sale replaces the placement in the same context, as ruling (3)'s stream site.
4. **The stop-ACK watchdog's fallback** (`scheduler._stop_ack_timeout_watchdog_job`, the stop at the entry's
   `orb_low` when a fresh fill has no stop — at the trade's LAST stop since 2026-11-21, #728), under its per-trade try-lock (#687 e). Sold → audit
   `stop_ack_breach_sold_at_market` (summary `"{ticker} #{trade_id}: …"`, added to the once-per-day dedup set, so
   the next 30-second tick does not act again), no CRITICAL page. The sale fails → today's `stop_ack_remediation_failed`
   + "CRITICAL: POSITION NAKED" page. A documented safeguard: `docs/setups/safeguards.md` change log 2026-10-03.
5. **The stream's partial-exit restore** (`trade_stream._handle_cancel_or_reject` §3, a plain partial sell died
   unfilled and the full-size stop cannot be put back). The reduced stop this path just cancelled is excluded from
   the broker's held count (Alpaca can still list it `new` for a moment). Sold → the pointer (that cancelled
   stop) is nulled, so the 16:05/21:00 sync does not page NAKED on it; no "STOP RESTORE FAILED" page. No lock —
   as ruling (3)'s full-exit sibling in the same handler. Nothing free / the sale fails → today's page.
6. **The OCO-cancel handler** (`trade_stream._handle_oco_parent_cancel`): its re-protect IS the reconciler, so it
   sells through site 1; its page carries the reconciler's line. (Known wording: the partial-exit abort page
   reads "No shares sold." above the reconciler's "SOLD AT MARKET" line — the partial sold nothing; the line
   below is the breach sale. Left as is.)

**Anticipated effect**: rare — it needs the price already below the stop a site is placing. When it happens, the
free shares are sold instead of left with no stop and a page asking for a manual decision. No change on any day
a stop is accepted, or refused for any other reason.

**Reversion-flag**: REFINEMENT of the 2026-10-02 entry's ruling (3) (same rule, more sites, as he ruled).

**Not extended — other stop placements found, listed for him (not in the six he ruled on):**
- `trade_stream._process_entry_fill`'s two entry-fill stops (bracket leg missing; the fill's own DB write failed):
  the row is not `filled` yet (or its write just failed), so a `full_exit` row cannot settle through
  `finalize_full_exit` — the sale cannot be reached safely there. Today's "UNPROTECTED" pages stand.
- `execute_partial_exit`'s #548 breakeven move and `_arm_breakeven_on_full_stop` (price-armed breakeven, OFF):
  price-only `replace_order`s; a refused replace is atomic — the old stop stays LIVE at its old price, so the
  position is still protected. The analogue of a refused trail raise, but not "a stop that cannot be placed";
  his call whether a refused breakeven move should also sell.
- The leg cancel-and-replace resize (`_replace_stop_leg_via_cancel_new`, partial-exit reduce + coverage widen) and
  the +8R profit-take OCO placement: their failures route to the coverage reconciler, so they inherit site 1.

**Status**: built on branch `687-stop-breach-everywhere`, MERGED and DEPLOYED (status corrected 2026-10-30 at the #687 close; this line was written before the merge). Tests:
`tests/test_687_ruling_iii_stop_breach_everywhere.py` (28: per site — sold once, any other refusal unchanged, a
failed sale still pages; the 09:35 refresh after a filled sale; the watchdog tick after a fill; three de-dupe proofs
against ruling (3)'s own sale); convergence scenarios s32-s38 (baseline re-pinned to main 8e1329f0; all 7
differences from main allow-listed "ruling (iii) 2026-10-02 — sell at market at <site>", a guard test holding every
reason to that prefix). Mutation-checked per site and per de-dupe layer (commit messages). Deploy: `broker/` +
`scheduler.py` → both + execution.

### 2026-10-02 (later) — #687 ruling (ii): a PLAIN resting profit-take limit is left resting; the other shares follow the close-below sale

**Trigger**: his rulings of 2026-10-02 on the four calls the cut-back listed (PLAN.md #687). Item (ii): a plain resting
profit-take LIMIT (no stop of its own — the #566 fallback when the profit-take OCO cannot be priced, or the
`profit_take_oco` toggle off) beside a close-below sale. His words: *"treat it as a wash/no-op as if it didn't get hit…
keep original stop and wait for next profit take"* — the same treatment as the +8R OCO third (09-29 ruling 3).

**Evidence**: operator ruling, not a threshold. Code reading: `_live_sell_orders_held_qty` already counts any live
resting sell order as held, so removing f8d5069e's skip gives exactly the ruled behaviour at both sale sites.

**Change**: `_size_sale_beside_resting_orders` (shared by the 16:45 `execute_full_exit` and the 19:01
`execute_depth_open_sale`) no longer skips on a plain resting limit: it sells the broker position minus the shares
live resting sell orders hold (other than the trade's own stop, which is cancelled — nothing else ever is), capped by
the books. The limit stays resting. Resting orders holding every share → the existing
`resting_orders_hold_all_shares` skip (nothing cancelled). The sale page and that skip say what the shares carry:
the OCO wording is unchanged; a plain limit reads *"a plain limit with no stop of its own — left resting, as ruled
2026-10-02"* (`_plain_resting_limit_qty`, read for wording only). Skip code `plain_resting_limit` is gone.

**Anticipated effect**: on the rare trade whose +8R third rests as a plain limit, a close below the line sells the two
thirds behind the stop instead of skipping the whole exit; the third is left to its limit. The third had no stop
before the sale (Alpaca holds its shares for the limit) and has none after it — unchanged. Not changed: the fill page
(`finalize_full_exit`) still says the remaining shares sit under "its own target and breakeven stop" — it cannot
tell the order type (listed).

**Reversion-flag**: REVERSAL of f8d5069e (2026-10-02 cut-back). That skip was not judged right — it was main's
behaviour held as a placeholder because the case was un-ruled; his ruling replaces it.

**Ruling (iv) 2026-10-02** (the same day's other build — a partial loss is counted once, on its own day, and netted
out of `total_pnl` on the close day) is a safeguard change: owned by `docs/setups/safeguards.md` item 5 + its
2026-10-02 entry.

**Status**: built + unit-tested on branch `687-depth-rule`, MERGED and DEPLOYED (status corrected 2026-10-30 at the #687 close; this line was written before the merge). Tests:
`tests/test_687_ruling_ii_plain_limit_left_resting.py` (4: 16:45 limit left resting + 4 free shares sold; nothing
sold or cancelled when the limit holds every share; 19:01 the same; the OCO third unchanged). Convergence s28 now
differs from main under "ruling (ii) 2026-10-02".

### 2026-10-02 — #687: his four rulings of 2026-10-01 built; the three review rounds cut back to parts A + B

**Trigger**: PLAN.md #687, 2026-10-01 — four decisions put to him after three review rounds that did not converge;
his answer to all four: *"Yes"*. Then ONE cut-back round (scope audit; every review-round hunk outside the five
depth pieces and fixes (a)–(f) reverted; the rulings built; a convergence test that the toggle-OFF path matches
main except the named fixes). Each ruling is its own commit with its tests.

**The cut-back (commits 66c1dcfa, 61a6c479, f8d5069e).** Every code and test file the three review rounds touched
was reset to part B byte-for-byte; what stays: fixes (a)–(f), the five depth pieces, two test-only pins, and ONE
review hunk re-added with its citation — the position sync never lowers the books below (broker + the shares our
own pending exits reserve) while a closing order is queued (61a6c479: a loss CREATED by (a)+(b) on paper, whose
after-hours queued sell soft-reserves the shares — the sync wrote 3, the 7 filled, 3 − 7 closed a row the broker
still held). Reverted, each with where it goes now:
- strict broker reads / "flat or unreadable → place nothing" in the restore → **his call** (open item (i) below);
- the failed-exit restore's price floor (`_restore_stop_after_failed_exit` is not floored like the stream's
  restore) → follow-up (touches the signed raise-only rule);
- the watchdog re-checking a position whose queued sale died at the open → follow-up (main's 24-hour
  `stop_ack_broker_covered` dedup is unchanged; a sale that dies at the open AND whose stream restore fails is not
  re-protected by the watchdog that day);
- a partly-filled opening-auction sale's sold part is not recorded by the stream's cancel path → follow-up,
  **before any flip** (depth path; the sync heals the count later);
- a depth trade held only by its OCO third is marked "sell at the next open" every evening and skipped at 19:01
  → follow-up, **before any flip** (depth path messaging);
- a repeat full-exit skip on a later day is audit-only (pages once per trade per kind for life) → follow-up;
- a plain resting profit-take limit cancelled and sold with the rest (review fix 9) → **his call** (open item (ii));
  until then it kept main's skip (f8d5069e) — **RULED 2026-10-02: left resting, the other shares sold** (entry above);
- sync orphan-repair cap, the stream restore under the trade lock, the watchdog coverage split → dropped (they
  guarded races the reverted hunks created).

**Ruling (2) — the two false "unprotected" pages are silenced (messaging only; nothing placed, cancelled or
sold differently):**
- **(i) On every planned sale.** `execute_full_exit` (16:45) and `execute_depth_open_sale` (19:01) write a
  `planned_sale_stop_cancel` audit row naming the exact stop immediately BEFORE they cancel it (never raises —
  a failed write only means the page goes out as before). The stream's stop-cancel handler (§2) still makes the
  same broker look and re-check; on finding that row for THIS trade and THIS stop order it writes
  `stop_cancel_by_planned_sale_silent` instead of paging "Stop order CANCELED — Position unprotected". The sale
  pages its own outcome ("Closing order placed", or FAILED + the restore result). No row, another order, another
  trade, or an unreadable log → the page goes out exactly as before.
- **(ii) On a position held only by its OCO third.** When the 16:20 / 09:35 stop refresh cannot place a stop,
  it now asks the broker the #527 detector's own coverage question (`_resting_exits_cover_position`: live sell
  stops + the unfilled qty of live OCO parents + OUR queued closing order, mirror AND broker). Covered → recorded
  as `covered_by_resting_exit` in `stop_refresh_ran`, no page, no `stop_refresh_failed`. A plain resting LIMIT
  counts for nothing (#566); an unreadable broker counts for nothing. A genuinely uncovered position still pages
  "No stop on X".
- Tests: `tests/test_687_ruling2_false_unprotected_pages.py` (19). Mutations: §2 suppression off (1 red);
  refresh pages regardless (3 red); any resting sell counted (2 red).

**Ruling (3) — a stop that cannot be placed because the price is already through it → SELL AT MARKET, as the
triggered stop would have.** Built where a PLANNED SALE's cancelled stop is being put back — the exit rule has
already decided to sell there:
- `_restore_stop_after_failed_exit` (the 16:45 sale or the 19:01 opening-auction sale was rejected) and the
  stream's full-exit cancel/expiry restore (§3: the queued closing order died unfilled). When the broker rejects
  the restore as above the market (`_is_stop_above_market`), `_sell_free_shares_after_stop_breach` sells the
  restore's own count — the broker's free shares; a resting +8R profit-take third keeps its own OCO — via
  `close_position(qty)` as a `full_exit` row (`exit_reason` = the planned sale's reason), audits
  `stop_breach_market_sale`, and the page says the shares are being sold at market. The sale failing too →
  `stop_breach_sale_failed` + the UNPROTECTED page, as before. Any other restore failure → main's page, nothing sold.
- **Not extended (his call — not covered by the ruling as built, main's behaviour kept):** the coverage
  reconciler `_ensure_stop_coverage` (still "operator decision needed — no auto-exit"), the sync orphan
  remediation (3 attempts, then "failed to remediate"), `update_stop` (both attempts fail → "STOP FAILED — position
  NAKED"), the stop-ACK watchdog's fresh-entry fallback, the stream's partial-exit restore and the OCO-cancel
  handler. Listed for him. **→ RULED 2026-10-02 (iii): extended — change log 2026-10-03.**
- Tests: `tests/test_687_ruling3_stop_through_price_sells.py` (9 at the time, incl. the reconciler still selling
  nothing — that one removed 2026-10-03, superseded by ruling (iii): 8 remain).
  Mutations: restore breach branch off + stream breach branch off → 4 red.

**Ruling (4) — a stale "sell at the next open" mark is cleared, paged, and the next close decides (depth path).**
Already built in part B as a design default (`execute_depth_open_sale`: a mark dated before today's ET session →
nothing cancelled or sold, mark cleared, `depth_sale_mark_stale` audit, page "the next close decides"); the
ruling makes it his, no code change. Pinned further: the 16:45 job re-marks a stale row for TODAY on a close below
the line and never acts on it on a close back above it. Tests: `tests/test_687_ruling4_stale_mark.py` (3) +
`test_depth_exit_rule.py::test_a_mark_from_an_earlier_session_is_never_sold_on`. Mutation: the stale check off →
1 red.

**Ruling (1)** (a loss on a partial sale counts toward the 2% daily loss limit at once) is a safeguard change —
owned by `docs/setups/safeguards.md` item 5 + its 2026-10-02 entry.

**Evidence — the convergence test** (as it stood for this entry; since 2026-10-03 the baseline is main 8e1329f0
and the allow-list names only ruling (iii) — change log 2026-10-03; since 2026-10-04 the baseline is main 76e2ce4b and
the allow-list names only ruling (i) — change log 2026-10-04) (`tests/test_687_toggle_off_convergence.py`, harness
`tests/_convergence_687_harness.py`): 31 fixed toggle-OFF scenarios run through the pinned pre-#687 code
(97b08d51 since the 2026-10-02 rebase — 90d02459 before it; a temporary git worktree —
`scripts/probes/_687/capture_toggle_off_baseline.sh`) and through this branch, recording every broker call, every
Telegram page, the return value and the book's end state. 12 of 29 two-tree scenarios are identical (incl. the 16:45
job on an unstamped trade, a stop raise, the sync without a queued sale, a fill of the whole sale, a hand-cancelled
stop, the watchdog on a fresh entry, a genuine 17:00 gap, main's 62f45ade intraday gap page — s29, which the
pre-rebase main never sent — and a partial loss + close on the same day, s31, counted once as main counts it).
Every other difference is allow-listed with its reason and its exact expected value: (a) ×2, (b), (c) ×4, (d),
(e), (f), the sync hunk, ruling (1), (2)(i), (2)(ii) ×2, (3) ×2, and (since his 2026-10-02 rulings) ruling (ii)
(s28, was (a)) and ruling (iv) (s30); the two depth scenarios are inert. A stray broker
call in `execute_full_exit` reddens 6 scenarios.

**Open for him (NOT decided here — main's behaviour kept):**
- (i) the failed-exit stop restore when the broker reads flat or unreadable: today it restores from the books
  (`remaining − pending exits`, #687 c) — restore from the books vs place nothing; **RULED 2026-10-02: keep the books
  for now, then separate "no position" from "can't read" so a real zero places nothing — built, change log 2026-10-04**;
- (v) **NEW 2026-10-04, from ruling (i)'s review** — the after-close coverage repair (17:00 / 19:00 ET) sizes from the
  BOOKS, so on a flat broker it re-places the stop ruling (i) withheld: (a) the repairer also skips when the broker
  reads flat, vs (b) the flat result resolves the row — both safeguard changes; main's repair kept; rec (a). Detail in
  the 2026-10-04 entry (**THE ROW IS NOT RESOLVED**); **RULED 2026-10-04: (a) — built, change log 2026-10-04 (ruling
  (a))**;
- (ii) a plain resting profit-take LIMIT (no stop) beside a close-below sale: main's skip kept — skip vs cancel it
  and sell everything; **RULED 2026-10-02: neither — left resting, the other shares follow the exit** (entry above);
- (iii) ruling (3) at the other stop-placing sites (listed under ruling (3)) — extend vs keep "page, no auto-exit";
  **RULED 2026-10-02: extend** (built — change log 2026-10-03);
- (iv) ruling (1): a partial loss counted on its own day is counted again inside `total_pnl` on the trade's close
  day — keep vs net it out. **RULED 2026-10-02: net it out — each realized dollar counts once, on its own day**
  (`docs/setups/safeguards.md` item 5 + its 2026-10-02 entry).

**Anticipated effect**: toggle-OFF trades behave as main except the listed exceptions; the depth flow stays OFF
(no row stamped). **Reversion-flag**: REFINEMENT of the two 2026-10-01 entries below (parts A and B) plus his
four rulings. **Status**: built + unit-tested on branch `687-depth-rule`, MERGED and DEPLOYED (status corrected 2026-10-30 at the #687 close; this line was written before the merge); toggle
`magna53_depth_exit` OFF in both modes.

### 2026-10-01 — #687 part B: the DEPTH exit rule for NEW MAGNA53 trades — BUILT behind `magna53_depth_exit`, toggle OFF (no live behaviour changes until he flips it)

**Trigger**: his ruling 2026-09-29 (PLAN.md #687, *"Aligned"*, then *"Ok, let's keep this and monitor how it
goes"*) — switch MAGNA53's trail to the depth rule, conditional on it executing mechanically: *"We need to make
sure it can work mechanically, meaning we can actually execute these orders properly given there will be stops,
cancelling, etc."* His four decisions, built exactly: (1) decide on the true close, sell in the next morning's
opening auction (opg); (2) NEW trades only — KOD, VICR keep today's stop; (3) a resting +8R profit-take third keeps
its own target and breakeven stop on a close-below sale; (4) next-morning losses count toward the 2% daily loss
limit and the circuit breaker as normal (no special-casing anywhere).

**Evidence**: `docs/analysis/687_depth_trail_backfill_2026-09-29.md` (1,505 rebuilt EPs: +29R vs today's stop,
p 0.33; 79 real EPs: −1.8R, noise) and `docs/analysis/687_depth_trail_mechanics_2026-09-29.md` (CHECKED section:
under live timing — true-close decision, next-open sale — +51.6R on the rebuilt list, p 0.087; −2.5R on the 79
real EPs, p 0.25). ⚠ The 1-ADR depth was picked after seeing FTK, INFQ and OKTA (in-sample); not a clear win on
the EPs we trade. The live resting stop is pinned to the analysis walker by a golden file built from the walker's
own lines (418 cases, 0 mismatches — `scripts/probes/_687/depth_stop_golden.py`).

**What it does (mechanism):**
- **Stamp at entry.** `entry_pipeline.submit_trade_entry` reads `mi_safeguard_state('magna53_depth_exit',
  <mode>)` before the cap-lock transaction (`order_manager.resolve_exit_rule_stamp`, MAGNA53 and — since 2026-10-10 — the small-cap lane `magna53_smallcap` only, each against its own row's mode; fails CLOSED)
  and, inside the insert's own transaction, writes `mi_live_trades.exit_rule = 'depth'`. NULL = today's rule. The
  16:45 job and the 19:01 sale read the ROW, never the toggle — flipping it cannot change an open trade's rule.
- **Resting stop, day 1 on.** 16:45 job: `exit_logic.depth_stop_price` = max(hard stop, entry once breakeven is
  armed, round(line × (1 − ADR20%), 2)); line = today's trailing line (max of the stock's SMA10 / SMA20, as
  today); ADR20% = mean (high − low)/close over the 20 sessions before entry (`exit_logic.adr20_pct_from_bars`, the
  replays' `ep_replay.adr20_pct`, from the bars `_load_exit_state` already fetches). Raised through `update_stop`
  (raise-only against the broker). Today's rule still rests ON the line (unchanged branch).
- **Decision, 16:45, on the true close.** `apply_daily_exit_step` unchanged. A close below the line on a depth row
  only sets `depth_sell_pending_on = today` (+ a `depth_close_below_line` audit row + a Telegram); nothing is
  cancelled or sold; the depth stop stays on until 19:01.
- **Sale, 19:01 ET** (`scheduler` job `depth_open_auction_sale`, execution-owned; Alpaca rejects OPG orders before
  19:00 and queues them after): `order_manager.run_depth_open_sales` → `execute_depth_open_sale` per marked row,
  under the per-trade #151 lock: re-read the row → size from the broker (position minus shares held by live
  resting sell orders other than the depth stop, capped by `remaining − pending partial qty` — the shared
  `_size_sale_beside_resting_orders`, same as #687 A) → cancel the depth stop → `_await_shares_released` (#646) →
  `place_market_on_open_sell` (TIF opg, mode-bound client order id) → `full_exit` row (`exit_reason
  'sma_trail_stop'`: the decision IS the trail's close test) → clear the mark. Rejected → `full_exit_rejected`
  audit, `_restore_stop_after_failed_exit` at the stop's price (sized from the broker, #687 A c), page.
- **Expiry.** An unfilled opg is cancelled by the broker after the open → `trade_stream._handle_cancel_or_reject`
  §3 (full-exit cancel/expiry) restores the stop at its price, sized from the broker, and pages "Close order
  CANCELLED … Stop re-placed @ $X for N sh". No new stream code: the path #687 A fixed is the one it takes.
- **Fill.** The auction fill runs `finalize_full_exit` (#687 A b: the row stays open at the third's size if a
  profit-take third rests; closes at zero otherwise).

**Design defaults NOT covered by the ruling — stated so they read as choices, and listed for him:**
- **No ADR20** (fewer than 10 sessions before entry, or the history fetch failed that pass): the stop rests at the
  hard / breakeven floor, as the analysis walker rests a trade it cannot host — never on the line. Chosen because
  the broker raise-only floor makes any one-evening move to the line irreversible, so a transient fetch failure
  must not be able to convert a trade to today's stop for life.
- **Failure retry:** the 19:01 attempt clears the mark whatever its outcome (queued, rejected-and-restored, skipped,
  raised). Nothing retries a sale on its own; a trade still held is re-decided on the next true close. An expired
  opg likewise leaves the trade open under its restored stop until the next close below the line.
- **A stale mark is never sold on** — ⚖ no longer a default: RULED by him 2026-10-01 (ruling (4), 2026-10-02
  entry). A mark dated before today's ET session (the 19:01 run was missed, or re-driven after midnight) is
  cleared with a `depth_sale_mark_stale` audit row and a page, nothing cancelled — the rule decides on the TRUE
  close, and today's may be back above the line.
- **Skips page once per trade per kind** (`full_exit_skipped`, shared with #687 A): nothing free to sell beside a
  resting profit-take, or the broker unreadable (nothing is cancelled in either case).

**Anticipated effect (after a flip only — nothing changes while OFF):** baseline today ~1 close-below sale a month
on MAGNA53; under the depth rule ~4–5 a month (21 in 4.5 months on the 79 real EPs). Each: one opg sell queued at
19:01, filled in the 09:30 auction; the evening stop sits one ADR20 under the line, never falls. Unintended, to
watch: next-open losses land at ~09:30 and count toward the 2% daily loss limit and re-arm the loss-count circuit
breaker more often (ruled: accepted, watch it); the WS stop-cancel page ("Stop order CANCELLED — Position
unprotected") no longer fires when the 19:01 job cancels the depth stop (ruling (2)(i), 2026-10-02 entry), nor do
the coverage slots (#687 A f).

**Reversion-flag**: REFINEMENT of the 2026-08-08 SMA-trail fix and the 2026-09-06 era-D trail for MAGNA53 — same
line, same close test; the stop rests lower and the close-below sale moves from the 16:45 queued market order to the
opening auction. Revert = the toggle row 'off' (new trades stop being stamped); trades already stamped keep the
depth rule for life by design — re-stamping them is a deliberate one-off SQL, his call.

**Status**: BUILT, toggle `magna53_depth_exit` OFF in both modes (no `mi_safeguard_state` row), paper rehearsal
pending, NOT deployed. Before any live flip: Mon–Tue PAPER rehearsal of the exact sequence in market hours (flip the
`paper` row only), then his final yes; the live watch registers EXPECT / DONE-WHEN / WOULD-FAIL-IF before the flip
(mechanics doc §8, corrected by its CHECKED section). Deploy: `execution` (broker + scheduler) AND `market-agent`
(the `ADD COLUMN IF NOT EXISTS exit_rule / depth_sell_pending_on` migration lands on boot).

**⚠ SUPERSEDED 2026-10-10 — DO NOT RUN THE BLOCK BELOW.** The rehearsal it waits on ran (paper Day A/B, 10-08/10-09) and he ruled the
go-live: the depth exit goes live Mon 2026-10-12 noon ET, and the small-cap paper lane follows it ("Ok"). The statements to run
are the TWO in `magna53_ep.md` change log 2026-10-10 (live row and paper row, `last_transition_at` bumped) — and the PAPER one
waits on his answer to that entry's ⚖ block (paper's only opg sale expired). Run as written, this block sets the paper row
ALONE: it would stamp the lane (and any `magna53` row on the paper account) and leave live MAGNA53 on today's rule.

**Flip (OPERATOR-ONLY, THE LINE — per mode; acts on the NEXT MAGNA53 entry, never an open trade) — SUPERSEDED, kept as history:**
```sql
-- SUPERSEDED 2026-10-10 — DO NOT RUN: sets the PAPER row alone (a half-flip). Use magna53_ep.md change log 2026-10-10.
INSERT INTO mi_safeguard_state (safeguard, account_mode, state, updated_at)
VALUES ('magna53_depth_exit', 'paper', 'on', now())          -- 'live' only after the rehearsal + his yes
ON CONFLICT (safeguard, account_mode) DO UPDATE SET state='on', updated_at=now();
```
**Flip-day duties (NOT done here — the toggle is OFF):** a dated line here and in `magna53_ep.md` the same day;
add the exit-era boundary to `rule_eras.py` for depth-stamped trades so the #482 recorder and era-scoped reviews
stamp the new rule (`test_exit_counterfactual_consolidation_631` pins the era literal — move it with the flip);
`scripts/live_rules.py` already prints the toggle's per-mode state. **→ DONE 2026-10-11 (the entry of that date
above): era E is stamped from the ROW / the toggle, all four walkers model the depth exit, and the one dated
constant is set on Tuesday 2026-10-13 (the first acting session) under a `live_rules` drift nag.**

**Tests**: `tests/test_depth_exit_rule.py` (29: walker parity on the golden file, ADR parity with
`ep_replay.adr20_pct`, the toggle and the in-transaction stamp, the 16:45 mark / stop raise / unstamped rows
unchanged, the 19:01 sale sequence under the lock with the OCO third, rejection → restore, skips, a stale mark,
expiry → restore, job registration). Eleven mutations each redden their tests (recorded in the commit).

### 2026-10-01 — BUG FIX (#687 part A): six defects in today's close-below-the-line exit (TRADE STATE — no exit rule, stop level, target or size changed)

**Classification: bug fixes enforcing already-signed intent** — the 16:45 close-below-the-line exit
(`live_tracker.update_open_positions_live` → `order_manager.execute_full_exit`) is today's signed
rule; these make it do what it already says. No CHANGE_PROCESS N≥10 gate. Found by the #687
mechanics study and its independent check (`docs/analysis/687_depth_trail_mechanics_2026-09-29.md`,
CHECKED section; `scripts/probes/_687/check_mech_verdict.txt` W2/W5/W6/W7/M1). The path has never
fired live on a MAGNA53 trail (open positions KOD, VICR).

**Trigger**: the #687 mechanics study (2026-09-29), read against the code at 2026-10-01.
**Evidence**: code reading + one behaviour test per defect, each confirmed red against the pre-fix
code (mutation runs recorded in the commit): (a)–(f) below. Single-path fixes, not threshold tunes.

- **(a) A resting +8R profit-take no longer skips the sale.** `execute_full_exit` skipped the WHOLE
  exit (an INFO log line; the 16:45 caller ignores the `False`) whenever any partial-exit order was
  pending — so with the OCO third resting, the two thirds behind the trailing stop rode on after
  the rule said sell. Now it sells `min(broker position − shares held by live resting orders other
  than the stop it cancels, remaining − pending partial qty)` via `close_position(qty=…)`; the OCO
  third keeps its own target and breakeven stop (operator ruling 2026-09-29). With nothing resting
  the call is byte-identical (`close_position(ticker)`, no qty). Every skip that remains (a closing
  order already queued · resting orders hold every share · broker unreadable beside a resting
  profit-take — nothing is cancelled in that case) writes `full_exit_skipped` and pages once per
  trade per skip kind (`_full_exit_skip_already_paged`, fails open). **Cut-back 2026-10-02:** the
  ruling covers the OCO third only — a PLAIN resting sell limit (no stop of its own) keeps main's
  skip: nothing sold, nothing cancelled, skip code `plain_resting_limit`, paged; his call (listed).
  **Superseded by his ruling (ii) 2026-10-02:** the plain limit is left resting and the free shares
  are sold, exactly as beside the OCO third (change log 2026-10-02 (later)).
- **(b) `finalize_full_exit` decrements, closes only at zero** — the #566 rule the stop-fill writer
  already follows. It wrote `status='closed', remaining_shares=0` regardless of the fill, which
  after (a) would record a closed trade the broker still held. The OCO third's own fill (limit →
  `_finalize_partial_exit_locked`, stop leg → `_finalize_stop_fill_locked`) closes the row.
- **(c) The stop restore after a failed exit is sized from the broker** — position minus shares
  held by LIVE resting sell orders (`_broker_free_qty_for_restore`; the stop the exit just
  cancelled is never counted, even while Alpaca still lists it `new` before the cancel settles —
  counting it would read "covered" a second before that stop is gone). It asked for `remaining_shares`, which still counts a resting
  third → rejected → "UNPROTECTED" while the other two thirds were the naked ones. Both sites:
  `_restore_stop_after_failed_exit` and the stream's full-exit cancel/reject/expiry restore
  (`trade_stream._handle_cancel_or_reject` §3). `get_position` → None (flat OR unreadable) falls back
  to `remaining − pending exits`, never zero. Every share held by OTHER live orders → no stop placed and
  the page says so ("check that one of them is a stop") instead of a false UNPROTECTED.
- **(d) `close_position(qty=…)` sends a `ClosePositionRequest`** (qty as `"2"`, not `"2.0"`). It
  passed a dict, and alpaca-py 0.43.2 calls `.to_request_fields()` on it — AttributeError before
  any HTTP call. No caller passed a qty before (a).
- **(e) The cancel → sell sequence runs under the per-trade #151 lock, and the stop-ACK watchdog
  takes the non-blocking try-lock** (defers, does not burn its once-a-day attempt —
  `stop_ack_deferred_trade_locked`, 1-hour dedup) and re-reads the row under it. Without the lock a
  30-second tick landing between the cancel and the sell placed a fallback stop at the ORIGINAL
  orb_low, reserving the shares the sale needed. ⚠ In prod the watchdog runs 09:00–15:59 and the
  only caller of `execute_full_exit` runs at 16:45, so today this closes an intraday-only window
  (any future intraday full exit) — not a live 16:45 race.
- **(f) A queued closing order counts as coverage** in `check_position_coverage` — only OUR full
  exit (`mi_live_orders` purpose `full_exit`, pending) AND only when the broker lists it as live
  (`accepted`/`new`/`pending_new`…). Counting stops only, every successful sale paged "UNPROTECTED"
  at 17:00, 19:00 and 21:10 (the #649 slots; the 17:00/19:00 repair arm then no-oped). ⚠ Narrower
  than "count `get_pending_exit_qty`": that helper includes plain partial-exit LIMITS, and #566
  requires a limit above the market to count for nothing (that reading IS defect 1 here); OCO
  parents were already counted from broker truth. A plain resting limit is still a gap (pinned).

**Anticipated effect**: on a close below the line with a profit-take third resting, the two thirds
sell at the next open and the row stays open at the third's size until it exits; on a successful
sale, no 17:00/19:00/21:10 "UNPROTECTED" pages for that position. With nothing resting, the order
sent and the row written are unchanged.

**Expected residue — NOT changed here, stated so it is not read as a new defect** (⚖ both pages
below were then SILENCED by his ruling (2) of 2026-10-01 — see the 2026-10-02 entry):
- The WS stop-cancel handler (`_handle_cancel_or_reject` §2) still pages "Stop order CANCELLED —
  Position unprotected" the moment the exit cancels the stop (16:45). (f) covers the coverage
  detector only; the handler is out of this fix's scope. → silenced 2026-10-02, ruling (2)(i).
- A row held open under a resting OCO third (after (b)) has `remaining_shares` fully covered by
  pending exits, so `update_stop` aborts (`stop_update_aborted`, "pending exits cover full
  remaining") and the 16:20 / 09:35 stop refresh pages "No stop on X" for it, and the 09:00
  watchdog writes `stop_ack_broker_covered` ("no_stop_only_market") — the third IS protected by its
  OCO's held stop leg. Same state #591 already produces for a day-1 stop with a resting carve-out.
  → the refresh page silenced 2026-10-02, ruling (2)(ii); the abort and the watchdog row are
  unchanged (neither pages).

**Reversion-flag**: REFINEMENT of the 2026-09-11 #646 full-exit fix (same function, same
never-naked rule) and of the #566 accounting rule (applied to the last writer that lacked it).

**Status**: DEPLOYED 2026-10-03 (both + execution, server bf8ebdb7) with `magna53_depth_exit` OFF — paper rehearsal Mon–Tue, then his yes. Deploy: `broker/` + `scheduler.py` → `deploy.sh
execution` AND `market-agent`. Verify-live needs a real close-below-the-line exit (none yet on
MAGNA53); the #687 paper rehearsal exercises (a)/(c)/(d).

**Tests**: `tests/test_646_full_exit_never_returns_naked.py` (#687 section: a, b, c, e),
`tests/test_replace_order_kwargs_numeric.py` (d — the real alpaca-py `TradingClient` with its HTTP
layer faked), `tests/test_position_coverage_check_527.py` (f, with the #566 negative pin).

### 2026-09-28 — the +8 ORB-R partial FIRED LIVE for the first time (KOD, trade 404) — verified at the broker, no rule changed

- **What fired:** KOD entered at the 09:31 ORB at $63.15 (5 shares, hard stop $58.08, so R = $2.53); the 1/3 partial
  sold **1 share at $85.125 at 10:10 ET** (+$21.98; +8R = $83.42), high seen $87.83.
- **Checked at the broker, read-only:** position 4 shares; the protective stop is a live SELL STOP for **4 shares at
  $63.15** (breakeven, moved at +3R), status NEW — the row's `stop_price` and `stop_order_id` agree.
- **Sizing note:** a third of 5 shares rounds DOWN to 1 (`exit_logic.py:359`, `remaining // 3`, unchanged behaviour),
  so on small positions the partial is under a third.
- First real firing of the 09-06 era-D rule ([[a-rule-is-not-live-until-it-has-fired-once]]); feeds the
  `exit_rules_since_2026_09_06_first_readable_n` review (accruing).

### 2026-09-19 — #665: the setup-review section's REPORTED numbers now carry their exit era too (REPORTING ONLY — no exit rule, stop, target or size changed)

**The gap #585 (2026-08-23, below) left.** #585 era-scoped every ASK the setup-review section
generates, but the numbers printed ABOVE those asks (`peak X -> real Y`, exit-reason
concentration, stop/ADR) stayed a single blended figure over the full `lookback_days` window —
never labelled with the era(s) it was made of. #662 (filed 2026-09-14) found exactly this:
*"the setup-review block report[s] ... exp −0.36R vs +0.95R, peak +0.99R → real −1.00R, MFE
19%, all over 90 days [but] 31 of the 33 closed trades predate [the 2026-09-06 exit rule] —
era D has n=2."*

**The fix**: every row now also prints an `eras:` line breaking its own `era_trades` cohort
down by `rule_eras.exit_era_label(alert_date, signal_type)` — e.g. `eras: era_c n=31 · era_d
n=2` — table-driven, so the NEXT exit-rule flip (era E) appears automatically with no code
change in `system_review.py`. Applies to every row, including retired/thin-N ones (it reports
what the numbers ABOVE it are made of, not a question, so it is not gated by the N-floor or the
retired-strategy early-continue). Fails closed the same way the #585 ASK logic already did: if
the era-scoped fetch breaks, the line is omitted, never a blended-cohort claim.

**Same-commit fixes to two OTHER private copies of a `rule_eras.py` boundary found while
building this** (both #533's `SEP_SCORE_DATE`, 2026-08-22): `scripts/ep_replay.py`'s
score-agreement bucket label had restated it as a bare `"2026-08-22"` string despite already
importing the constant for everything else in the file; `health_checks.py`'s
`_LATTICE_FLIP_DATE_FALLBACK` carried its own `date(2026, 8, 22)` literal for the identical
#533 flip. Both now read the shared constant (`is`, not just `==`) — same value, one source.

**Proved live**: ran `get_setup_era_trades`'s exact SQL (no boundary date in the query) against
prod read-only, then bucketed the returned rows through `exit_era_label` in a script with zero
hand-written dates. Result (today's 90d window): `era_a n=13 · era_b n=10 · era_c n=6 ·
era_d n=2` — era_d matches #662's hand count exactly (the total differs from their 33 only
because the 90-day window has moved since 09-13/14). Zero-authority, reporting-only (THE LINE):
no threshold, stop, target or entry rule changed. `replay_regression.py`'s live-vs-calibration
section is still era-blind by design (`kill_scale_bands.assemble_band_inputs` carries no
per-trade dates) — that is #662's item (3), not touched here.

### 2026-09-09 — #631: ONE exit-counterfactual recorder, ONE read — two shadow tables retired read-only, six reviews folded, one closed by ruling (RECORD/READ ONLY — no exit rule, stop, target, size or admission changed)

**Trigger**: operator — *"stop one off, consolidate"* (full quote + the retraction that prompted it
in §"Exit counterfactuals — ONE recorder, ONE read" above, which is the owner of everything below).

**What changed:**
- `live_fill_counterfactuals.py`: three arms added — `stop_orb_3r`, `trail_pivot_swing`,
  `trail_character_ma` (the pivot-stop shadow's P1/P2, on the recorder's own walk); a `trail_rule`
  column on every row (`cf_v2`; old rows read NULL = `sma`); `RULED_OUT_ARMS` names the giveback
  omission. Existing arms byte-identical (parity tests unchanged). **A fill's live rule is fixed by
  its own first follows-live row**: an arm added later (these three, on the seven era-C fills) or
  one still pending across a flip walks the levels its siblings stored, never today's — caught in
  review before the first run, when the new arms would have landed at +8R / +3R beside +2R / none.
- `scheduler.py`: `giveback_shadow` (17:38) and `pivot_stop_shadow` (17:42) UNREGISTERED. Tables and
  rows kept; modules kept importable. `exit_path_shadow` untouched.
- `sell_discipline.py`: the digest's candidate block now reads the ONE table, every arm, current
  exit era only, with the CHANGED count against `live_replay` — the running read.
- `data_gated_reviews.yaml`: `live_fill_counterfactuals_first_read_482` rewritten as THE ONE READ
  (era-scoped control-pair predicate, six sections); `pivot_stop_shadow_review` ·
  `exit_path_shadow_first_read` · `stop_2r_running_comparison` · `harvest_rule_effectiveness` ·
  `exit_regime_interaction_review` · `regime_conditional_exit_grid_parked` → done, each outcome
  naming the read and its arm; `giveback_shadow_review` → done by the 2026-08-11 ruling;
  `exit_tune_cohort_review` + `exit_tune_bull_regime_read` era literal 08-16 → 09-06 (missed on
  the flip; now test-pinned to `rule_eras`).
- Tests: `tests/test_exit_counterfactual_consolidation_631.py` pins the arm set, the coverage map,
  the era pin, the retired-not-dropped tables, the digest and the trail-arm walk.

**Reversion-flag**: n/a — records and reads. Re-registering the two jobs is a two-line scheduler
change; nothing live depends on either direction.

**Deploy**: `market-agent` (the recorder and the digest run there; the `ALTER TABLE … ADD COLUMN
IF NOT EXISTS trail_rule` lands on boot) **then `execution`** — `db.py` and `scheduler.py` are on
`scripts/exec_loaded_modules.txt`, so the scope-drift guard demands the second step (the #482
precedent); execution's behaviour is unchanged by either edit.

### 2026-09-06 (evening PT) — #545 FLIPPED LIVE for MAGNA53: partial +2R → +8R, price-armed breakeven ON at +3R (OPERATOR-SIGNED)

**BEHAVIOUR CHANGED TODAY.** The mechanism entry below (built dark, same date) is now ACTIVE for
`magna53` only. Operator authorised in-session ("go"), after being shown the rec, its cost and the
open-position check.

**What was run** (the exact SQL this file specified, in one transaction):
```sql
UPDATE mi_strategies SET profit_trigger_r = 8.0, updated_at = NOW() WHERE strategy_id = 'magna53';
UPDATE mi_strategies SET breakeven_arm_r  = 3.0, updated_at = NOW() WHERE strategy_id = 'magna53';
```

**Verified end-to-end INSIDE the running `apollo-execution` container** (not just as a DB row):
`get_strategy_exit_overrides` returns `{'magna53': {'profit_trigger_r': 8.0, 'breakeven_arm_r': 3.0}}`,
and the resolvers return `magna53 → 8.0 / 3.0` while `magna53_lowcap` and `parabolic_short` still
return `2.0 / None`. **No other strategy changed** — every other row is still NULL.

**R frame, so this is not misread:** both levels are ORB-R (`entry − orb_low`, via
`profit_target_r_per_share`), NOT the placed-stop distance. The stop sits 2 ORB-R below entry, so
+8R ≈ 4× the money risked and +3R ≈ 1.5×.

**Open-position check made BEFORE flipping** (the retroactive-arm hazard — the arm reads `MAX(high)`
across the whole hold, so a position that cleared +3R before the rule existed would arm on the first
poll, and below entry that is a sell-stop above market):
| ticker | entry | ORB low | arms at +3R | in-hold high | would arm | partial taken |
|---|---|---|---|---|---|---|
| HOOD | 118.37 | 113.04 | 134.36 | 124.88 | no | no |
| OKTA | 167.879 | 159.20 | 193.92 | 174.85 | no | no |
Neither was near its OLD 2R level either (HOOD 129.03, OKTA 185.24), so nothing was applied
retroactively. Flipped with the market CLOSED so neither could cross a trigger mid-flip.

⚠ **Accepted mid-hold change, stated:** HOOD and OKTA will no longer take a partial at +2R if they
reach it — their exit rule changed while held. Everything else touches only trades entered under
the new rules.

**NOT YET VERIFIED-LIVE.** The rule is live but has not ACTED. Verify on the next MAGNA53 fill:
`scan_profit_triggers` must compute its target at entry + 8 × (entry − orb_low) — confirm in the
trigger context / audit row, NOT by re-reading this file. ~11 fills in the prior 30 days ≈ one every
~3 days. A rule is not live until it has fired once.

⚠ **OUTSTANDING FLIP-DAY DUTY (from the dark entry below, NOT yet done):** `scripts/live_rules.py`
does not know these two columns, so the acting-rules view still prints "+2 × R" for MAGNA53. That is
now a genuine docs-vs-prod lie and must be fixed before it is quoted.

### 2026-09-06 — #545: the partial's MULTIPLE becomes per-strategy and a PRICE-ARMED breakeven exists — BOTH BUILT DARK (no exit rule, stop level, target, size or cadence changed today)

**Why**: the #545 replay recommends, for MAGNA53 only, a +8R partial with breakeven at +3R on
price (evidence, caveats and the proposed rule: `magna53_ep.md` 2026-09-06 — that file owns
the proposal; this one owns the mechanism). It could not be applied because
`constants.PROFIT_TRIGGER_R` is one global number consumed by a scan with no `signal_type`
predicate, and breakeven only exists inside `execute_partial_exit`. This entry records what
was built so the operator's eventual flip is one SQL row, and what stays exactly as it is.

**1. Per-strategy partial multiple — `mi_strategies.profit_trigger_r` (NULL = today).**
- `order_manager.resolve_profit_trigger_r(signal_type, overrides, PROFIT_TRIGGER_R)`: the
  strategy's own positive `profit_trigger_r` when set, else the global constant. Read FRESH
  every 5-minute poll by `scan_profit_triggers` (`db.get_strategy_exit_overrides`, keyed by
  `signal_type` — the key trade rows carry; deliberately NOT the registry's process cache, so a
  direct `UPDATE mi_strategies` acts on the next poll with no restart).
- **The SWITCH stays global.** `PROFIT_TRIGGER_R = None` still means no intraday partial for
  ANY strategy and the day-3/5 ladder returns; `scan_profit_triggers`' first line and
  `run_partial_exits`' `skip_partial_decision=bool(PROFIT_TRIGGER_R)` are byte-identical. An
  override can only change the LEVEL a strategy's partial fires at, and only while the global
  switch is on — so the two partial paths can never both act (#508's one-owner rule holds).
- The resolved multiple is what the target, the "Profit target hit" Telegram and the
  `profit_trigger_fired` audit row now carry (`r_multiple` in the detail JSON).
- A read failure → `{}` → the globals: a DB hiccup can never move a live partial's level.

**2. Price-armed breakeven — `mi_strategies.breakeven_arm_r` (NULL = OFF → today).**
- `order_manager.scan_breakeven_arms`, driven by `_track_open_position_extremes_job` right
  AFTER `scan_profit_triggers`, in its own try/except (an exception out of the new path can
  never starve the live partial). Same shape as the trigger: the in-hold minute HIGH from
  `mi_intraday_bars`, R via `profit_target_r_per_share` (entry − ORB low for MAGNA53; no valid
  frame → skipped loudly). With every `breakeven_arm_r` NULL it returns `[]` before the
  position query and before any broker call — that line is the dark branch.
- **The stop it moves is the FULL-position OTO leg** (`mi_live_trades.stop_order_id`) — it
  arms BEFORE any partial, so it is NOT the reduced stop `execute_partial_exit`'s resting-mode
  breakeven handles. Mechanism: **atomic price-only `alpaca.replace_order`** — quantity
  untouched, so it cannot race the share reservation (the IBM 2026-05-27 class), and a
  rejected replace leaves the old stop live (probe T1b/P4: "price-only replace works, the
  replacement remains a leg"). Not routed through `update_stop`'s cancel-then-new, whose own
  #433 note records the 3-second naked retry an OTO leg often needs. ⚠ **First production use
  of a price-only replace on a FULL leg** (the #548 site runs on the already-reduced stop) —
  a verify-live item on the first arm.
- **Raise-only against the BROKER** (the 2026-08-10 rule): the live stop is read first; at or
  above entry → no replace, flag only. Unreadable / not live → nothing touched, audit only (a
  dead stop is the coverage invariant's job, not a second stop-placer's).
- **Idempotent two ways**: the SQL skips `breakeven_active = TRUE` rows, and the live broker
  read skips a stop already at entry — a lost flag write cannot produce a second replace.
- **Composes with the EOD trail by construction**: the flag it sets is the SAME
  `breakeven_active` that `exit_logic.apply_daily_exit_step` folds into
  `max(hard_stop, trail, entry)`, and `update_stop`'s broker floor refuses any later lower move.
- **Trade-state writer**: `order_manager._mark_breakeven_armed` — pointer + `stop_price` +
  flag in ONE statement, written ONLY after the successor reads back live
  (`_STOP_CONFIRMED_LIVE_STATUSES`, ~3s bounded poll). Registered in `audit_column_writes` and
  `preflight_db_updates`. `stop_price` follows the broker here for the same reason as the #548
  write: a stale lower value would let a later trail pass re-place LOWER.
- **Outcomes** (every one audited): `armed` (🛡 Telegram, one message — the price-only replace
  does not raise a WS cancel event, so the safety-net "Stop replaced" does not double it) ·
  `already_at_breakeven` (flag only) · `arm_rejected` (old stop confirmed live → nothing
  written, retried next poll, ⚠ Telegram ONCE per trade via `_breakeven_arm_already_alerted`)
  · `arm_unverified` (successor still pending after budget → pointer persisted via
  `set_stop_order_id(reason='breakeven_arm_unverified')`, price + flag WITHHELD — the DB
  understating protection is the safe direction; next poll's broker read converges it) ·
  `arm_failed_*` (a stop read back DEAD → pointer nulled, `_ensure_stop_coverage` post-lock,
  🚨) · `skipped_*` (no pointer / a partial holds the advisory lock / stop unreadable → audit
  only). An exception out of one trade's arm is audited + ⚠ Telegrammed and never skips the
  next trade.
- Advisory lock: the arm takes `_trade_advisory_try_lock` (non-blocking) and defers to an
  in-flight partial, exactly as `_ensure_stop_coverage` does.

**Flip (OPERATOR-ONLY, THE LINE — one row per column, acts on the next 5-minute poll):**
```sql
-- MAGNA53 partial at +8 ORB-R (NULL restores the global PROFIT_TRIGGER_R):
UPDATE mi_strategies SET profit_trigger_r = 8.0, updated_at = NOW() WHERE strategy_id = 'magna53';
-- MAGNA53 breakeven armed at +3 ORB-R on price (NULL restores today's partial-only breakeven):
UPDATE mi_strategies SET breakeven_arm_r = 3.0, updated_at = NOW() WHERE strategy_id = 'magna53';
```
Both columns are `CHECK (… IS NULL OR … > 0)`. Flip-day duties: a dated line here and in
`magna53_ep.md` the same day; bump `system_review._PROFIT_TRIGGER_ERA_START` / the
`rule_eras` boundary so era-scoped reviews and the #482 recorder stamp the new era; and teach
`scripts/live_rules.py` the two columns (`build_exit_section` reads only the global constant
today, so after a flip the rules view would still print "entry + 2 × R" for MAGNA53 — no drift
while NULL, drift the moment a value is set).

**Known deviation vs the replay**: the harness arms on the bar HIGH; live polls every 5 minutes,
so a same-day arm-then-stop the harness abstains on WILL occur live (`magna53_ep.md`
2026-09-06). **Evidence is in-sample** (same 65 trades for every cell and the selection).

**Verification**: `tests/test_545_per_strategy_exit_levels.py` (26 tests, nine mutations
each red on the test that names it); `python scripts/audit_column_writes.py check` OK;
`scripts/ep_replay.py validate` unchanged (VALIDATION PASS). Verify-live on the first flip:
`breakeven_armed` audit row + the successor stop visible on Alpaca at entry for the full
quantity; `profit_trigger_fired` detail carrying `r_multiple = 8.0`.

**Status**: plumbing shipped inert — every row NULL → byte-identical to the 2026-08-23
"acting partial" description above. The VALUES are **PROPOSED — NOT LIVE — awaiting operator
sign-off** (`magna53_ep.md` 2026-09-06).

### 2026-09-04 — BUG FIX (#600 fork 2): the cancel/reject handler discarded the dead stop's own price the instant it nulled the pointer — the #600 floor was DARK on the common intraday path; it now consumes a preserved price instead (TRADE STATE — no exit rule, stop level, target or size changed)

**Classification: bug fix closing the gap the 2026-09-03 #600 entry's own REACH section named and the
operator approved building** (*"go with the rec, build fork 2 friday"*). Not a detection-criterion or
strategy change; no CHANGE_PROCESS N≥10 gate — this extends the SAME raise-only rule #600 already
enforces to the one place it could not previously reach. Nothing about WHEN a stop is placed or WHICH
level the strategy wants changed.

**The gap.** #600's floor (`_apply_reprotect_floor`) reads the trade's `stop_order_id` pointer and
floors the placement to whatever broker order it names. But `trade_stream._handle_cancel_or_reject`
section 2 — the WS handler that fires on every `canceled`/`cancelled`/`expired`/`rejected` event for a
trade's stop leg — NULLs that pointer *unconditionally*, via T1.5a's `cancel_or_reject_null` fail-safe
(assume naked, Path C remediates), **before** any re-protect can run. On the common intraday path (a
stop dies, something re-arms it within the same session) the pointer is already NULL by the time
`_ensure_stop_coverage`, `sync_positions`' orphan remediation, or the WS restore paths look for it —
#600's floor had nothing to read and silently fell through to the (possibly stale-low) DB price, the
exact defect #600 was built to close. The paths #600 DID already close — `sync_positions` racing a
same-tick WS event, `trade_stream`'s partial-exit restore (reads the pointer before it cancels it),
and post-remediation re-syncs — are the rarer ones; this handler is the primary route almost every dead
stop takes.

**The fix — preserve the price at the exact point it would otherwise be lost, consume it only as a
last resort:**
- `trade_stream._handle_cancel_or_reject` now calls `order_manager._preserve_dead_stop_price(trade_id,
  order_id, order.stop_price, order.status, account_mode)` **immediately before** its existing
  `set_stop_order_id(trade_id, None, reason="cancel_or_reject_null", ...)` call — same call, same
  arguments, same place, UNCHANGED. `order` is the WS event's own order object (`data.order`) — the
  handler already holds the dying stop's broker-side price and status in hand at this instant; the fix
  only stops it from being thrown away.
- Four new columns on `mi_live_trades` hold it: `dead_stop_price`, `dead_stop_order_id`,
  `dead_stop_status`, `dead_stop_recorded_at` (added both to `CREATE TABLE` and as an `ALTER TABLE ...
  ADD COLUMN IF NOT EXISTS` migration in `db.py`, matching how `risk_dollars_actual` and
  `pnl_attribution` were added). A PRICE plus the STATUS it died in — **never an order id treated as
  live**: nothing reads these columns as a pointer, adopts them as a stop, or uses them to skip placing
  one.
- `_apply_reprotect_floor` gained an opt-in `consult_dead_stop: bool = False` parameter. When the live
  broker read already in the function (unchanged) still leaves `order` as `None` — no pointer, an
  unreadable order, or the caller had none to hand — and the caller passed `consult_dead_stop=True`, it
  calls `order_manager._read_preserved_dead_stop(trade_id)` and, if something was preserved, re-runs
  the SAME `_floor_reprotect_price(base, dead_stop)` the live path already uses. Default `False`
  reproduces #600's exact original behaviour byte-for-byte for every existing caller — the one call
  site that never needs it (`update_stop`'s terminal-old-stop carve-out, which always already has a
  non-None `broker_order` when it fires) was left untouched. Wired `consult_dead_stop=True` at the four
  sites that CAN reach the floor with no live pointer: `_ensure_stop_coverage`'s place branch, sync
  orphan remediation, and both `trade_stream` WS restore paths (partial-exit and full-exit).
- Reusing `_floor_reprotect_price` for the preserved value (rather than a second comparison) means a
  preserved **'rejected'** stop is ignored by the exact same rule as a live one — one place decides
  that, not two. `_read_preserved_dead_stop` hands back the identical shape (`id`/`status`/
  `stop_price`) a live `get_order()` result has, so no new branch exists to drift out of sync with the
  live path.
- Small unrequested touch-up, noted so it isn't mistaken for a behaviour change: `_apply_reprotect_floor`'s
  existing log line and audit payload named the source id as `stop_order_id` (the pointer PARAM), which
  is wrong once a preserved value can win — the price can come from a different order than the pointer
  named. Now logs/audits `info["broker_order_id"]` (falling back to `stop_order_id` when neither is
  set) and adds `floor_source` to the audit JSON. Text/observability only — no control-flow or price
  change; the 08-10 and #600 suites pass unchanged.

**Never refuses — proved, not assumed.** Every no-data path (nothing preserved, an unparseable
preserved price, `_read_preserved_dead_stop` itself raising) returns `None`/falls through and the
caller places at `base_price` exactly as it would have before this change; `_apply_reprotect_floor`
wraps the fallback read in its OWN `try/except` even though `_read_preserved_dead_stop` already fails
open internally — belt-and-suspenders, so a future bug in the read helper still cannot block a
placement here. `consult_dead_stop=False` (the default) means the fallback is never even consulted,
so every pre-existing test and call site is provably unaffected — confirmed by the full suite staying
at the identical pass count of new tests added (see Tests below).

**Staleness — decided, not assumed.** The preserved value is scoped by `trade_id` (one row per
position; a new trade starts at `dead_stop_price = NULL`, so nothing leaks across positions or across a
flat-then-re-enter on the same ticker) and RATCHETED: `_preserve_dead_stop_price`'s `UPDATE` only
matches `WHERE dead_stop_price IS NULL OR $2 > dead_stop_price`, so all four columns (price/order
id/status/timestamp) move together, atomically, only on a STRICTLY higher price — no window where the
price reflects one dead order and the status reflects another. This is safe, not merely convenient,
because the system already enforces system-wide that a live protective stop only ever rises during a
trade's life (the 2026-08-10 raise-only rule, and every site in the #600/fork-2 class is sell-side) —
so the highest dead stop a trade has ever held is always at least as protective as any earlier one, and
an out-of-order WS delivery can only fail to raise the ratchet, never walk it down. It is deliberately
**never cleared** on a later live placement: whenever a live pointer exists, `_apply_reprotect_floor`
never even reads these columns (the `order is None` gate), so a stale-but-lower preserved value can
never wrongly floor a placement that already has real broker truth — the column simply sits inert on a
closed or currently-protected trade. A tie (new price equals the preserved one) intentionally does
**not** overwrite, so the first-recorded status for a given price level stays authoritative rather than
flip-flopping on a same-price event arriving in a different order.

**What is pinned:** `tests/test_600_reprotect_floor.py` §6 — the pure raise-only property for a
preserved-shaped dict (parametrized, including a preserved `'rejected'` entry never raising); the write
side (`_preserve_dead_stop_price`): writes + audits only when the ratchet's `RETURNING id` reports a
row, stays silent when the guard blocks it (tie or lower), skips the DB entirely on no price / an
unparseable price, and fails open on a DB error; the read side (`_read_preserved_dead_stop`): returns
the broker-order shape, `None` on nothing preserved / a missing row / a DB error; the consumption side
(`_apply_reprotect_floor`'s `consult_dead_stop`): the default-False no-op guarantee, the fallback
raising the price when opted in, ignoring a preserved rejected stop, falling through on nothing
preserved / an unparseable price / the read raising, and live broker truth always beating the fallback
(never even consulted when a live pointer resolves); and the wiring itself — `_handle_cancel_or_reject`
calls `_preserve_dead_stop_price` with the exact `(trade_id, order_id, stop_price, status,
account_mode)` **before** the unchanged `set_stop_order_id(trade_id, None, reason=
"cancel_or_reject_null", account_mode=...)` call, on `canceled`, `expired`, AND `rejected` events alike
(a rejected stop is still preserved — tagged, so the SAME downstream rule ignores it — rather than
filtered here, avoiding a second copy of that rule).

**Mutation-proved:** inverting the ratchet's comparison (`$2 > dead_stop_price` → `$2 <
dead_stop_price`) is caught by `test_preserve_ratchet_sql_only_accepts_a_strictly_higher_price` — a
text-level pin, because the mocked-`asyncpg` unit tests cannot execute real SQL and would not otherwise
notice a flipped comparison. Making the fallback refuse (removing `_apply_reprotect_floor`'s
belt-and-suspenders `try/except` around the dead-stop read) is caught by
`test_apply_floor_dead_stop_fallback_fails_open_when_the_read_raises`. Making the write side always
audit regardless of whether the ratchet guard actually fired is caught by
`test_preserve_is_quiet_when_the_ratchet_guard_blocks_the_write`. All three were run by hand — code
changed, confirmed red, reverted — not just written and trusted.

**Checked the whole class, per the operator's ask — found FOUR more sites, NOT built, surfaced for his
decision, not decided here — but LIGHTER WEIGHT than the WS handler, not equal.** All four live inside
`execute_partial_exit` and follow the same shape (`alpaca.get_order(...)` reads the FULL dying order
into a local variable, confirms it dead, then nulls the pointer without ever preserving that variable's
price): the `partial_naked` null (`order_manager.py` — old stop confirmed dead after a replacement
rejection); `partial_verify_stop_dead` (the reduced stop confirmed dead in the pre-sell verify poll);
and BOTH `breakeven_replace_failed` nulls (the reduced-stop and the breakeven-successor dead-poll
branches — the latter is the `_be_outcome == "dead"` path this file's own 09-03 entry said "never
rested," which is only usually true: its status check does not distinguish a successor that briefly
lived then died from one that never rested at all, same ambiguity the WS handler has). **The weight
distinction:** in all four, the stop dying at the broker almost always ALSO fires a WS
`canceled`/`expired`/`rejected` event for that same order — and that event runs
`_handle_cancel_or_reject`, which (as of this fork) now preserves its price already. So these four are
NOT a fifth independent dark spot most of the time; they are exposed only on the narrower race where
this fn's own poll (`alpaca.get_order`, a REST read) observes the dead status and nulls the pointer
BEFORE the WS event's handler runs and preserves it — a real gap, but the WS handler is very likely to
win that race in practice, unlike `_handle_cancel_or_reject` itself, which has no substitute. Weigh
accordingly when deciding whether it is worth a fork 3. `update_stop`'s `stop_update_failed` null (both
retry placements failed) is a fifth candidate, less clearly in-class since the OLD stop's
broker-verified price may no longer be in scope by that point — not re-checked in depth. **The
infrastructure this fork built already generalizes to all of these — `_read_preserved_dead_stop`/
`consult_dead_stop` needs no changes; only a `_preserve_dead_stop_price` call at each additional null
point.** This is scope beyond what was approved today (`_handle_cancel_or_reject` section 2 only) and
touches trade-state code inside the partial-exit money path — an operator decision, not built here.

**Deploy:** `broker/` (both `trade_stream.py` and `order_manager.py`) + `db.py` run on
apollo-execution → `deploy.sh execution` AND `market-agent` (the sync/retry jobs and the DDL migration
both need it).

### 2026-09-03 — BUG FIX (#600): a re-protect could re-arm the stop BELOW the last level the broker held — the raise-only rule now floors every re-protect placement (TRADE STATE — no exit rule, stop level, target or size changed)

**Classification: bug fix enforcing already-signed intent** — the SAME rule the 2026-08-10 entry
below enforces (a protective long stop is raise-only), applied to the placements that entry
deliberately left out. Not a detection-criterion or strategy change; no CHANGE_PROCESS N≥10 gate.
Nothing about WHEN a stop is placed or WHICH level the strategy wants changed — only that a
re-protect can no longer place BELOW where the broker's stop already was.

**The defect.** Five sites placed a protective stop at `mi_live_trades.stop_price` with no
reference to the broker: `_ensure_stop_coverage`'s place branch (reachable every 5 minutes since
#596's retry), `sync_positions`' orphan remediation (16:05 / 21:00 — the once-a-day exposure the
task was filed against), `trade_stream`'s two WS cancel-restore paths (partial-exit cancelled →
cancel the current stop + restore full-size; full-exit cancelled → re-place), and `update_stop`'s
terminal-old-stop carve-out (`_stop_refresh` after a stop died). That column is DELIBERATELY allowed
to sit low. **Sources of a stale-low `stop_price`, confirmed in code 2026-09-03** (all in
`execute_partial_exit`, the ticket's "three" plus one it missed): (1) breakeven replace RAISED and
the reduced stop then read back terminal — pointer NULLed; if the replace actually went through
the successor rests at breakeven while the DB keeps the original; (2) replace RAISED and the
reduced stop unverifiable — pointer KEPT at the consumed reduced-stop id, price unchanged;
(3) replace ACCEPTED but the successor unconfirmed within the ~3s budget — pointer = successor,
price WITHHELD (the #548 "uncertain" branch: correct, pinned, untouched); (4) OUTSIDE the
breakeven-replace: the market-mode fold-in (the 3:45 ladder and `/partialnow` partials) raises the
broker stop to breakeven, and neither it nor `finalize_partial_exit` ever writes `stop_price`.
`_be_outcome == "dead"` is NOT a source — that branch's breakeven never rested, so the original is
the last live level. Worst case is bounded at ~1R (`breakeven − original stop`); FIGS 2026-08-07
(below) was the real-money analog of the same pathology via a different trigger.

**Why the place branch was NOT routed through `update_stop`'s floor** (the DoD's first half,
refused on three facts): that floor compares a requested move against the LIVE broker stop and
REFUSES a non-raise; a re-protect is placing precisely because there is NO live stop, so routing
would apply no floor at all (its terminal/NULL carve-out is explicit — `test_reprotect_after_dead_
broker_stop_has_no_floor`); `update_stop` sizes from DB `remaining_shares − held` whereas the
coverage invariant deliberately sizes from BROKER qty (the 109-vs-28 incident, 2026-06-23) — a
sizing regression on the money path; and it cancels the pointer first. Wrong tool.

**The fix** — one pure helper, `order_manager._floor_reprotect_price(base, broker_order)`, and one
async wrapper `_apply_reprotect_floor(...)` that every re-protect site calls:
- The price to place is `base` (what the site would have placed — the DB `stop_price`, or the
  requested price) RAISED to the DB stop pointer's broker `stop_price` when that order is readable
  and was ever accepted. `get_order` returns terminal orders with their price, so a cancelled /
  expired / replaced / filled stop's level — the last protection the broker actually held — is the
  floor. `rejected` never rested and is ignored.
- **It NEVER refuses. Fail direction, deliberate and the opposite of the 08-10 live-stop floor:**
  NULL pointer, `get_order` → None or raising, no `stop_price` on the order, a raising pointer read
  → `base`, and the placement goes ahead exactly as before. An unprotected position is strictly
  worse than a stop that is ~1R low. The floor only ever RAISES the price it is handed.
- Sites: coverage place branch (pointer read FRESH from the row — an in-memory copy can be stale;
  this covers `retry_failed_coverage_repairs`, `sync_positions`, both `execute_partial_exit`
  re-protects and `_handle_oco_parent_cancel` without threading a parameter); sync orphan
  remediation (the dead order the loop already read — no second broker call); `trade_stream`
  partial-exit restore (reads the CURRENT stop's price BEFORE cancelling it — the cancel-then-lower
  shape); full-exit restore (the pointer is nulled only on the fill commit, so it still names the
  cancelled stop; its `SELECT` now fetches `stop_order_id`); `update_stop` after a terminal old
  stop (`new_stop_price = max(requested, dead stop's price)` — the live-stop REFUSE floor and the
  unreadable-REFUSE path are untouched).
- Durable: `stop_reprotect_floor_applied` audit row (db price, placed price, pointer, status,
  site) + `logger.warning` ONLY when the floor raised the price; every no-truth path is a quiet
  info line. No new `stop_price` writer — the place branch records both prices in its own
  `stop_coverage_repaired` row and the DB keeps understating (the signed safe idiom);
  `update_stop`, already the authorized writer, writes the floored price.

**The one behavioural consequence — an operator fork, NOT decided here.** If the market has
ALREADY traded through the last broker level (that stop partially filled, then died), the floored
placement breaches → `_is_stop_above_market` → ONE alert, converge, no stop, operator decides —
exactly what happens today whenever the DB is accurate (signed 2026-06-23). Before #600 a
stale-low DB price could instead be accepted below market, re-arming the position at the ORIGINAL
stop as an accidental lower net. (a) keep the signed breach convergence (shipped — no new policy);
(b) on breach at the floored price, fall back to the DB price = a new two-tier placement rule and
a stop the strategy never signed — operator's call only. Pinned:
`test_place_branch_floored_price_that_breaches_converges_exactly_as_before`.
**✅ OPERATOR RULING 2026-09-03: (a) — KEEP the signed breach convergence. No change.** Asked for the recommendation and the reason, and took it: the breach-and-converge behaviour is what he already signed on 2026-06-23 for any breach, and (b) would mean inventing a two-tier placement rule for a path that has fired twice in the system's life. **This fork is CLOSED — do not re-open or re-litigate it without him raising it first.**

**REACH — where the floor can and cannot act (stated, not built).** The floor reads the DB stop
pointer, so it acts wherever that pointer still names the stop whose level matters at re-protect
time: (a) `trade_stream`'s partial-exit restore — the pointer is LIVE when it reads it (the
cancel-then-re-place shape) → fully closed; (b) `sync_positions` at 16:05 when a DAY stop expired
at 16:00 and the WS `expired` event (~16:15, #507) has not yet arrived — the pointer still names
the expired order → closed; (c) any re-protect after a missed / late WS event or a container
restart, and the stale red-unknown / red-dead pointers once `_try_adopt_existing_stop` or the
stop-ack watchdog has re-synced them to the live successor. **It CANNOT act in the common intraday
path:** a WS `canceled`/`expired`/`rejected` for the stop the pointer names reaches
`_handle_cancel_or_reject` section 2, which NULLs `stop_order_id` unconditionally
(`cancel_or_reject_null`, the signed T1.5a fail-safe — assume naked, Path C remediates) and never
re-places; the 30-second stop-ack watchdog then re-arms at `orb_low` (at the trade's `stop_price`
since 2026-11-21, #728), or the 5-minute retry /
16:05 sync at the DB price — and by then there is no pointer to floor against. That WS handler
holds the cancelled stop's `stop_price` in hand when it nulls. **Preserving that level (or the
successor id from the `partial_exit_breakeven_unverified` audit row) so a later re-protect can
floor against it is a change to signed trade-state behaviour → an operator fork, recorded in
PLAN.md, not built here. ✅ **OPERATOR APPROVED 2026-09-03 — BUILD IT FRIDAY 2026-09-04** (his words: *"go with the rec, build fork 2 friday"*). The reason it was recommended, and the reason it must not be quietly dropped: WITHOUT it the #600 floor is effectively DARK on the common intraday path — the paths it does cover (b) and (c) above are the rarer ones. Scope: preserve the cancelled stop's level at the point `_handle_cancel_or_reject` §2 nulls the pointer, so a later re-protect has something to floor against; the T1.5a assume-naked fail-safe itself does NOT change. Sonnet-class (Fable capacity is gone until Friday evening). Tracked on #600's PLAN.md line.** Chasing Alpaca's `replaced_by` one hop for the red-unknown pointer is
the same class of follow-up. The full-exit restore path is covered only when the sell's reject
event beats the stop's cancel event (rare — the stop is cancelled first). Out of class, unchanged:
`trade_stream` entry-fill remediation and the stop-ack watchdog place at `orb_low` (first
placement / a documented lower fallback the EOD trail corrects) — *no longer true: the watchdog
moved to the trade's `stop_price` on 2026-11-21 (#728) and the entry-fill remediation + DB-failure
fallback on 2026-12-20, `orb_low` only for a row with no stop price; owner `safeguards.md`
2026-12-20*; `_replace_stop_leg_via_cancel_new`
places the caller's price and a second partial per trade is not reachable unattended. Direction:
every site here is sell-side (`place_stop_order` defaults to sell, `_live_sell_stops` filters sell
stops), so raise-only is the right direction everywhere the floor runs.

**Tests:** `tests/test_600_reprotect_floor.py` — the pure helper (every status, no-truth, never-
below-base property), the wrapper (fail-open on None/raise, no read on NULL pointer, audit only on
raise), and BOTH directions at every site: stale-low placed at the broker level AND a legitimate
placement with nothing to compare against still happens at the DB price. Mutation-proved:
inverting the floor reddened 8 tests, making the wrapper REFUSE on no-truth reddened 11, making
the place branch ignore the floored price reddened the ticket test. The 08-10 suite passes
unchanged. Deploy: `broker/` + `trade_stream` run on apollo-execution → `deploy.sh execution` AND
`market-agent` (the sync / retry jobs).

### 2026-09-03 — #482: counterfactual stops and harvests are RECORDED beside every MAGNA53 fill, era-stamped (RECORD ONLY — no exit rule, stop, target, size or admission changed)

**Trigger**: operator 2026-09-03 — *"After every analysis you just give the opposite rec, I
don't trust any of this."* Four stop findings in three days each reversed the last, and each
ran on a different re-slice of history: Phase 3 (`docs/analysis/545p3_day1_stop_target_runner_
sweep_2026-09-03.md`) found ORB-low and 0.5×ADR beat the live `entry − 2R` stop on the
ADMITTED population, which conflicts with the 08-16 read the live stop was signed on (43
reconstructed April–May trades). Both reads are sound for their population; the populations
differ and nothing said so. His added requirement, verbatim, is a design constraint: *"even if
we stop looking explicitly at entries with the counterfactual, there's still possibility that
we'll be updating our filters, etc. as we observe live EPs, i.e. if i see we miss one i'd
suggest it so we can update to catch it."* The admitted population WILL move under any forward
recorder (P1: a real EP must never be missed); it must not silently corrupt the accrual.

**What is recorded** (`agents/market_intelligence/live_fill_counterfactuals.py`, table
`mi_live_fill_counterfactuals`, job `live_fill_counterfactuals` 18:04 ET Mon–Fri). For every
MAGNA53 fill in `mi_live_trades` filled on/after 2026-08-16 (era C, the current stop's own
population), ONE row per arm, each settled on the SAME stored bars through the SAME
`exit_logic.apply_daily_exit_step` ladder the live tracker calls, each rule one sentence:
- `live_actual` — what the real trade did (`total_pnl ÷ placed risk`).
- `live_replay` — the live rule walked on the same bars: the per-fill fidelity check. A
  counterfactual is quotable only where this agrees with `live_actual`.
- `stop_orb_low` · `stop_adr_050` · `stop_adr_075` — the stop sits at the ORB low / entry −
  0.5×ADR20$ / entry − 0.75×ADR20$; everything else is the live ladder; the +2R partial target
  stays pinned to `entry + 2·(entry − ORB low)` (Phase 3 §6: the pin is what makes any stop
  tolerable).
- `harvest_no_breakeven` — live stop; 1/3 off at +2R; the stop does NOT move to entry after the
  partial. Tests the +0.33R unit effect (26 of 54 partial-takers end at exactly +0.33R).
- `harvest_trail_only` — live stop; no partial ever; hard stop + SMA trail on the whole
  position. Tests whether the partial itself caps the winners (0 of 26 closed live trades has
  reached 4R).
- `harvest_t3` — live stop; 1/3 off at +2R; the remaining 2/3 sold at the close of the 3rd
  session after the partial (hard stop stays; no breakeven, no trail post-partial). Phase 3's
  one direction-only runner (+16R on 55 takers, three names carrying 80%).
R is in each arm's OWN units (pnl ÷ (entry − its stop)) so a wider stop is not flattered;
`realized_pct` and `pnl_adr` are size-free. ADR20 is the mean (high−low)/close over the ≤20
stored sessions before the alert (NULL below 10 — recorded and counted, never substituted;
the two ADR arms then close `unscoreable`). ADR$ is anchored at the ENTRY (Phase 3 anchored
at the ORB high; `adr20_pct` is stored so that frame can be rebuilt).

**The era stamp** — every row carries `exit_era` (A/B/C) + `exit_rules` (stop mode, partial,
trail, breakeven, ladder partial) + `admission_era` (the latest admission switch on/before
the alert, dated by the FIRST SESSION whose ORB admission ran under the rule — a rule that
flipped after 09:45 ET admitted nothing that day: 08-20 gap floor 9% · 08-24
lattice/separation/shortlist · 08-26 RT universe · 08-28 rubric v4 + RT gap authority ·
08-31 extension cap 50 + RS slot rank) from
`rule_eras.py` — the ONE dated switch table `scripts/ep_replay.py` and `system_review.py`'s
era pins now also read — PLUS the alert row's own admission-time stamps copied verbatim
(`rubric_version`, `score_tier`, `ep_score`, `judge_grade`, `judge_tier`,
`grade_engine_authority`, `setup_class`, `baseline_floor_tier`; since the 2026-11-28 build also
`ep_score_scale`, the alert row's own score-scale tag — a counterfactual row's `ep_score` is
on the scale of its ALERT, so read it through `ep_rubric.score_on_current_scale` before banding
scores across that date). The question this lets a
reader answer that pooling cannot: *within one admission regime, which stop wins — and does
the winner flip at a regime boundary?* When the operator adds a filter after a missed EP, the
rows before and after carry different labels and are read apart. ⚠ SAME-COMMIT RULE: an
admission-criterion change lands as a change-log entry in `magna53_ep.md` AND a row in
`rule_eras.ADMISSION_SWITCHES` (a test pins that every row cites a dated heading there; the
reverse is not mechanically decidable).

**What it mirrors, and where it deliberately differs.** The walk re-implements
`scripts/ep_replay._walk_leg` — the only mechanics validated per-trade against real fills
(44/44 · 33/33 · 29/30 · 25/30) — because that harness cannot be imported into the market
agent; parity is pinned by test on identical bars. Deviations, each stated in the module:
a 40-session horizon (open beyond → `horizon` with a MARK, never a return); a missing session
BLOCKS the walk and is retried nightly, then written `abstain` after 5 further sessions
(never leapt — the #616 rule); one fractional share instead of the row's integer count.
Missing day-0 minutes → the same pending-then-abstain path. Same-bar stop-and-target →
`abstain` (order unknowable at 1-minute grain).

**THE LINE, verified in code and pinned by `tests/test_live_fill_counterfactuals.py`:** the
recorder's ONLY write target is its own table (+ `mi_audit_log`); it never writes
`mi_live_trades` / `mi_live_orders`, never calls the broker, imports nothing from `broker/`
but the pure `exit_logic` ladder, and nothing in any grading / entry / sizing / ordering /
safeguard path imports it. The acceptance test captures every SQL statement the run executes
against a fake pool and asserts no write names anything but the recorder's table, and that
the served `mi_live_trades` row is byte-identical after the run. A total recorder failure
(every arm raising, every write raising) leaves the live trade untouched: counted errors +
audit rows, no Telegram, the job returns. Write-once (`UNIQUE (trade_id, arm)`, `ON CONFLICT
DO NOTHING`).

**Gate**: `data_gated_reviews.yaml` → `live_fill_counterfactuals_first_read_482`, own gate
(not a rider on `exit_tune_cohort_review` — that counts closed trades incl. ones this recorder
cannot settle; its question is the exit forensic), at 20 live era-C fills whose `live_actual`
and all three stop arms are settled, read PAIRED and SEGMENTED by `admission_era`. Any
change it motivates is CHANGE_PROCESS + operator sign-off + backtest (THE LINE).

**Reversion-flag**: n/a — a record, not a rule. Disable = remove the scheduler job; the table
stays (kept forever, same class as `mi_exit_path_shadow`).

**Status**: BUILT 2026-09-03, working tree. Deploy: `market-agent` (the job runs there; the
schema lands on boot) **then `execution`** — no `broker/` or `execution_routes` file changed
and the recorder module is absent from `scripts/exec_loaded_modules.txt`, but `db.py` and
`scheduler.py` are on that list, so the scope-drift guard will (correctly) demand the second
step; execution's behaviour is unchanged by either edit (an additive table + an
intelligence-only job registration).

### 2026-09-06 — BUG FIX (#545 follow-up): `live_replay` now follows MAGNA53's live partial/breakeven level instead of a hardcoded +2R (RECORD ONLY — no exit rule, stop, target, size or admission changed)

**Trigger**: same day #545 flipped MAGNA53 live to a +8R partial and a NEW price-armed
breakeven at +3R (`mi_strategies.profit_trigger_r` / `.breakeven_arm_r`,
`order_manager.scan_profit_triggers` / `.scan_breakeven_arms`). `live_fill_counterfactuals.
TARGET_R` was a hardcoded module constant every arm walked regardless — from the next
settled fill, `live_replay` would walk +2R while `live_actual` followed +8R, disagreeing on
every new row and failing the fidelity gate the whole table exists to police (module
docstring, `THE ARMS`).

**The fix**: `resolve_target_r` / `resolve_breakeven_arm_r` (local to the recorder —
duplicated, not imported, since the recorder may import nothing from `order_manager`;
pinned byte-for-byte against the originals by `tests/test_live_fill_counterfactuals.py`)
read `db.get_strategy_exit_overrides` ONCE per run. Every arm that IS "the live ladder"
(`live_actual`, `live_replay`, the three `stop_*` arms) now walks the resolved level;
the price-armed breakeven is modelled in `walk_arm` as a decoupled trigger (raise-only,
composes with the SMA trail and the at-partial breakeven via `max()`) with the SAME
same-bar ambiguity abstain `scripts/ep_replay._walk_leg` uses (`day0_stop_and_breakeven_
same_bar` / `fwd_stop_and_breakeven_same_day`). The three fixed harvest arms
(`harvest_no_breakeven` / `harvest_trail_only` / `harvest_t3`) are UNCHANGED — each is a
DECLARED mechanism probe at its own stated +2R, not "whatever's live."

**New arm — `harvest_legacy_2r`** (operator: *"do we track the old strategy to constantly
compare"*): walks the RETIRED rule forever — 1/3 at +2R, breakeven at the partial only, no
price arm, live stop, SMA trail — exactly what `live_replay` itself walked before this fix,
preserved deliberately so old-vs-new stays a continuous live comparison.

**No history rewritten**: existing rows (write-once) keep their meaning unchanged. A new
column, `breakeven_arm_r` (NULL = no price-armed breakeven for that arm), joins `target_r`
(now the arm's ACTUAL partial multiple, not always the module constant) and `target_price`
so a row states the exact levels it was walked under; old and new rows can never be pooled
blindly. A re-run only ever fills in arms not yet written (`UNIQUE (trade_id, arm)`) — it
never re-frames a settled row.

**Status**: BUILT 2026-09-06, working tree. Deploy: `market-agent` (schema `ADD COLUMN IF
NOT EXISTS breakeven_arm_r` lands on boot) — same scope-drift note as the #482 entry above.

### 2026-08-24 — BUG FIX (#591): the day-1 stop-out closed the row while a profit-take was still resting at the broker (TRADE STATE — operator-signed; no exit rule, stop, target or size changed)

**Trigger**: #588's audit (entry below) surfaced it and deliberately left it open as
state, not recording. **ETON 2026-08-14, live money**: 17 entered; 09:35 the +2R
carve-out placed a resting limit for 5 and armed a stop on 12; 09:45:11 the 12-share
stop filled and `attempt_day1_reentry` closed the row at `remaining_shares = 0` while
five real shares sat live at the broker. The limit did not fill until 15:58:02, for
**+$21.89**. For six hours the books said flat. Prod pins it: audit rows
`r3_day1_reentry_blocked ETON 09:45:11` and `position_unprotected: live stop qty 12 <
17 shares held` at 09:45:00; `mi_live_orders` id 295 (qty 5, `purpose='partial_exit'`,
`filled_at` 19:58 UTC) — the order carried its purpose label, so
`get_pending_exit_qty(367)` would have returned 5 at 09:45 and this fix would have
fired on the incident it is named after.

**Operator sign-off (2026-08-24).** Put to him as a fork — when the day-1 stop fills
and a +2R limit is still resting, keep the trade open or cancel the resting order? His
ruling: *"if profit take is pending then why close it?"* The fork was false; cancelling
a resting, profitable order was never a real option. **It is a bug, not a design
choice.** That ruling is the authority for this change and for nothing wider.

**The fix.** `attempt_day1_reentry` computes `new_remaining = remaining_shares −
shares-the-stop-actually-sold` and, when that is above zero, writes `status='filled',
remaining_shares=<new>, stop_order_id=NULL` and RETURNS — no close, no `closed_at`, no
re-entry. Whatever exit owns the outstanding shares closes the trade on the real final
state (`_finalize_partial_exit_locked` closes at zero, #566). Nulling the pointer is
what keeps `_check_day1_reentry` from re-processing the row (its scan requires a
non-null `stop_order_id`), so no duplicate stop leg can be appended.

**Deliberately the same trigger as the websocket path.** `_process_stop_fill` has
branched on `new_remaining > 0` since #566. Path divergence between the two stop-fill
handlers is the root cause of this entire bug family (#566 fixed websocket; #588 found
polling still broken), so they must branch identically. ⚠ That makes this a
**superset** of the literal ruling: it also holds the row open when shares remain and
*no* exit order is working — the state #566 already produces on the websocket path.
Stated plainly rather than smuggled; narrow it on request.

**Stale-mirror corner.** `get_pending_exit_qty > 0` while `new_remaining == 0` means
the broker's confirmed stop fill consumed shares our `mi_live_orders` mirror still
reserves — the broker cannot fill shares held for another order, so the MIRROR is
wrong. Per ADR 0008 the confirmed broker event wins: the row closes, and
`pending_exit_mirror_stale` is logged. `remaining_shares` is never inflated to match a
mirror already known wrong.

**Also shipped — the cancelled-spelling correction (money-path behaviour).**
`get_pending_exit_qty` listed only the double-l `cancelled` as terminal, so an exit
order Alpaca spelled `canceled` counted as still working forever. That UNDERSTATES
coverage: every caller sizing a stop against it (`update_stop`,
`_ensure_stop_coverage`) placed a stop too SMALL. **Enumerated across the live and
paper book before shipping — it changes the pending-exit quantity on ZERO trades**
(`scripts/probes/_591_state_capture.sql` Q2/Q2B: every `partial_exit`/`full_exit` order
in the book is `filled`).

**Guard adjusted.** The `exit_share_sum_mismatch` L1 invariant (#588) excluded trades
with an exit still working at the broker, *because* the row used to close early. That
state can no longer occur — the check only looks at CLOSED rows and the row now stays
open — so the exclusion would MASK any other path that closes a row early instead of
suppressing noise. **Removed**; cutoff `2026-08-24` unchanged. Verified against prod
first: unbounded it returns the same two known-bad legacy rows (ETON 08-14, FPS 06-01)
it already returned with the exclusion in place, and **0 rows** at the cutoff.

**Anticipated effect**: on a partial-qty day-1 stop fill the row stays open at the
outstanding shares instead of closing at zero; booked P&L and every downstream
`mi_sell_discipline_records` figure reflect the real final state. Zero change to the
common case (full stop-out, nothing resting) and zero change on today's book from the
spelling correction.

⚠ **Consequence to expect, not a regression.** A held-open row is `status='filled'`
with `stop_order_id=NULL`, so `check_naked_position` can flag it and the broker
classifier will call it REAL NAKED when only a limit (not a stop) covers the remainder.
That alarm is TRUE — those shares have no stop. The old bug hid them by closing the
row. `_ensure_stop_coverage` sizes from broker truth minus pending exits and so places
nothing while the limit reserves them. Identical state to what #566 already produces on
the websocket path; no safeguard was touched.

**Evidence**: 1 live incident (ETON) — single-case, flagged as such; plus the
book-wide prod enumeration above for the spelling correction (N=0 affected) and for the
invariant exclusion removal (N=0 at cutoff, 2 unbounded legacy). Both fixes
mutation-proven: reverting the guard reddens 4 tests and restores the close-at-zero;
reverting the spelling reddens 2.

**Reversion-flag**: REFINEMENT of the 2026-08-24 #588 entry below — it fixed the
RECORDING and explicitly deferred the state question to the operator. He has now ruled.

**Status**: shipped, awaiting field validation (next partial-qty day-1 stop fill).

**Tests**: `tests/test_day1_stop_leaves_row_open_591.py` (13);
`tests/test_exit_share_double_count_588.py` retargeted —
`test_r3_close_state_is_byte_identical` became
`test_r3_close_state_is_unchanged_when_nothing_is_resting` at held=0, because held=5
is exactly the case the ruling changed.

---

### 2026-08-24 — BUG FIX (#588): the day-1 stop leg recorded the whole tracked position, double-counting a resting partial (RECORDING ONLY — no exit rule, stop, target or size changed)

> ⚠ **SUPERSEDED IN PART by the #591 entry above (2026-08-24).** The two items this
> entry flagged as the operator's call — the row closing at zero with a carve-out
> resting, and the single-l `canceled` spelling — have both been ruled on and shipped.
> The invariant's "no exit order still working" exclusion described below has been
> REMOVED. Read this entry for the recording fix and the ETON forensics; read #591 for
> the current state behaviour.

**The defect.** `order_manager.attempt_day1_reentry` booked the stop-out exit leg at
`mi_live_trades.remaining_shares` — the tracked position — instead of the shares the stop actually
sold. When a +2R carve-out has been PLACED but has not FILLED, `remaining_shares` is still at its
pre-partial value (the deferred-commit pattern), so the stop leg absorbs the carve-out's shares and
they are counted a second time when the limit later fills.

**ETON 2026-08-14, live money.** 17 entered. 09:35 the carve-out placed a resting limit for 5 and
armed a breakeven stop on 12. 09:45:11 the 12-share stop filled and the leg was written as **17**
(prod audit: `r3_day1_reentry_blocked` at 09:45:11; `position_unprotected: live stop qty 12 < 17
shares held` at 09:45:00; `mi_live_orders` shows that stop `filled_qty=12`). 15:58:02 the limit
filled 5. `sum(exits[].shares) = 22` on a 17-share trade; booked **$19.3236 / +0.5187R** against a
true **$20.0796 / +0.5390R** — a winner under-stated by $0.76.

**Why PLTR (2026-08-04) escaped — two independent reasons, both needed stating:**
1. Different write path: PLTR stopped on day 14 → `trade_stream._process_stop_fill`, which since
   #566 books the ACTUAL fill quantity. ETON stopped on day 1 → `attempt_day1_reentry`, which #566
   gated ENTRY into (`full_stop_out`) but never fixed inside.
2. Different partial state: PLTR's partial had filled and COMMITTED two weeks earlier (6 → 4), so
   `remaining_shares` was already net. ETON's rested unfilled for six hours and filled AFTER the stop.

**The fix.** `attempt_day1_reentry` takes the stop order's `filled_qty`; with no quantity available
it falls back to `remaining_shares − get_pending_exit_qty()` — the same subtraction `update_stop`
already applies for exactly this reason — and emits `stop_leg_shares_netted` when the correction
bites. Both callers now hand over the quantity they already hold: `_check_day1_reentry` (which
fetched the filled stop order and dropped its `filled_qty` — the live hole) and
`_process_stop_fill`. With no resting exit order the recorded leg is byte-identical to before.

⚖ **THE LINE.** The share count feeds only the exit leg, its P&L and the Telegram text. The R3
gate, the re-entry decision, `remaining_shares` and `status` are untouched, and the R3-disabled
close still writes `status='closed', remaining_shares=0, skip_reason='block:r3_reentry_disabled'`.

⚠ **The state gap this deliberately does NOT close — operator's call.** Unlike the two writers
#566 fixed, `attempt_day1_reentry` has no partial-qty branch: it still closes the row at
`remaining_shares = 0` even when a carve-out is resting at the broker (ETON: 5 real shares sat
outside the books for six hours). That is state, not recording, so it is surfaced rather than
changed. Reachability today: the websocket path is gated by `full_stop_out` (#566); the polling
path `_check_day1_reentry` is not.

**Guard.** New L1 invariant `exit_share_sum_mismatch` (`audit_invariants.py`) — a CLOSED,
single-attempt trade whose exit legs do not sum to `entry_shares`. Narrowed so a breach means a
real write-path defect: closed only; `entry_attempt = 1` (a re-entered trade legitimately exits a
multiple of `entry_shares`); every leg must carry `shares`; float tolerance; **and no exit order
still working at the broker** — while a +2R carve-out rests, a CORRECTLY recorded ETON reads 12 of
17 (the row is already closed at zero) and an unguarded check would alarm on the very shape this
fixes; ETON's limit rested six hours and filled 17 minutes before the 16:15 sweep. Bounded to rows
closing on/after 2026-08-24, so the pre-fix rows below do not alarm nightly while the operator
decides on a backfill. Verified against prod: **0 rows** at that cutoff, exactly 2 unbounded
(ETON, and FPS below) — the exclusion clause suppresses neither.

⚠ **Latent, NOT fixed — operator's call because it moves money-path behaviour.**
`get_pending_exit_qty` filters `status NOT IN ('filled','cancelled',…)` but Alpaca emits BOTH
spellings (prod today: 29 `canceled` vs 55 `cancelled` on stop legs). A carve-out cancelled with
the single-l spelling would read as still-resting, and `update_stop` subtracts that helper when it
sizes a protective stop — so correcting it would make a live stop cover MORE shares. Provably a
no-op on the current book (every `partial_exit`/`full_exit` order ever written is `filled`), so it
is filed rather than shipped. The new invariant lists both spellings on its own copy of the clause,
which is read-only and changes nothing.

**Existing rows — NOT corrected; backfilling is the operator's call.** Across the whole live+paper
book (59 trades carry exit legs) 9 have `sum(exits[].shares) ≠ entry_shares`; 7 are legitimate or older
classes (5 re-entered trades whose legs correctly sum to 2× entry; one 2026-04 legacy repair leg
keyed `qty`; one backfilled leg 2 shares light). **This defect: ETON only, P&L delta +$0.76.**
Separately, **FPS (paper, 2026-06-01)** records one 28-share leg against 163 entered — a different
defect (an 81-share fill on a CANCELLED stop plus a 54-share reduction never committed to `exits`),
under-stating it by at least $273.40. Capture: `scripts/probes/_588_exit_share_audit.sql`.

**FIXED AT THE WRITE SITE 2026-08-26 (#590) — the cancelled-stop half.** `_handle_cancel_or_reject`
section 2 (the stop-leg cancel path) nulled `stop_order_id`, decided whether to alarm and returned,
**never reading `order.filled_qty`** — so a stop that partly filled and was then cancelled dropped
those shares. #566 had added exactly this commit for a cancelled PARTIAL-EXIT order (section 3) and
not for the stop leg, which is the primary cancel path for every live trade. The handler now commits
the fill through `finalize_stop_fill` (idempotent per `order_id`; decrements rather than closing per
#566) BEFORE anything else, then re-reads the row — the "Position unprotected (N sh)" alarm would
otherwise quote a share count the fill had just made stale, and must not fire at all when the fill
closed the position. **The LIVE book can hit this**: nothing about the path is paper-specific, and
our own machinery cancels live stops routinely (the #508 leg-safe reduce, the #523 widen, the
breakeven replace, EOD cleanup). Tests: `tests/test_590_cancelled_stop_partial_fill.py`.

⚠ **The 54-share half is NOT closed, and cannot be attributed from the rows in this repo.** Two
paths could have dropped it and only a prod read distinguishes them: (a) a limit/OCO partial-exit
order that partly filled and was then cancelled — **already fixed**, by #566 on 2026-08-14, which is
after the 2026-06-04 event; (b) the WS fill event for the partial-exit sell arriving BEFORE
`execute_partial_exit`'s `mi_live_orders` INSERT commits, so `_handle_fill` resolves no tracked
order and falls to its branch 4 "Untracked fill" — Telegram only, **no DB write, shares dropped**.
Path (b) is still open and the live book can hit it. Neither `reconcile_order_states` nor anything
else re-derives an exit leg from a terminal `mi_live_orders` row (#123: reconcile "does not derive
trade close-out"), so a missed WS fill has no backstop at all — that gap is #597's territory, not
fixed here. The settling query: `mi_live_orders` for `trade_id = 183` with `purpose, status,
filled_qty, filled_at, cancelled_at, submitted_at` (#588's Q3 errored on a non-existent
`o.created_at` — use `submitted_at`).

**Correcting FPS's stored row is the operator's call and was NOT done.** It needs a committed
backfill script (never an ad-hoc `docker exec`, per #287), operator-signed, applying two exit legs
reconstructed from `mi_live_orders` — the 81-share stop fill and the 54-share sale — with their real
fill prices and times, then recomputing `total_pnl` and the matching `mi_sell_discipline_records`
row (`realized_pnl`/`realized_r`, which every exit-rule replay reads). The `exit_share_sum_mismatch`
L1 invariant is bounded to rows closing on/after 2026-08-24, so FPS does not alarm nightly either
way.

⚠ **The reported "exits array out of chronological order" does NOT exist.** Checked book-wide:
**0** trades have an `exits` array whose `time` values descend. ETON's array is `[stop_hit
13:45:11Z, partial_profit 19:58:02Z]` — ascending, and the fill order it records is correct; what
happened first was the partial's *trigger* (09:35), which is not what the array stores. Once the
stop leg reads 12 the array reconstructs correctly. No sort-on-write was added. (One 2026-04-23
legacy repair leg carries `at` instead of `time` and is skipped by the ordering check.)

### 2026-08-23 — RECORD OF OBSERVED STATE: four exit runtime toggles are ON in prod; the flips were never logged here (NO behaviour change in this entry)

**Found by `scripts/live_rules.py` (drift rule: a toggle ON in `mi_safeguard_state` whose every
doc mention still reads "shipped dark / default OFF").** This entry records what prod says, so the
newest-first reader stops concluding these mechanisms are dark:

| toggle | mi_safeguard_state | since (DB `last_transition_at`) |
|---|---|---|
| `partial_exit_leg_safe` | global = **on** | 2026-08-04 22:52 UTC |
| `entry_ask_aware` | live = **on** | 2026-08-07 (already recorded in `magna53_ep.md`) |
| `profit_take_resting_limit` | live = **on** | 2026-08-10 21:15 UTC |
| `profit_take_oco` | live = **on** | 2026-08-17 15:03 UTC |
| `breakeven_at_broker` | live = **on** | (row carries no transition date) |

So the ACTING partial today is: intraday +2R trigger → resting GTC limit AT the target →
freed 1/3 protected by an OCO (limit at target + stop at breakeven) → remaining shares' stop to
breakeven at the broker, with leg-safe stop handling on bracket orders. The earlier "SHIPPED
DARK / default OFF" entries below were true when written; the flips themselves were made via the
operator-only flip SQL those entries document. This entry changes NOTHING — it is the missing
record. Discipline going forward: **a toggle flip gets its own dated line here in the same day.**

### 2026-08-23 — #585: the weekly setup review now reports only current-rule-era cohorts (REPORTING ONLY, no exit rule/stop/size changed)

**The bug**: the 2026-08-23 weekly review's setup-review section said *"5 trades reached ≥+2R and
still closed red — winners converting to losers"* as a live open question. Ground truth: of the 7
live trades that ever reached ≥+2R (MANE, PLTR, QBTS, SMCI, FIGS, ETON, NVCR), 4 predate
`PROFIT_TRIGGER_R` going live 2026-08-01, and **none** were entered on/after the 2026-08-16 stop
change — the date "R" itself is measured under (see the R-unit note above: `peak_r`/`realized_r`
use `entry − hard_stop`, which widened on 08-16). The operator caught it; the system should have.

**The fix** (`agents/market_intelligence/system_review.py::_setup_performance_section`): every
"Questions for you" ask in the setup review is now re-checked against only the trades entered
under the CURRENT rule — `_PROFIT_TRIGGER_ERA_START` (2026-08-01) for the exit-reason-concentration
ask, `_STOP_GEOMETRY_ERA_START` (2026-08-16) for the winners-converting-to-losers and stop/ADR
asks, since those two read `peak_r`/`realized_r`/`stop_per_adr`. When the current-era sample is too
thin to carry the ask, the review says so ("N trade(s) under the current rules — not enough to
ask") instead of asking the blended question or going silent. Same era-scoping principle already
applied to `data_gated_reviews.yaml`'s `exit_tune_cohort_review` predicate (commit `8fbce666`,
2026-08-22) — bump both boundary constants in the SAME commit as any future exit-rule change.
Zero-authority, reporting-only (THE LINE): no threshold, stop, or entry rule changed.

### 2026-08-16 — MAGNA53 protective stop → entry − 2R at half size; +2R target pinned to the ORB R (OPERATOR-SIGNED, THE LINE)

**Trigger**: `docs/roadmap/ep_profitability_program.md` §0c/§0c-pre (2026-08-16) — the live cohort
keeps −0.91R of a reached +1.54R, 10 of 12 losses print ≈ −1.00R, and the median adverse excursion
while held is −1.97R: the ORB-low stop exits inside the normal noise path of a working EP. The
operator described the bounded rule; §0c-pre ran it as a real arm; he signed it 2026-08-16.

**Change** (implementation in `order_manager.prepare_orb_order` + `scan_profit_triggers`; the
authoritative full-field entry lives in `magna53_ep.md` change log 2026-08-16 — one home, this
entry cross-references because this file owns the exit ladder the stop anchors):
1. Placed stop = `entry − 2R`, `R = entry − ORB_low` (`2·ORB_low − ORB_high`). ORB low still
   defines R; it is no longer the exit.
2. Size halves **by the sizing formula** (distance doubled ⇒ shares halve) — dollar risk per
   trade unchanged; NO second multiplier (that would quarter the position — test-pinned).
3. 🔴 Target unmoved: 1/3 off at the ORIGINAL `entry + 2·(entry − ORB_low)`.
   `profit_target_r_per_share` owns the frame (ORB-based for magna53; `entry − stop` for every
   other strategy; unframeable magna53 row ⇒ loud skip, never a fabricated level). Legacy open
   rows have stop == orb_low, so their target is byte-identical at flip.
4. **This file's ladder is untouched**: partial fraction/trigger cadence, breakeven
   (`max(stop, entry)` = entry under either stop), SMA10/20 trail, `update_stop`'s raise-only
   broker floor, OCO carve-out #566, partial accounting #567 — no diff in any of them.

**Evidence** (cited from §0c-pre): matched 43 reconstructed HIGH trades at equal dollar risk —
live ORB-low stop **SUM −6.0R, median −1.00** vs **2R stop at half size SUM +11.4R, median
+0.33**; 3R at a third size +12.2 but lower median/max → 2R chosen. Limits: one regime
(April–May 2026), reconstructed not lived, slippage/auction fills unmodelled, **out-of-sample
gated on `mi_exit_path_shadow` ≥ 20 closed positions (~early October)** — that shadow's
`stop_ref` prefers `orb_low`, so its R record stays unit-consistent across the change.

**R-unit note for every reader of this file's measurements**: `mi_sell_discipline_records`,
`pivot_stop_shadow`, `giveback_shadow` define R = `entry − hard_stop` (actual placed risk) — for
NEW trades that unit is the 2R stop distance, so the same price move reads as ≈ half the old
numeric R there. `kill_scale_bands` (pnl/risk_dollars) and `mgmt_judge` (`entry − orb_low` by
design) are unit-stable. Do not mix the two frames in one table without normalising.

**Reversion-flag**: REVERSAL of the founding ORB-low stop (operator's `EP_TRADING_RULES.md` §B,
2026-03-27). Prior reasoning wrong, not incomplete: it read a touch of the ORB low as
invalidation; measured, the typical trade goes ~2R against and the names that dipped past −2R
still summed +13.9R — at −1R nothing is decided. Hard revert = restore `stop_loss_price =
orb_low` in `prepare_orb_order` + drop the target frame in `scan_profit_triggers` + redeploy
(market-agent + execution). No dark toggle exists for a stop level.

**Status**: **LIVE — deployed and verified 2026-08-16** (commit `561a8c6f`; full field entry +
prod verification against real trades is in `magna53_ep.md`'s 2026-08-16 change-log entry —
this entry cross-references, see there). Tests `tests/test_2r_stop_change.py` (14 behavioural;
7 mutations each reddening the named test).

### 2026-08-15 — BUILT (#566): OCO on the freed 1/3 at +2R + the accounting fix — SHIPPED DARK, default OFF

**Status: BUILT, NOT DEPLOYED, toggle (`profit_take_oco`) DEFAULT OFF** — true when written; see
the 2026-08-23 "RECORD OF OBSERVED STATE" entry above for the current flip. Implements the
2026-08-14 operator-signed proposal below (design unchanged — do not re-litigate it there). Both
defects in ONE change, as directed: the protection hole (defect 1) and the accounting hole
(defect 2).

**Protection half — the order shape (new runtime toggle `profit_take_oco`, default OFF):**
- At +2R, steps 1 (reduce stop to 2/3, cancel-then-new leg-safe) and 2b (price-only replace of
  the 2/3's stop to breakeven, gated on `breakeven_at_broker`) are **byte-for-byte unchanged**.
- Step 2, when `profit_take_resting_limit` AND `profit_take_oco` are both ON: the freed 1/3 is
  sold with **ONE OCO** (`alpaca_client.place_oco_sell`) — GTC limit at the +2R target +
  sibling GTC stop at **breakeven** (`max(current stop, entry)` — never below the stop the
  shares already had). Probe shape B verbatim: `order_class=oco` + top-level `limit_price` +
  `take_profit.limit_price` (bare limit_price → 40010001, banked fact) + tick-rounded
  `stop_loss.stop_price`. The limit **stays resting** — no cancel/re-place-on-price shapes
  (operator constraint). A parent returned without a stop leg is cancelled + raised
  (naked-third guard — a limit-only third IS the ETON hole).
- Both sides are mirrored into `mi_live_orders`: parent `purpose='partial_exit'`, held stop leg
  `purpose='stop_loss'` — the leg is **hidden from `get_open_orders` while held** (banked probe
  fact), so that row is the mirror's only record of it and what routes its fill.
  `stop_order_id` keeps tracking the 2/3's stop only; the trail governs the 2/3 only (the OCO
  stop stays AT breakeven by construction — `update_stop` sizes `remaining − pending exits`).
- No stop/entry anchor to price the sibling (both NULL) → falls back to the plain resting limit
  with a loud `partial_exit_oco_fallback` audit row — never a broken OCO, never worse than today.

**Accounting half — the invariant, enforced at every writer (NOT toggle-gated; these are
bookkeeping bug fixes enforcing already-signed intent, no order behaviour changes):**
- `trade_stream._process_stop_fill` + `order_manager._finalize_stop_fill_locked` (the two
  writers that zeroed ETON): a stop fill now decrements by the **actual filled qty** — a
  partial-qty fill (the 2/3 stop firing while the third rests) leaves the row **OPEN** with the
  true remainder and books P&L on the shares that actually sold (ETON booked 17 when 12 sold).
  Only a fill that exhausts the position closes the row. Day-1 **re-entry is gated on a FULL
  stop-out** — re-entering on a partial-qty fill would double the position.
- `_finalize_partial_exit_locked`: remaining is **clamped at 0** (never negative — the −5) with
  a loud `remaining_shares_clamped` audit row when the books already disagreed; and a partial
  fill that exhausts the position now **closes** the trade (remaining=0 on an open row is the
  mirror-image lie).
- A cancelled partial-exit order that had **partially filled** commits its filled portion via
  `finalize_partial_exit` before any restore sizing (those shares sold; dropping them recreates
  the drift).

**Coverage checks audited for the held-leg blind spot (build flag 2) — the wrong-reading class:**
- `check_position_coverage` (15-min detector) — **FIXED**: counts an open sell OCO parent's
  unfilled qty as stop coverage (an open parent is broker-proof the sibling stop holds those
  shares; the pair lives/dies as a unit). A **plain** sell limit still counts for NOTHING —
  that limit-is-not-protection reading IS defect 1 and the detector must keep firing on it.
- `trade_stream._handle_cancel_or_reject` — **FIXED (the dangerous one)**: an OCO parent's
  cancel (which the broker emits when the sibling stop FILLS) no longer runs the plain-partial
  restore, which would have cancelled the 2/3's good stop and placed a full-size stop the
  broker rejects 40310000 — a genuinely naked position announced as protected. Now: leg
  filled → no action (the leg's own fill event owns accounting); leg dead/unreadable → the
  third IS uncovered → `_ensure_stop_coverage` from broker truth (idempotent), never a blind
  cancel-and-restore.
- `coverage_drift` D2 — **FIXED**: the tracking set now unions `mi_live_orders.alpaca_order_id`
  (managed exits are tracked there, never as trade-row pointers), ending the false
  "untracked open order" HIGH a resting GTC limit / OCO parent fired every 24h window.
- `trade_stream._handle_partial_fill` — **FIXED**: terminal-partial routing now resolves the
  trade via `mi_live_orders` when the order is not an entry/stop pointer (pre-fix, a resting
  limit's terminal state reported through partial_fill events was silently dropped).
- Audited, **no change needed**: `_ensure_stop_coverage`, `update_stop`, `sync_positions`'s
  orphan loop (all size `broker/remaining − get_pending_exit_qty`, and the OCO parent is a
  pending exit — targets already exclude the third); `_try_adopt_existing_stop` (the hidden leg
  can never be adopted, correct — adopting a leg would hand the trail a pair-bound order); the
  stop-ack watchdog (counts remaining unfilled sell orders incl. the parent, and its stop-sync
  no-ops on a limit-only book — benign, verified by trace).

**Documented interaction (emergent, stated not hidden): the trigger can RE-FIRE after the OCO
stop scratches the third.** `scan_profit_triggers` selects on `partial_taken=FALSE` (which only
flips on a partial-PROFIT fill) with a sticky in-hold `MAX(high)`; while the OCO rests, the
dedup-pending guard blocks re-fires — but if the OCO **stop** side fills (third out at
breakeven, no `partial_taken`), the pending order is gone and a later poll re-fires the
trigger: reduce the (now 2/3) stop to its own 2/3 and rest a fresh OCO third at the same
target. Risk never increases — every share stays behind a breakeven stop throughout — and
re-arming a resting sell at the target after a scratch is aligned with the operator's
keep-the-limit-resting intent; suppressing it would itself be a trigger-discipline change.
The Telegram announcement stays once-per-trade (`_profit_trigger_already_announced`), so a
re-fire acts quietly. Recorded so the first live occurrence reads as designed-emergent, not
as a bug.

**Partial fill of a multi-share OCO limit — the one unprobed outcome, decided in advance:**
a 1-share OCO cannot partial-fill, so whether Alpaca down-adjusts the sibling held stop leg is
**unverifiable without a broker fact we do not have; we do not guess.** What ships: accounting
commits only from actual fills (terminal events + the cancelled-with-fills commit above), the
coverage detector counts only the parent's **unfilled remainder**, and the first real
occurrence is flagged loudly (`oco_partial_fill_observed` audit + a Telegram line saying the
sibling-leg adjustment is UNVERIFIED) so it can be confirmed at the broker before it is relied
on. If Alpaca in fact cancels rather than adjusts, the parent-cancel path above re-protects.

**Prod-row repair (defect-2 damage already written) — PROPOSED, operator-run only (production
write; nothing here executes it):**
```sql
-- 1. Review the damage (expected: exactly the ETON row at -5):
SELECT id, ticker, account_mode, status, remaining_shares, total_pnl, closed_at
FROM mi_live_trades WHERE remaining_shares < 0;

-- 2. Repair, only after the SELECT shows exactly the expected row(s).
--    Each row becomes remaining_shares = 0; status/closed_at/total_pnl/exits untouched
--    (ETON's net +$19.32 is correct; the position is genuinely flat).
UPDATE mi_live_trades SET remaining_shares = 0
WHERE remaining_shares < 0 AND status = 'closed';
```
Known cosmetic residue, deliberately NOT repaired: ETON's `exits` array over-states the
stop-hit entry's share count (17 booked vs 12 sold, at breakeven so ~$0 P&L impact). Rewriting
exit history is a bigger intervention than the defect warrants — recorded here instead.

**TO FLIP (operator only — this acts on live money; requires `profit_take_resting_limit` +
`breakeven_at_broker` already on for the same mode):**
```sql
INSERT INTO mi_safeguard_state (safeguard, account_mode, state, updated_at)
VALUES ('profit_take_oco', 'live', 'on', now())
ON CONFLICT (safeguard, account_mode) DO UPDATE SET state='on', updated_at=now();
```
Reverting is the same statement with `'off'`. No redeploy either way. Fails CLOSED (an
unreadable flag leaves the plain resting-limit behaviour).

**VERIFY-LIVE:** the next +2R fire should show `partial_exit_sell_placed` with
`order_class=oco` + a `stop_loss` leg row in `mi_live_orders`, the Telegram naming BOTH prices,
and the 15-min coverage detector staying silent while the OCO rests. Until seen in prod this is
built, not proven.

**Tests:** `tests/test_oco_carveout_566.py` (12), `tests/test_partial_carveout_accounting_566.py`
(14), `tests/test_oco_cancel_handler_566.py` (6), plus the D2 case in `tests/test_coverage_drift.py`
— every terminal outcome (limit fills part/last/over-fill · stop fills partial/full/leg/over-fill ·
neither = GTC placement · partial fill routing/cancel-commit) mutation-proven (15 mutations, each
reddening its target test; recorded per test docstring).

**Reversion-flag:** REFINEMENT of the 2026-08-10 resting-limit design (the resting limit was not
wrong, it was incomplete — it left the third stop-less if unfilled). The accounting fixes are bug
fixes enforcing signed intent (a closed row with live shares was never intended by anything).

### 2026-08-14 — PROPOSAL (operator-designed, NOT SHIPPED): OCO on the freed 1/3 at +2R — closes the uncovered-shares hole

> **SUPERSEDED 2026-08-15 — BUILT as specified; see the #566 entry above.** Kept for the design
> rationale and the banked broker facts.

**Status: DESIGN ONLY. Nothing in this entry is deployed. Ships only after operator sign-off
(THE LINE) + CHANGE_PROCESS.** The broker question it depends on is ANSWERED — paper probe
`scripts/probes/_548_oco_alongside_stop_probe.py`, run 2026-08-14 09:51 ET, full output in
`docs/analysis/548_oco_probe_run_2026-08-14.log`.

**THE HOLE (found live 2026-08-14 by the operator, on ETON).** The +2R resting-limit shape
(shipped 08-10) reduces the stop to cover 2/3 at breakeven and rests a GTC limit for the freed
1/3 at the target. **If that limit never fills, the 1/3 has NO stop.** ETON live at discovery:
17 shares held · stop covers 12 @ $55.20 (breakeven) · limit sells 5 @ $59.58 · **5 shares
uncovered** — a limit above the market protects nothing on a decline. Per his instruction
(*"let's not do anything one-off or manual"*), the ETON position was NOT touched; it stays as-is
until the real change ships.

**THE DESIGN — his, verbatim:** *"can we have the 2R limit sell matched with stop at original?
The other 2/3rd can still stick with the breakeven stop."* One accepted refinement: the 1/3's
stop goes at **BREAKEVEN**, not the original hard stop — no reason to protect those shares less
than the other 12.

**Design constraint from his own ruling — the limit must STAY RESTING.** The cancel-below-2R /
re-place-on-return alternative was proposed and REJECTED by him: *"stock is volatile and moves
in & out of 2R range, if we cancel the 2R and re-sell again when it hits chances are we'll
likely miss it again, so best way to actually fill is to keep the 2R limit sell on."* Do not
re-propose reactive cancel/re-place shapes.

**Order sequence at +2R fire (proposed):**
1. Reduce the full-size stop to a 2/3-quantity stop at breakeven — **unchanged** from shipped
   behaviour (verified-clear cancel-then-new on the bracket leg, leg-safe mechanism, breakeven
   via `max(stop, entry)`).
2. For the freed 1/3, submit **ONE OCO order** instead of the plain limit: `order_class=oco`,
   sell qty = 1/3, **GTC**, `take_profit.limit_price` = the 2R target, `stop_loss.stop_price` =
   breakeven. The broker holds a sibling stop leg (`status=held`) against the same shares —
   whichever side fills cancels the other.

**What covers what:** 2/3 → plain breakeven stop (trail governs it as today). 1/3 → the OCO
(exactly one of limit/stop fills). **Broker-proven property: every share is reserved** — the
probe's extra 1-share sell was rejected `40310000 available:0, held_for_orders:3`, naming both
orders. The ETON shape (an uncovered 1/3) cannot exist under this design.

**Terminal outcomes:**
- **Limit fills** (target reached): OCO sibling stop auto-cancels; 1/3 banked at the target
  price (not a market chase — the FIGS defect stays fixed); 2/3 unchanged behind breakeven+trail.
- **OCO stop fills** (price falls to breakeven): limit auto-cancels; 1/3 out at ~breakeven. The
  2/3's own stop sits at the same breakeven price and fires on the same move — the whole
  position scratches, which is the intent of breakeven.
- **Neither by close:** both OCO legs are GTC and rest overnight alongside the GTC 2/3 stop —
  no expiry hole, no daily re-place.
- **Partial fill of the limit** (possible when the 1/3 is >1 share): ⚠ **NOT probed** — a
  1-share OCO cannot partial-fill. Alpaca's documented advanced-order behaviour adjusts the
  sibling leg, but this must be confirmed (probe or first live observation via the existing
  coverage watchdog) before the design is declared fully verified.

**Broker facts (paper probe, 2026-08-14 — raw responses in the log):**
- Request shape: `order_class=oco` with only top-level `limit_price` → REJECTED `40010001 "oco
  orders require take_profit.limit_price"`. With `take_profit.limit_price` (+ matching top-level
  `limit_price`) + `stop_loss.stop_price` → **ACCEPTED first try**.
- **An OCO on the freed 1/3 COEXISTS with the separate plain 2/3 stop** — board readback shows
  both live (`oco/limit qty 1` + `simple/stop qty 2`); the sibling stop leg rides as
  `status=held`.
- Cancelling the OCO parent terminates **both** legs — the pair unwinds as a unit (one cancel,
  no orphan).
- Sequencing constraint STANDS (08-10 probe): the OCO can only be placed AFTER the stop
  reduction is verified-clear — a sell is rejected 40310000 while the full-size stop holds the
  shares. Same ordering the shipped code already uses.

**Build requirements to flag at implementation (not design changes):**
- `get_open_orders` does NOT surface the OCO's held stop leg as its own row — any coverage
  arithmetic that sums open stop-order qty would read the 1/3 as UNPROTECTED and try to
  "repair" it (the repair would itself be rejected 40310000). `_ensure_stop_coverage` / stop
  watchdogs must count the OCO parent's reservation as coverage.
- The OCO's legs are advanced-order LEGS: qty-replace is structurally rejected (42210000 class);
  price-only replace on a leg is allowed (T2). Design intent keeps the OCO stop AT breakeven —
  the trail governs the 2/3 only.

**Fallback:** not needed — the broker accepted the exact proposed shape. Had it been rejected,
the decision would have returned to the operator; no workaround was designed.

### 2026-08-10 — BUG FIX: update_stop could LOWER a live stop; raise-only floor added against the broker stop

**Classification: bug fix enforcing already-signed intent** (a protective long stop is raise-only —
the production comment on `execute_partial_exit`'s `_be_outcome == "live"` branch is the signed
intent: *"a stale (lower) value would let a later trail pass cancel this stop and re-place LOWER —
loosening protection"*). Not a detection-criterion or strategy change; no CHANGE_PROCESS N≥10 gate.
Nothing about WHEN the trail moves a stop or by how much changed — only whether an already-computed
move that would LOWER the live stop is allowed to execute (it never was, by intent).

**The defect.** `update_stop` cancelled the live stop and re-placed at whatever the caller computed;
its only price reference was `mi_live_trades.stop_price`. The EOD trail decides "am I raising?"
against that DB value (`live_tracker.py` — `step.effective_stop > current_stop + 0.01`), and
nothing reconciles `stop_price` back from broker truth. The reachable window: the #548 resting-mode
breakeven "uncertain" branch DELIBERATELY persists the successor stop pointer while withholding
`stop_price` (the DB understating protection is the safe direction — pinned in
`test_resting_mode_breakeven_548.py`; that branch is correct and was not touched). DB then sits at
the old, LOWER value while the broker rests at breakeven; a later trail pass whose `effective_stop`
lands between the two would cancel the good breakeven stop and re-place LOWER. Protection silently
loosens.

**The fix** — in `update_stop` itself, not at each caller, so any future caller inherits it:
- Live (non-terminal) broker stop + requested price not strictly above it → refuse: no cancel, no
  place, `stop_update_aborted` audit row (`reason=raise_only_floor`), return False. Equal price is
  refused too — cancel + re-place at the same price only opens a no-stop window (the #444 shape).
- **Fail direction, deliberate:** broker stop unreadable (`get_order` → None, or a non-terminal
  order with no `stop_price`) → refuse the same way (`reason=broker_stop_unreadable`). An
  unreadable stop means the move cannot be proven a raise; leaving the existing stop untouched
  keeps protection unchanged, while proceeding blind is exactly how the defect loosens it. Loud,
  never silent: `logger.warning` + audit row.
- Terminal old stop (cancelled/expired/rejected/replaced/done_for_day/filled) or NULL pointer → no
  floor; the re-protect paths re-place at the DB price exactly as before.

Tests: `tests/test_update_stop_raise_only_floor.py` (9), each mutation-proved (inverted comparison,
disabled floor, blind-proceed on unreadable, skipped no-price branch, floor applied to terminal
stops, broker read on NULL pointer — every mutation reddened its test). `execute_partial_exit`'s own
stop re-creation is a separate path and was not touched.

### 2026-08-08 — Real-time breakeven at the BROKER — SHIPPED DARK (#548 defect 2)

**Operator signed off** (*"yes to both… stop to breakeven needs to be real-time"*). **Deployed
INERT behind `mi_safeguard_state('breakeven_at_broker', <mode>)`, DEFAULT OFF**, because #508's
own history is the argument: that change shipped inert, was confirmed in prod, and only then
flipped — *"so the path was proven before it was allowed to act on money."*

**THE BUG.** The profit-take Telegram says *"stop moves to breakeven."* `finalize_partial_exit`
set `breakeven_active = TRUE` **in the database**, and the only consumer of that flag is
`exit_logic`'s DAILY pass, which runs after the close. FIGS 08-07 stopped out at **09:51 the same
morning** — ~6h before any daily pass could act — with the remaining 41 shares still behind the
ORIGINAL $15.19 stop, losing $13.74 on a trade that had already banked a profit. Structural, not
bad luck: live MAGNA53 averages ~1.5-day holds and most trades die on day 0-1.

**THE FIX IS A PRICE ARGUMENT, NOT NEW MACHINERY.** The stop is *already* re-created at partial
time — a bracket leg's quantity cannot be replaced (Alpaca 42210000), so it is cancel-then-new
regardless. Breakeven simply supplies `max(stop_price, entry_price)` to that existing operation.
**Zero extra orders, zero extra legs, zero new failure modes** — which is why this half could ship
while the 2R-limit half is still being designed, under the operator's ranked constraint (*"we've
been bitten by stop orders failing at broker when it gets complex"*).

- `max()` — it can only ever RAISE the stop. An original stop already above entry stays put.
- Fails CLOSED: an unreadable toggle leaves exit behaviour exactly as it is.
- Writes `partial_exit_breakeven_armed` naming old stop, new stop and entry — the original defect
  was invisible precisely because nothing recorded that breakeven had NOT happened.

**TO FLIP IT** (operator only — this acts on live money):
```sql
INSERT INTO mi_safeguard_state (safeguard, account_mode, state, updated_at)
VALUES ('breakeven_at_broker', 'live', 'on', now())
ON CONFLICT (safeguard, account_mode) DO UPDATE SET state='on', updated_at=now();
```
Reverting is the same statement with `'off'`. No redeploy either way.

**VERIFY-LIVE:** the next partial that fires should log `partial_exit_breakeven_armed` AND the
reduced stop should be created at the entry price, not the original stop. Until that is seen in
prod this is deployed, not proven.

Tests: `tests/test_breakeven_at_broker_548.py` (6), mutation-checked against removing the gate,
swapping `max()` for `min()`, and never applying the price.


### 2026-08-08 — ⚠ FINDING, NOTHING CHANGED: the +2R rule fired once on live money and BOTH halves under-delivered

**Operator's question, 2026-08-08:** *"if 5 got to +2R and our new profit take is at +2R with
breakeven entry then those 5 would be winners by definition, yet you said 0 winners."* The logic is
right. The answer is that the rule was live for only ONE of the five — and that one still lost.

**FOUR OF THE FIVE PREDATE THE RULE.** `PROFIT_TRIGGER_R = 2.0` went live 2026-08-01. MANE (07-15,
reached +7.92R), SMCI (07-22, +3.21R), NVCR (07-23, +2.00R) and QBTS (07-27, +3.74R) all closed
before it existed. They could not fire it.

**THE FIFTH — FIGS, 2026-08-07 — FIRED IT AND STILL LOST −0.37R.** Full audit trail:

| time (ET) | event |
|---|---|
| 09:32 | entry filled, 61 sh @ $15.4951, hard stop $15.19 (R = $0.305, 2R target = **$16.11**) |
| 09:35:01 | `partial_exit_stop_replaced` — stop reissued for 41 sh **@ $15.19** |
| 09:35:01 | `partial_exit_sell_placed` — **market** sell 20 |
| 09:35:02 | `profit_trigger_fired` — high $16.38 ≥ 2R target $16.11 |
| 09:35:04 | committed — sold 20 **@ $15.84**, +$6.90 |
| 09:51:02 | `stop_hit` — 41 sh @ **$15.16**, −$13.74 |

**DEFECT 1 — the partial sells at MARKET, so it does not get the target price.** The trigger
correctly detected the high at $16.38, then placed a market order that filled at **$15.84 = +1.13R,
not +2R**. The high had already passed. The 08-01 build-prep doc proposed a *resting LIMIT sell at
entry + 2×risk* precisely to avoid this; what shipped is 5-minute-poll → market sell.
Banked $6.90 where the target level was worth ~$12.30.

**DEFECT 2 — "stop moves to breakeven" is TRUE IN THE DATABASE AND ABSENT AT THE BROKER.** The
Telegram tells the operator *"stop moves to breakeven."* `finalize_partial_exit` does set
`breakeven_active = TRUE`. But the actual broker stop was reissued at **$15.19 — the original hard
stop** — and `mi_live_trades.stop_price` still reads 15.19. The flag is consumed only by
`exit_logic`'s DAILY pass (`if breakeven_active and entry_price > effective_stop: effective_stop =
entry_price`), which runs after the close. **FIGS stopped out at 09:51 the same morning, ~6 hours
before any daily pass could act on it.**

⚠ **This is structural, not bad luck.** Live MAGNA53 average hold is ~1.5 days and most trades die
on day 0-1, so the breakeven half of the rule can rarely protect the trades it was designed for.

**ARITHMETIC OF THE ONE LIVE FIRING:**

| | banked | remainder | total |
|---|---|---|---|
| as designed (limit @ $16.11, stop → $15.4951) | +$12.30 | $0 | **+$12.30** |
| as it actually ran (market @ $15.84, stop @ $15.19) | +$6.90 | −$13.74 | **−$6.84** |

**NOTHING HAS BEEN CHANGED.** Exit discipline is THE LINE — CHANGE_PROCESS + operator sign-off.
Both defects are recorded here and filed for his ruling. n=1, so this is a mechanism finding, not
a statistical one: the mechanism did not do what the rule and the Telegram both say it does.


### 2026-08-08 — #508 CLOSED: the sell-discipline surface is verified live, and it says the candidates are inert

**DISPLAY ONLY. No exit rule changed.** Verified by RENDERING the operator-facing section against
production, not by reading the code — which is how both defects below were found.

**THE HEADLINE, and it is the sharpest statement of the exit problem we have:**

| live MAGNA53 cohort | n=17 |
|---|---|
| winners | **0** |
| reached ≥ +1R | 8 |
| reached ≥ +2R | 5 |
| average REACHED | **+1.54R** |
| average KEPT | **−0.91R** |

Every one of the 17 ended a loser, including the five that got to +2R. Nothing banks the excursion.

**CANDIDATE RULES: both replayed, both INERT.** `mi_pivot_stop_shadow` carries each candidate
profile's would-have-kept per trade. On the live cohort, profile **p1 changed 0 of 12** trades and
**p2 changed 0 of the 5** it was populated on (7 of 12 abstained). They would have kept exactly
what we actually kept. Recorded here so neither is re-proposed on intuition — that is the entire
point of making candidates replayable rather than arguable.

**DEFECT 1 — the surface and the trigger disagreed on regime, 5 trades out of 17.** The section
was labelled `regime@entry` but the query RECONSTRUCTED regime by joining `mi_market_regime` on
`alert_date` — the regime as later REVISED. That reported **Bull 6**, while
`exit_tune_bull_regime_read` (the trigger that gates every bull-tape conclusion) counts
`mi_live_trades.regime`, stamped at entry, and reads **Bull 3**. The disagreeing trades: WULF,
TSEM, FTNT, BTDR, BLZE — 08-04 was Choppy at 09:31 and resolved Bull.

**RULE ADOPTED: for any exit-rule read, regime is the value STAMPED AT ENTRY.** The question an
exit-rule analysis asks is *what tape did we believe we were entering into*, because that is the
information the decision actually had. A later revision cannot retro-justify or retro-condemn a
decision made without it. The reconstruction-by-date join is still correct for other questions —
just not this one.

**DEFECT 2 — DoD leg 3 rendered a row count.** `counterfactual stores: giveback n=1 · pivot n=12`
answers "does the store have rows", not "what would a candidate rule have kept". The data was
already there; the surface never asked. It now renders reached / actual / p1 / p2 **plus the
CHANGED count** — deliberately load-bearing over the average, because an average drifts merely
because a profile is NULL on some trades, and only the changed count distinguishes an inert
candidate from a working one.

**CARRIED FORWARD:** `CRMD` trade 137 is skipped by the recorder every night (hard_stop $8.45
above entry $8.36 → no valid R frame) and cannot resolve on its own. Job-hygiene, filed on #528.


### 2026-08-04 — The partial-exit breaker can now be reset, because it had deadlocked the fix

**Trigger**: operator, 2026-08-04 — *"we take partial profit at 2R ... if not, then it's all
garbage."* The rule could not fire, and clearing the reason it could not fire was itself blocked.

**The deadlock**: the breaker closed on exactly one condition — a SUCCESSFUL partial
(`partial_exit_committed`). The bracket-leg defect made every partial fail, so the breaker opened by
that defect also prevented the automatic path from ever demonstrating the fix. Three failures, no
exit.

**Change**: `_consecutive_partial_exit_failures` now counts from the most recent
`partial_exit_committed` **or `partial_exit_breaker_reset`** row. The reset is a deliberate, audited
row naming the fault it clears. It deletes nothing — the failures stay in the log — and it moves
only the window, so failures after a reset count normally against the unchanged threshold of 3.

**Not a weakening**: without it the only escape was `/partialnow` (force=True), which bypasses the
breaker entirely AND requires the operator to act manually — strictly worse on both counts than an
audited reset.

**Tests**: `tests/test_partial_at_2r_is_reachable.py` (7).

### 2026-08-04 — The profit-trigger Telegram now announces ONCE per trade, not once per 5-minute poll

**Trigger**: operator, 2026-08-04 — *"profit take failed and I've been bombarded with these msg non
stop, this is a really really bad bug."* The volume was a **pair** of messages every 5 minutes for
hours on PLTR 307: the partial-exit circuit-breaker alert, and the `💰 Profit target hit`
announcement at the top of `scan_profit_triggers`.

**Why it repeated**: both of the trigger's selection conditions are *sticky while the partial keeps
failing*. `partial_taken` only flips TRUE on a SUCCESSFUL partial, so a trade whose partial fails is
re-selected on every pass; and detection is `MAX(high) >= target` over the whole in-hold window,
which having once been true is true forever. A position that cannot be harvested therefore
re-announces its target hit every poll for as long as it stays open — and would have resumed at
09:30 the next session.

**Fix**: both messages are now deduped per trade against `mi_audit_log` — `_breaker_already_alerted`
(breaker) and `_profit_trigger_already_announced` (announcement). The audit row IS the state, so the
dedupe **survives a service restart** (a process-local set would re-arm the loop on every deploy).
Both fail OPEN: on a read error the message still goes out, because a duplicate is a nuisance and a
missed one on a money path is not. **Only the Telegram is deduped — the `profit_trigger_fired` /
`profit_trigger_failed` audit rows still land every cycle**, so the durable record stays complete.
(2026-11-18: `profit_trigger_resting` — a third already resting — is a third such row and is counted by the dedupe.)

**Not a rule change**: no threshold, fraction, target or stop is touched. This is notification
behaviour on a fail-safe path. Tests: `tests/test_profit_trigger_508.py` (6 added, all fail against
the pre-fix code), including one that pins the audit trail as NOT deduped.

### 2026-08-04 — Profit-trigger partial could NEVER execute on MAGNA53 (bracket-leg stop) — leg-safe mechanism, shipped OFF

**Trigger**: PLTR trade 307, the FIRST live +2R profit-trigger fire. Alpaca rejected the stop
reduction with `42210000 "qty cannot be changed for advanced orders"`. Every MAGNA53 entry is an OTO
bracket, so its stop is an advanced-order LEG — the qty-replace in `execute_partial_exit` is
structurally rejected on ALL of them. Fail-safe (the rejected replace left the original stop live;
nothing harvested), but the operator-signed rule could never execute.

**Evidence** (mechanism bug fix, not a criteria change — the 2R trigger / 1/3 fraction / stop level /
breakeven move are untouched): empirical paper probe `scripts/probes/_508_oto_leg_probe.py` (full
responses + ms timings captured in `scripts/probes/_508_oto_leg_probe_output.json`, run 2026-08-04
15:52 ET on a real filled OTO bracket):
- qty replace on the leg → REJECTED 42210000 (reproduces PLTR); the leg stays LIVE after the
  rejection (atomic — confirms the abort path's fail-safe assumption).
- price-only replace on the leg → OK, but the replacement is STILL `order_class=oto`, and a qty
  replace on the replacement → REJECTED 42210000. Once a leg, always a leg — no detach trick.
- a second stop while the leg holds the shares → REJECTED 40310000 insufficient qty; a market sell
  while the leg holds → REJECTED 40310000. No over-cover transition, no sell-first ordering exists.
- cancel → cancel CONFIRMED +15ms → share reservation released +78ms (**the release lags the cancel
  confirm by ~60ms — the IBM 2026-05-27 race, now measured**) → reduced stop accepted FIRST try at
  +87ms → partial sell accepted with the reduced stop live.

**Conclusion**: cancel-then-new is the ONLY mechanism Alpaca permits on a bracket leg. The May
incident was not "cancel+new is unusable" — it was cancel+new WITHOUT waiting for the broker's
share-reservation release. New `_reduce_stop_via_cancel_new` (order_manager) gates the new-stop
submit on `qty_available` covering the remainder, retries the reservation-lag rejection, and funnels
every failure into the existing #151 abort machinery (old-stop probe → clean protected abort if the
leg still lives; null + in-process `_ensure_stop_coverage` re-protect to broker truth otherwise).
Simple (non-leg) stops keep the atomic replace path byte-for-byte.

**Naked window, stated honestly**: from cancel-confirm to new-stop-accept the position has NO resting
stop — measured ~72ms on paper, bounded by poll budgets (3s cancel-confirm + 5s release + 4 placement
attempts) with the in-process re-protect and the sync cron behind it. This exposure is structural on
Alpaca (every alternative ordering is rejected, per the probe); it occurs only at +2R in profit, with
the market far above the stop. Duplicate-stop risk is closed by the broker itself: a stop can never
be ACCEPTED while another one holds the shares (40310000), so an accept is broker-side proof the old
reservation cleared.

**Anticipated effect**: the +2R partial becomes executable on bracket-protected (= all MAGNA53)
positions. `partial_exit_stop_replaced` audit rows now carry `mechanism` +
`timings_ms` (cancel/release/accept) so the live naked-window size is verifiable per fire.

**Reversion-flag**: REFINEMENT of 2026-08-01 (mechanism only). Contains a scoped REVERSAL of the
#136 2026-05-27 "replace, never cancel+new" rule for LEGS ONLY — prior reasoning ("cancel+new races
the share reservation") was not wrong, it was incomplete: it treated the race as intrinsic to
cancel+new when it is intrinsic to submitting BEFORE the reservation release, and it never accounted
for bracket legs where replace-qty is impossible. Replace remains the rule for simple stops.

**Status**: shipped OFF (runtime toggle `partial_exit_leg_safe`, `mi_safeguard_state` /
`PARTIAL_EXIT_LEG_SAFE`, default off, ~60s flip, no deploy) — awaiting live verification, then flip.
Tests: `tests/test_partial_exit_leg_safe_508.py` (7 of 8 fail against the pre-fix code; the 8th pins
today's toggle-OFF fail-safe).

**#523 BUILT (2026-08-18, in the working tree — not yet broker-confirmed, not deployed, not CLOSED)**:
the known bracket-leg coverage-repair gap is fixed. `stop_coverage_repair_failed` was checked in prod before starting — ZERO
rows to date, so this had never actually fired live; the fix is preventive, not a live-cost remediation.
`_ensure_stop_coverage`'s under-covered branch now detects an advanced-order (OTO/bracket) LEG via the
already-fetched `order_class` and, under the SAME `partial_exit_leg_safe` toggle, widens it through the
SAME verified-cancel → release-gate → new-stop mechanism #508 built — extracted into a shared
`_replace_stop_leg_via_cancel_new` helper so `_reduce_stop_via_cancel_new` (unchanged behavior, pure
delegation) and the new `_widen_stop_via_cancel_new` share one implementation. Toggle OFF, or a simple
(non-leg) stop, take the byte-identical atomic-replace path from before this fix.

Widening is NOT the mirror image of reducing: a reduce's new qty is always `<=` what cancelling the old
stop itself frees; a widen's new qty is LARGER than the leg's own qty by construction, so nothing
guarantees the release gate clears. `_ensure_stop_coverage` therefore reads the broker position BEFORE
ever cancelling the leg and refuses to cancel unless there is confirmed headroom for `target` — making
the "cancelled but can't replace" failure mode unreachable rather than something to recover from. In the
rare case it still occurs (a fill races in, or a transient broker error strikes after a confirmed
cancel), the function does NOT place a stop sized off the (possibly stale) `target` qty — it tells the
operator coverage may be ZERO and defers to the next reconciler pass, which re-reads broker truth from
scratch. `live_qty` can itself be unreadable (malformed broker qty field) — that case is barred from the
leg-safe branch entirely (falls back to the atomic replace, same as toggle-off) rather than doing
arithmetic on a `None`. Tests: `tests/test_never_naked_invariant.py` (`test_523_*`, 6 new — one proven to
fail against the pre-fix code; the toggle-off/leg path proven byte-identical to today; the pre-flight
guard, the "never claim the old stop is still live after a confirmed cancel" messaging, the
leg's-own-price (never `db_stop_price`) invariant, and the unreadable-`live_qty` guard are each
mutation-tested; the success and naked-outcome tests also assert the audit row's `mechanism`/
`widen_outcome` fields, the same verify-live contract #508 shipped). Remaining before this can graduate
to "verified live": a paper-broker probe confirming an actual leg widen completes, then deploy + one real
firing. SSoT also updated: `docs/architecture/entry_pipeline.md`.


### 2026-08-01 — Intraday profit trigger BUILT (shipped OFF; operator-signed)

**Trigger**: operator 2026-07-30 (*"1/3rd at 3R then move stop to breakeven"*), sharpened 2026-08-01
— the day-3 gate "may not be optimal" because live trades die before reaching it. Confirmed: it has
fired **once in 12 live trades**.

**Evidence**: N=36 magna53 closed trades, 34 candidate rules replayed, every figure independently
recomputed twice. Incumbent +0.09R/trade on live; 1/3-at-+2R +0.47R. Re-scored under the REAL
5-minute-poll fill (not the idealised limit fill the proposal assumed): **+0.43R vs actual on the 11
measurable trades, and the mechanism change costs ≤0.04R** — nil at +2R.

**Anticipated effect**: partial fires ~1 in 3 live trades instead of 1 in 12; full −1R losses fall
from 10-in-12 toward ~6-in-12. **No change to win rate** — it makes some losses smaller, it does not
make losers into winners.

**Reversion-flag**: REVERSAL of the 2026-03-27 "v2 rules" decision (`EP_TRADING_RULES.md` §B5).
Per CHANGE_PROCESS r4 the prior reasoning was not *wrong* — it assumed trades survive to day 3, true
of the population it was designed against (paper mean hold 3.17d, 9 of 24 reached day 3) and false
live (1.50d, 1 of 12). **Inapplicable, not mis-specified** — so if live holds ever lengthen, revisit.

**Implementation**: `order_manager.scan_profit_triggers()`, called sequentially from the existing
5-minute `track_position_extremes` job on the bars that job just persisted. Deliberately NOT a branch
inside the recorder — that function is name-registered in the column-write authority gate, and a
money action there would trip Gate 5 G (#500 class). Detection is BAR-based (in-hold `MAX(high)`), so
a spike between polls is still caught. It reuses `execute_partial_exit`, which reduces the stop
**before** selling under a per-trade advisory lock — no window where the stop over-covers the
position, and no resting order.

**Status**: **LIVE — `constants.PROFIT_TRIGGER_R = 2` set 2026-08-01, operator-signed.**
Take 1/3 at entry + 2 × risk_per_share, then stop to breakeven. **Reversion = set the constant back
to `None`** (restores the day-3/day-5 rule with no code change) and redeploy market-agent +
execution.

Deployed inert first and verified in prod (both containers read `None`, `scan_profit_triggers`
present), THEN flipped — so the code path was proven live before it was allowed to act.

**Validation performed** (CHANGE_PROCESS r1 = N≥10 historical samples; we have 36):
- Replay over 36 magna53 closed trades, 34 candidate rules, every figure independently recomputed
  twice.
- **Re-scored under the REAL 5-minute-poll fill**, not the idealised limit fill the proposal assumed:
  +2R is −0.56 either way (delta −0.00), worst case across candidates 0.04R. **+0.43R vs actual.**
- **Code-vs-rule parity** (`scripts/probes/_508_trigger_parity.py`): the shipped predicate reproduces
  the replay's decisions — 11 agree, 0 diverge, 1 unmeasurable (MANE, which the shipped code DOES
  fire on, so the measured number excludes the cohort's biggest runner and is conservative).

**Watch for** (pre-committed, `docs/analysis/508_change_proposal_profit_trigger_2026-08-01.md`):
1. Partial fires, remainder scratched at breakeven, trade then runs ≥+4R same session — one
   occurrence is a review, two is a revert.
2. Next 10 closed live trades worse than the same 10 replayed under the incumbent.

⚠ **Not expected to make the strategy profitable.** The shadow control shows zero winners across
bull AND correcting months with no broker involved. This makes losses smaller.


### 2026-08-01 — SSoT created; no behaviour change

**Trigger**: A proposed change to the profit-take rule (`docs/analysis/508_change_proposal_profit_trigger_2026-08-01.md`)
had no file under CHANGE_PROCESS discipline to update (r6/r7). ⚠ Creating it also corrected TWO of my
own errors: the rule is **not** undocumented — it is in `EP_TRADING_RULES.md` §B5, written by the
operator 2026-03-27 — and describing it as "gates profit-taking at day 3" omitted the day-5
unconditional branch. What is genuinely unwritten is only the day-5-while-underwater INTERACTION that
closes the remainder.

**Evidence**: n/a — this entry documents existing behaviour, read directly from
`broker/exit_logic.py` at commit `6f8652d`. Measured columns above come from 43 recorded closed
trades, verified twice.

**Anticipated effect**: none. No code changed.

**Reversion-flag**: NEW.

**Status**: shipped (documentation only), no field validation applicable.

---

## 2026-08-11 — OPERATOR RULING: no peak-lock giveback floor. We let winners run.

**Asked and answered the same evening.** After the nightly sell-discipline digest showed the live
cohort reaching +1.5R on average and keeping −0.9R, I explained the peak-lock giveback floor
(ADR 0023 Card 1 / A3, `exit_logic.giveback_floor` — default-OFF) and asked whether to bring
evidence for arming it. His answer, verbatim:

> **"no, we let winners run"**

### What is ruled OUT
Arming `giveback_floor` — a stop that cannot fall below a FRACTION OF THE PEAK GAIN once a trade
runs past an arm threshold. It stays DEFAULT-OFF. **Do not re-propose it on the strength of a
reached-vs-kept table**; that table is the reason it looks attractive and the ruling was made with
that table in hand.

### Why — the reasoning behind the ruling, so it is not re-litigated
The methodology this system implements (Qullamaggie / Bonde / Stamatoudis) is carried by a small
number of very large winners. A floor set at a fraction of peak gain does its work by CUTTING THE
RIGHT TAIL: it converts the trade that would have run to +10R into one that stops at the floor on
the first sharp pullback. The giveback statistic cannot see that cost, because it only measures
what was reached and kept on trades we already exited — it has no column for the trade that would
have kept going. **Optimising the reached→kept gap directly optimises AGAINST the tail the whole
edge depends on.** He has flagged this risk before, on the 2R rule: *"if this +2R and especially
breakeven stops ends up killing our chance of big winners, then it would have failed its goal."*

### What is NOT ruled out — the distinction matters
This is not "no exit rules". Already accepted and LIVE:
- the **+2R partial** — take a third off at the target (fired correctly on ABCL 2026-08-11);
- **breakeven at partial** — the remainder cannot lose money;
- the **SMA10/20 trail** — it rises with the stock's own structure rather than with our P&L, and
  by construction it never caps a runner: it only follows one.

The accepted shape is therefore: **bank a piece, remove the risk, then let the rest run behind a
trail that follows the STOCK.** What is rejected is a stop that follows OUR GAIN.

### Live evidence at the moment of the ruling
PLTR: entry $149.05, peak +5.3R, now +4.6R on 4 shares, stop at breakeven, SMA10 $144.18 (still
below entry, so breakeven is the higher protection). ABCL: entry $8.96, +1.5R, 57 shares, stop at
breakeven, SMA10 $6.27 — the trail will not engage for some time on a name that gapped off a low
base. Under a half-of-peak floor PLTR would have been capped near +2.6R.

---

## 2026-08-15 — ⚠ ETON's +$21.89 was a LUCKY ACCIDENT, not evidence the design works

**Operator, unprompted, on the same day the fix shipped:**

> "we banked a profit on ETON but it was a lucky accident in this case given it would've been
> stopped out first if not for the bug, not a concern but something to keep in mind"

**He is right, and this must be recorded or it will be cited later as a win for the design.**

- ETON's carved-out 1/3 (5 shares) survived to fill its $59.58 limit **only because it had NO
  STOP.** That was the defect.
- Under the design that shipped today, those 5 shares carry an OCO with a stop at breakeven — so
  they would have been taken out at $55.20 alongside the other 12, and the limit would never have
  filled.
- **The correct fix therefore turns this specific trade from +$19.32 into roughly breakeven.**

### Why this matters beyond one trade

- **It is not an argument against the fix.** Being unprotected paid once; it is a coin-flip that
  can equally take the position to zero, and the operator's own framing has been consistent —
  positioning for positive expectancy over many trades, never optimising a single outcome.
- ⚠ **It IS an argument against citing ETON as the +2R rule's first success.** The rule's actual
  first success is still unproven: the mechanism fired correctly (limit at the target, stop to
  breakeven the same second — ABCL 08-11), but the one trade that produced realised profit did so
  through a hole, not through the design.
- ⚠ Anyone measuring the exit stack's performance must exclude or flag this trade. It is
  contaminated by the very defect the measurement would be testing.

This is the standing rule applied to a case in our own favour: **no single trade is evidence** —
including the ones that make money.

### ⚠ And the fill itself is LIQUIDITY-DEPENDENT — we have no model of this

Operator, same conversation:

> "ETON in theory is a success but in trading and getting a fill it's not because of it's small
> size / float, being more volatile, etc. If it was a 100B market cap, it would fill no problem but
> it's 1B market cap which is harder to fill at our limit"

**A resting limit is a promise about price, never about a fill.** On a ~$1B name with a thin book,
price can print through the level on size we cannot get, or gap past it entirely. On a $100B name
the same limit fills without thinking about it. **Today the exit stack treats every name the same.**

- ETON DID fill at $59.58 — so this is not a post-mortem on a miss. It is that the fill was never
  as certain as the design implicitly assumes, and we should not read one fill as proof it will
  repeat on the next small-cap.
- ⚠ **This makes the OCO MORE important on exactly these names, not less.** The no-fill branch is
  likeliest where the float is smallest, which is precisely where an unprotected third would sit
  longest.
- **Unmeasured and worth measuring** (cheap, from data we already hold): fill rate of the +2R
  resting limit, split by market cap / average dollar volume / float. If small caps systematically
  fail to fill at the limit, the 2R take on those names needs a different instrument, not a
  different price.
- ⚠ Do NOT tune a threshold off this note. It records a VARIABLE the design currently ignores; what
  to do about it is a detection/exit-criterion question = CHANGE_PROCESS + operator sign-off.
