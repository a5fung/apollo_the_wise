# Setup SSoT — Delayed-EP Re-entry (tiny-cap fast-runner) · #270

> 📜 **THE PRINCIPLES (P1-P10) + THE GOAL live in `docs/roadmap/ep_profitability_program.md` § THE PRINCIPLES.** Read them before any analysis, card or proposal here — they are the operator's own rules, in precedence order, and they govern this document. Cite by name (P1, P2…). ⚖ THE LINE sits above all of them.


**Status: PRE-DEPLOY SPEC (shadow-first). Analysis + tuning COMPLETE 2026-06-14 (gate-free);
deployable wiring is the first post-#277-gate build. This file is the canonical definition
the deployment references — read it + `docs/setups/CHANGE_PROCESS.md` before any change.**

> ⚠ **2026-08-16 — THE LONG-WAIT VARIANT OF THIS SETUP CONVERGES INTO FAMILY A.** Measured: of the
> names caught by a 20-day reclaim window with a ≥5R outcome, **81% were already on the Family A
> candidate detector** — though NONE reached its tradeable entry signal. So a long-wait delayed-EP
> re-entry is a **promotion problem inside the consolidation play**, not a separate setup. The
> short-wait variants (3–10 days, reclaim of the EP-day low or close) remain genuinely distinct.
> Evidence + caveats: `docs/roadmap/ep_profitability_program.md` (2026-08-16 sections);
> Family A reference: `docs/decisions/0013-consolidation-plays-post-runup.md` §2026-08-16.

One **end-to-end trade tactic**, three layers, built as one unit (memory
`user-sip-setup-is-one-e2e-tactic`). NOT five fragments. Blueprint: the MNTS case
(`docs/analysis/mnts_delayed_ep_case_study_2026-06-11.md`); evidence + replay:
`docs/analysis/delayed_ep_composition_270.md` + `scripts/_270_*` (replay / cohort / entry).

## 🗂 THE CONTEXT LEDGER — read this before ANY delayed-entry work (operator 2026-08-29)

> 🗄 **2026-09-26 — the voided first-week rows are OUT of the live tables (operator: *"Ok, move them out"*).** 3,667 trigger and 4,397 watch rows on non-EP gappers (EP dates before 2026-09-01, no live EP alert) moved to `mi_delayed_entry_trigger_voided_0901` / `mi_delayed_entry_watch_voided_0901`; the live tables now hold only real-EP rows (100 trigger, 329 watch). A nightly check (`health_checks.run_delayed_entry_population_check`) pages if a non-EP row ever appears again. Analyses dated before 2026-09-26 that read the live tables include that cohort.

> *"i don't want delay entry to be re-discussed everytime with no context, make sure everything
> is saved 100%, history, convo, context and linked everywhere we have delay entries, all tasks,
> etc. and whatever finding when we're done."*

**Why this exists.** On 2026-08-29 I ran two cards on delayed entry with no context loaded. Both
returned his own methodology restated back to him: *"these 'detectors' are stuff I already told
you about... you didn't discover anything."* The context was all here — this file, the pivot
principles, the #562 study — and I did not read it. **This ledger is the fix: one place that
carries the goal, his rulings, every study and its result, and the open questions.** Anything
below is a pointer, not a copy — the linked doc stays the SSoT for its own numbers.

🔒 **Mechanically held** — by `tests/test_ssot_router_complete.py::test_declared_topics_carry_their_findings`, which FAILS the build when a delayed-entry analysis or design document exists that this ledger does not reference. A finding cannot become orphaned by inertia, which is how this context was lost the first time.
⚠ **This line used to name `tests/test_delayed_entry_ledger_complete.py`, which HAS NEVER EXISTED IN THIS REPO** (found 2026-09-01). The gate itself is real and did catch the #562 finding above — only the pointer was fiction. A claimed gate nobody can find is the same class of rot this ledger exists to prevent, so the name is now the real test's.

### Why delayed entry exists at all

**P1 — a real EP must never be missed.** When a real EP gets past us on day 1 (infra skip,
cooldown, a gate we have since changed, or we were simply stopped out), **the EP is still real
and the tail is still there.** Missing day 1 must not mean missing the name. With **1–3 real EPs
a quarter**, one recovered name is a material fraction of the whole objective.
**THE GOAL it serves:** ~4 converted tail winners in 4½ months. At a ~20% win rate the average
winner must exceed **4R just to break even** — so judge every arm by **P3 (hunt the tail, not
the average)**, never by win rate alone.

### His rulings — verbatim, because they keep getting re-derived

| date | ruling |
|---|---|
| 2026-06-11 | A **pivot is any reasonable reference point for risk management** — it locates the ENTRY and IS the STOP. MAs and gap-day lows are merely the EASY ones; congestion, volume shelves, swing levels count equally. |
| 2026-06-11 | **Pivots are conditioned on the stock's own character** — some names pull back to the 10MA, some the 20MA, some habitually undercut before resuming. ⚠ *"Do NOT implement as one global pullback-MA parameter tuned on aggregate data — that erases the per-stock character that IS the principle."* |
| 2026-06-16 | The undercut is **ONE shape, not the requirement**. The core signal is a constructive tightening pullback. |
| 2026-08-16 | The **pivot ladder**: EP-day LOW · EP-day CLOSE · EP-day HIGH · prior-day high · MA10 — each with its own entry and stop. Plus **proximity-not-touch**: switch to the intraday **620 chart** when price NEARS a pivot; a rigid touch test is the wrong instrument (P2). |
| 2026-08-29 | **Day 1 geometry does not transfer.** *"day 2 shouldn't use any ORB entry, delay entries always look for some base and/or reclaim pivots; not just day 2, it's day 2+ can be any subsequent days up to a point."* An opening range is a **day-1 construct**. |
| 2026-08-29 | 🔑 **"NEAR" IS A BEHAVIOUR, NOT A DISTANCE.** *"near by default is not numerical, it's an approximation, if it's a hard rule then we wouldn't call it near... when I see a chart and see it dropping towards a pivot then it slows down, stops dropping, consolidates, then turn back up, then this is the near point for that particular stock for that particular instance."* → **approach → deceleration → cessation → consolidation → turn.** Self-scaling per stock and per instance; no percentage. ⚠ #562's `pivot ± 0.5×ADR` is the rigid instrument this ruling replaces. |
| 2026-08-29 | 🔑 **THE PIVOT IS THE FILTER, NOT THE TRIGGER.** Follows from the ruling above: the behaviour gets you in, the pivot only says whether this turn is worth taking. **A tool alone is worthless** — *"you can't take 620 on its own, there's going to be dozens and hundreds of 620 turns over 20 sessions... you couple 620 with pivots."* Measured: 620-ANY **+0.04R**, 620@EPC **+0.21R**. |
| 2026-08-29 | **Innovate, do not just check his list.** *"the tactics I shared are ideas, there may be more, this is where your analysis needs to add value beyond just mechanically check my ideas, innovate."* |

### The studies — what each one established

| study | population | what it established |
|---|---|---|
| `docs/analysis/mnts_delayed_ep_case_study_2026-06-11.md` | MNTS, one name | **The blueprint.** The **two-fold U&R** — 21EMA/20MA reclaim AND gap-day-low reclaim resolving in ONE move. Two pivots agreeing ⇒ a tight honest stop with the whole consolidation as cushion. **Confluence is the original idea and it has still never been measured as its own arm.** |
| `docs/analysis/delayed_ep_composition_270.md` · `delayed_ep_rmv_step0_270.md` | 134 huge-gap names, 03–05 | The Layer-1 state machine (WATCHED → ARMED → READY) and its funnel: 62 → 30 (48%) → 16 (26% of watched). Selective. |
| `docs/analysis/pivot_ladder_delayed_entry_562_2026-08-18.md` | DECLINED names, daily proxy | First ladder sweep. **Superseded** by the study below — wrong population, daily-grain proxy. |
| `docs/analysis/conversion_rehearsal_2026-08-18.md` | surfaced tail winners | **The mechanism that motivates all of this:** our tail winners' runs start **7–21 sessions AFTER** the EP day, and in 3 of 5 measurable cases the launching base formed later and **BELOW** the EP-day low. The day-1 entry is structurally the wrong moment. |
| **`docs/analysis/delayed_entry_562_2026-08-22.md`** | **44 stopped-out magna53 episodes, minute bars, pre-registered** | **The load-bearing study.** Eight triggers priced. Only positive arm: **620 turn near the EP-day CLOSE, +0.21R (31/44 fire, 39% win)**. Everything else negative: EPL-UR −0.56 · 620@EPL −0.44 · 620@MA10 −0.40 · 620@PDH −0.34 · EPC-REC −0.06 · EPH-BRK −0.03 · 620-ANY +0.04. ⚠ **Its positive sum is TWO STILL-OPEN AUGUST MARKS (SMCI, TEAM); closed-only it is −3.74R.** Settles ~mid-September. |
| **`docs/analysis/pivot_proximity_2026-08-16.txt`** | **99 HIGH-tier EP alerts, 60 forward sessions** | 🔴 **THE TENSION AT THE HEART OF THE WHOLE LADDER, and it was sitting orphaned in a .txt until 2026-08-29.** Split by whether price ever came near the EP-day low: **TOUCHED** the pivot → median **+7.5**, only **43%** reach ≥8×ADR. **NEVER APPROACHED it** → median **+11.1**, and **66–83%** reach ≥8×ADR (rising with the window). **The strongest names never come back to the pivot at all.** So a pivot-touch requirement systematically selects the WEAKER half of the cohort, and the best outcomes are structurally *uncapturable* by any pivot-reclaim entry. ⚠ This does not kill the ladder — a delayed entry must reference *something*, and the names we MISS on day 1 may be a different mix — but any ladder result must be read against it, and the "never approached" group is a standing argument for a **breakout-side** delayed entry (buy strength) alongside the pullback-side one. |
| `docs/analysis/real_ep_retention_562b_2026-08-22.md` | — | Companion retention read. |
| **`docs/analysis/delayed_entry_stop_grid_2026-09-01.md`** | **all 4 signals × 13 stop bases on the same 267 campaigns; 602/602 fires reproduced, incumbent settlements 0-drift** | 🔑 **ONE SHAPE, AND IT IS THE ANSWER: THE WORKING STOP IS VOLATILITY-PROPORTIONAL, NOT STRUCTURAL.** Every incumbent sits OUTSIDE the 0.75–1.25×ADR band — the reclaims and 620 at 0.34–0.50×ADR (noise; median fire is a full stop), high-break at 1.91×ADR (winners barely pay) — and moving into the band improves every rung *from either direction*, peaking at 0.75–1.0×ADR and decaying beyond. ✅ **THE ONE POSITIVE CELL FAMILY: `ep_low_reclaim` × entry−0.75..1.0×ADR × trailing exit.** Verified independently: n=130, **+0.17 to +0.25R per fire pooled, +0.16 to +0.19R EX-MAY (n=70)** — the only family positive in May AND June AND July — and it **kills ZERO fires**, so recall is untouched. ⚠ **AND IT KILLS MY OWN EARLIER HIGHLIGHT: `ep_high_break` × adr_025 reads +1.18R pooled but +0.02R ex-May on n=17** — the +53R was VPG and ARM, two May gap-overs. **Do not build on it.** ❌ Dead: `ep_close_reclaim` everywhere (best cell is one-fire-carried); every bar-anchored stop (dominated on all four rungs, 119/119 full stops on 620, kills VPG/ARM); EP-close as a stop for pullback rungs (kills 176 mature fires including EVERY big reclaim winner — STUB, TE, ABVX, GO, BHVN, NAVN); EP-low under low_reclaim (0.06×ADR, −0.89R, worst on the board). 📉 **FAMILY-WIDE the lever is real but modest: −0.18 → +0.05R per fire, holding ex-May, ex-May ≥4R tail 6 → 15. It turns "clearly losing" into "about break-even" — not a business.** Selection and harvest still decide profit (25 fires TOUCHED ≥4R; only 13 kept it on hold-only, 6 on the trail). ⚠ ~104 cells scanned per arm — **the evidence is the monotone band shape across four rungs and three months, not any single cell**; knife-edge is real (ABVX +14.1R vs −1.0R across 20 cents of stop). **A candidate for a forward out-of-sample read, NOT a proven edge.** ⚖ Nothing flipped. |
| **`docs/analysis/545_selection_test_2026-09-01.md`** | **569 settled fires, 18 tails, 10 of 11 PRE-REGISTERED features, 49 cuts** | 🛑 **THE NULL, AND IT WAS WRITTEN DOWN BEFORE THE TEST RAN. Nothing knowable at fire time separates the tail.** Base tail rate 3.2%; the bar was ≥8% at n≥30 holding ex-May and on both exit arms. **Zero of 49 cuts passed.** The only cut over 8% with n≥30 is *only one signal fired* (13.3%) and **May alone carries it — 4.5% once May is removed**, the same collapse every other delayed-entry result showed. Mean R is negative in every cut but an n=8 curio. RS, gap size, dollar volume, catalyst grade, theme membership, which signal, when it fired — all land 3-6% against a 3.2% base. ⚠ **49 cuts on 18 positives means a SINGLE passing cut would have been noise; zero passing is the stronger statement.** ⚠ Extension at the EP was untestable (0 of 569 fires carry it — the same darkness that killed `screen_member`). ▶ **RECOMMENDATION — CORRECTED the same day: stop hunting for a FILTER, not for the tactic.** My first version said kill delayed entry; the operator reframed it and he was right — *"we are not predicting anything… we find entries and exits where we can manage risk properly and where we have positive expected returns."* This study tested PREDICTION and the answer is no. It did not test profitability, and the evidence already in hand says the STOP moves it far more than any filter: the same 32 `ep_high_break` fires go **−0.41R → +1.66R** purely by moving the stop from the prior session low (10.8% of entry) to entry − 0.25×ADR (1.4%), and `ep_close_reclaim` goes −0.44R → −0.06R on the trailing arm with ≥4R rising 2 → 8. **The stop sweep has been run for ONE of the four signals. Do that for all four before any verdict on the tactic.** ⚖ Nothing flipped. |
| **`docs/analysis/delayed_entry_theoretical_day1_2026-09-01.md`** | **157 of 267 caught EPs that MET OUR ENTRY CRITERIA, with the day-1 ORB trade SIMULATED for every one** | ⚖ **OPERATOR RULING that forced it:** *"the names we didn't enter can be for reasons beyond the stock itself, like we hit our cap, or the window beyond 9:45… we should just look at all EPs that meet our criteria"* — "did we enter" mixed what the STOCK did with whether WE had capacity and timing, and **111 of the 157 (71%) had no fill for OUR reasons** (window-late 38 · order unfilled 34 · no attempt 9 · key outage 8 · breaker 7 · cap 5 · size 5). 🔴 **IT ALSO CAUGHT AN INSTRUMENT ERROR IN THE STUDY ABOVE: our live ORB is the FIRST 1-MINUTE BAR** (`entry_pipeline.py:99`, `alpaca_client.get_first_bar`), **not the 9:30-9:45 range** that study measured against. Validated 13/13 against real fills. Under the correct level only **12 of 157 never trigger** — the earlier "94 never broke the ORB high" was mostly the wrong level. **Simulator agreement with our real day-1 trades: 33 of 34 (97%)**, sole miss MANE on a pessimistic intra-bar convention; 25 abstains counted, ALAB among them (±34R, stated not guessed). 🔑 **AND THE RANKING INVERTS — the 09-01 recommendation built on the old split is WITHDRAWN.** Simulated stopped-out-on-day-1 (68 campaigns) is −0.45R/fire and holds the biggest in-population tail (ANF +7.3, FET +7.1, VPG +6.2, NAVN +4.9; the trail arm adds BLZE, FTNT, KLAR), with **4 of 7 tail fires OUTSIDE May**; never-triggered is −0.79R with ZERO tail (n=12, thin). Most of the backfill's recorded tail (TE, GO, BHVN, MMYT, QBTS) sits on names that never met the day-1 criteria at all. ▶ **Still no positive group — the median fire is a full stop everywhere, so SELECTION (P13) remains the binding constraint and day-1 group membership is at most a ranking signal.** ⚖ Nothing flipped. |
| **`docs/analysis/545_retry_test_2026-09-02.md`** | **#545 Phase 1, THE RETRY TEST — pre-registered grid (stop 0.25/0.50/0.75/1.00×ADR × attempts 1/2/3/unlimited × both exit arms) chained through the lane's own two re-entry shapes on the same 267 campaigns; attempts=1 reproduces the 09-01 stop grid on all 4,816 rows, 0 drift; per-NAME accounting at equal dollars per attempt** | 🔑 **THE OPERATOR'S TIGHT-STOP-MORE-TRIES IDEA MEETS THE PRE-REGISTERED BAR ON ITS LETTER — on ONE rung, in ONE cell family, carried by TWO names.** `ep_low_reclaim` × entry−0.25×ADR × up to 3 tries × trailing exit: **+54.4R across 46 ex-May names vs +5.3R for one try at 0.75×ADR on the same 46**; worst name −3.0R vs −1.0R (exactly the two extra tries' nominal risk); survives drop-best (+18.2R); positive in June AND July. **The kill condition did not fire.** ⚠ **What it rests on:** NRIX (+36.3R after two −1R cuts, third try 06-11 hand-walked in raw bars) and EFOR (+33.2R after one) are +69.5R of it; 34 of 46 names lose; 11 of 46 spend all three stops and never position; the −3R worst is the −1.0R convention's number — **charging the 8 gap-through stops at the open it is +43.7R with the worst name −5.8R, which FAILS the bar's drawdown clause**; at live sizing the 20% notional cap makes a 1.5% stop worth a third of a dollar-R (+14.9 vs +7.4 R-eq). ❌ Retries SUBTRACT on `ep_close_620_prox` (every retry column worse than one try at 0.75×ADR, +11.4R), `ep_close_reclaim`'s one good-looking cell is FET alone, `ep_high_break` has 9 readable ex-May names. ⚠ Limitation the pre-registration did not foresee: chained windows run past the lane's 20-session minute capture → 783 blind (ticker, day) pairs, 4 of the 46 headline names touched (`_545rt_blind_capture.sql` pulls the 162 prod holds). ▶ **Status: CANDIDATE for the forward out-of-sample read (record the 0.25×ADR variant beside #616's two), not an edge.** ⚖ Nothing flipped. |
| **`docs/analysis/delayed_entry_stop_and_population_2026-09-01.md`** | **the same 267 caught EPs, split by what happened on day 1; plus 48 high-break fires under 8 stop bases** | 🔑 **THE NAMES THAT KNOCKED US OUT ARE THE WORST PLACE TO GO BACK IN.** Split (my own count re-run from the classification file): **entered day 1 and stopped out 41 · never broke the ORB high 94 · entered and still running 4 · BROKE THE ORB HIGH BUT WE NEVER ENTERED 124 · unclassifiable 4.** Delayed entry on the stopped-out group is **−0.71R per fire (n=60), 1 fire in 60 reaching 4R — worst of every group, in every month, under both exits.** The never-entered group is the least bad (−0.29, trail +0.01) and holds half the tail. **Being stopped out on day 1 is itself evidence the name has no tail** — the 08-29 stopped-cohort finding, now on 3× the n. ▶ **STOP WIDTH ON THE HIGH BREAK (operator: *"stop for high break needs to be tighter"*): tighter is right, but NOT anchored on the bar's own low.** Breakout-bar-low and low-of-day kill **21 of 48 fires at birth — including BOTH winners (ARM +4.45R, VPG +6.17R), because winners GAP OVER the EP high**, so their fire bar's low is already far beneath. Anchoring on ADR instead (entry − 0.25×ADR) or the EP-day close kills nothing, cuts the stop 10.8% → 1.4-2.2%, and turns −13R into **+53R**. ▶ **He also asked about "the entry day low" — BOTH readings are now measured and neither helps.** The low of the session the entry fires is the TEAM basis above (kills 21 of 48). The EP DAY's own low is **not tight at all: 11.1% median stop, mean −0.39R — statistically the incumbent** (10.8%, −0.41R), because on a big gap day the gap-day low sits about as far under the gap-day high as the prior session's low does. **Only ADR-anchored or EP-close bases tighten without killing fires.** ⚠ **AND THAT +53R IS TWO MAY NAMES.** June −8R and July −9R under the same tight stop; every month but May is a total loss, and May is the era he ruled stale. **n(winners)=2 — this RANKS the basis families and cannot pick a value.** ⚠ 105 of the 124 never-entered names had NO ORDER AT ALL, and **every one was detected outside the 9:31-9:45 submission window** (59 of them HIGH tier) — that is the ORB-window question **#587 already owns**, not a delayed-entry one, and a late detection is not the same as a missed entry. ⚖ Nothing flipped. |
| **`docs/analysis/delayed_entry_backfill_2026-09-01.md`** | **267 caught EPs replayed from stored bars, May-Aug (74·53·41·99) — the RIGHT population, ~570 settled fires** | 🔑 **RECALL IS NOT THE PROBLEM AND NEVER WAS. The family fires on 257 of 267 caught EPs (96%) and on 13 of the 13 that ran ≥8×ADR — it finds the turns.** ▶ **AND IT LOSES MONEY AS DEFINED: every rung is mean-negative, median −1.00R — i.e. THE TYPICAL FIRE IS A FULL STOP-OUT.** Mature fires: low-reclaim −0.39 (n=130) · close-reclaim −0.44 (n=86) · high-break −0.41 (n=32) · 620-prox −0.35 (n=126); win rate 6-12%; **18 of ~570 fires ever harvested ≥4R.** Pooling the immature August rows (biased negative by construction) it is −0.60/fire, −342R total — I recomputed that from the raw fire rows rather than take the card's word. ⚠ **THE WHOLE TAIL IS MAY, THE ERA HE RULED STALE:** the six biggest winners are ALAB +21.6/+12.3, STUB +11.4/+8.9, TE +10.7/+8.3 — every one a May campaign; drop the top three and the sum falls from −342R to −388R. **August is unreadable on purpose** — its settled fires are stops by construction because the winners are still open; reads ~late Sept. ▶ **SO THE MISSING PIECE IS SELECTION AND RE-ENTRY, NOT RUNG DEFINITIONS** — at a 10% win rate the average winner must clear 8.5R and clears 4.74R; no tier or grade cut closes it. **5 of the 13 monsters (NRIX, ALOY, EFOR, HLIT, AKTS) had every first fire stop out BEFORE the run** — the re-entry lens, not replayed here. ⚖ Nothing flipped; any rung change is CHANGE_PROCESS + sign-off. |
| **`docs/analysis/562_delayed_entry_trigger_2026-09-01.md`** | 🛑 **NUMBERS VOID — WRONG POPULATION** (1,269 campaigns, only SIX of them EP alerts; 816 gapped under our own 9% floor). Mechanism survives, percentages do not | 🔑 **IT INVERTS THE PREMISE THIS TASK WAS BUILT ON.** *"1 of 104 ever reached TRIGGERED"* described the FLAG stage machine the operator ruled out — the rungs fired constantly and died at the stop almost immediately — but on GAPPERS, not caught EPs, so **no rate from this study may be quoted.** ⚠ Its one durable contribution is the DESCRIPTION of the four rungs (buy point, stop, gates, abstain rule), read from the code. ▶ The same rungs are replayed over the 267 EPs our system actually caught (May-Aug) in `docs/analysis/delayed_entry_backfill_2026-09-01.md` — read that for any number. Same mechanism the 08-22 study found on 44 stopped-out episodes, now on a 1,018-campaign population that was never selected on outcome. ▶ **Binding constraint = a MISSING SELECTION RULE, not a threshold and not a data gap** (enrollment recall 100%, bar gaps 0.7%): nothing decides which of ~350 fires/day to take. ⚠ **And the lane's own selection instrument is DARK — `screen_member` is stamped on 2 of 1,269 campaigns.** ⚠ **Counts re-run independently against prod before this row was written**, not taken on the card's word. **No p, no ranking, no expectancy from one night — the honest first outcome read is ~2026-09-23**, NOT when the 30-settled gate trips (settled-only rows today are all losers by construction, because the open rows are the candidate winners). |
| **`docs/analysis/missed_ep_population_327_2026-08-29.md`** | **55 real EPs that got past us on day 1** | **The population the ladder was never measured on**, built because #562 only ever ran on names we ENTERED and were stopped out of. ⚠ **CORRECTED same day — the 22 attributed to the top-20-by-gap cap is a rule that NO LONGER EXISTS** (replaced 2026-08-22 by the liquidity-led pre-score; toggle confirmed on in prod). Historically true, operationally useless — re-measure before citing any per-cause count. Causes: **top-20-by-gap cap 22** · old grading/score 7 · RVOL 3 · entry-blocked 3 · silent floors 3 · infra 3 · extension 3 · mcap 2 · M&A 1 · unknowable 4 · misc 4 · provisional 6. 🔑 **THE COHORTS DIFFER MATERIALLY, so #562's ranking does NOT transfer:** the ≥10R missed EPs gapped **8.7–11.1%** against the stopped cohort's **12.1–20.9%**, and the stopped 44 were **~93% tail-free**. We were stopped out of names that had no tail; we MISSED the ones that did. Also settles half the 620@EPC band: **SMCI closed +4.19R** (verified against the study's +5.45 mark), giving **+0.45R over n=30 settled — about zero per trade, median −1.00R** — through +8.18R with TEAM's open mark. **TEAM settles 09-08; no conclusion from the open mark.** ⚠ Its own stated weakness: the label is outcome-conditioned, so real EPs that FAILED are invisible to it. |
| **`docs/analysis/delayed_entry_stage2_327_2026-08-30.md`** | **the missed real EPs, 43 of 55 evaluable, minute bars** | **#562's ranking does NOT transfer — it inverts.** Same instrument both cohorts (9 anchor trades + 3 full arms reproduce #562 exactly; 620-arm tolerance ±0.4R stated): on missed real EPs every arm is mean-positive; the stopped cohort's worst arm (EPL-UR, the MNTS undercut blueprint) is top by mean (+5.79R, ALMU-carried; +2.00 ex-top-1), **EPC-REC is the robust one** (median +1.02, 57% win, +1.76 ex-top-1) and EPH-BRK fires on 95% (median +0.26, best-in-class ADR units with EPC-REC). **Fire-rate inversion:** pullback arms fire 14–53% on real EPs vs 55–95% on stopped names — the strong names don't come back (the pivot-proximity tension, now measured on the miss side). Union ceiling: 12/43 events bank ≥4R. 72 of 80 pullback-arm full stops sat in front of a ≥4R run — stop geometry, not location, still binds. ⚠ Label is outcome-conditioned (all numbers inflated by construction; the stopped table is the bleed proxy) and 12 events are DARK (no bars — the April cap-kill class; coverage 64% and correlated). |
| **`docs/analysis/delayed_entry_stage2_327_2026-08-30.md`** | **the 55 MISSED EPs (Stage 2)** | 🔑 **#562's RANKING DOES NOT TRANSFER — IT INVERTS.** Same eight triggers, same definitions, same harness; only the population changed. On the missed cohort: EPL-UR **+5.79R mean / −1.00 median (n=13)** — #562's WORST arm is now top by mean — 620@EPL +2.57 · **EPC-REC +2.26 mean and +1.02 MEDIAN (n=23) — the only arm with a positive median anywhere in either study, and the robust one** · 620@PDH +1.83 · 620@EPC +1.40 (was the sole positive at +0.21) · 620-ANY +1.18 · EPH-BRK +0.72 (n=41) · 620@MA10 +0.38. **12 of 43 events bank ≥4R via the best arm.** EPL-UR's mean is ALMU-carried (+2.00 ex-top-1). Instrument validated: reproduces 9 of #562's anchors exactly. ⚠ **THE CAVEAT IS STRUCTURAL, not a footnote: the "real EP" label is OUTCOME-CONDITIONED, so every number here is inflated by construction — real EPs that FAILED are invisible to the population.** Also 12 of 55 events have no minute bars (the April cap-kill class). ⚖ Evidence only; entry discipline is the operator's. |
| **`docs/analysis/delayed_entry_campaign_policies_327_2026-08-30.md`** | **the missed EPs, CAMPAIGN level (Stage 3): 13 pre-registered policies (entry+stop+management+re-entry+abandon), per NAME** | 🔑 **MANAGEMENT is the dominant dimension, and RECALL needs the breakout side.** Same EPC-REC entries, only management varied: **no-management (stop + 20-session hold) +162.3R vs the live shape (+2R partial→BE→trail) +52.1R — the live harvest gives back two-thirds of what the entry finds** (trail −72R, partial −37R, BE ~0; FTNT +24.7 vs +13.3, STX +53.6 vs +12.0, UMC +43.8 vs −0.0, all bar-verified). Every pullback-entry policy enters only 23/43; EPH-BRK-carrying policies enter 41/43 — 18 events (the 04-08 cluster) are reachable ONLY via the breakout side. Re-entry is small and bounded: best = re-enter on EP-high strength proof (+12.9R net, −2.5R failed-attempt cost); unlimited re-entry doubles cost for no added win. Events ≥4R net: no-mgmt 10, live-shape 5. Bleed proxy (stopped-44): M-none is the only management arm positive on BOTH cohorts; composites need ~8–18% of fires to be real tails vs a measured ~2.3% raw-screen base rate — **selection, not campaign design, is the binding problem (P13)**. ⚠ Outcome-conditioned label inflates everything, maximally flattering no-management; #270's Layer-3 found the opposite sign on its cohort (P8). Proposes persisting the ex-ante screen daily to build the first non-conditioned population. |
| **`docs/analysis/327_stage0_anticipation_diagnosis_2026-08-30.md`** | **the #270 machine itself: all 19 `mi_anticipation_lifecycle` rows, `mi_job_runs`, gate volumes 05-01..08-29** | 🔑 **STAGE 0 VERDICT: REBUILD the watch lane — a re-seed does not suffice.** The machine ran for EXACTLY ONE evaluation cycle ever (readiness once 06-16 17:35 ET; the 3b entry job once at 16:20 ET — 75 min BEFORE the table's first-ever write, so the entry layer has examined zero names) and was paused 3h later; that alone explains the zero settled outcomes. Seed admits ~3.7/session raw, ~1.1/session confirmed vs the EP scan's 39 (n=3,266/83 sessions) — 3% of the population, and a different one. `entry_tactic` NULL everywhere because the entry layer was never reached (not a silent failure). The one `ready` row is MNTS, written 5 days stale; its own tactics would have fired 06-12 and LOST. The one-block uncomment still compiles but is unsafe (phantom universe + loud alerts + stale-armed mistimed entries + retroactive hindsight outcomes). 13 defects ledgered D1-D13; salvage = harvest core/abstain rule/plumbing; `replay()` + the table stay frozen per ADR 0013. |
| `docs/design/delayed_entry_definitions_327_2026-08-29.md` | 237 EP names | Base and reclaim criteria. **Measured: a valid daily base forms for only 9 of 237 names (4%)** — 8 filled, 4 up / 4 down. **EP-low reclaim fires for 92 (39%)**, 46 volume-confirmed, of which 25 (54%) made a new post-EP high within 10 sessions. The depth rule alone killed 3,252 basing days — it is the binding constraint and may be too strict. ⚠ Otherwise it restated known methodology; the operator rejected it on that basis. |
| **`docs/analysis/327_delayed_entry_tail_read_2026-09-22.md`** | **the LIVE, non-outcome-conditioned lane: all 3,537 fires (115 near-zero-stop excluded), 2,980 settled at 20 sessions, 2026-08-25 → 09-21** | 🔑 **ALL FOUR PATTERNS ARE NEGATIVE AND THE TAIL IS MOSTLY A TIGHT-STOP ARTIFACT.** `ep_close_620_prox` −0.581R (n=1021) · `ep_close_reclaim` −0.635R (n=769) · `ep_high_break` −0.575R (n=181) · `ep_low_reclaim` −0.605R (n=1009); −1,797R pooled. **30 of 2,980 reach 3R = 1.01% against the 13% #624 records as healthy.** Raising the stop-width floor collapses the tail — 0.66% at 1%, 0.47% at 2%, 0.24% at 3% — and four of the six biggest winners disappear at 2% (RCT +9.58R on a 0.62% stop, BZAI, RGNX, CALC); the mean improves at NO floor. 🔑 **THE NO-TARGET ARM IS −1.00R WITH ZERO POSITIVES IN ALL 2,980 ROWS, every pattern: absent a target, every fire eventually reaches its stop — so the measured defect is STOP PLACEMENT, not entry timing, which routes to #545 rather than to retiring the lane.** ⚠ This is the FIRST non-outcome-conditioned read of this lane — it does not carry the `delayed_entry_stage2`/`campaign_policies` inflation, and it disagrees with them in sign, which is what a non-conditioned population was expected to do. ⚠ 557 fires (16%) are unsettled with NULL outcome columns — excluded, never counted as losses; they are young (5.7-8.5 of 20 sessions), which is what defuses the 'settled rows are the losers by construction' trap. ⚖ Graduation is the operator's call, in the PLAN standing-ask table. ⚠ **POPULATION (found 2026-09-26, the diagnosis row below): 98.5% of these fires are on names the EP screen REJECTED on the gap day — the 08-31 first-run cohort the 09-01 ruling voided; the cells stand as a read of that cohort, not of delayed entry on EPs.** |
| **`docs/analysis/327_exit_determination_2026-09-26.md`** | **Block 5: the same live lane, 3,767 fires 2026-08-25 → 09-25 (median entry $1.70; 84% under $5), population by SESSIONS ELAPSED (3,398 with ≥10 sessions), re-walked from bars through the REAL `compute_settlement` (99.84% reproduction, n=1,283) — 7 stops × 7 targets × 12 exits (the block's six + the incumbent trail + five arms from his 2026-09-23 marked charts) on BOTH the recorded entry and a fillable one; entry edge in ADR$ against a matched same-window control** | 🔑 **NO STOP × TARGET × EXIT RESCUES THE LANE ON THIS POPULATION — THE FORK LANDS ON OPTION 3 ("dead on this population").** 0 of 588 cells clear the pre-registered bar at s10 on the recorded entry and 0 of 588 on the fillable entry; no cell has a positive pooled mean (best −0.10R, n=3,314); 203 cells reach a ≥3R rate ≥3% and every one carries a negative mean and a negative second half. **Three of the four patterns pick WORSE-than-random sessions** — +2ADR-before-−1ADR at s10 is 2.5–2.9 points BELOW the matched control (n=1,028 / 790 / 1,099), so this is selection, not exits. `ep_high_break` alone clears the entry bar (+8.4 points, n=223) **but on the level the lane records, which a resting stop-buy could not have filled on 44 of 177 level-priced fires** (median over-shoot 0.63 ADR); priced at max(level, open) it reads +2.2 points with 0 positive grid cells and its 2× tail is the control's. The 2,042 fires the grid cannot walk on the incumbent stop recorded the same outcomes as the walked 1,325 (trail ≥3R 1.8% vs 1.5%, median −1.00 both; `ep_high_break`'s 26 abstains are 26 full losses) — a minute fetch would not move the answer. Exits from his charts (21/23 two-close, 50-DMA, 65-EMA, the FVRR no-reclaim caution) fire on 52–69% of fires (the no-reclaim arm 0.3% — the stop arrives first) and raise the mean while cutting the tail; **64–69% of fires close below their 50/65-day within ten sessions — these are gappers inside downtrends, not the leaders his charts are drawn on.** Revive candidates, his call: record the fire-day open beside the level (the +8.9-point first-shape thread is n=123, under the floor), a leader-only selection, a real second half. The k-ladder stays RETRACTED. ⚖ Nothing picked; nothing deployed (an inert `target_r` on `compute_settlement` is the only code change, pinned never to be passed by the lane). ⚠ **POPULATION (found 2026-09-26, the diagnosis row below): 98.5% of these fires are on names the EP screen REJECTED on the gap day — the 08-31 first-run cohort the 09-01 ruling voided; the cells stand as a read of that cohort, not of delayed entry on EPs.** |
| `docs/analysis/482_geometry_counterfactual_2026-08-29.md` | — | ⛔ **RETRACTED — do not cite.** Kept as the record of a population failure. |
| **`docs/analysis/327_real_ep_rerun_2026-09-26.md`** | **THE RIGHT POPULATION, RERUN: the 277 live-source EP alerts 2026-05-01 → 09-11 (gate reproduced exactly — ERA A 261 campaigns before the 08-22 score redesign, ERA B 16 after), the lane's four patterns replayed through the 09-01 backfill's own walker (602 of 602 reproduced; the live lane's 14 of 14 recorded ERA B first fires on the six minute-covered campaigns reproduced (19 exact of 37 overall)), 632 first fires; Block 5's 588-cell grid + 66 management cells (the 18 partial/breakeven/trail arms, the live MAGNA53 stack as-of and as it stands today) = 654 draws; pre-registered before any number (`b8e7bd19`)** | 🔑 **NOTHING HOLDS IN BOTH ERAS — 0 of 654 cells clear; 202 cells are positive in ERA A and ERA B is negative in every cell, so the declared outcome is "eras disagree — re-score under today's rules".** What ERA A (595 fires on 252 EPs) establishes on its own: **the reclaim patterns pick BETTER-than-random sessions on real EPs** — `ep_low_reclaim` reaches +2ADR before −1ADR on 27.9% of fires vs 21.7% of matched non-fire sessions (+6.1 pts, n = 201 / 3,599, 188 names, survives the drop-best-name; `ep_close_reclaim` +6.7 on n = 141) — the opposite sign of Block 5's gapper cohort; **but the lane's own arm still loses** (−0.13R, median −1.00R, 62% stopped, 6.3% kept ≥ 3R, n = 540) and no exit (all within ±0.06R at a 1×ADR stop) or management shape makes it a winner that keeps the tail (best cell +0.22R, tail 5.2%, n = 408). **Big winners: 7 of 270 classifiable campaigns ran +50% in 15 sessions and held +30%; the lane fired on all 7; a 1×ADR stop keeps 7–9 of their 11 fires at ≥ 3R vs 4 for the lane's stop, at a LOWER cost on the other ~616 fires (−0.14 to −0.19R vs −0.32R) — the tight stop is where the loss is made — but no arm turns the rest positive.** ERA B: the lane's own 35 settled first fires are 35 stops of 35; ERA A's own August already leans that way (lane's arm by alert month May +0.11 · Jun −0.24 · Jul −0.10 · Aug −0.31 · ERA B −0.85), so the disagreement cannot be pinned on the redesign alone. Named cases: **TEAM 08-07 — two lane fires on 08-10 after our 12-minute stop-out, +5.0R / +7.6R at s10 and +8.7R / +13.0R at 09-25 on 2–3% stops; MRNA 08-19 — no pattern could fire: the EP-day close was the top for 23 sessions and every anchor sat above the base it then ran from (the NWL hole, n = 2).** ⚠ Data fact: prod's `mi_intraday_bars` holds no September minute bars for 10 of the 16 ERA B names; their fires came from the lane's own rows (declared before any number). ⚖ Nothing picked; nothing deployed. | ⚠ **VERIFIED 09-26: population confirmed (632/632 fires in the 277 alerts); the registered outcome is "the eras agree on a null" — on real EPs no exit or management rule makes the lane pay in either rule period; the ERA A reads are descriptive only.** || **`docs/analysis/327_delayed_entry_diagnosis_2026-09-26.md`** | **the same live lane, 3,398 fires with ≥ 10 sessions elapsed (3,228 after Block 5's 0.5% width floor), cut FIRST by what our own EP screen did on the gap day (live `mi_ep_alerts` join, scan-log rejection stage), then the path (Q1), the entry moment vs P2's matched control with pre-entry features (Q2), pre-entry buckets + runner AUCs (Q3) and the EP's own sessions 1–3 (Q4); pre-registered before any number (`0f8fa521`), walk reproduces production on 1,139 of 1,141 rows** | 🔑 **THE ISSUE: THE COHORT IS NOT EPs, AND ON IT THE LOSS IS MADE AT THE TRIGGER.** 98.5% of the lane's fires at ten sessions (3,347 of 3,398; 97% of all 3,767) are on stocks our screen REJECTED on the gap day — 92% at the universe floor, 783 campaigns for a prior close under $5 — the 08-31 first-run population the 09-01 ruling voided, which the 09-22 read and both Block 5 docs measured without applying that ruling (their cells stand as reads of that cohort; they are not a read of delayed entry on EPs). On it: **the stop is hit inside the fire session on 43% of fires and within two sessions on 73% — 2,346 fires carrying 135% of the −1,279R loss — while the 882 that survive two sessions net +0.51R a fire**; 72% of same-session-stopped stocks sit BELOW the stop ten sessions later (the stock kept falling, not a shake-out); the fire session reaches +2ADR-before-−1ADR less often than a random session of the same stock at the same place (15.4% vs 17.4%, n=3,358/7,853; within-stratum −2.0, composition +0.05 — NOT overhead supply, NOT the bounce size: the reclaim session itself); half the fires are re-entries into EPs that closed below their EP low within 3 sessions (73% of the loss) but the HELD/FAILED label is look-ahead — on fires at session ≥ 4 it separates nothing; runners (+50%, 324 fires) are sub-$1 high-ADR names (AUC adr20 0.72, price 0.34, nothing else > 0.62; score / catalyst / theme DARK on 98%) and 0 are alerts. **The real-EP cohort is 51 fires on 15 names**: −0.81R, 68% stopped within one session, 0 kept ≥ 3R, fires 6 of 51 vs control 21 of 58 reach +2ADR first, fires arrive after a +1.5 ADR three-session bounce; unlike the gappers, 13 of 19 early-stopped names recovered above the entry. At the live alert rate (~22 campaigns / ~100 fires a month) the EP cohort reaches ~150 fires at ten sessions around early November. ▶ Fork for his ruling, stated neutrally: selection fix (made 09-01; produced the 51), trigger fix (the same-session stop is the trigger's own geometry; on real EPs the early stops were shake-outs, n=19), or structurally a bad-moment buyer (−2 pts on the gappers, −24 on the 51 EPs) — what separates the last two is n≈150 on real EPs, six weeks away at $0. ⚖ Nothing picked; nothing deployed. |
| **`docs/analysis/327_reentry_stop_study_2026-09-27.md`** | **RE-ENTRY × STOP on the same 277 real EPs (ERA A 261 / ERA B 16, gate reproduced): the lane's four patterns × stop {lane's own, 0.75, 1.0, 1.5 × ADR} × up to 1/2/3 re-entries after a stop-out × exit {trail, hold} = 128 cells; chain logic reproduces the 09-02 retry test's 10,239 attempt rows with 0 drift; pre-registered in the probe docstring before any cell** | 🔑 **ERAS DISAGREE — outcome (ii), stop there. Re-entries do not rescue the lane:** on a 1×ADR stop the EP-low reclaim makes +32.2R on 202 ERA A campaigns with one try and +33.6R with up to three re-entries; on the other three patterns every re-entry column is worse than one try. 8 of 120 cells clear ERA A — all the WIDER stop on the EP-low reclaim, 21.6R of its 32.2R from May — and ERA B contradicts all eight (1×ADR: 10 of 13 lose, −4.5R). | ⚠ **VERIFIED 09-27 by the orchestrator from the row file:** population and the 1×ADR cells reproduced to the decimal; the lane's-own-stop re-entry cells CORRECTED — the probe dropped whole campaigns for one sub-0.5% re-entry stop, hiding −14.7R; kept, they fail drop-best-two (10 → 8 clearing). |
| **`docs/analysis/327_hypotheses_2026-09-27.md`** | **HYPOTHESES FOR THE LANE, on his ask 2026-09-27 (*"keep observing, but we also need hypothesis… so we don't just blindly collect with no goal/idea in mind"*): five independent lenses (trigger, stop, selection, data, his own method) → one synthesis → an adversarial critic; a synthesis of the listed docs on the 277 real EPs, no new measurement** | 🔑 **11 ranked hypotheses, 9 claims already ruled out on real EPs, 18 data gaps, 30 untested variables, and what the lane records and why.** Lead: the stop sits inside the day's noise under a minutes-old low (the wider stop beats the lane's own stop fire-for-fire in both eras on the three pullback patterns, low reclaim +0.37R ERA A n=202 / +0.48R ERA B n=10); the trigger buys the first 5-min close over the line; the eras may differ by tape or kind of stock, not the rule — testable free on the 142 ERA A campaigns today's rules would admit. | ⚠ **VERIFIED AND CORRECTED 09-27:** two fixes made the same day — the 09-29 first-read gate counted losers first (66 of 66 settled rows were stops) and now counts mature fires only; TEAM's low-of-day time corrected to 09:56 ET. The 'big winner' label matches none of his four labelled EPs; H1's width floor and H5 on ERA A are in-sample. |
| **`docs/analysis/327_hypothesis_tests_2026-09-27.md`** | **THE FREE TESTS of the hypotheses doc on the 277 real EPs (gate reproduced): H2, H1b, H1c, H3, H4, H5 and his two ideas H12 (620 turn near any pivot) and H13 (close-based stop with a violence override); 35 pre-registered draws, noise band ≤ 2; discovery = ERA A to 08-14 (250 campaigns / 573 fires), held-out = ERA A 08-15..08-21 (11) + ERA B (16); week-block permutation; next-bar fills beside** | 🔑 **No new edge: 3 of 35 clear, all one mechanism (a stop scaled to the post-gap range beats the lane's razor stop, +0.17..+0.22R a fire, but not the pre-EP 1×ADR stop and it keeps fewer winners).** H2 fails the permutation (p 0.07–0.09). H1c, H3, H12, H13 fail; H12 fires near the EP close on 154 of 267 and loses −0.45R a campaign vs the lane; H13's close rule on the initial stop lets losers run (295 vs 20 fires below −1.5R). **H4: the wider stop's edge is COMPOSITION — on the EPs today's score would admit it loses every month (−0.12R, n 102); 10 of its 11 ≥ 3R fires are EPs today's score rejects or cannot decide.** H5 can't tell (in-sample); only extension leans (least-extended third runs ≥ 5 ADR 19.5% vs 9.1%, n 231, p 0.03). TEAM: a day-0 11:40 ET 620 cross at $143.68 qualifies (+21.2R marked) but day 0 is outside the lane and inside the live same-day re-entry ban (R3). | ⚠ **VERIFIED 09-27:** gate and H4 reproduced by the orchestrator to the decimal; the lane's trail already exits on a close (his mental-stop rule), so H13 tested the close rule on the INITIAL stop. |
| **`docs/analysis/delayed_entry_first_read_2026-10-09.md`** | **the gated review `delayed_entry_shadow_first_read`: the live lane's 33 MATURE settled fires (fire 08-31 → 09-09, 14 campaigns, 0 open, pattern v2 / screen_v1 throughout), tail = harvested R ≥ 4 on the M-none arm; p\* restated on the 277 real EPs** | 🔑 **EXTEND — every cell is under 30 fires.** 1 tail in 33 (CRWD, a same-pattern re-entry, +22.4R); 0 in 24 first attempts; 0 in 8 screened. `screen_member` is never false — NULL on 25 of 33 (missing extension / catalyst inputs), so the screened cell grows at about half the raw rate. **Restated on the 277, the lane's own arm needs 7–11% genuine tails per rung to break even (ep_close_reclaim 7.1% vs the published M1 "positive at 0%"); the 277's own rate (2.7–4.6%) is below it on every rung**, so the pre-registered 2–10% band sits mostly in the losing region and needs re-registering. Next read with `delayed_entry_mid_november_reread` (11-16): raw 620 / low / close cells reach 30 by 10-22 / 10-23 / 11-06. |

### Open questions — what is genuinely NOT known

1. ~~The whole ladder has only ever been priced on names we ENTERED AND WERE STOPPED OUT OF.~~ **ANSWERED 2026-08-30 (Stage 2, `delayed_entry_stage2_327_2026-08-30.md`): the ranking inverts on the missed population** — but 12 of 55 events are dark (no minute bars: the April cap-kill class) and the label is outcome-conditioned, so what remains open is (a) the dark 12 after a backfill extension, and (b) the live-blend question: no ex-ante feature measured yet separates a real-EP fire from a stopped-cohort-shaped bleed at trigger time (P13).
2. **620@EPC's sign is undetermined** until SMCI and TEAM settle (~mid-Sept).
3. **Confluence has never been an arm** — the MNTS two-fold shape, the original blueprint.
4. **Per-stock character has never been applied.** Every arm measured to date is the global rule the 06-11 ruling names as the anti-pattern; a −0.40R aggregate may be two populations averaged into mush.
5. **"Near" as behaviour has never been implemented** — every existing measurement used the `±0.5×ADR` proximity test the 08-29 ruling replaces.
6. **Nothing has been innovated beyond his list.** Candidate hypotheses (approach quality · the same-session spring · test-count decay · volume dry-up floor · higher-low sequence · relative strength on the pullback · gap-fill refusal · the P13 unpriced residual) are pre-registered in the plan and unmeasured.

### Where the work lives

`PLAN.md` **#327** is the active task. Related: **#270** (composition), **#562** (pivot ladder),
**#482** (geometry, retracted), **#354** (Family A merge). Plan of record:
`~/.claude/plans/crystalline-waddling-charm.md`.
**The entry/exit tactics FRAME across every lane — day-1 AND these day-2+ rungs, including the
retry test (stop width × attempts, per NAME) and the harness ownership map:**
`docs/design/545_entry_exit_program_2026-09-05.md` (v3, 2026-09-05 — re-graded TAIL-FIRST under the
operator's ruling *"big tail is the key ingredient"*; established that on the day-1 replay the entry finds
the tail and the breakeven-after-partial step gives it back (TEAM turns on one cent of target), that the
next-day-open re-entry at a tight stop recovers ONE legitimate tail name (TEAM) and is otherwise
THC-carried on a 0.53% stop — direction only — that the retry chain cannot be reconstructed forward, and
that the population gap — refused / pre-05-11 / never-alerted names with no bars — is the prerequisite to
any sweep). It supersedes
`docs/design/545_entry_exit_program_v2_2026-09-02.md` (2026-09-02; supersedes the 08-07 design doc).
**BUILD (2026-08-30, post-Stage-0):** the record-everything watch lane is
`agents/market_intelligence/delayed_entry_shadow.py` (EOD 17:57 ET job, SILENT) writing
`mi_delayed_entry_watch` / `mi_delayed_entry_trigger`; three v1 rungs (EP-low reclaim /
EP-close reclaim / EP-high break), stop width first-class, ex-ante screen stamp per row;
accrual gate `delayed_entry_shadow_first_read` (30 settled triggers). Settlement
(M-none / M-trail over 20 sessions) is the follow-on card; the schema already carries
its NULL-while-open columns. `replay()`/`mi_anticipation_lifecycle` untouched (ADR 0013).
**#616 ADR-stop variants (2026-09-02, operator-authorised 09-01 — *"ok, so let's record it
as you suggested"*):** every trigger row now ALSO records, beside the incumbent stop and
never instead of it, the counterfactual **entry − 0.75×ADR$** and **entry − 1.00×ADR$**
stops (EP-anchored ADR$, `compute_ep_adr_dollar` — the stop grid's exact basis), settled
through the SAME `compute_settlement` walk under both exit arms (`*_075` / `*_100`
columns; `settle_v3`). Each variant settles through its OWN guarded write — a wider stop
resolves LATER than the incumbent, so the incumbent settles exactly as before and
`settle_open_variant_triggers` finishes the stragglers on later runs from stored daily
bars, with NO minute refetch ever (the day-0 post-fire excursion is cached once,
`day0_post_low/high`; a variant needing day-0 minutes that were never in scope closes
unscoreable at the orphan horizon, counted). A missing ADR records NULL and is COUNTED,
never substituted; triggers fired before the deploy keep every variant column NULL
(`ep_adr20_n IS NULL` marks them). RECORDING ONLY — nothing live reads any variant
column. Accrual gate `delayed_entry_adr_stop_variant_616` (30 trail-settled
`ep_low_reclaim` 0.75×ADR fires) reads the grid's candidate band out of sample.
**#794 0.25×ADR retry chain (2026-12-05, SHADOW):** `mi_delayed_entry_chain` — up to 3 attempts
per ep_low_reclaim campaign, each re-armed off the 0.25 leg's OWN trail-arm stop-out (the #545
probe's `run_chain`, primary policy); rules in the change log below; gated read
`delayed_entry_chain_025_794`.
**`compute_settlement(target_r=None)` (2026-09-26, #327 Block 5 P3):** the walk carries an
INERT-BY-DEFAULT profit-target parameter so the offline stop × target × exit grid
(`scripts/probes/_327_block5/p3_grid.py`, its README carries the result) scores a target through
the SAME walk rather than a re-implementation. The lane never sets it — pinned by
`tests/test_delayed_entry_shadow.py::test_the_lane_never_passes_target_r` — and with it unset the
function's output is unchanged; no recorded settlement can move.
⚠ **The long-wait variant converges into Family A** (`docs/decisions/0013-consolidation-plays-post-runup.md`) — 81% of ≥5R 20-day-reclaim names were already on the Family A detector. Short-wait (3–10 day) variants stay distinct.

---

## What it catches

The tiny-cap fast-runner "one-pays-for-ten-losers" tail the live auto-scanner FILTERS OUT
(`mcap_too_small < $500M`): a huge EP gap, a low-volume pullback that UNDERCUTS the gap-day
low, then an explosive volume-confirmed RECLAIM. Universe deliberately INCLUDES sub-$500M
for this WATCH/observe lane (the mcap floor stays only on the auto-trade lane).

## Layer 1 — READINESS (daily state machine)

From daily OHLCV (validated reproducing MNTS: WATCHED 5/26 → ARMED 6/08 → TRIGGERED 6/11):

| State | Criterion (defaults — see DECIDE) |
|---|---|
| WATCHED | gap day: close ≥ (1+GAP)·prev_close, close > SMA200, vol ≥ VOLX·ADV20. Record gap_day_low. |
| ARMED | within ARM_WINDOW days: low < gap_day_low (UNDERCUT — the arming event, NOT invalidation), vol < burst. |
| READY | close > gap_day_low AND close > SMA20 (two-fold U&R) AND vol > EXPANSION·avg(pullback vol). |

Defaults GAP +40% / VOLX 3× / ARM_WINDOW 15d / EXPANSION 1.5×. Cohort (134 huge-gap names,
2026-03..05): funnel WATCHED 62 → ARMED 30 (48%) → READY 16 (26% of watched) = SELECTIVE.

> **⚠ GENERALIZATION IN PROGRESS (operator 2026-06-16) — the undercut is ONE shape, NOT the
> requirement.** The core signal is a *constructive tightening pullback*; the gap-low UNDERCUT is
> one way it tightens, alongside MA-pullback, range-low test, and low-volume rest (the 5
> entry-techniques, `user_tight_range_entry_techniques`). **Stage A (shipped 6/16, shadow):** a
> broad RECORDER persists the tightening telemetry + `pullback_shape`/`armed_shape`
> (`fresh_tightening`/`fresh_2bar_tr_pct`/`atr14_pct`, reusing `flag_detector._compute_fresh_tightening`
> + RMV) on EVERY post-thrust name — incl. watched names that tighten into an MA/rest WITHOUT
> undercutting the gap-low. The ARMED state/alert is UNCHANGED (still the narrow gap-low undercut)
> so the table above still holds. **Stage B (gated):** flip ARMED to fire on the generalized
> tightening gate — a DETECTION-CRITERION change, gated on the Stage-A recorded-cohort evidence
> (does broadening capture continuations the undercut-only gate misses, without flooding?) +
> operator sign-off on the criteria (HARD-gate rule) + CHANGE_PROCESS. #15 ("general-anticipation
> sister") folds into this generalized lane. (advisor 6/16: don't swap one un-calibrated hard gate
> for another — record broad, gate/alert narrow, certify nothing until the cohort gives the numbers.)

## Layer 2 — ENTRY (the layer that gets you in; READY ≠ entry). THREE modes.

Two are CONFIRMATION (fire on the trigger day, tuned on minute bars over 17 triggers + MNTS,
`_270_entry_replay.py`); one is ANTICIPATION (EOD, the day before, `_270_anticipation_replay.py`).
They are COMPLEMENTARY — anticipation fires only on the ~37% of armed names that coil; the fast
runners (MNTS-style undercut→trigger) never coil and take a confirmation entry.

- **ANTICIPATION (EOD, on a MATURE COILED day)** — Pradeep's "enter the day before, anticipating
  the breakout". COILED = reclaimed gap_day_low & SMA20 + tight range + quiet volume, no expansion
  (= the trigger minus the volume burst). **WHEN: not the first quiet day — wait for the coil to
  MATURE** (a ≥3-day developed base = the cheap EOD proxy for the operator's chart-read; the richer
  visual maturity read integrates with **#267 chart-vision** — see Known limitations).
  Entry = coiled close; **stop = coiled low**; **RE-ENTER at the next mature coil if shaken**
  (re-entry discipline is LOAD-BEARING — one-shot is −1R, the strawman). Captures ~25% of the run
  earlier (≈6% below the FIRST5 price) + fails small/fast (~2% stops). Maturity gate (vs the loose
  first-coiled entry): **keeps all 5 winners while dropping losers** — the real signal is this
  winner-retention (`caught` holds as `fired` falls 11→8), NOT the +R rise (which is partly
  mechanical: a higher gate just shrinks the set + excludes losers). Also lands entries closer to
  the breakout + **cuts outlier reliance** (top name 73%→40%).
  **⚠ R vs confirmation — MFE-vs-MFE, NOT a realized edge (advisor 6/14):** the parity numbers
  (anticipation 6.5R loose / 15.0R mature vs FIRST5 7.6R, N=4) are **perfect-foresight MFE
  ceilings on BOTH sides** — they rank entry *timing/price*, not harvested P&L. Run the
  anticipation win leg through the **same realized-exit rules** as Layer 3 (over the full N=8
  triggered cohort) and the +3.3R MFE net **collapses to realized median ≈ 0R (all-out +1R AND
  scale +1R/+3R; −1R on ½-trail), mean negative** — the −1R shake costs eat every harvest rule.
  That is **below FIRST5's matched-rule realized (+1R all-out, +2R scale): harvested, FIRST5
  edges anticipation on every rule — there is NO realized-R advantage for anticipation** (cohort
  caveat: FIRST5 N=15 day-0-minute single-entry no-shakes vs anticipation N=8 daily with re-entry
  shake costs → directional, not head-to-head). So anticipation's ONLY defensible edge is the
  **earlier/lower entry** (price capture: ~25% of the run, ~6% below FIRST5) + complementarity.
  ILLUSTRATIVE — N=8, threshold ≈3 in-sample; the DIRECTION (require maturity) is robust
  (winner-retention), the magnitude needs multi-window re-validation (data-blocked today).
- **CONFIRMATION PRIMARY — FIRST5-BREAK** (trigger day): break above the first-5-min high;
  **stop = first-5-min low**. Median stop **3%**, median **3.5R (intraday MFE/risk, NOT
  realized)**, fills 15/18. = the MNTS "first-minute high/low HELD". *Realized* under Layer 3
  harvest = median **+1R** all-out / **+2R** scale +1R/+3R (the load-bearing number).
- **CONFIRMATION FALLBACK — GDL-RECLAIM**: reclaim the gap-day-low; stop = gap-day-low. Median
  10% stop, 1.4R **(MFE/risk)**, fills 18/18 — covers the ~3 names where the 5-min break never
  clears the gap-day-low. The tighter FIRST5 stop (3% vs 10%) is 2.5× the R on the same move (U&R
  paradox). *(All Layer-2 entry R's are MFE/risk ceilings — the realized number lives in Layer 3.)*

## Layer 3 — EXIT / harvest (derisk FASTER — BACKTESTED 2026-06-14)

Now backtested (`scripts/_270_exit_replay.py`, gate-free): FIRST5 entry held CONSTANT to
isolate the exit; **realized R** (not MFE) under a speed spectrum; advisor methodology —
median + ex-top-2 (mean is outlier-dominated), intrabar opt/pess bracket, day-0 MINUTE +
day-1+ daily resolution, gap-through stop-fills `min(stop, bar_open)`. N=15 filled triggers.

| harvest rule | med R | mean R | ex-top2 R | win% |
|---|---|---|---|---|
| **hold to 10d close** | **−1.00** | +1.64 | −0.19 | 27% |
| all-out at +1R | +1.00 | +0.45 | +0.36 | 73% |
| scale +1R / +3R (½/½) | **+2.00** | +0.78 | +0.59 | 53% |
| Pradeep two-phase (day-0 trail → hold survivors to d5) | +0.52 | +0.71 | +0.16 | **73%** |
| (perfect-foresight MFE ceiling) | +7.62 | +8.99 | +6.66 | 100% |

**Findings (robust DIRECTION — not the magnitudes, which are in-sample):**
- **Buy-and-hold LOSES the median name** (−1R, 27% win). Its +1.6R *mean* is purely the
  HCAI/ASTI outliers — exactly the artifact the median exposes (W2 skip-wide-open lesson).
  **Derisk-fast is empirically necessary**, not a preference.
- **The harvest is a SAME-DAY (trigger-day) event**: opt==pess for every rule → the
  spike-and-give-back happens at minute resolution on the trigger day, so the daily
  intrabar ambiguity never bites. "Derisk fast" literally = **scale out into the
  trigger-day spike.**
- **The +137% fat tail is NOT systematically harvestable** by a stop rule — any held
  runner bleeds the median in this same-day-give-back cohort. It's a rare bonus, not a
  harvest target; a scale-out ladder caps it (e.g. at +3R) and that's the right trade.
- **Pradeep TWO-PHASE exit tested (operator 2026-06-15, from his anticipation tweets):**
  day-0 aggressive intraday giveback-trail that activates ONLY once up ≥+1R ("protect profit
  if it gaps/breaks out fast") → hold the survivors to a day-5 time stop ("genuine breakouts
  don't fade"). Result: **median +0.52R, mean +0.71R, 73% win** — a high-win-rate, derisk-fast
  rule, but **NOT superior to the +1R/+3R scale here** (scale median +2.0 / mean +0.78). The
  per-name detail confirms the operator's hypothesis PARTIALLY: it **DOES capture tail the +3R
  cap throws away** — MXL **+5.8R** (vs scale +2.0), STRL **+2.8R** — the genuine multi-day
  runners it held. But the day-0 trail is double-edged: it **stops out dip-then-rip names early**
  (ASTI +0.4R despite a +35R MFE — trailed out on a day-0 dip, missed the run). Net = it trades
  the reliable +2R names for the occasional held runner → mean ≈ scale, median lower, win higher.
  **No free lunch: chasing the tail (two-phase) costs the reliable middle; the scale's guaranteed
  +2R median is robust.** N=15 in-sample; two-phase params (giveback 0.5/0.33, +1R activation, d5
  cap) tunable. (`_270_exit_replay.py` rules `twophase_g50`/`g33`.)
- **Catalyst-conditional leash — TESTED, but INCONCLUSIVE (confounded by UNSOURCED catalysts;
  operator caught it 2026-06-15).** First read said "refuted" (MXL ran +5.8 on a "routine"
  catalyst, TRT lost on "game_changer") — but checking the catalyst SOURCE invalidates that: the
  cohort's grades are mostly **historical-backfill PLACEHOLDERS** — MXL's "routine" catalyst text
  is literally `"Historical scan: 57.7% gap, 26.0x rvol"` (no catalyst sourced; `catalyst_type` /
  `fire_status` = None), ditto CNTA/TRT/ASTI; and 9/17 names carry no EP row at all. A 57.7% gap
  on 26× vol HAD a real catalyst — **we never found it** (an *unknown* catalyst, not a weak one).
  The ONE properly-sourced name — **STRL = "blowout Q1 earnings" (strong) → ran +2.8R** — is
  CONSISTENT with the leash. **So the leash is NOT refuted; it is UNTESTABLE on this cohort** until
  the catalysts are properly sourced. This gates it on the **#210/#211 catalyst-sourcing backbone**
  (direct primary sources, unknown-rate KPI) — and flags a DATA-QUALITY caveat on ALL
  catalyst-conditioned #270 analysis: the backfill cohort's grades are not real reads. The
  technical-breakout reading ("the breakout IS the catalyst", `user_flagbreak_universe_and_judging`)
  remains a plausible explanation but **can't be confirmed against unknown catalysts.**
  **EXIT CONCLUSION (sourcing-independent):** scale-out (+1R/+3R, median +2R) = robust PRIMARY
  shadow; two-phase = SECONDARY shadow (73% win, captures clean runners). The catalyst-leash =
  REOPEN + re-test once #210/#211 source the cohort properly (filed follow-up).

**RULE (illustrative direction; deploy in SHADOW, size only after multi-window re-validation
+ the live forward data):** scale out FAST into the trigger-day spike — bank a floor tranche
at ~+1R + a spike tranche at ~+3R; do NOT buy-and-hold. The exact targets/fractions
(+1R/+3R, ½/½) are tuned on N=15 one window → an OPERATOR DECISION (see below), shadow first.
(W3 exits / P3 management-judge — this is that layer, built WITH the tactic.)

## Surfacing

A READY/ARMED transition is RARE (~1/week in the cohort) + actionable → operator ALERT
(NOT the #168 per-tick-noise class; `memory:feedback_alert_vs_audit`). ARMED → name joins
the intraday entry-watch + a `/`-board (watched/armed/ready) + EOD digest; ENTRY (intraday
tactic fires) → real-time alert with the structural stop (the reclaimed gap-day-low) + the
harvest-fast note. Shadow = informational; graduates to actionable only with forward-outcome
data + the exit layer (the #168 actionability gate).

## ⚠ OPERATOR DECISIONS — set BEFORE the deployable wiring (step 3)

1. **EXPANSION floor** — the ratio is unstable on near-zero pullback baselines (HCAI 86×,
   RLYB 104× are tiny-denominator artifacts) → floor the pullback-avg volume or cap the ratio.
   **▶ DATA PROBE (2026-06-14, `scripts/_270_calibration_probe.py`, N=17, ILLUSTRATIVE —
   PENDING OPERATOR SIGN-OFF, not self-certified):** the **1.5× gate is NOT the problem** —
   every real trigger passes it on the true base, and the ratio magnitude does **not** predict
   outcome (HCAI 4/30 86× → +137% WINNER, but RLYB 104× → +8% dud). Tiny-denominator inflation
   only corrupts the ratio as a DISPLAY/ranking number. **RECOMMEND: floor `base` at 0.5×ADV20**
   (caps the displayed ratio at ~36×, drops zero triggers) + **keep the gate at 1.5×**. Cosmetic
   stability, no selectivity change — the knob is low-stakes.
2. **Trigger-volume floor** — thin trigger days slip through despite the $20M gap-day
   liquidity (SILO/KFRC/CAMP < 0.5M shares) → add a min absolute / dollar-volume floor on the
   trigger bar. **▶ DATA PROBE (2026-06-14, N=17, ILLUSTRATIVE — PENDING SIGN-OFF): the cohort
   REFUTES a trigger-bar floor.** The two thinnest $-vol names TIE at $2M with OPPOSITE outcomes
   — CAMP +6% (dud) vs **SILO +37% (WINNER)** — so no $-floor separates them; the gentlest
   meaningful floor ($5M) sacrifices SILO, and $20M also drops ASTI (+83%). Same by shares (SILO
   0.27M/+37%). The **$20M gap-day liquidity SEED (the WATCHED gate) already ensures the NAME is
   liquid**; a thin trigger BAR does not predict failure here. **RECOMMEND: NO trigger-bar floor**
   — the seed suffices; revisit only if a larger cohort shows thin-trigger failures.

   **♻ RE-VALIDATION REGISTERED (operator 6/14 — don't let an N=17 finding silently go stale):**
   both knob conclusions are wired into the recurring reviews — `data_gated_reviews.yaml::delayed_ep_270_calibration_revalidation`
   (N≥30 deep tune/confirm; THE re-test = does the SILO-class thin WINNER hold or do thin triggers
   now fail?) + a cross-ref eyeball in the N≥5 graduation peek, and `_270_calibration_probe.py`
   joins the Monthly backward-check sweep when live data flows. Tuning a threshold = CHANGE_PROCESS
   + N≥30 + sign-off; the review re-bumps each cycle (recurring, not one-shot).
3. (Optional) tighten GAP/VOLX/ARM for fewer/higher-quality flags — the funnel is already selective.
4. **ANTICIPATION inclusion + maturity threshold + re-validation** — include the anticipation EOD
   entry path in the step-3 deployable? **Realized** (Layer-3 harvest, advisor 6/14, full N=8
   triggered cohort) it nets **median ≈ 0R (all-out AND scale +1R/+3R; −1R on ½-trail), mean
   negative** — *below FIRST5's matched-rule realized (+1R all-out, +2R scale), NOT the +2.9–15R
   the MFE ceilings implied.* So the honest case for inclusion is **price capture + complementarity**
   (it fires on the ~37% coil set the confirmation entry catches late), NOT a higher realized R —
   harvested, FIRST5 edges it. The **maturity gate (≥3-day base)** is the key knob — keeps all winners while
   cutting outlier reliance (top 73%→40%); confirm the threshold (≈3, in-sample). Decide over how
   many windows to re-validate before SIZING (the signal can ship shadow regardless; sizing is the
   gated decision). Re-entry discipline + the maturity chart-read surfacing must be supported.
5. **EXIT ladder targets/fractions** — the backtest (Layer 3) confirms derisk-FAST (don't hold)
   and that a scale-out ladder beats a single target in-sample (+1R/+3R ½/½ → median +2R). The
   exact targets/fractions are tuned on N=15 one window. Decide the shipped SHADOW ladder (default
   +1R/+3R ½/½) and how many windows to re-validate before SIZING; the rule ships shadow now
   (records realized R against the live forward path), sizing is the gated decision.

## Known limitations / caveats

- Cohort calibration is N=16 triggers over one ~3.5-month window — observational, not a
  multi-regime backtest. MFE is favorable-excursion, NOT realized P&L (no exit applied).
- Anticipation expectancy is N=8, **outlier-leveraged** (one name = 73% of total R; survives
  ex-top at +0.5R/name but the magnitude needs multi-window re-validation), and **conditional on
  re-entry discipline** (one-shot is −1R). The headline +2.9–15R figures are **MFE ceilings**;
  **realized (Layer-3 harvest, full N=8) median ≈ 0R (all-out and scale; −1R ½-trail), mean
  negative — below FIRST5's matched-rule realized (+1R/+2R)** — anticipation's edge is the
  earlier/lower ENTRY PRICE + complementarity, not a higher realized R than FIRST5 (advisor 6/14).
- Readiness is EOD (daily); the intraday confirmation entry-watch needs the live bar stream
  (execution-side). The anticipation signal is EOD-computable (no intraday stream needed).
- **Chart-vision maturity (#267 integration, operator 6/14):** the `base_run` gate is a cheap
  numeric proxy; the real maturity judgment is visual. **#267** builds a point-in-time
  `mi_daily_closes` renderer (no-lookahead) + a VLM chart-structure axis for the EP grade judge —
  it should be built as SHARED infra so the #270 anticipation maturity read is a 2nd consumer
  (`base_run` = pre-filter; chart-vision = the richer read, advisory→scored). Today's `charts.py`
  (Finviz live mosaic) is lookahead-unsafe and NOT usable for this. Wire #270 into #267's scope.
- Deployable wiring (scheduler job + lifecycle state table + entry-watch + alerts) is GATED
  post-#277 (it runs in `combined` = the §C rollback target).

## Change log

- **2026-06-14** — Setup SPEC created. Readiness validated vs MNTS + cohort-calibrated;
  entry tuned (FIRST5-BREAK 3.5R); exit characterized (derisk-fast). All gate-free analysis.
  Deployable wiring sequenced post-#277. Operator decisions (above) pending before wiring.
- **2026-06-14 (later)** — **ANTICIPATION entry added as Layer-2 third mode** (`_270_anticipation_replay.py`,
  step 2c). Pradeep's EOD coiled-day entry: +2.9R mean/name stop-and-reenter, validates both his
  claims. Parity vs confirmation was computed at min_base=1 (loose): FIRST5's tighter stop edges it
  7.6R vs 6.5R (after the advisor-caught MFE-parity fix — the first cut wrongly denied FIRST5 the
  breakout-day high). Anticipation's edge = the earlier/lower entry. ILLUSTRATIVE (N=8,
  outlier-leveraged, re-entry load-bearing). Decision #4 added. Gate-free.
- **2026-06-14 (later still — Layer 3)** — **EXIT/harvest BACKTESTED** (`_270_exit_replay.py`,
  operator: "go with 270"). FIRST5 entry held constant, realized R, advisor methodology
  (median+ex-top2, intrabar opt/pess bracket, day-0 minute / day-1+ daily, gap-through stops).
  N=15. RESULT: buy-and-hold loses the median name (−1R/27% win; its +1.6R mean is the
  HCAI/ASTI outlier artifact) → derisk-fast is EMPIRICALLY NECESSARY. Harvest is a same-day
  event (opt==pess everywhere). Scale-out +1R/+3R beats single-target in-sample (median +2R).
  +137% tail is NOT systematically harvestable (held runners bleed the median). Rule = scale
  out fast into the trigger-day spike; magnitudes illustrative (N=15) → operator decision #5,
  shadow-first. Gate-free.
- **2026-06-14 (e2e honesty pass — advisor holistic review)** — the advisor's whole-tactic review
  caught that the **entry-mode R ranking was MFE-vs-MFE**, not realized. Three fixes: **(a)** ran
  the ANTICIPATION win leg through the **same Layer-3 realized-exit harness** (`harvest_realized`
  in `_270_anticipation_replay.py`, full N=8 triggered cohort) — the +3.3R MFE net **collapses to
  realized median ≈ 0R (all-out and scale; −1R ½-trail), mean negative — below FIRST5's matched-rule
  realized (+1R/+2R)**, so **harvested FIRST5 edges it; no realized-R basis to prefer anticipation**
  (its edge is the earlier/lower entry PRICE + complementarity only); **(b)** **measured** the
  fill-day distribution in `_270_exit_replay.py` (was inferred from opt==pess) — confirms
  **same-day harvest: all-out banks 93% on the trigger day, scale +1R/+3R 87%**; **(c)** relabeled
  every Layer-2 entry R as an **MFE/risk ceiling** with the realized number adjacent. Verdict
  (absolute tactic) UNCHANGED: FIRST5 + derisk-fast = realized median +1–2R, positive; only the
  entry-mode *ranking* was corrected. Gate-free.
- **2026-06-14 (later still)** — **MATURITY gate** (operator: "wait for the coil to mature — this
  is where chart-reading helps"). Anticipate on a ≥3-day developed base, NOT the first quiet day.
  REAL evidence = **winner-retention** (advisor): `caught` holds at 5 while `fired` falls 11→8
  across min_base 1→3, clip at 4 → ≈3 = edge/ceiling; the +R-magnitude rise is partly mechanical
  selection (in-sample). Also: entry closer to breakout (7→5d), fewer attempts, **outlier reliance
  73%→40%**. **Parity RE-BASED at the maturity setting** (advisor — the min_base=1 number doesn't
  describe a min_base=3 cohort): @3 the tight mature coil matches FIRST5's 2% stop while keeping the
  lower entry → anticipation 15.0R vs 7.6R (N=4, illustrative; flips the loose result). Second
  window data-blocked (`mi_daily_closes` from 2025-05-12, SMA200 eats the lookback). Surfacing adds
  coil-maturity (day-N of base) for the chart-read. Gate-free.
- **2026-06-16 — GENERALIZATION Stage A (tightening recorder), operator: "undercut is one shape
  not necessary".** The lifecycle was U&R-overfit (ARMED hard-gated on the gap-low undercut, so
  coil→breakout / MA-pullback / low-vol-rest could never arm). Stage A ships a BROAD shadow
  RECORDER: `anticipation.tightening_telemetry` (+ `detect_pullback_shape`, the daily-bar EOD
  analog of `flag_detector.compute_entry_technique_annotations` which is snapshot-bound) persists
  `pullback_shape`/`pullback_shapes`/`armed_shape`/`fresh_tightening`/`fresh_2bar_tr_pct`/`atr14_pct`
  on every post-thrust row — reusing `_compute_fresh_tightening` + RMV (search-before-build;
  volume-extended adapter `bars_to_ft_rows`, equality-pinned in `test_anticipation_tightening.py`).
  The ARMED state machine + alert are UNCHANGED (narrow gap-low undercut) — the recorder gates
  NOTHING; its cohort is the calibration set for the gated Stage B (generalize the ARMED gate;
  CHANGE_PROCESS + sign-off). `replay()` stays frozen (golden test intact). Shadow; gate-free.
  TODO: slot the operator's exact "bar % range" formula (from the 6/15 tweet) into the recorder
  alongside `atr14_pct`/`fresh_2bar_tr_pct` (pluggable placeholder until confirmed).
- **2026-12-14 — #794 READ: the 0.25×ADR retry chain FAILS out of sample.** 53 terminal campaigns
  (09-09..11-30, all replayed): chain −41.1R (gap-adjusted −60.7R) vs one try at 0.75×ADR −7.3R
  (−16.9R) vs incumbent −32.9R; 23 campaigns spent all 3 stops; worst PBR −18.5R gap-adjusted.
  Fails every leg of the #545 bar (`data_gated_reviews.yaml` `delayed_entry_chain_025_794`
  resolution_2026_12_14, `scripts/probes/_verify_1214/review_794.out`). No rule changed; the recorder
  keeps writing (shadow). Reversion-flag: none (a read, not a change).
- **2026-12-05 — #794 the 0.25×ADR RETRY CHAIN recorder (SHADOW ONLY; operator 'Go' 12-04 after
  the `delayed_entry_adr_stop_variant_025_545` read: a single 0.25×ADR try lost −0.67R trail on
  31 prospective first attempts, matching the backfill; the backfill's +54.4R ex-May came only
  WITH up to 3 re-entries).** What changed: a new table `mi_delayed_entry_chain`, written LAST by
  the same 17:57 ET job (`record_chain_attempts`), chains off the 0.25 leg's OWN stop-out — the
  trigger table's re-entry rows key off the incumbent's stop-out and can never reconstruct #545.
  Rules copied from the probe's `run_chain` (`docs/analysis/545_retry_test_2026-09-02.md` §1–2):
  ep_low_reclaim first attempts only; every attempt's stop = its entry − 0.25 × the campaign's
  EP-anchored ADR$; re-arm only on the M-trail arm's STOP (a trail/time exit ends the campaign);
  window = 20 sessions from the session after each stop-out; next attempt = the earlier of
  same_pattern (fresh undercut-and-reclaim) / new_high_break (break of the campaign high through
  the latest stop-out), a same-day tie to same_pattern; level attempts derive their touch bar from
  contiguous 5-min bars, else settle daily-grade (pess); max 3 attempts (schema CHECK); each
  attempt settled on the lane's existing ladder (`compute_settlement`, both arms) with day-0
  minutes FETCHED whenever its own stop is touched on the fire day. The M-none columns are
  settled but are NOT a chain. Also narrowed the #616 no-refetch rule: the variant pass now
  fetches day-0 minutes for the 0.25 leg of an ep_low_reclaim row whose 0.25 stop was touched on
  day 0 (the DFTX/ERO/SRRK/CIFR/ACN/SMCI censoring hole); the 0.75/1.00 legs are byte-unchanged.
  Existing chains seed from EVERY post-09-02 ep_low_reclaim first attempt (a replay over stored
  bars + Polygon minutes); `recorded_lag_sessions` separates live rows (0–1) from that backfill.
  A replayed row's orphan horizon runs from the night it was recorded (so an empty minute fetch
  retries instead of censoring it), and a full re-entry window with blind sessions is re-searched
  until 7 days after the LATER of its last session and its settle night (a live campaign settles
  ~4 weeks before its window fills) before `no_reentry` is stamped with its `window_blind` count
  (excluded from the read). Blind = the probe's minute rule (a same_pattern session whose minutes
  were needed and missing) plus a session with no daily bar anywhere (stricter than the probe on
  purpose); the level-break shape adds none (a level attempt that cannot state its stop
  is no hit). A next attempt whose 0.25 stop cannot be priced ends `unscoreable` (counted). Polygon
  minute fetches are cached per (ticker, day) for one evening run (non-empty only), and the summary
  line carries the run's fetch count and the chain pass's seconds. Review fixes 12-05 (same day,
  pre-deploy). Gated read: `delayed_entry_chain_025_794` (30 complete campaigns; worst campaign
  judged with post-fire-day gap-through stops charged at the open, as #545 §4; the 0.75 leg's stop
  day is re-derived from bars). Reversion: drop the
  `record_chain_attempts` call; nothing else reads the table. No live entry, stop, sizing or
  safeguard path changed (THE LINE); live re-buys only on his sign-off after the read.

---

## 2026-08-16 — THE ENTRY ARCHITECTURE (operator) — a PIVOT LADDER plus an intraday trigger

> *"we need proper buy points and we need to define it ahead of time. EP day low and EP close are two
> that i'm familiar with. We can have multiple entry pivots as long as we clearly know how we enter
> and exit and any one of them can trigger and work. This also couples with finer grain entries like
> looking at the 620 chart intraday when it's near one of those pivots — for example, when it is
> closing in on the EP day low we switch to looking at intraday chart for an entry even if it doesn't
> touch the EP low, there may be a 620 turn near it. The main thing is there's no rigid hard rule
> here, but we have tactics and tools to help us get into EP with proper risk management."*

**This is the entry model for the whole delayed-EP family. Three parts, and the third is the one we
did not have:**

1. **A PIVOT LADDER, defined in advance.** Named price levels fixed at the EP event, not chosen
   later: **EP-day LOW · EP-day CLOSE · EP-day HIGH / ORB high · prior-day high · the reclaim levels
   · the 10-day MA.** Multiple pivots are fine and expected — **any one may trigger.**
2. **Each pivot carries its OWN entry and stop, stated up front** (CLAUDE.md SETUP vs FAMILY: no buy
   point + no stop = not a setup). A pivot without a stop is not on the ladder.
3. 🔴 **PROXIMITY, NOT TOUCH — the part that was missing.** When price *approaches* a pivot, we
   switch to the intraday chart (the **620**, his 08-07 share) and take a turn **near** it. **The
   pivot does not have to be touched.** A hard limit at the pivot is the wrong instrument: it is a
   rigid rule where he explicitly wants a zone plus a trigger.

**⚠ The INTC 2026-04-24 case shows exactly why this matters** (plan §2026-08-16): a limit at the
EP-day low of **$79.62 NEVER FILLED** — the stock bottomed at **$80.80**, about **1.5% above the
pivot**, and then ran to $130.57. A limit missed a +14R name by a percent and a half. **Under the
proximity model, $80.80 is an approach to the pivot and the 620 turn is the entry.** The EP-day
CLOSE pivot at $82.54 DID fill (04-28) and returned **+9.18R** — which is the same lesson from the
other side: more pivots on the ladder = more ways to be in the trade.

### What this makes measurable, and it is the next step

**"Approached but never touched" is currently invisible to every test we have run**, because every
entry rule modelled so far requires a touch. **Size it:** over the delayed-EP cohort, how often does
price come within a defined band of a pivot (say 0.25–0.5×ADR) WITHOUT tagging it, and what did
those names go on to do? **That number is the value of the proximity model over a hard limit** — and
it cannot be recovered from any existing result.

⚠ **The 620 trigger itself needs the intraday bars**, which we now persist for alert ticker-days
(#567, 08-15) but NOT for arbitrary later dates. A proximity+620 backtest needs a targeted minute
pull for the approach days — cheap, but it is a prerequisite, not a given.

🛑 Buy points and stops are entry discipline = THE LINE. This records the ARCHITECTURE he specified;
no rule is proposed or changed.

---

## 2026-08-16 — THE EP-DAY LOW IS AN INVALIDATION LINE (operator), and the data is emphatic

> *"shallower pull back means stronger — that is why EP low is the lowest pivot. If it drops below
> and can't reclaim, the EP failed. It may setup some other time or a different setup, but for a real
> EP it has failed, or shown weakness and not strength after EP."*

Tested directly on 99 HIGH-tier names with 60 forward sessions (60-day max excursion, ADR units):

| | n | median MFE/ADR | **≥8×ADR** | **≥15×ADR** |
|---|---|---|---|---|
| **never breached the EP-day low** | 16 | **10.5×** | **68.8%** | **25.0%** |
| breached, RECLAIMED within a week | 67 | 5.2× | 25.4% | 1.5% |
| breached, NEVER reclaimed | 16 | 4.3× | 18.8% | 6.2% |

### ✅ His framing holds, with ONE refinement the data insists on

- **Never giving back the EP-day low is the dominant signal on the board.** 68.8% reach ≥8×ADR
  against ~20–25% for anything that breaches, and **25% reach ≥15×ADR against 1.5% / 6.2%** — a
  sixteen-fold difference at the far tail.
- 🔴 **The refinement: the BREACH is the damage, not the failure to reclaim.** Breached-and-reclaimed
  (25.4% ≥8×ADR) is only marginally better than breached-and-never-reclaimed (18.8%), and at the far
  tail reclaiming is actually *worse* (1.5% vs 6.2%, on 67 vs 16 names). **A reclaim does not restore
  the name to strength** — it makes it an ordinary candidate, not a strong one.
- 📌 **So "the EP failed" is right, and it fails at the breach.** The reclaim buys a tradeable setup
  (that is what T1 measures) but not the original thesis.

### How this is usable — a MANAGEMENT signal, not an entry filter

The classification is only knowable AFTER the fact, so it cannot rank alerts on the morning. **What
it can do is grade a position you already hold:** once price breaches the EP-day low, the expected
tail collapses by roughly two-thirds and the ≥15×ADR case all but disappears. That is a
size/conviction input, and it is computable from daily bars with no new capture.

⚠ n=16 in each of the two extreme buckets; one regime (April–May); max excursion, not realized R.
🛑 Position sizing and management are entry/exit discipline = THE LINE. Measurement only.
